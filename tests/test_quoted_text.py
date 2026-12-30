import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import DEFAULT, AsyncMock, Mock, patch

from api.routes.webhook.waha.processors.common import process_explicit_commands

HANDLES = "api.routes.webhook.waha.handles"
VIDEO = "agents.video_generation.agent"


async def run_command(command, conversation, quoted_text):
    await process_explicit_commands(
        command, conversation, "chat", "request", SimpleNamespace(id=7), {}, None, Mock(), None,
        {"text_quote": (quoted_text, "quoted-id")} if quoted_text else {},
        SimpleNamespace(message_id="request", content=conversation, group_id=None, quoted_message_id=None),
    )


class QuotedLinkTests(unittest.IsolatedAsyncioTestCase):
    async def test_instagram_uses_quoted_link_unless_command_has_one(self):
        own, quoted = "https://www.instagram.com/reel/own", "https://www.instagram.com/reel/quoted"
        for conversation, expected in (("!instagram", quoted), (f"!instagram {own}", own)):
            with (
                self.subTest(conversation=conversation),
                patch(f"{HANDLES}.social.download_instagram_reel",
                      return_value=SimpleNamespace(is_success=True, media_bytes=b"video")) as download,
                patch(f"{HANDLES}.social.send_video", new=AsyncMock()) as send,
            ):
                await run_command("instagram", conversation, f"olha isso {quoted}/?igsh=abc")
                download.assert_called_once_with(expected)
                send.assert_awaited_once()

    async def test_youtube_uses_quoted_link_unless_command_has_one(self):
        own, quoted = "https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"
        for conversation, expected in (("!youtube", "bbbbbbbbbbb"), (f"!youtube {own}", "aaaaaaaaaaa")):
            with (
                self.subTest(conversation=conversation),
                patch(f"{HANDLES}.youtube.download_youtube_video", new=AsyncMock(return_value=b"video")) as download,
                patch(f"{HANDLES}.youtube.send_video", new=AsyncMock()) as send,
            ):
                await run_command("youtube", conversation, quoted)
                self.assertIn(expected, download.await_args.args[0])
                send.assert_awaited_once()


class QuotedTextTests(unittest.IsolatedAsyncioTestCase):
    async def test_audio_speaks_quoted_text_unless_command_has_text(self):
        for conversation, expected in (("@Gork !audio", "Bom dia, grupo"), ("!audio Oi", "Oi")):
            with (
                self.subTest(conversation=conversation),
                patch(f"{HANDLES}.chat.get_disabled_command_message", new=AsyncMock(return_value=None)),
                patch(f"{HANDLES}.chat.is_feature_blocked", new=AsyncMock(return_value=False)),
                patch(f"{HANDLES}.chat.reserve_audio_action", new=AsyncMock(return_value=True)),
                patch(f"{HANDLES}.chat.text_to_speech", new=AsyncMock(return_value="encoded")) as speech,
                patch(f"{HANDLES}.chat.send_audio", new=AsyncMock()),
            ):
                await run_command("audio", conversation, "Bom dia, grupo")
                self.assertEqual(speech.await_args.args[0], expected)

    async def test_video_uses_quoted_text_as_prompt_unless_command_has_one(self):
        @asynccontextmanager
        async def no_tag(*args, **kwargs):
            yield None

        model = SimpleNamespace(id=3, openrouter_id="video-model", metadata_={"video": {
            "supported_durations": [5, 10], "supported_resolutions": ["480p"],
            "supported_aspect_ratios": ["16:9"],
        }})
        for conversation, expected in (
            ("@Gork !video :duration=10", "um gato dançando"),
            ("!video @me :duration=10", "um gato dançando"),
            ("!video um cachorro :duration=10", "um cachorro"),
        ):
            with (
                self.subTest(conversation=conversation),
                patch.multiple(
                    VIDEO, AgentRepository=DEFAULT, ModelConversationRepository=DEFAULT,
                    UserRepository=DEFAULT, CommandRepository=DEFAULT,
                    get_mentions_from_content=AsyncMock(return_value=[]),
                    get_instance_number=AsyncMock(return_value="0"),
                    pending_media_tag_any=no_tag, send_message=AsyncMock(), _finish_video=AsyncMock(),
                ) as repos,
                patch(f"{VIDEO}.submit_video", new=AsyncMock(return_value={"id": "job"})) as submit,
            ):
                repos["AgentRepository"].return_value.find_by_name = AsyncMock(
                    return_value=SimpleNamespace(id=1, prompt="Generate.", metadata_={}))
                repos["ModelConversationRepository"].return_value.resolve_agent_model = AsyncMock(return_value=model)
                repos["UserRepository"].return_value.find_by_phone_or_id = AsyncMock(return_value=None)
                repos["UserRepository"].return_value.find_by_id = AsyncMock(return_value=None)
                repos["CommandRepository"].return_value.create_command = AsyncMock(return_value=SimpleNamespace(id=9))
                await run_command("video", conversation, "@5511888888888 um gato dançando")
                payload = submit.await_args.args[0]
                self.assertTrue(payload["prompt"].endswith(f"USER REQUEST:\n{expected}"))
                self.assertEqual(payload["duration"], 10)

    async def test_remember_includes_quoted_text(self):
        for quoted, expected in (
            ("reunião com o João", "amanhã às 10h\nMensagem quotada: reunião com o João"),
            (None, "amanhã às 10h"),
        ):
            with (
                self.subTest(quoted=quoted),
                patch(f"{HANDLES}.reminder.remember_generator", new=AsyncMock(side_effect=RuntimeError("stop"))) as generate,
            ):
                with self.assertRaisesRegex(RuntimeError, "stop"):
                    await run_command("remember", "!remember amanhã às 10h", quoted)
                self.assertEqual(generate.await_args.args[1], expected)


if __name__ == "__main__":
    unittest.main()
