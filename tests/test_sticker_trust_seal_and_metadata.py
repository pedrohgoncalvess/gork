import base64
from contextlib import asynccontextmanager
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, Mock, patch

from PIL import Image

from agents.describe_sticker import agent as describe_sticker_agent
from api.routes.webhook.waha.handles.core import clean_text
from api.routes.webhook.waha.handles.image import handle_sticker_command
from api.routes.webhook.waha.handles.image.sticker_caption import add_trust_seal_to_image
from api.routes.webhook.waha.handles.image.sticker_metadata import (
    DEFAULT_STICKER_PACK_ID,
    DEFAULT_STICKER_PACK_NAME,
    embed_sticker_metadata,
    read_sticker_metadata,
    resolve_sticker_metadata_options,
)
from api.routes.webhook.waha.handles.image.sticker_sound import deliver_sound_sticker
from api.routes.webhook.waha.handles.image.sticker_static import static_sticker
from services.params import parse_params


def _make_webp(*, animated: bool = False, rgba: bool = True, color=(200, 60, 60, 255)) -> bytes:
    buf = BytesIO()
    mode = "RGBA" if rgba else "RGB"
    fill = color if rgba else color[:3]
    first = Image.new(mode, (64, 64), fill)
    if animated:
        second = Image.new(mode, (64, 64), (40, 120, 220, 255) if rgba else (40, 120, 220))
        first.save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=[second],
            duration=[150, 250],
            loop=0,
        )
    else:
        first.save(buf, format="WEBP", quality=90)
    return buf.getvalue()


def _make_png(color="red", size=(64, 64)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class TrustSealTests(unittest.IsolatedAsyncioTestCase):
    def test_add_trust_seal_draws_badge_in_bottom_right_corner(self):
        base = Image.new("RGBA", (512, 512), (240, 240, 240, 255))
        sealed = add_trust_seal_to_image(base)

        # Top-left corner stays untouched; bottom-right corner has the semi-transparent badge.
        self.assertEqual(sealed.getpixel((10, 10)), (240, 240, 240, 255))
        corner_region = sealed.crop((420, 455, 510, 510))
        diff_pixels = [px for px in corner_region.getdata() if px != (240, 240, 240, 255)]
        self.assertGreater(len(diff_pixels), 100)
        # Background of the badge is semi-transparent (blended with light background, not pure black).
        self.assertTrue(any(80 < r < 180 for r, g, b, a in diff_pixels))

    async def test_quote_sticker_with_profile_picture_applies_gts_seal(self):
        command = SimpleNamespace(
            quoted_message_id=1,
            content="!sticker",
            media_id=None,
            message_id="cmd-id",
            user_id=10,
        )
        quoted = SimpleNamespace(
            content="eu nunca disse isso",
            media_id=None,
            message_id="quoted-id",
            user_id=20,
        )
        user = SimpleNamespace(profile_pic_path="profile/user.jpeg")
        profile_b64 = base64.b64encode(_make_png("white")).decode("ascii")

        with (
            patch("api.routes.webhook.waha.handles.image.sticker_static.MessageRepository") as msg_repo,
            patch("api.routes.webhook.waha.handles.image.sticker_static.UserRepository") as user_repo,
            patch("api.routes.webhook.waha.handles.image.sticker_static.S3Client") as s3,
            patch("api.routes.webhook.waha.handles.image.sticker_static.add_trust_seal_to_image", wraps=add_trust_seal_to_image) as seal,
        ):
            msg_repo.return_value.find_by_id = AsyncMock(return_value=quoted)
            user_repo.return_value.find_by_id = AsyncMock(return_value=user)
            s3.return_value.connect = AsyncMock()
            s3.return_value.get_image_base64 = AsyncMock(return_value=profile_b64)

            result = await static_sticker(command, AsyncMock())

        seal.assert_called_once()
        with Image.open(BytesIO(base64.b64decode(result))) as sticker:
            self.assertEqual(sticker.size, (512, 512))

    async def test_uploaded_image_with_caption_does_not_apply_gts_seal(self):
        command = SimpleNamespace(
            quoted_message_id=None,
            content="!sticker frase falsa",
            media_id=5,
            message_id="cmd-id",
            user_id=10,
        )
        with (
            patch("api.routes.webhook.waha.handles.image.sticker_static.MessageRepository") as msg_repo,
            patch("api.routes.webhook.waha.handles.image.sticker_static.add_trust_seal_to_image") as seal,
        ):
            msg_repo.return_value.find_by_id = AsyncMock(return_value=None)
            await static_sticker(command, AsyncMock(), source_image_bytes=_make_png("blue"))

        seal.assert_not_called()

    async def test_corrupted_profile_pic_fallback_does_not_apply_gts_seal(self):
        command = SimpleNamespace(
            quoted_message_id=1,
            content="!sticker",
            media_id=None,
            message_id="cmd-id",
            user_id=10,
        )
        quoted = SimpleNamespace(
            content="texto real",
            media_id=None,
            message_id="quoted-id",
            user_id=20,
        )
        user = SimpleNamespace(profile_pic_path="profile/broken.jpeg")
        with (
            patch("api.routes.webhook.waha.handles.image.sticker_static.MessageRepository") as msg_repo,
            patch("api.routes.webhook.waha.handles.image.sticker_static.UserRepository") as user_repo,
            patch("api.routes.webhook.waha.handles.image.sticker_static.S3Client") as s3,
            patch(
                "api.routes.webhook.waha.handles.image.sticker_static._random_image",
                new=AsyncMock(return_value=Image.new("RGB", (32, 32), "green")),
            ),
            patch("api.routes.webhook.waha.handles.image.sticker_static.add_trust_seal_to_image") as seal,
        ):
            msg_repo.return_value.find_by_id = AsyncMock(return_value=quoted)
            user_repo.return_value.find_by_id = AsyncMock(return_value=user)
            s3.return_value.connect = AsyncMock()
            s3.return_value.get_image_base64 = AsyncMock(return_value=base64.b64encode(b"broken").decode())
            await static_sticker(command, AsyncMock())

        seal.assert_not_called()


class StickerMetadataExifTests(unittest.TestCase):
    def test_embed_and_read_metadata_across_static_rgb_rgba_and_animated_webp(self):
        for label, webp in (
            ("static-rgb", _make_webp(animated=False, rgba=False)),
            ("static-rgba", _make_webp(animated=False, rgba=True)),
            ("animated", _make_webp(animated=True, rgba=True)),
        ):
            with self.subTest(label=label):
                embedded = embed_sticker_metadata(
                    webp,
                    pack_name="Gork",
                    publisher="Gato laranja olhando surpreso",
                )
                meta = read_sticker_metadata(embedded)
                self.assertEqual(meta["sticker-pack-id"], DEFAULT_STICKER_PACK_ID)
                self.assertEqual(meta["sticker-pack-name"], "Gork")
                self.assertEqual(meta["sticker-pack-publisher"], "Gato laranja olhando surpreso")
                self.assertEqual(meta["emojis"], [])

                with Image.open(BytesIO(embedded)) as img:
                    self.assertEqual(img.format, "WEBP")
                    self.assertEqual(img.size, (64, 64))
                    if label == "animated":
                        self.assertTrue(img.is_animated)
                        self.assertEqual(img.n_frames, 2)

    def test_re_embedding_replaces_existing_exif(self):
        first = embed_sticker_metadata(_make_webp(), pack_name="Gork", publisher="Primeira")
        second = embed_sticker_metadata(first, pack_name="Outro", publisher="Segunda")
        self.assertEqual(
            read_sticker_metadata(second),
            {
                "sticker-pack-id": DEFAULT_STICKER_PACK_ID,
                "sticker-pack-name": "Outro",
                "sticker-pack-publisher": "Segunda",
                "emojis": [],
            },
        )
        self.assertEqual(second.count(b"EXIF"), 1)

    def test_params_and_clean_text_for_metadata_pack_and_author(self):
        self.assertEqual(parse_params("!sticker :metadata"), {"metadata": False})
        self.assertEqual(parse_params("!sticker :metadata=false"), {"metadata": "false"})
        self.assertEqual(
            parse_params('!sticker :pack="Meu Pack" :author=\'Gato rindo\' Legenda'),
            {"pack": "Meu Pack", "author": "Gato rindo"},
        )
        self.assertEqual(
            clean_text('!sticker :pack="Meu Pack" :author=\'Gato rindo\' Legenda'),
            "Legenda",
        )
        self.assertEqual(clean_text("!sticker :metadata Legenda"), "Legenda")

    def test_resolve_sticker_metadata_options(self):
        default = resolve_sticker_metadata_options({})
        self.assertTrue(default.enabled)
        self.assertEqual(default.pack_name, DEFAULT_STICKER_PACK_NAME)
        self.assertEqual(default.publisher, "")
        self.assertTrue(default.should_describe)

        for raw in ({"metadata": False}, {"metadata": "false"}, {"metadata": "f"}, {"metadata": "0"}, {"metadata": "no"}):
            opts = resolve_sticker_metadata_options(raw)
            self.assertFalse(opts.enabled)
            self.assertFalse(opts.should_describe)

        pack_only = resolve_sticker_metadata_options({"pack": "Amigos"})
        self.assertTrue(pack_only.enabled)
        self.assertEqual(pack_only.pack_name, "Amigos")
        self.assertEqual(pack_only.publisher, "")
        self.assertFalse(pack_only.should_describe)

        author_only = resolve_sticker_metadata_options({"author": "Risada do João"})
        self.assertTrue(author_only.enabled)
        self.assertEqual(author_only.pack_name, DEFAULT_STICKER_PACK_NAME)
        self.assertEqual(author_only.publisher, "Risada do João")
        self.assertFalse(author_only.should_describe)


class StickerDescriptionAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_describe_sticker_metadata_includes_audio_for_sound_stickers(self):
        configured = SimpleNamespace(id=9, prompt="Descreva curto", disable_system_prompt=False)
        model = SimpleNamespace(id=4, openrouter_id="google/gemini-2.5-flash-lite")
        webp = _make_webp(animated=True)
        ogg_audio = b"OggS\x00\x02fake-opus-audio"

        with (
            patch.object(describe_sticker_agent, "AgentRepository") as agents,
            patch.object(describe_sticker_agent, "ModelConversationRepository") as models,
            patch.object(describe_sticker_agent, "InteractionRepository") as interactions,
            patch.object(describe_sticker_agent, "completions", new_callable=AsyncMock) as api,
        ):
            agents.return_value.find_by_name = AsyncMock(return_value=configured)
            models.return_value.resolve_agent_model = AsyncMock(return_value=model)
            interactions.return_value.create_interaction = AsyncMock()
            api.return_value = {
                "choices": [{"message": {"content": '"Descrição: Meme gritando ai meu deus"'}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 12},
            }

            result = await describe_sticker_agent.describe_sticker_metadata(
                Mock(), 1, "msg-1", webp, audio_bytes=ogg_audio, group_id=2,
            )

        self.assertEqual(result, "Meme gritando ai meu deus")
        payload = api.await_args.args[0]
        self.assertEqual(payload["model"], "google/gemini-2.5-flash-lite")
        parts = payload["messages"][1]["content"]
        types = [p["type"] for p in parts]
        self.assertEqual(types[0], "text")
        self.assertIn("image_url", types)
        self.assertEqual(types[-1], "input_audio")
        self.assertEqual(parts[-1]["input_audio"]["format"], "ogg")
        self.assertEqual(base64.b64decode(parts[-1]["input_audio"]["data"]), ogg_audio)


class StickerCommandMetadataIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_static_sticker_default_disabled_and_overridden_metadata(self):
        webp_b64 = base64.b64encode(_make_webp()).decode("ascii")
        module = "api.routes.webhook.waha.handles.image"

        async def run(content: str):
            command = SimpleNamespace(
                content=content,
                quoted_message_id=None,
                media_id=None,
                message_id="msg-1",
                user_id=7,
                group_id=3,
            )
            with (
                patch(f"{module}.MessageRepository") as repo,
                patch(f"{module}.sticker_static.static_sticker", new=AsyncMock(return_value=webp_b64)),
                patch(f"{module}.describe_sticker_metadata", new=AsyncMock(return_value="Cachorro sorrindo")) as desc,
                patch(f"{module}.send_sticker", new=AsyncMock()) as send,
            ):
                repo.return_value.find_by_id = AsyncMock(return_value=None)
                await handle_sticker_command("chat", command, AsyncMock())
                sent_bytes = base64.b64decode(send.await_args.args[1])
                return read_sticker_metadata(sent_bytes), desc.await_count

        meta, calls = await run("!sticker")
        self.assertEqual(calls, 1)
        self.assertEqual(meta["sticker-pack-name"], "Gork")
        self.assertEqual(meta["sticker-pack-publisher"], "Cachorro sorrindo")

        meta, calls = await run("!sticker :metadata")
        self.assertEqual(calls, 0)
        self.assertIsNone(meta)

        meta, calls = await run("!sticker :metadata=false")
        self.assertEqual(calls, 0)
        self.assertIsNone(meta)

        meta, calls = await run('!sticker :pack="Turma" :author="Zueira"')
        self.assertEqual(calls, 0)
        self.assertEqual(meta["sticker-pack-name"], "Turma")
        self.assertEqual(meta["sticker-pack-publisher"], "Zueira")

        meta, calls = await run('!sticker :pack="Turma"')
        self.assertEqual(calls, 0)
        self.assertEqual(meta["sticker-pack-name"], "Turma")
        self.assertEqual(meta["sticker-pack-publisher"], "")

    async def test_sound_sticker_postprocess_receives_extracted_audio(self):
        root = "api.routes.webhook.waha.handles.image.sticker_sound"
        webp = _make_webp()
        message = SimpleNamespace(user_id=5, message_id="cmd")
        captured = {}

        async def postprocess(data, *, audio=None):
            captured["audio"] = audio
            return embed_sticker_metadata(data, pack_name="Gork", publisher="Grito engraçado")

        @asynccontextmanager
        async def no_tag(_user_id, _kind):
            yield None

        with (
            patch(root + ".pending_media_tag", no_tag),
            patch(root + ".extract_sticker_audio", return_value=(b"OggSopus", 1.5)),
            patch(root + ".get_reference", AsyncMock(return_value={"chat_id": "123@lid"})),
            patch(root + ".send_sound_sticker", AsyncMock()) as send,
        ):
            await deliver_sound_sticker(
                "chat", message, MagicMock(), webp, b"video", {}, AsyncMock(),
                postprocess_webp=postprocess,
            )

        self.assertEqual(captured["audio"], b"OggSopus")
        sent_webp = send.await_args.args[1]
        meta = read_sticker_metadata(sent_webp)
        self.assertEqual(meta["sticker-pack-name"], "Gork")
        self.assertEqual(meta["sticker-pack-publisher"], "Grito engraçado")


if __name__ == "__main__":
    unittest.main()
