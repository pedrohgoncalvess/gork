import re
from typing import Iterable, List

from sqlalchemy.ext.asyncio import AsyncSession

from database.models.base import User
from database.models.content import Message
from database.operations.base import UserRepository
from database.operations.content import MessageRepository


def _has_me_mention(content: str | None) -> bool:
    return bool(content and re.search(r"(?<!\w)@me\b", content, re.IGNORECASE))


def mentions_gork(mentions: Iterable[str], gork_ids: Iterable[str | None]) -> bool:
    """True when a bare mention id (no @ or JID suffix) is one of Gork's WhatsApp ids (phone or LID)."""
    return not {gork_id for gork_id in gork_ids if gork_id}.isdisjoint(mentions)


QUOTED_MEDIA_COMMANDS = frozenset({
    "sticker",
    "image",
    "video",
    "describe",
    "deactivate",
    "tag",
    "transcribe",
    "favorite",
})


def is_quoted_media(context_message: dict | None, quoted_message) -> bool:
    ctx = context_message or {}
    return bool(
        ctx.get("image_quote")
        or ctx.get("video_quote")
        or ctx.get("sticker_quote")
        or ctx.get("audio_quote")
        or (quoted_message and quoted_message.media_id)
    )


def replies_to_gork(
    quoted_message,
    gork_user_id: int | None,
    quoted_is_media: bool,
    *,
    allow_media_quote: bool = False,
) -> bool:
    # Quoting Gork's media is not a conversation turn unless explicitly enabled.
    return bool(
        quoted_message
        and gork_user_id
        and quoted_message.user_id == gork_user_id
        and (allow_media_quote or not quoted_is_media)
    )


def verifiy_media(body: dict) -> dict[str, str]:
    event_data = body.get("data")
    message_id = event_data["key"]["id"]
    phone_send = event_data["key"]["participantAlt"] if event_data["key"].get("participantAlt") else event_data["key"].get("remoteJidAlt")
    message_type = event_data["messageType"]

    audio_message = True if message_type == "audioMessage" else False
    image_message = True if message_type == "imageMessage" else False
    sticker_message = True if message_type == "stickerMessage" else False
    video_message = True if message_type == "videoMessage" else False

    context_info = event_data.get("contextInfo") if event_data.get("contextInfo") is not None else {}
    if not context_info:
        raw_context_info = (event_data.get("message", {})
            .get("ephemeralMessage", {})
            .get("message", {})
            .get("extendedTextMessage", {})
            .get("contextInfo")
                        )
        context_info = raw_context_info if raw_context_info else {}

    quoted_id = context_info.get("stanzaId")
    quoted_sticker = context_info.get("quotedMessage", {}).get("stickerMessage")
    if not quoted_sticker:
        quoted_sticker = (
            context_info
            .get("quotedMessage", {})
            .get("ephemeralMessage", {})
            .get("message", {})
            .get("stickerMessage")
        )

    image_quote = context_info.get("quotedMessage", {}).get("imageMessage")
    if not image_quote:
        image_quote = (
            context_info
            .get("quotedMessage", {})
            .get("ephemeralMessage", {})
            .get("message", {})
            .get("imageMessage")
        )

    video_quote = context_info.get("quotedMessage", {}).get("videoMessage")
    if not video_quote:
        video_quote = (
            context_info
            .get("quotedMessage", {})
            .get("ephemeralMessage", {})
            .get("message", {})
            .get("videoMessage")
        )

    document_quote = context_info.get("quotedMessage", {}).get("documentMessage")
    if not document_quote:
        document_quote = (
            context_info
            .get("quotedMessage", {})
            .get("ephemeralMessage", {})
            .get("message", {})
            .get("documentMessage")
        )

    caption = context_info.get('imageMessage', {}).get('caption', '')
    if not caption:
        context_info.get('videoMessage', {}).get('caption', '')

    conversation = caption if caption else event_data["message"].get("conversation", "")

    if not conversation:
        conversation = (
            event_data["message"]
            .get("ephemeralMessage", {})
            .get("message", {})
            .get("extendedTextMessage", {})
            .get("text", "")
        )
        if not conversation:
            conversation = event_data["message"].get("videoMessage", {}).get("caption", "")
        if not conversation:
            conversation = event_data["message"].get("imageMessage", {}).get("caption", "")
        if not conversation:
            conversation = (event_data["message"].get("documentMessage") or {}).get("caption", "")

    quoted_message_payload = context_info.get("quotedMessage", {}) or {}
    ephemeral_quoted_payload = (
        quoted_message_payload.get("ephemeralMessage", {}).get("message", {}) or {}
    )
    text_quote = quoted_message_payload.get("conversation")
    if not text_quote:
        text_quote = (quoted_message_payload.get("extendedTextMessage") or {}).get("text")
    if not text_quote:
        text_quote = (ephemeral_quoted_payload.get("extendedTextMessage") or {}).get("text")
    if not text_quote and isinstance(image_quote, dict):
        text_quote = image_quote.get("caption")
    if not text_quote and isinstance(video_quote, dict):
        text_quote = video_quote.get("caption")
    if not text_quote and isinstance(document_quote, dict):
        text_quote = document_quote.get("caption")

    audio_quote = context_info.get("quotedMessage", {}).get("audioMessage")
    if not audio_quote:
        audio_quote = (
            context_info
            .get("quotedMessage", {})
            .get("ephemeralMessage", {})
            .get("message", {})
            .get("audioMessage")
        )

    quoted_mentions_raw: list[str] = []
    for candidate in (
        quoted_message_payload.get("extendedTextMessage"),
        ephemeral_quoted_payload.get("extendedTextMessage"),
        image_quote,
        video_quote,
        document_quote,
    ):
        if isinstance(candidate, dict):
            candidate_ctx = candidate.get("contextInfo") or {}
            candidate_mentions = candidate_ctx.get("mentionedJid") or candidate_ctx.get("mentionedJID") or []
            if candidate_mentions:
                quoted_mentions_raw.extend(candidate_mentions)

    quoted_participant = context_info.get("participant")

    mentions: list[str] = list(context_info.get("mentionedJid", []) or [])
    if not mentions:
        mentions = list((
            context_info
            .get("ephemeralMessage", {})
            .get("message", {})
            .get("extendedTextMessage", {})
            .get("contextInfo", {})
            .get("mentionedJid", [])
        ) or [])

    if _has_me_mention(conversation) and phone_send:
        mentions.append(phone_send)

    clean_id = lambda t: t.replace("@s.whatsapp.net", "").replace("@lid", "")
    tt_mentions = list(dict.fromkeys(
        clean_id(mention) for mention in mentions if isinstance(mention, str)
    ))
    quoted_mentions = list(dict.fromkeys(
        clean_id(mention) for mention in quoted_mentions_raw if isinstance(mention, str)
    ))

    medias = {}
    if quoted_id:
        medias.update({"quoted_message": quoted_id})
    if quoted_participant and isinstance(quoted_participant, str):
        medias.update({"quoted_sender": clean_id(quoted_participant)})
    if quoted_sticker:
        medias.update({"sticker_quote": quoted_id})
    if conversation:
        medias.update({"text_message": conversation})
    if audio_quote:
        medias.update({"audio_quote": quoted_id})
    if image_quote:
        medias.update({"image_quote": quoted_id})
    if video_quote:
        medias.update({"video_quote": quoted_id})
    if image_message:
        medias.update({"image_message": message_id})
    if audio_message:
        medias.update({"audio_message": message_id})
    if sticker_message:
        medias.update({"sticker_message": message_id})
    if video_message:
        medias.update({"video_message": message_id})
    if message_type == "documentMessage":
        document = event_data["message"].get("documentMessage") or {}
        medias["document_message"] = message_id
        filename = document.get("fileName") or document.get("filename")
        if isinstance(filename, str) and filename.strip():
            medias["document_name"] = filename
    if text_quote:
        medias.update({"text_quote": (text_quote, quoted_id)})
    if tt_mentions:
        medias.update({"mentions": tt_mentions})
    if quoted_mentions:
        medias.update({"quoted_mentions": quoted_mentions})

    return medias


async def get_mentions_from_content(db_message: Message, db: AsyncSession) -> List[User]:
    content = db_message.content or ""
    mention_ids = re.findall(r'@(\d{7,25})', content)
    mentions_all = bool(re.search(r"(?<!\w)@all\b", content, re.IGNORECASE))
    mentions_me = _has_me_mention(content)

    if not mention_ids and not mentions_all and not mentions_me:
        return []

    if mentions_all and db_message.group_id:
        message_repo = MessageRepository(db)
        mentioned_users = await message_repo.get_users_by_group(db_message.group_id)
    else:
        mentioned_users = []
        if db_message.group_id:
            user_repo = UserRepository(db)
            for mention_id in mention_ids:
                user = await user_repo.find_by_phone_or_id(mention_id)
                if user and all(existing.id != user.id for existing in mentioned_users):
                    mentioned_users.append(user)

    if mentions_me and db_message.user_id:
        user_repo = UserRepository(db)
        sender = await user_repo.find_by_id(db_message.user_id)
        if sender and all(existing.id != sender.id for existing in mentioned_users):
            mentioned_users.append(sender)

    return mentioned_users
