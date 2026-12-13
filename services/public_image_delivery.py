"""Keep public image selections and any inspected bytes in the current turn."""
import base64
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from external.public_image import download_public_image
from external.waha import send_image
from services.media_search import MAX_MEDIA_OPTIONS


SEND_PUBLIC_IMAGE = "send_public_image"


@dataclass
class _ImageResult:
    url: str
    source_url: str | None
    data: bytes | None


@dataclass
class _ImageSelections:
    results: dict[int, _ImageResult] = field(default_factory=dict)
    sent: set[int] = field(default_factory=set)


_selections: ContextVar[_ImageSelections | None] = ContextVar("public_image_selections", default=None)


@contextmanager
def public_image_turn():
    token = _selections.set(_ImageSelections())
    try:
        yield
    finally:
        _selections.reset(token)


def register_public_image(result: dict, data: bytes | None = None) -> dict:
    turn = _selections.get()
    if turn is None:
        return result
    url = result["image_url"]
    image_id = next((number for number, image in turn.results.items() if image.url == url), len(turn.results) + 1)
    existing = turn.results.get(image_id)
    turn.results[image_id] = _ImageResult(url, result.get("source_url"), data or (existing.data if existing else None))
    return {**result, "image_id": image_id}


def is_public_image_selection(image_id: object) -> bool:
    turn = _selections.get()
    return turn is not None and type(image_id) is int and image_id in turn.results


async def deliver_public_image(remote_id: str, image_id: int, caption: str = "") -> None:
    turn = _selections.get()
    if turn is None or type(image_id) is not int or image_id not in turn.results:
        raise ValueError("Image was not selected from the current public search")
    if image_id in turn.sent or len(turn.sent) >= MAX_MEDIA_OPTIONS:
        return

    image = turn.results[image_id]
    data = image.data or await download_public_image(image.url)
    caption = caption.strip()[:500] if isinstance(caption, str) else ""
    source = image.source_url or image.url
    if len(source) <= 900 - len(caption):
        caption = "\n\n".join(part for part in (caption, source) if part)
    await send_image(remote_id, base64.b64encode(data).decode("ascii"), filename="imagem.jpg", caption=caption)
    turn.sent.add(image_id)
