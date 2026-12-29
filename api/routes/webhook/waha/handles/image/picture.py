from typing import List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from database.models.base import User
from database.operations.base import UserRepository
from s3 import S3Client
from utils import get_instance_number


def _normalize_identifier(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.split("@", 1)[0].split(":", 1)[0].strip().lstrip("+")
    return normalized or None


def _identifier_variants(value: str | None) -> set[str]:
    normalized = _normalize_identifier(value)
    if not normalized:
        return set()
    variants = {normalized}
    if normalized.isdigit() and normalized.startswith("55"):
        if len(normalized) == 13 and normalized[4] == "9":
            variants.add(normalized[:4] + normalized[5:])
        elif len(normalized) == 12:
            variants.add(normalized[:4] + "9" + normalized[4:])
    return variants


async def _load_bot_identity(
    db: Optional[AsyncSession] = None,
) -> tuple[set[int], set[str]]:
    from services.setup import settings

    bot_user_ids: set[int] = set()
    bot_identifiers: set[str] = set()
    phone_number: str | None = None

    try:
        config = await settings(db)
    except Exception:
        config = None

    if isinstance(config, dict):
        principal_user_id = config.get("principal_user_id")
        if isinstance(principal_user_id, int):
            bot_user_ids.add(principal_user_id)
        phone_number = _normalize_identifier(config.get("phone_number"))
        if phone_number:
            bot_identifiers.update(_identifier_variants(phone_number))
        lid = _normalize_identifier(config.get("lid"))
        if lid:
            bot_identifiers.add(lid)

    if not phone_number:
        try:
            phone_number = _normalize_identifier(await get_instance_number())
        except Exception:
            phone_number = None
        if phone_number:
            bot_identifiers.update(_identifier_variants(phone_number))

    if db is not None and phone_number:
        try:
            bot_user = await UserRepository(db).find_by_phone(phone_number)
        except Exception:
            bot_user = None
        if bot_user:
            if isinstance(getattr(bot_user, "id", None), int):
                bot_user_ids.add(bot_user.id)
            bot_identifiers.update(_identifier_variants(getattr(bot_user, "phone_number", None)))
            bot_identifiers.update(_identifier_variants(getattr(bot_user, "src_id", None)))

    return bot_user_ids, bot_identifiers


def _is_bot_mention(
    mention: User,
    bot_user_ids: set[int],
    bot_identifiers: set[str],
) -> bool:
    mention_id = getattr(mention, "id", None)
    if isinstance(mention_id, int) and mention_id in bot_user_ids:
        return True

    mention_identifiers = (
        _identifier_variants(getattr(mention, "phone_number", None))
        | _identifier_variants(getattr(mention, "src_id", None))
    )
    return bool(mention_identifiers and not bot_identifiers.isdisjoint(mention_identifiers))


async def get_pictures(
    mentions: List[User],
    db: Optional[AsyncSession] = None,
) -> list[tuple[str | None, str]]:
    if not mentions:
        return []

    bot_user_ids, bot_identifiers = await _load_bot_identity(db)
    filtered_mentions = [
        mention for mention in mentions if not _is_bot_mention(mention, bot_user_ids, bot_identifiers)
    ]
    if not filtered_mentions:
        return []

    s3_client = None
    pictures: list[tuple[str | None, str]] = []
    for mention in filtered_mentions:
        if mention.profile_pic_path:
            if s3_client is None:
                s3_client = S3Client()
                _ = await s3_client.connect()
            image_base64 = await s3_client.get_image_base64("whatsapp", mention.profile_pic_path)
            pictures.append(("picture", image_base64))
        else:
            pictures.append((None, f"O vagabundo {mention.name} não tem foto salva."))

    return pictures
