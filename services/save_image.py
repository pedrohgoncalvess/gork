import base64
import hashlib
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from database.models.content import Media
from database.operations.content import MediaRepository, MessageRepository
from external.waha import download_media
from log import logger
from services.save_media import save_media_if_new
from utils import get_phash
from agents.describe_video.agent import is_animation


PHASH_MAX_DISTANCE = 8


async def save_image_if_new(
        db: AsyncSession,
        user_id: int,
        message_id: str,
        image_message_id: str,
        group_id: Optional[int] = None,
        media_type: str = "image",
) -> Media | None:
    media_base64, name = await download_media(image_message_id)
    if not media_base64:
        return None

    decoded = base64.b64decode(media_base64)
    media_hash = hashlib.sha256(decoded).digest()
    media_repo = MediaRepository(db)
    if is_animation(decoded) or await media_repo.find_by_hash(media_hash):
        return await save_media_if_new(
            db=db, user_id=user_id, message_id=message_id,
            media_message_id=image_message_id, media_type=media_type,
            group_id=group_id, media_base64=media_base64, media_name=name,
        )

    message_repo = MessageRepository(db)
    message = await message_repo.find_by_message_id(message_id)
    message_id_db = message.id if message else None
    message_media_id = message.media_id if message else None

    phash = None
    try:
        phash = get_phash(media_base64)
        similar_media = await media_repo.find_by_similar_phash(phash, max_distance=PHASH_MAX_DISTANCE)
        if similar_media and similar_media.description:
            if message_id_db and message_media_id != similar_media.id:
                await message_repo.update(message_id_db, {"media_id": similar_media.id})
            return similar_media
    except Exception as e:
        await logger.warning("Media", "PerceptualHash", f"Failed to compute or match phash for {message_id}: {e}")

    return await save_media_if_new(
        db=db,
        user_id=user_id,
        message_id=message_id,
        media_message_id=image_message_id,
        media_type=media_type,
        group_id=group_id,
        phash=phash,
        media_base64=media_base64,
        media_name=name,
    )
