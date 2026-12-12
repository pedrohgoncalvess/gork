import base64
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image

from api.routes.webhook.waha.handles.image import handle_sticker_command


MODULE = "api.routes.webhook.waha.handles.image"


class WhatsAppStickerCaptionTests(unittest.IsolatedAsyncioTestCase):
    async def test_caption_from_quoted_video_can_be_omitted_or_replaced(self):
        video = SimpleNamespace(message_id="video", media_id=None, content="Legenda do vídeo")
        command = SimpleNamespace(quoted_message_id=1, message_id="reply", media_id=None)
        cases = {
            "": "Legenda do vídeo",
            ":text=t": "Legenda do vídeo",
            ":text=n": "",
            ":text=f": "",
            ":text=no": "",
            ":text=FALSE": "",
            ":text=0": "",
            ":text=f Minha legenda": "Minha legenda",
        }
        with (
            patch(f"{MODULE}.MessageRepository") as repository,
            patch(f"{MODULE}._load_source_media_bytes", new=AsyncMock(return_value=b"video")),
            patch(f"{MODULE}.sticker_animated.animated_sticker_from_bytes", new=AsyncMock()) as render,
            patch(f"{MODULE}.send_animated_sticker", new=AsyncMock()) as send,
        ):
            repository.return_value.find_by_id = AsyncMock(return_value=video)
            for options, expected in cases.items():
                with self.subTest(options=options):
                    command.content = f"!sticker {options}"
                    await handle_sticker_command("chat", command, AsyncMock(), {"video_quote": "video"})
                    self.assertEqual(render.await_args.args[:2], (b"video", expected))

        self.assertEqual(send.await_count, len(cases))

    async def test_static_sticker_skips_attached_and_quoted_media_captions(self):
        source = BytesIO()
        Image.new("RGB", (16, 16), "red").save(source, format="PNG")
        image_base64 = base64.b64encode(source.getvalue()).decode("ascii")
        quoted = SimpleNamespace(message_id="image", media_id=None, content="Legenda original")
        command = SimpleNamespace(message_id="reply", media_id=None)
        with (
            patch(f"{MODULE}.MessageRepository") as repository,
            patch(f"{MODULE}.sticker_static.MessageRepository", new=repository),
            patch(f"{MODULE}.sticker_static._download_media_base64", new=AsyncMock(return_value=image_base64)),
            patch(f"{MODULE}.sticker_static.add_caption_to_image", side_effect=lambda image, *args, **kwargs: image) as draw,
            patch(f"{MODULE}.send_sticker", new=AsyncMock()) as send,
        ):
            repository.return_value.find_by_id = AsyncMock(return_value=quoted)

            command.quoted_message_id = None
            command.content = "!sticker :text=n Legenda anexada"
            await handle_sticker_command("chat", command, AsyncMock(), {"image_message": "image"})
            draw.assert_not_called()

            command.quoted_message_id = 1
            command.content = "!sticker :text=f"
            await handle_sticker_command("chat", command, AsyncMock(), {"image_quote": "image"})
            draw.assert_not_called()

            command.content = "!sticker :text=f Minha legenda"
            await handle_sticker_command("chat", command, AsyncMock(), {"image_quote": "image"})
            self.assertEqual(draw.call_args.args[1], "Minha legenda")

        self.assertEqual(send.await_count, 3)
