import base64
import json
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from agents.modify_image.agent import ImageGenerationResult
from api.routes.webhook.waha.handles.chat import _dispatch_gork_response
from api.routes.webhook.waha.handles.image import (
    handle_generate_sticker_command,
    handle_image_command,
    handle_sticker_command,
)


def _png_base64() -> str:
    buffer = BytesIO()
    Image.new("RGB", (4, 4), (10, 20, 30)).save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class ActionChainingTests(unittest.IsolatedAsyncioTestCase):
    async def test_generate_sticker_with_effect_uses_animated_pipeline(self):
        image_b64 = _png_base64()
        message = SimpleNamespace(message_id="req-1", content="faz uma figurinha explodindo")
        params = {
            "prompt": "um pc pegando fogo",
            "caption": "EXPLODIU",
            "effect": "explosion",
            "speed": 2.0,
            "duration": 3,
            "metadata": False,
        }

        with (
            patch(
                "api.routes.webhook.waha.handles.image.generate_image",
                new=AsyncMock(return_value=ImageGenerationResult(success=True, image_base64=image_b64)),
            ),
            patch(
                "api.routes.webhook.waha.handles.image.sticker_animated.animated_sticker_from_bytes",
                new=AsyncMock(return_value="animated-webp-url"),
            ) as make_animated,
            patch(
                "api.routes.webhook.waha.handles.image.send_animated_sticker",
                new=AsyncMock(),
            ) as send_animated,
            patch(
                "api.routes.webhook.waha.handles.image.send_sticker",
                new=AsyncMock(),
            ) as send_static,
        ):
            await handle_generate_sticker_command(
                remote_id="group-1",
                user_id=7,
                db_message=message,
                db=AsyncMock(),
                action_params=params,
            )

        make_animated.assert_awaited_once()
        args = make_animated.await_args.args
        kwargs = make_animated.await_args.kwargs
        self.assertEqual(args[0], base64.b64decode(image_b64))
        self.assertEqual(args[1], "EXPLODIU")
        self.assertEqual(args[2], "explosion")
        self.assertEqual(kwargs["speed"], 2.0)
        self.assertEqual(kwargs["duration"], 3)
        send_animated.assert_awaited_once_with("group-1", "animated-webp-url")
        send_static.assert_not_awaited()

    async def test_image_to_sticker_chain_suppresses_intermediate_image_by_default(self):
        image_b64 = _png_base64()
        image_bytes = base64.b64decode(image_b64)
        response = {
            "reasoning": "Edit image and convert to sticker.",
            "queries": [],
            "actions": [
                {"action": "image", "parameters": {"save_as": "edited"}},
                {"action": "sticker", "parameters": {"from_artifact": "edited", "caption": "CALVO"}},
            ],
        }
        message = SimpleNamespace(
            id=50, message_id="msg-50", user_id=7, group_id=None,
            content="deixa ele careca e faz figurinha escrito CALVO",
            media_id=None, quoted_message_id=None,
        )

        with (
            patch(
                "api.routes.webhook.waha.handles.chat.get_disabled_command_message",
                new=AsyncMock(return_value=None),
            ),
            patch(
                "api.routes.webhook.waha.handles.image.generate_image",
                new=AsyncMock(return_value=ImageGenerationResult(success=True, image_base64=image_b64)),
            ),
            patch(
                "api.routes.webhook.waha.handles.image.send_image",
                new=AsyncMock(),
            ) as send_img,
            patch(
                "api.routes.webhook.waha.handles.chat.handle_sticker_command",
                new=AsyncMock(),
            ) as handle_sticker,
        ):
            await _dispatch_gork_response(
                raw_response=json.dumps(response),
                remote_id="chat-1",
                message_id="msg-50",
                user=SimpleNamespace(id=7),
                db=AsyncMock(),
                db_message=message,
                scheduler=Mock(),
                context={},
                group_id=None,
            )

        send_img.assert_not_awaited()
        handle_sticker.assert_awaited_once()
        self.assertEqual(handle_sticker.await_args.kwargs["source_artifact_bytes"], image_bytes)
        self.assertEqual(handle_sticker.await_args.kwargs["action_params"]["caption"], "CALVO")

    async def test_image_to_sticker_chain_delivers_image_when_deliver_true(self):
        image_b64 = _png_base64()
        response = {
            "reasoning": "Send image and sticker.",
            "queries": [],
            "actions": [
                {"action": "image", "parameters": {"save_as": "img1", "deliver": True}},
                {"action": "sticker", "parameters": {"from_artifact": "img1", "caption": "TOP"}},
            ],
        }
        message = SimpleNamespace(
            id=51, message_id="msg-51", user_id=7, group_id=None,
            content="gera a imagem e também faz figurinha",
            media_id=None, quoted_message_id=None,
        )

        with (
            patch(
                "api.routes.webhook.waha.handles.chat.get_disabled_command_message",
                new=AsyncMock(return_value=None),
            ),
            patch(
                "api.routes.webhook.waha.handles.image.generate_image",
                new=AsyncMock(return_value=ImageGenerationResult(success=True, image_base64=image_b64)),
            ),
            patch(
                "api.routes.webhook.waha.handles.image.send_image",
                new=AsyncMock(),
            ) as send_img,
            patch(
                "api.routes.webhook.waha.handles.chat.handle_sticker_command",
                new=AsyncMock(),
            ) as handle_sticker,
        ):
            await _dispatch_gork_response(
                raw_response=json.dumps(response),
                remote_id="chat-1",
                message_id="msg-51",
                user=SimpleNamespace(id=7),
                db=AsyncMock(),
                db_message=message,
                scheduler=Mock(),
                context={},
                group_id=None,
            )

        send_img.assert_awaited_once()
        handle_sticker.assert_awaited_once()

    async def test_sticker_handler_uses_source_artifact_bytes_and_explicit_caption(self):
        image_bytes = base64.b64decode(_png_base64())
        message = SimpleNamespace(
            id=52, message_id="msg-52", user_id=7, group_id=None,
            content="@gork gera uma imagem e transforma em figurinha",
            media_id=None, quoted_message_id=None,
        )

        with (
            patch(
                "api.routes.webhook.waha.handles.image.sticker_static.static_sticker",
                new=AsyncMock(return_value="webp-b64"),
            ) as make_static,
            patch(
                "api.routes.webhook.waha.handles.image.send_sticker",
                new=AsyncMock(),
            ) as send_static,
        ):
            await handle_sticker_command(
                remote_id="chat-1",
                db_message=message,
                db=AsyncMock(),
                context={},
                action_params={"caption": "CALVO", "metadata": False},
                source_artifact_bytes=image_bytes,
            )

        make_static.assert_awaited_once()
        kwargs = make_static.await_args.kwargs
        self.assertEqual(kwargs["source_image_bytes"], image_bytes)
        self.assertEqual(kwargs["caption_text"], "CALVO")
        send_static.assert_awaited_once_with("chat-1", "webp-b64")

    async def test_image_to_video_and_describe_chains_forward_artifact_data(self):
        image_b64 = _png_base64()
        image_bytes = base64.b64decode(image_b64)
        response = {
            "reasoning": "Generate image, animate and describe.",
            "queries": [],
            "actions": [
                {"action": "image", "parameters": {"save_as": "scene"}},
                {"action": "video", "parameters": {"from_artifact": "scene", "prompt": "anima a cena"}},
                {"action": "describe", "parameters": {"from_artifact": "scene"}},
            ],
        }
        message = SimpleNamespace(
            id=53, message_id="msg-53", user_id=7, group_id=None,
            content="gera, anima e descreve",
            media_id=None, quoted_message_id=None,
        )

        with (
            patch(
                "api.routes.webhook.waha.handles.chat.get_disabled_command_message",
                new=AsyncMock(return_value=None),
            ),
            patch(
                "api.routes.webhook.waha.handles.image.generate_image",
                new=AsyncMock(return_value=ImageGenerationResult(success=True, image_base64=image_b64)),
            ),
            patch(
                "api.routes.webhook.waha.handles.chat.handle_video_command",
                new=AsyncMock(),
            ) as handle_video,
            patch(
                "api.routes.webhook.waha.handles.chat.handle_describe_image_command",
                new=AsyncMock(),
            ) as handle_describe,
        ):
            await _dispatch_gork_response(
                raw_response=json.dumps(response),
                remote_id="chat-1",
                message_id="msg-53",
                user=SimpleNamespace(id=7),
                db=AsyncMock(),
                db_message=message,
                scheduler=Mock(),
                context={},
                group_id=None,
            )

        handle_video.assert_awaited_once()
        self.assertEqual(handle_video.await_args.kwargs["source_image_bytes"], image_bytes)
        handle_describe.assert_awaited_once()
        self.assertEqual(handle_describe.await_args.kwargs["image_base64"], image_b64)

    async def test_failed_intermediate_image_stops_chain_cleanly(self):
        response = {
            "reasoning": "Edit image then sticker.",
            "queries": [],
            "actions": [
                {"action": "image", "parameters": {"save_as": "edited"}},
                {"action": "sticker", "parameters": {"from_artifact": "edited", "caption": "OPS"}},
            ],
        }
        message = SimpleNamespace(
            id=54, message_id="msg-54", user_id=7, group_id=None,
            content="edita e faz figurinha",
            media_id=None, quoted_message_id=None,
        )

        with (
            patch(
                "api.routes.webhook.waha.handles.chat.get_disabled_command_message",
                new=AsyncMock(return_value=None),
            ),
            patch(
                "api.routes.webhook.waha.handles.image.generate_image",
                new=AsyncMock(return_value=ImageGenerationResult(success=False, user_message="Falhou.")),
            ),
            patch(
                "api.routes.webhook.waha.handles.image.send_message",
                new=AsyncMock(),
            ) as send_error,
            patch(
                "api.routes.webhook.waha.handles.chat.handle_sticker_command",
                new=AsyncMock(),
            ) as handle_sticker,
        ):
            await _dispatch_gork_response(
                raw_response=json.dumps(response),
                remote_id="chat-1",
                message_id="msg-54",
                user=SimpleNamespace(id=7),
                db=AsyncMock(),
                db_message=message,
                scheduler=Mock(),
                context={},
                group_id=None,
            )

        send_error.assert_awaited_once()
        handle_sticker.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
