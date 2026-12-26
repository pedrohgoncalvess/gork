import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from api.routes.webhook.waha.handles.utility import handle_help_command
from api.routes.webhook.waha.processors.common import process_commands


class HelpCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_help_includes_video_command_and_sends_response(self):
        with patch(
            "api.routes.webhook.waha.handles.utility.send_message",
            new=AsyncMock(),
        ) as send, patch(
            "api.routes.webhook.waha.handles.utility.available_voices",
            new=AsyncMock(return_value=[SimpleNamespace(name="new_voice", display_name="Nova voz")]),
        ):
            await handle_help_command("remote", "message-id")

        send.assert_awaited_once()
        remote_id, help_message, message_id = send.await_args.args
        self.assertEqual(remote_id, "remote")
        self.assertEqual(message_id, "message-id")
        self.assertIn("🎬 *VÍDEOS*", help_message)
        self.assertIn("*!video*", help_message)
        self.assertIn(":voice=new_voice", help_message)
        self.assertIn("Nova voz", help_message)
        self.assertIn("!help :sticker", help_message)
        self.assertIn("!help :image", help_message)
        self.assertIn("*!change-log*", help_message)
        self.assertIn("*:version*", help_message)

    async def test_sticker_filter_from_webhook_dispatch(self):
        with (
            patch("api.routes.webhook.waha.handles.utility.send_message", new=AsyncMock()) as send,
            patch("api.routes.webhook.waha.handles.utility.available_voices", new=AsyncMock()) as voices,
            patch("api.routes.webhook.waha.processors.common.get_disabled_command_message", new=AsyncMock(return_value=None)),
        ):
            await process_commands(
                "!HELP :sTicKer", "remote", "message-id", SimpleNamespace(id=7),
                {}, 3, Mock(), Mock(), {}, Mock(),
            )

        send.assert_awaited_once()
        help_message = send.await_args.args[1]
        self.assertIn("*!sticker*", help_message)
        self.assertIn("GTS", help_message)
        self.assertIn("Gork Trust Seal", help_message)
        self.assertIn("*:no-background*", help_message)
        self.assertNotIn("*!image*", help_message)
        self.assertNotIn("*!audio*", help_message)
        voices.assert_not_awaited()

    async def test_image_category_and_single_image_command(self):
        with patch("api.routes.webhook.waha.handles.utility.send_message", new=AsyncMock()) as send:
            await handle_help_command("remote", "message-id", "!help :image")
            await handle_help_command("remote", "message-id", "!help :command=image")

        category, command = (call.args[1] for call in send.await_args_list)
        self.assertIn("*!image*", category)
        self.assertIn("*!sticker*", category)
        self.assertNotIn("*!audio*", category)
        self.assertIn("*!image*", command)
        self.assertNotIn("*!sticker*", command)

    async def test_unknown_or_hidden_filter_returns_usage(self):
        with patch("api.routes.webhook.waha.handles.utility.send_message", new=AsyncMock()) as send:
            for selector in (":unexpected", ":english"):
                with self.subTest(selector=selector):
                    await handle_help_command("remote", "message-id", f"!help {selector}")
                    help_message = send.await_args.args[1]
                    self.assertIn("Filtro de ajuda desconhecido", help_message)
                    self.assertIn("!help :sticker", help_message)
                    self.assertNotIn("*!sticker*", help_message)


if __name__ == "__main__":
    unittest.main()
