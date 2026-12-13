from contextlib import nullcontext
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession

from api.routes.webhook.waha.handles.audio import transcribe_audio
from api.routes.webhook.waha.handles.core import (
    get_explicit_command_feature,
    is_message_too_old,
)
from api.routes.webhook.waha.processors.common import process_commands
from database.operations.base import GroupRepository, UserRepository, WhiteListRepository
from database.operations.content import MediaRepository, MessageRepository
from external.waha import get_group_info, send_message
from log import logger
from services import (
    BLACK_LIST_MESSAGE,
    is_feature_blocked,
    log_blocked_request,
    save_image_if_new,
    save_media_if_new,
    save_profile_pic,
    save_video_if_new,
    verifiy_media,
)
from services.message_buffer import buffer_group_message, clear_group_message_buffer
from services.conversation_lock import serialize_group_conversation
from utils import get_instance_number


async def process_group_message(
        body: dict,
        remote_id: str,
        db: AsyncSession,
        scheduler: AsyncIOScheduler,
):
    group_jid = remote_id.replace("@g.us", "")

    event_data = body["data"]
    sender_jids = [event_data["key"]["participant"], event_data["key"].get("participantAlt", "")]
    contact_id = next((value.split("@")[0] for value in sender_jids if value.endswith("@lid")), sender_jids[0].split("@")[0])
    phone_number = next((value.split("@")[0] for value in sender_jids if value.endswith("@s.whatsapp.net")), None)
    contact_name = event_data["pushName"]
    message_id = event_data["key"]["id"]
    context_message = verifiy_media(body)

    if await is_message_too_old(event_data["messageTimestamp"]):
        received_at_raw = body.get("date_time")
        try:
            received_at = datetime.fromisoformat(
                received_at_raw.replace("Z", "+00:00")
            ).astimezone(timezone.utc).replace(tzinfo=None)
        except (AttributeError, ValueError):
            received_at = None

        # O provedor pode reenviar timestamps com o relógio da instância defasado.
        # Se o webhook foi recebido agora, processamos a mensagem e registramos o desvio.
        if received_at and not await is_message_too_old(received_at.timestamp()):
            await logger.warn(
                "GroupMessage",
                "TimestampClockSkew",
                f"message_id={message_id} timestamp={event_data['messageTimestamp']} "
                f"webhook_date_time={received_at_raw}",
            )
        else:
            await logger.info(
                "GroupMessage",
                "IgnoredStaleMessage",
                f"message_id={message_id} timestamp={event_data['messageTimestamp']}",
            )
            return

    user_repo = UserRepository(db)
    group_repo = GroupRepository(db)
    message_repo = MessageRepository(db)
    whitelist_repo = WhiteListRepository(db)
    user_gork = await user_repo.find_by_phone((await get_instance_number()))

    user = await user_repo.find_or_create(name=contact_name, lid=contact_id, phone_number=phone_number)
    _ = await save_profile_pic(user.id)

    group = await group_repo.find_or_create(group_jid=group_jid)

    if not group.name:
        gp_infos = await get_group_info(remote_id)
        group = await group_repo.find_or_create(
            group_jid=group_jid,
            name=gp_infos["subject"],
            description=gp_infos.get("desc"),
        )

    is_whitelisted = await whitelist_repo.is_whitelisted(
        sender_type="group",
        sender_id=group.id
    )

    conversation = context_message.get("text_message", "")
    quoted_message_ext_id = context_message.get("quoted_message")
    quoted_message = (
        await message_repo.find_by_message_id(quoted_message_ext_id)
        if quoted_message_ext_id
        else None
    )

    db_message = await message_repo.find_or_create(
        message_id=message_id,
        sender_id=user.id,
        group_id=group.id,
        content=conversation,
        created_at=datetime.fromtimestamp(event_data["messageTimestamp"]),
        quoted_message_id=quoted_message.id if quoted_message else None
    )

    if context_message.get("image_message"):
        media_message = await save_image_if_new(
            db=db,
            user_id=user.id,
            message_id=message_id,
            image_message_id=context_message["image_message"],
            group_id=group.id,
        )
        media_id = media_message.id if media_message else None
    elif context_message.get("video_message"):
        video_id = context_message.get("video_message")
        media_message = await save_video_if_new(
            db=db,
            user_id=user.id,
            message_id=message_id,
            video_message_id=video_id,
            group_id=group.id,
        )
        media_id = media_message.id if media_message else None
    elif context_message.get("sticker_message"):
        media_message = await save_media_if_new(
            db=db,
            user_id=user.id,
            message_id=message_id,
            media_message_id=context_message["sticker_message"],
            media_type="sticker",
            group_id=group.id,
        )
        media_id = media_message.id if media_message else None
    elif context_message.get("audio_message"):
        media_message = await save_media_if_new(
            db=db,
            user_id=user.id,
            message_id=message_id,
            media_message_id=context_message["audio_message"],
            media_type="audio",
            group_id=group.id,
        )
        media_id = media_message.id if media_message else None
    elif context_message.get("document_message"):
        media_message = await save_media_if_new(
            db=db, user_id=user.id, message_id=message_id,
            media_message_id=context_message["document_message"], media_type="document",
            group_id=group.id, media_name=context_message.get("document_name"),
        )
        media_id = media_message.id if media_message else None
    else:
        media_id = None

    if media_id:
        db_message = await message_repo.update(db_message.id, {"media_id": media_id})

    if not is_whitelisted:
        return

    mentions: list[str] = context_message.get("mentions", [])

    is_mention = False
    for mention in mentions:
        if not is_mention:
            tt_mention = (mention
                          .replace("@lid", "")
                          .replace("s.whatsapp.net", "")
                          .replace("@", "")
                          ).strip()
            if tt_mention == (await get_instance_number()) or (user_gork and tt_mention == user_gork.src_id):
                is_mention = True

    is_quoted_image = bool(context_message.get("image_quote"))
    if not is_quoted_image and quoted_message and quoted_message.media_id:
        media_repo = MediaRepository(db)
        quoted_media = await media_repo.find_by_id(quoted_message.media_id)
        if quoted_media and quoted_media.type == "image":
            is_quoted_image = True

    is_reply_to_gork = bool(
        quoted_message
        and user_gork
        and quoted_message.user_id == user_gork.id
        and not is_quoted_image
    )

    requested_feature = get_explicit_command_feature(conversation)

    if is_mention or is_reply_to_gork or requested_feature:
        if group.auto_message:
            await clear_group_message_buffer(group.id)

    if not is_mention and not is_reply_to_gork and not requested_feature:
        if group.auto_message:
            await buffer_group_message(
                group_id=group.id,
                message_db_id=db_message.id,
                remote_id=remote_id,
                scheduler=scheduler,
            )
        return

    requested_feature = requested_feature or "interaction"
    if await is_feature_blocked(
        db,
        user.id,
        requested_feature or "interaction",
    ):
        await log_blocked_request(
            user_id=user.id,
            group_id=group.id,
            feature=requested_feature or "interaction",
            message_id=message_id,
            source="group-command",
        )
        await send_message(remote_id, BLACK_LIST_MESSAGE, message_id)
        return

    if "audio_message" in context_message and requested_feature != "tag":
        conversation = await transcribe_audio(body, user.id, group.id)
        if conversation:
            db_message = await message_repo.update(
                db_message.id,
                {"content": conversation},
            )
            context_message["text_message"] = conversation
            from services.media_search import index_audio_transcript
            await index_audio_transcript(db, user.id, db_message, conversation, group.id)

    # Sticker and moderation commands do not need the agent's conversation lock,
    # which may outlive a restarted worker.
    command_context = (
        nullcontext()
        if requested_feature in ("sticker", "tag", "ban", "unban")
        else serialize_group_conversation(group.id)
    )
    async with command_context:
        await process_commands(
            conversation,
            remote_id,
            message_id,
            user,
            body,
            group.id,
            db,
            scheduler,
            context_message,
            db_message,
        )
