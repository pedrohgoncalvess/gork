from external.waha import send_message
from services.media_tags import mark_media


_TAGGABLE_MEDIA = (
    ("audio_message", "audio", "Áudio marcado."),
    ("image_message", "image", "Imagem marcada."),
    ("video_message", "video", "Vídeo marcado."),
    ("audio_quote", "audio", "Áudio marcado."),
    ("image_quote", "image", "Imagem marcada."),
    ("video_quote", "video", "Vídeo marcado."),
)


async def handle_tag_command(remote_id, db_message, context):
    context = context or {}
    for key, kind, confirmation in _TAGGABLE_MEDIA:
        source_id = context.get(key)
        if source_id:
            await mark_media(db_message.user_id, kind, source_id, db_message.message_id, db_message.created_at)
            await send_message(remote_id, confirmation, db_message.message_id)
            return
    await send_message(
        remote_id,
        "Responda a um áudio, imagem ou vídeo com !tag para marcá-lo.",
        db_message.message_id,
    )
