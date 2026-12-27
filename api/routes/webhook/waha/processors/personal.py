from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession

from api.routes.webhook.waha.handles.core import get_explicit_command_feature, is_message_too_old
from api.routes.webhook.waha.processors.common import process_commands
from database.operations.base import UserRepository, WhiteListRepository
from database.operations.content import MessageRepository
from services import (
    QUOTED_MEDIA_COMMANDS,
    is_quoted_media,
    save_image_if_new,
    save_media_if_new,
    save_profile_pic,
    save_video_if_new,
    verifiy_media,
)
from utils import get_instance_number


async def process_private_message(
        body: dict,
        event_data: dict,
        remote_id: str,
        number: str,
        db: AsyncSession,
        scheduler: AsyncIOScheduler
):
    contact_name = event_data["pushName"]
    message_id = event_data["key"]["id"]
    context = verifiy_media(body)

    if await is_message_too_old(event_data["messageTimestamp"]):
        return

    user_repo = UserRepository(db)
    message_repo = MessageRepository(db)
    whitelist_repo = WhiteListRepository(db)

    user = await user_repo.find_or_create(name=contact_name, lid=remote_id, phone_number=number)
    _ = await save_profile_pic(user.id)

    is_whitelisted = await whitelist_repo.is_whitelisted(
        sender_type="user",
        sender_id=user.id
    )
    from services.setup import settings
    config = await settings(db)
    is_whitelisted = is_whitelisted or (config["test_mode"] and number == config["test_number"])

    conversation = context.get("text_message", "")

    quoted_message = (
        await message_repo.find_by_message_id(context["quoted_message"])
        if context.get("quoted_message") else None
    )

    db_message = await message_repo.find_or_create(
        message_id=message_id,
        sender_id=user.id,
        group_id=None,
        content=conversation,
        created_at=datetime.fromtimestamp(event_data["messageTimestamp"]),
        quoted_message_id=quoted_message.id if quoted_message else None,
    )

    if context.get("image_message"):
        media = await save_image_if_new(
            db=db,
            user_id=user.id,
            message_id=message_id,
            image_message_id=context["image_message"],
            group_id=None,
        )
        media_id = media.id if media else None
    elif context.get("video_message"):
        media = await save_video_if_new(
            db=db,
            user_id=user.id,
            message_id=message_id,
            video_message_id=context["video_message"],
            group_id=None,
        )
        media_id = media.id if media else None
    elif context.get("sticker_message"):
        media = await save_media_if_new(
            db=db,
            user_id=user.id,
            message_id=message_id,
            media_message_id=context["sticker_message"],
            media_type="sticker",
            group_id=None,
        )
        media_id = media.id if media else None
    elif context.get("audio_message"):
        media = await save_media_if_new(
            db=db,
            user_id=user.id,
            message_id=message_id,
            media_message_id=context["audio_message"],
            media_type="audio",
            group_id=None,
        )
        media_id = media.id if media else None
    elif context.get("document_message"):
        media = await save_media_if_new(
            db=db, user_id=user.id, message_id=message_id,
            media_message_id=context["document_message"], media_type="document",
            media_name=context.get("document_name"),
        )
        media_id = media.id if media else None
    else:
        media_id = None

    if media_id:
        db_message = await message_repo.update(db_message.id, {"media_id": media_id})

    if not is_whitelisted:
        return

    explicit_command = get_explicit_command_feature(conversation)
    if (
        not getattr(user, "reply_to_media_quote", False)
        and is_quoted_media(context, quoted_message)
        and quoted_message is not None
    ):
        user_gork = await user_repo.find_by_phone(await get_instance_number())
        if (
            user_gork
            and quoted_message.user_id == user_gork.id
            and explicit_command not in QUOTED_MEDIA_COMMANDS
        ):
            return

    if ("audio_message" in context and explicit_command != "tag"
            and media and media.type == "audio" and media.description):
        conversation = media.description
        db_message = await message_repo.update(db_message.id, {
            "content": conversation, "content_embedding": media.description_embedding,
        })
        context["text_message"] = conversation

    await process_commands(
        conversation,
        number or f"{remote_id}@lid",
        message_id,
        user,
        body,
        None,
        db,
        scheduler,
        context,
        db_message,
    )
