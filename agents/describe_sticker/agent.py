"""Generate short searchable descriptions for outgoing WhatsApp sticker metadata."""

import base64
from io import BytesIO
import re

from PIL import Image

from agents.transcriber.parser import audio_format
from database.models.manager import Interaction
from database.operations.manager import (
    AgentRepository,
    InteractionRepository,
    ModelConversationRepository,
)
from external import completions
from services.agent_settings import apply_prompt_setting


MAX_METADATA_DESCRIPTION_CHARS = 120
_FRAME_MAX_DIM = (384, 384)


def _clean_description(raw: str) -> str:
    text = re.sub(r"\s+", " ", (raw or "").strip())
    text = text.strip("\"'`“”")
    text = re.sub(r"^(?:descri[çc][ãa]o|legenda|sticker|figurinha)\s*:\s*", "", text, flags=re.IGNORECASE)
    text = text.strip()
    if len(text) <= MAX_METADATA_DESCRIPTION_CHARS:
        return text
    clipped = text[:MAX_METADATA_DESCRIPTION_CHARS].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return clipped or text[:MAX_METADATA_DESCRIPTION_CHARS]


def _extract_sticker_frames(webp_bytes: bytes) -> list[str]:
    frames_b64: list[str] = []
    with Image.open(BytesIO(webp_bytes)) as image:
        last_frame = max(0, getattr(image, "n_frames", 1) - 1)
        indices = sorted({0, last_frame // 2, last_frame})
        for index in indices:
            image.seek(index)
            picture = image.convert("RGBA")
            picture.thumbnail(_FRAME_MAX_DIM)
            buffer = BytesIO()
            picture.save(buffer, format="PNG")
            frames_b64.append(base64.b64encode(buffer.getvalue()).decode("ascii"))
    return frames_b64


async def describe_sticker_metadata(
    db,
    user_id: int | None,
    message_id: str | None,
    webp_bytes: bytes,
    *,
    audio_bytes: bytes | None = None,
    group_id: int | None = None,
) -> str:
    """Describe a rendered WebP sticker (and optional audio track) for EXIF metadata."""
    if not webp_bytes:
        return ""

    agent_repo = AgentRepository(db)
    agent = await agent_repo.find_by_name("describe-sticker")
    if not agent:
        agent = await agent_repo.find_by_name("describe-video")
    if not agent:
        return ""

    model = await ModelConversationRepository(db).resolve_agent_model(
        agent,
        user_id=user_id,
        group_id=group_id,
    )
    if not model:
        return ""

    frames = _extract_sticker_frames(webp_bytes)
    if not frames:
        return ""

    instruction = (
        "Descreva esta figurinha com áudio em uma frase muito curta para facilitar a busca nos favoritos."
        if audio_bytes
        else "Descreva esta figurinha em uma frase muito curta para facilitar a busca nos favoritos."
    )
    content: list[dict] = [{"type": "text", "text": instruction}]
    for frame_b64 in frames:
        content.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/png;base64,{frame_b64}"},
        })

    if audio_bytes:
        fmt = audio_format(audio_bytes, "audio.ogg")
        content.append({
            "type": "input_audio",
            "input_audio": {
                "data": base64.b64encode(audio_bytes).decode("ascii"),
                "format": fmt,
            },
        })

    payload = {
        "model": model.openrouter_id,
        "max_tokens": 80,
        "messages": [
            {"role": "system", "content": agent.prompt},
            {"role": "user", "content": content},
        ],
    }
    apply_prompt_setting(payload, agent)

    response = await completions(payload)
    raw_text = (response["choices"][0]["message"].get("content") or "").strip()
    description = _clean_description(raw_text)

    usage = response.get("usage") or {}
    await InteractionRepository(Interaction, db).create_interaction(
        model_id=model.id,
        user_id=user_id,
        group_id=group_id,
        agent_id=agent.id,
        user_prompt=f"Describe sticker metadata: {message_id or 'unknown'}",
        response=description,
        input_tokens=usage.get("prompt_tokens", 0),
        output_tokens=usage.get("completion_tokens", 0),
    )

    return description
