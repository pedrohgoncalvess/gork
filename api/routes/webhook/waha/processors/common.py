import re
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession

from api.routes.webhook.waha.handles import (
    clean_text,
    handle_audio_command,
    handle_consumption_command,
    handle_deactivate_command,
    handle_conversation_agent,
    handle_describe_image_command,
    handle_favorite_message,
    handle_help_command,
    handle_image_command,
    handle_instagram_command,
    handle_list_favorites_message,
    handle_list_images_command,
    handle_model_command,
    handle_philo_command,
    handle_picture_command,
    handle_remember_command,
    handle_remove_favorite,
    handle_resume_command,
    handle_sticker_command,
    handle_transcribe_command,
    handle_twitter_command,
    handle_version_command,
    handle_video_command,
    handle_youtube_command,
    get_explicit_command_feature,
    has_explicit_command,
)
from database.models.base import User
from api.routes.webhook.waha.handles.media_tag import handle_tag_command
from database.models.content import Message
from external.waha import send_message
from services import get_disabled_command_message, get_mentions_from_content, parse_params


async def process_commands(
        conversation: str,
        remote_id: str,
        message_id: str,
        user: User,
        body: dict,
        group_id: Optional[int],
        db: AsyncSession,
        scheduler: AsyncIOScheduler,
        context: dict[str, str],
        db_message: Message,
):
    treated_text = clean_text(conversation)
    has_explicit = has_explicit_command(conversation)
    requested_command = (
        get_explicit_command_feature(conversation)
        if has_explicit
        else "interaction"
    )
    disabled_message = await get_disabled_command_message(
        db=db,
        command=requested_command or "interaction",
        user_id=user.id,
        group_id=group_id,
    )
    if disabled_message:
        await send_message(remote_id, disabled_message, message_id)
        return

    if has_explicit:
        await process_explicit_commands(
            conversation, remote_id, message_id, user,
            body, group_id, treated_text, db, scheduler, context, db_message
        )
    else:
        await handle_conversation_agent(
            remote_id, user, db_message,
            db, scheduler, context
        )


async def process_explicit_commands(
        conversation: str,
        remote_id: str,
        message_id: str,
        user: User,
        body: dict,
        group_id: Optional[int],
        treated_text: str,
        db: AsyncSession,
        scheduler: AsyncIOScheduler,
        context: dict[str, str],
        db_message: Message,
):
    lw_conversation = conversation.lower()
    if re.search(r"(?<!\S)!ban(?=\s|$)", lw_conversation):
        from services.group_ban import handle_ban_command
        await handle_ban_command(remote_id, conversation, message_id, body)
        return
    if re.search(r"(?<!\S)!unban(?=\s|$)", lw_conversation):
        from services.group_ban import handle_unban_command
        await handle_unban_command(remote_id, conversation, message_id, body)
        return
    if "!status" in lw_conversation:
        await send_message(remote_id, "🤖 Robo do mito está pronto", message_id)
        return

    if "!help" in lw_conversation:
        await handle_help_command(remote_id, message_id)
        return

    if re.search(r"(?<!\S)!version(?=\s|$)", lw_conversation):
        await handle_version_command(remote_id, message_id)
        return

    if "!model" in lw_conversation:
        await handle_model_command(remote_id, message_id, db, user_id=user.id, group_id=group_id)
        return

    if "!resume" in lw_conversation:
        await handle_resume_command(remote_id, message_id, user.id, group_id)
        return

    if "!transcribe" in lw_conversation:
        await handle_transcribe_command(remote_id, message_id, body, user.id, group_id)
        return

    if re.search(r"(?<!\S)!audio(?=\s|$)", lw_conversation):
        await handle_audio_command(
            conversation, remote_id, user, db_message, db, scheduler, context, group_id,
        )
        return

    if "!image" in lw_conversation:
        await handle_image_command(
            remote_id,
            user.id,
            db_message,
            context=context,
        )
        return

    if "!describe" in lw_conversation:
        await handle_describe_image_command(remote_id, db_message, db_message.user_id, db, group_id)
        return

    if re.search(r"(?<!\S)!deactivate(?=\s|$)", lw_conversation):
        await handle_deactivate_command(remote_id, db_message, db, context)
        return

    if "!sticker" in lw_conversation:
        await handle_sticker_command(remote_id, db_message, db, context)
        return

    if re.search(r"(?<!\S)!tag(?=\s|$)", lw_conversation):
        await handle_tag_command(remote_id, db_message, context)
        return

    if "!video" in lw_conversation:
        await handle_video_command(
            remote_id=remote_id,
            user_id=user.id,
            db_message=db_message,
            db=db,
        )
        return

    if "!remember" in lw_conversation:
        await handle_remember_command(
            scheduler, remote_id, message_id, user.id, treated_text, group_id
        )
        return

    if "!usage" in lw_conversation:
        params = parse_params(conversation)
        if group_id:
            await handle_consumption_command(
                remote_id,
                group_id=group_id,
                user_name=params.get("user"),
                when=params.get("when"),
                granularity=params.get("granularity"),
            )
        else:
            await handle_consumption_command(
                remote_id,
                user_id=user.id,
                when=params.get("when"),
                granularity=params.get("granularity"),
            )
        return

    if "!gallery" in lw_conversation:
        if group_id:
            await handle_list_images_command(remote_id, db_message, db, group_id=group_id)
        else:
            await handle_list_images_command(remote_id, db_message, db, user_id=user.id)
        return

    if "!picture" in lw_conversation:
        mentions = await get_mentions_from_content(db_message, db)
        await handle_picture_command(remote_id, mentions)
        return

    if "!favorite" in lw_conversation:
        if "!list" in lw_conversation:
            await handle_list_favorites_message(remote_id, db, message_id, user.id, group_id)
            return

        if "!remove" in lw_conversation:
            await handle_remove_favorite(remote_id, db, conversation, user.id if not group_id else None, group_id)
            return

        await handle_favorite_message(remote_id, context, db)
        return

    if "!twitter" in lw_conversation:
        await handle_twitter_command(remote_id, conversation, message_id)
        return

    if "!instagram" in lw_conversation:
        await handle_instagram_command(remote_id, conversation, message_id)
        return

    if re.search(r"(?<!\S)!youtube(?=\s|$)", lw_conversation):
        await handle_youtube_command(remote_id, conversation, message_id)
        return

    if "!philo" in lw_conversation:
        params = parse_params(conversation)
        await handle_philo_command(
            remote_id=remote_id,
            message_id=message_id,
            conversation=conversation,
            db_message=db_message,
            db=db,
            params=params,
        )
        return

    await handle_conversation_agent(
        remote_id=remote_id,
        user=user,
        db_message=db_message,
        db=db,
        scheduler=scheduler,
        context=context,
    )
