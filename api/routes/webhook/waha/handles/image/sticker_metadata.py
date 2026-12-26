"""WhatsApp WebP EXIF metadata helpers and parameter resolution for stickers."""

from dataclasses import dataclass
from io import BytesIO
import json
import struct

from PIL import Image


DEFAULT_STICKER_PACK_ID = "com.gork.stickers"
DEFAULT_STICKER_PACK_NAME = "Gork"

_NEGATIVE_VALUES = {"false", "f", "0", "no", "n"}
_VP8X_EXIF_FLAG = 0x08
_VP8X_ALPHA_FLAG = 0x10

# Standard 22-byte little-endian TIFF header used by WhatsApp stickers (tag 0x5741).
_WHATSAPP_EXIF_PREFIX = bytes([
    0x49, 0x49, 0x2A, 0x00,  # Little-endian TIFF ("II*\0")
    0x08, 0x00, 0x00, 0x00,  # Offset to first IFD (8)
    0x01, 0x00,              # Number of IFD entries (1)
    0x41, 0x57,              # Tag 0x5741 ("WA")
    0x07, 0x00,              # Type 7 (UNDEFINED)
])
_WHATSAPP_EXIF_OFFSET = bytes([0x16, 0x00, 0x00, 0x00])


@dataclass(frozen=True)
class StickerMetadataOptions:
    enabled: bool = True
    pack_name: str = DEFAULT_STICKER_PACK_NAME
    publisher: str = ""
    should_describe: bool = True


def _extract_string_override(params: dict, key: str) -> str | None:
    if key not in params:
        return None
    value = params[key]
    if value is None or isinstance(value, bool):
        return None
    return str(value).strip()


def resolve_sticker_metadata_options(params: dict | None) -> StickerMetadataOptions:
    """Resolve :metadata, :pack and :author flags into sticker metadata behavior."""
    params = params or {}
    raw_metadata = params.get("metadata", True)
    if isinstance(raw_metadata, bool):
        enabled = raw_metadata
    else:
        enabled = str(raw_metadata).strip().lower() not in _NEGATIVE_VALUES

    if not enabled:
        return StickerMetadataOptions(
            enabled=False,
            pack_name="",
            publisher="",
            should_describe=False,
        )

    pack_override = _extract_string_override(params, "pack")
    author_override = _extract_string_override(params, "author")
    manipulated = pack_override is not None or author_override is not None

    return StickerMetadataOptions(
        enabled=True,
        pack_name=pack_override if pack_override is not None else DEFAULT_STICKER_PACK_NAME,
        publisher=author_override if author_override is not None else "",
        should_describe=not manipulated,
    )


def is_webp_bytes(data: bytes | None) -> bool:
    return bool(
        isinstance(data, (bytes, bytearray))
        and len(data) >= 12
        and data[:4] == b"RIFF"
        and data[8:12] == b"WEBP"
    )


def build_whatsapp_exif(
    pack_name: str = DEFAULT_STICKER_PACK_NAME,
    publisher: str = "",
    *,
    pack_id: str = DEFAULT_STICKER_PACK_ID,
    emojis: list[str] | None = None,
) -> bytes:
    payload = {
        "sticker-pack-id": pack_id,
        "sticker-pack-name": pack_name,
        "sticker-pack-publisher": publisher,
        "emojis": list(emojis) if emojis else [],
    }
    json_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return (
        _WHATSAPP_EXIF_PREFIX
        + struct.pack("<I", len(json_bytes))
        + _WHATSAPP_EXIF_OFFSET
        + json_bytes
    )


def _iter_riff_chunks(webp_bytes: bytes) -> list[tuple[bytes, bytes]]:
    chunks: list[tuple[bytes, bytes]] = []
    offset = 12
    total = len(webp_bytes)
    while offset + 8 <= total:
        fourcc = webp_bytes[offset:offset + 4]
        size = struct.unpack("<I", webp_bytes[offset + 4:offset + 8])[0]
        data_start = offset + 8
        data_end = data_start + size
        if data_end > total:
            raise ValueError("Truncated WebP RIFF chunk")
        chunks.append((fourcc, webp_bytes[data_start:data_end]))
        offset = data_end + (size & 1)
    return chunks


def _pack_chunk(fourcc: bytes, payload: bytes) -> bytes:
    padding = b"\x00" if len(payload) & 1 else b""
    return fourcc + struct.pack("<I", len(payload)) + payload + padding


def _build_vp8x_chunk(webp_bytes: bytes, chunks: list[tuple[bytes, bytes]]) -> bytes:
    with Image.open(BytesIO(webp_bytes)) as image:
        width, height = image.size
        has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
    if any(fourcc == b"ALPH" for fourcc, _ in chunks):
        has_alpha = True
    flags = _VP8X_EXIF_FLAG | (_VP8X_ALPHA_FLAG if has_alpha else 0)
    payload = (
        struct.pack("<I", flags)
        + (width - 1).to_bytes(3, "little")
        + (height - 1).to_bytes(3, "little")
    )
    return payload


def embed_sticker_metadata(
    webp_bytes: bytes,
    *,
    pack_name: str = DEFAULT_STICKER_PACK_NAME,
    publisher: str = "",
    pack_id: str = DEFAULT_STICKER_PACK_ID,
    emojis: list[str] | None = None,
) -> bytes:
    """Embed a WhatsApp sticker EXIF chunk into a static or animated WebP container."""
    if not is_webp_bytes(webp_bytes):
        return webp_bytes

    chunks = _iter_riff_chunks(webp_bytes)
    if not chunks:
        return webp_bytes

    exif_payload = build_whatsapp_exif(
        pack_name=pack_name,
        publisher=publisher,
        pack_id=pack_id,
        emojis=emojis,
    )

    filtered: list[tuple[bytes, bytes]] = [
        (fourcc, payload) for fourcc, payload in chunks if fourcc != b"EXIF"
    ]

    if filtered and filtered[0][0] == b"VP8X" and len(filtered[0][1]) == 10:
        vp8x = bytearray(filtered[0][1])
        vp8x[0] |= _VP8X_EXIF_FLAG
        filtered[0] = (b"VP8X", bytes(vp8x))
    else:
        vp8x_payload = _build_vp8x_chunk(webp_bytes, filtered)
        filtered.insert(0, (b"VP8X", vp8x_payload))

    filtered.append((b"EXIF", exif_payload))
    body = b"WEBP" + b"".join(_pack_chunk(fourcc, payload) for fourcc, payload in filtered)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def read_sticker_metadata(webp_bytes: bytes) -> dict | None:
    """Read WhatsApp sticker EXIF JSON metadata from WebP bytes, if present."""
    if not is_webp_bytes(webp_bytes):
        return None
    for fourcc, payload in _iter_riff_chunks(webp_bytes):
        if fourcc != b"EXIF":
            continue
        if len(payload) < 22 or not payload.startswith(_WHATSAPP_EXIF_PREFIX):
            continue
        json_len = struct.unpack("<I", payload[14:18])[0]
        raw_json = payload[22:22 + json_len]
        try:
            parsed = json.loads(raw_json.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return parsed if isinstance(parsed, dict) else None
    return None
