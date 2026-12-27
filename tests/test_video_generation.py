import unittest
import base64
from contextlib import asynccontextmanager
import json
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image

from agents.video_generation.agent import (
    MIN_REFERENCE_IMAGE_DIMENSION,
    VideoRequestError,
    _finish_video,
    _prepare_reference_image,
    _quoted_media_reference,
    _reference_images,
    _replace_user_references,
    _tagged_media_reference,
    handle_video_command,
    normalize_quality,
    resolve_video_options,
    video_completion_error_message,
    video_submit_error_message,
)
from external.openrouter import OpenRouterVideoError, submit_video, wait_for_video
from services.media_tags import MediaTagBusy


class VideoOptionsTests(unittest.TestCase):
    capabilities = {
        "supported_durations": [5, 10],
        "supported_resolutions": ["1080p", "480p", "720p", "4K"],
        "supported_aspect_ratios": ["1:1", "16:9"],
        "generate_audio": True,
    }

    def test_defaults_to_five_seconds_lowest_supported_quality_and_no_audio(self):
        options = resolve_video_options({}, self.capabilities)

        self.assertEqual(options.duration, 5)
        self.assertEqual(options.resolution, "480p")
        self.assertEqual(options.aspect_ratio, "16:9")
        self.assertFalse(options.generate_audio)

    def test_explicit_duration_audio_and_quality(self):
        options = resolve_video_options(
            {"duration": 10, "audio": "t", "quality": "4k"},
            self.capabilities,
        )

        self.assertEqual(options.duration, 10)
        self.assertEqual(options.resolution, "4K")
        self.assertTrue(options.generate_audio)

    def test_duration_above_ten_is_rejected_before_model_capability(self):
        with self.assertRaisesRegex(VideoRequestError, "entre 1 e 10"):
            resolve_video_options({"duration": 11}, self.capabilities)

    def test_unsupported_model_duration_is_rejected(self):
        with self.assertRaisesRegex(VideoRequestError, "não suporta 7s"):
            resolve_video_options({"duration": 7}, self.capabilities)

    def test_unsupported_quality_is_rejected(self):
        with self.assertRaisesRegex(VideoRequestError, "não suporta 2K"):
            resolve_video_options({"quality": "2k"}, self.capabilities)

    def test_audio_is_rejected_when_model_does_not_support_it(self):
        capabilities = {**self.capabilities, "generate_audio": False}
        with self.assertRaisesRegex(VideoRequestError, "não oferece"):
            resolve_video_options({"audio": True}, capabilities)

    def test_public_quality_values_are_normalized(self):
        expected = {
            "480": "480p",
            "720p": "720p",
            1080: "1080p",
            "2K": "2K",
            "4k": "4K",
        }
        for value, normalized in expected.items():
            with self.subTest(value=value):
                self.assertEqual(normalize_quality(value), normalized)


class VideoReferenceTests(unittest.TestCase):
    def test_mentions_and_me_are_replaced_with_names_in_prompt(self):
        mentioned = SimpleNamespace(
            name="Maria",
            phone_number="5511999999999",
            src_id="123456789012345",
        )
        sender = SimpleNamespace(name="Pedro")

        result = _replace_user_references(
            "faça @5511999999999@s.whatsapp.net correr com @me",
            [mentioned],
            sender,
        )

        self.assertEqual(result, "faça Maria correr com Pedro")


class VideoReferenceUploadTests(unittest.IsolatedAsyncioTestCase):
    async def test_profile_picture_is_published_as_temporary_https_reference(self):
        buffer = BytesIO()
        Image.new("RGB", (2, 2), "red").save(buffer, format="JPEG")
        client = Mock()
        client.connect = AsyncMock()
        client.get_image_base64 = AsyncMock(
            return_value=base64.b64encode(buffer.getvalue()).decode("ascii")
        )
        user = SimpleNamespace(name="Maria", profile_pic_path="profiles/maria.jpg")

        with (
            patch("agents.video_generation.agent.S3Client", return_value=client),
            patch(
                "agents.video_generation.agent.upload_temporary_file",
                new=AsyncMock(return_value="https://d.tmpfile.link/reference.jpg"),
            ) as upload,
        ):
            references = await _reference_images([user])

        self.assertEqual(
            references,
            [{
                "type": "image_url",
                "image_url": {"url": "https://d.tmpfile.link/reference.jpg"},
            }],
        )
        upload.assert_awaited_once()

    async def test_quoted_image_is_uploaded_as_image_reference(self):
        buffer = BytesIO()
        Image.new("RGB", (2, 2), "blue").save(buffer, format="PNG")
        db_message = SimpleNamespace(quoted_message_id=41)
        quoted_message = SimpleNamespace(media_id=7, message_id="quoted-message")
        media = SimpleNamespace(
            type="image",
            name="photo.png",
            bucket="whatsapp",
            path="media/photo.png",
        )
        message_repo = Mock(find_by_id=AsyncMock(return_value=quoted_message))
        media_repo = Mock(find_by_id=AsyncMock(return_value=media))
        s3_client = Mock(
            connect=AsyncMock(),
            get_image_base64=AsyncMock(
                return_value=base64.b64encode(buffer.getvalue()).decode("ascii")
            ),
        )

        with (
            patch("agents.video_generation.agent.MessageRepository", return_value=message_repo),
            patch("agents.video_generation.agent.MediaRepository", return_value=media_repo),
            patch("agents.video_generation.agent.S3Client", return_value=s3_client),
            patch(
                "agents.video_generation.agent.upload_temporary_file",
                new=AsyncMock(return_value="https://d.tmpfile.link/photo.png"),
            ),
        ):
            reference = await _quoted_media_reference(db_message, Mock())

        self.assertEqual(reference, ({
            "type": "image_url",
            "image_url": {"url": "https://d.tmpfile.link/photo.png"},
        }, "image"))

    async def test_quoted_video_is_uploaded_as_video_reference(self):
        video_bytes = b"\x00\x00\x00\x18ftypmp42test"
        db_message = SimpleNamespace(quoted_message_id=42)
        quoted_message = SimpleNamespace(media_id=8, message_id="quoted-video")
        media = SimpleNamespace(
            type="video",
            name="clip.mp4",
            bucket="whatsapp",
            path="media/clip.mp4",
        )
        message_repo = Mock(find_by_id=AsyncMock(return_value=quoted_message))
        media_repo = Mock(find_by_id=AsyncMock(return_value=media))
        s3_client = Mock(
            connect=AsyncMock(),
            get_image_base64=AsyncMock(
                return_value=base64.b64encode(video_bytes).decode("ascii")
            ),
        )
        upload = AsyncMock(return_value="https://d.tmpfile.link/clip.mp4")

        with (
            patch("agents.video_generation.agent.MessageRepository", return_value=message_repo),
            patch("agents.video_generation.agent.MediaRepository", return_value=media_repo),
            patch("agents.video_generation.agent.S3Client", return_value=s3_client),
            patch("agents.video_generation.agent.upload_temporary_file", new=upload),
        ):
            reference = await _quoted_media_reference(db_message, Mock())

        self.assertEqual(reference, ({
            "type": "video_url",
            "video_url": {"url": "https://d.tmpfile.link/clip.mp4"},
        }, "video"))
        upload.assert_awaited_once_with(
            video_bytes,
            "quoted-video-reference.mp4",
            "video/mp4",
        )

    async def test_tagged_image_is_uploaded_as_image_reference(self):
        buffer = BytesIO()
        Image.new("RGB", (320, 320), "green").save(buffer, format="PNG")
        tagged_message = SimpleNamespace(media_id=9, message_id="tagged-image")
        media = SimpleNamespace(
            type="image",
            name="tagged.png",
            bucket="whatsapp",
            path="media/tagged.png",
        )
        message_repo = Mock(find_by_message_id=AsyncMock(return_value=tagged_message))
        media_repo = Mock(find_by_id=AsyncMock(return_value=media))
        s3_client = Mock(
            connect=AsyncMock(),
            get_image_base64=AsyncMock(
                return_value=base64.b64encode(buffer.getvalue()).decode("ascii")
            ),
        )
        upload = AsyncMock(return_value="https://d.tmpfile.link/tagged.png")

        with (
            patch("agents.video_generation.agent.MessageRepository", return_value=message_repo),
            patch("agents.video_generation.agent.MediaRepository", return_value=media_repo),
            patch("agents.video_generation.agent.S3Client", return_value=s3_client),
            patch("agents.video_generation.agent.upload_temporary_file", new=upload),
        ):
            reference = await _tagged_media_reference("tagged-image", "image", Mock())

        self.assertEqual(reference, ({
            "type": "image_url",
            "image_url": {"url": "https://d.tmpfile.link/tagged.png"},
        }, "image"))
        upload.assert_awaited_once_with(
            buffer.getvalue(),
            "tagged-video-reference.png",
            "image/png",
        )

    async def test_tagged_video_falls_back_to_waha_download_when_not_in_db(self):
        video_bytes = b"\x00\x00\x00\x18ftypmp42tagged"
        message_repo = Mock(find_by_message_id=AsyncMock(return_value=None))
        download = AsyncMock(return_value=(base64.b64encode(video_bytes).decode("ascii"), "clip.mp4"))
        upload = AsyncMock(return_value="https://d.tmpfile.link/tagged.mp4")

        with (
            patch("agents.video_generation.agent.MessageRepository", return_value=message_repo),
            patch("agents.video_generation.agent.download_media", new=download),
            patch("agents.video_generation.agent.upload_temporary_file", new=upload),
        ):
            reference = await _tagged_media_reference("tagged-video", "video", Mock())

        self.assertEqual(reference, ({
            "type": "video_url",
            "video_url": {"url": "https://d.tmpfile.link/tagged.mp4"},
        }, "video"))
        download.assert_awaited_once_with("tagged-video")
        upload.assert_awaited_once_with(
            video_bytes,
            "tagged-video-reference.mp4",
            "video/mp4",
        )

    def test_small_reference_image_is_upscaled_proportionally(self):
        square = BytesIO()
        Image.new("RGB", (225, 225), "red").save(square, format="JPEG")
        resized_bytes, ext, mime = _prepare_reference_image(square.getvalue(), error_message="bad")
        self.assertEqual((ext, mime), ("jpg", "image/jpeg"))
        with Image.open(BytesIO(resized_bytes)) as img:
            self.assertEqual(img.size, (MIN_REFERENCE_IMAGE_DIMENSION, MIN_REFERENCE_IMAGE_DIMENSION))

        portrait = BytesIO()
        Image.new("RGBA", (200, 400), (0, 128, 255, 255)).save(portrait, format="PNG")
        resized_bytes, ext, mime = _prepare_reference_image(portrait.getvalue(), error_message="bad")
        self.assertEqual((ext, mime), ("png", "image/png"))
        with Image.open(BytesIO(resized_bytes)) as img:
            self.assertEqual(img.size, (MIN_REFERENCE_IMAGE_DIMENSION, MIN_REFERENCE_IMAGE_DIMENSION * 2))

    def test_large_reference_image_is_not_reencoded(self):
        large = BytesIO()
        Image.new("RGB", (400, 400), "blue").save(large, format="PNG")
        original = large.getvalue()
        result_bytes, ext, mime = _prepare_reference_image(original, error_message="bad")
        self.assertEqual((ext, mime), ("png", "image/png"))
        self.assertEqual(result_bytes, original)


class VideoTaggedCommandTests(unittest.IsolatedAsyncioTestCase):
    def _setup_agent_and_model(self):
        agent = SimpleNamespace(id=1, prompt="Make a video.", metadata_={})
        model = SimpleNamespace(
            id=2,
            openrouter_id="bytedance/seedance-2.0-mini",
            metadata_={
                "video": {
                    "supported_durations": [5, 10],
                    "supported_resolutions": ["480p", "720p"],
                    "supported_aspect_ratios": ["16:9"],
                    "generate_audio": True,
                }
            },
        )
        return agent, model

    async def test_text_video_command_uses_and_consumes_tagged_media(self):
        agent, model = self._setup_agent_and_model()
        db_message = SimpleNamespace(
            message_id="cmd-1",
            content="!video animate this photo",
            group_id=None,
            quoted_message_id=None,
        )
        consumed = False

        @asynccontextmanager
        async def fake_tag(user_id, kinds, *, busy_message):
            nonlocal consumed
            self.assertEqual(user_id, 5)
            self.assertEqual(tuple(kinds), ("image", "video"))
            yield ("tagged-msg-1", "image")
            consumed = True

        tagged_ref = ({"type": "image_url", "image_url": {"url": "https://d.tmpfile.link/tagged.png"}}, "image")
        submit = AsyncMock(return_value={"id": "job-1"})
        send = AsyncMock()
        finish = AsyncMock()

        with (
            patch("agents.video_generation.agent.AgentRepository") as agent_repo,
            patch("agents.video_generation.agent.ModelConversationRepository") as model_repo,
            patch("agents.video_generation.agent.get_mentions_from_content", new=AsyncMock(return_value=[])),
            patch("agents.video_generation.agent.get_instance_number", new=AsyncMock(return_value="0")),
            patch("agents.video_generation.agent.UserRepository") as user_repo,
            patch("agents.video_generation.agent.pending_media_tag_any", side_effect=fake_tag),
            patch("agents.video_generation.agent._tagged_media_reference", new=AsyncMock(return_value=tagged_ref)) as load_tag,
            patch("agents.video_generation.agent.CommandRepository") as cmd_repo,
            patch("agents.video_generation.agent.submit_video", new=submit),
            patch("agents.video_generation.agent.send_message", new=send),
            patch("agents.video_generation.agent._finish_video", new=finish),
        ):
            agent_repo.return_value.find_by_name = AsyncMock(return_value=agent)
            model_repo.return_value.resolve_agent_model = AsyncMock(return_value=model)
            user_repo.return_value.find_by_phone_or_id = AsyncMock(return_value=None)
            cmd_repo.return_value.create_command = AsyncMock(return_value=SimpleNamespace(id=99))

            await handle_video_command("chat", 5, db_message, Mock())

        self.assertTrue(consumed)
        load_tag.assert_awaited_once_with("tagged-msg-1", "image", unittest.mock.ANY)
        payload = submit.await_args.args[0]
        self.assertEqual(payload["input_references"], [tagged_ref[0]])
        self.assertIn("Reference [1] is the image tagged by the user", payload["prompt"])
        send.assert_awaited_once()

    async def test_failed_video_submit_releases_tagged_media_without_consuming(self):
        agent, model = self._setup_agent_and_model()
        db_message = SimpleNamespace(
            message_id="cmd-2",
            content="!video animate this",
            group_id=None,
            quoted_message_id=None,
        )
        consumed = False
        released = False

        @asynccontextmanager
        async def fake_tag(user_id, kinds, *, busy_message):
            nonlocal consumed, released
            try:
                yield ("tagged-msg-2", "video")
                consumed = True
            finally:
                released = True

        tagged_ref = ({"type": "video_url", "video_url": {"url": "https://d.tmpfile.link/tagged.mp4"}}, "video")
        send = AsyncMock()

        with (
            patch("agents.video_generation.agent.AgentRepository") as agent_repo,
            patch("agents.video_generation.agent.ModelConversationRepository") as model_repo,
            patch("agents.video_generation.agent.get_mentions_from_content", new=AsyncMock(return_value=[])),
            patch("agents.video_generation.agent.get_instance_number", new=AsyncMock(return_value="0")),
            patch("agents.video_generation.agent.UserRepository") as user_repo,
            patch("agents.video_generation.agent.pending_media_tag_any", side_effect=fake_tag),
            patch("agents.video_generation.agent._tagged_media_reference", new=AsyncMock(return_value=tagged_ref)),
            patch("agents.video_generation.agent.CommandRepository") as cmd_repo,
            patch("agents.video_generation.agent.submit_video", new=AsyncMock(side_effect=OpenRouterVideoError(429, "rate limited"))),
            patch("agents.video_generation.agent.send_message", new=send),
            patch("agents.video_generation.agent.logger.error", new=AsyncMock()),
        ):
            agent_repo.return_value.find_by_name = AsyncMock(return_value=agent)
            model_repo.return_value.resolve_agent_model = AsyncMock(return_value=model)
            user_repo.return_value.find_by_phone_or_id = AsyncMock(return_value=None)
            cmd_repo.return_value.create_command = AsyncMock(return_value=SimpleNamespace(id=100))

            await handle_video_command("chat", 5, db_message, Mock())

        self.assertTrue(released)
        self.assertFalse(consumed)
        self.assertIn("Aguarde", send.await_args.args[1])

    async def test_busy_tagged_media_reports_error_without_submitting(self):
        agent, model = self._setup_agent_and_model()
        db_message = SimpleNamespace(
            message_id="cmd-3",
            content="!video animate this",
            group_id=None,
            quoted_message_id=None,
        )

        @asynccontextmanager
        async def busy_tag(user_id, kinds, *, busy_message):
            raise MediaTagBusy(busy_message)
            yield  # pragma: no cover

        send = AsyncMock()
        submit = AsyncMock()

        with (
            patch("agents.video_generation.agent.AgentRepository") as agent_repo,
            patch("agents.video_generation.agent.ModelConversationRepository") as model_repo,
            patch("agents.video_generation.agent.get_mentions_from_content", new=AsyncMock(return_value=[])),
            patch("agents.video_generation.agent.get_instance_number", new=AsyncMock(return_value="0")),
            patch("agents.video_generation.agent.UserRepository") as user_repo,
            patch("agents.video_generation.agent.pending_media_tag_any", side_effect=busy_tag),
            patch("agents.video_generation.agent.submit_video", new=submit),
            patch("agents.video_generation.agent.send_message", new=send),
        ):
            agent_repo.return_value.find_by_name = AsyncMock(return_value=agent)
            model_repo.return_value.resolve_agent_model = AsyncMock(return_value=model)
            user_repo.return_value.find_by_phone_or_id = AsyncMock(return_value=None)

            await handle_video_command("chat", 5, db_message, Mock())

        submit.assert_not_awaited()
        send.assert_awaited_once_with(
            "chat",
            "Sua mídia marcada já está sendo usada em outro vídeo.",
            "cmd-3",
        )


class OpenRouterVideoClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_submit_error_extracts_nested_provider_code_and_redacts_prompt(self):
        nested_error = {
            "error": {
                "code": "InputImageSensitiveContentDetected.PrivacyInformation",
                "message": "The input image may contain real person.",
            }
        }
        response = Mock(status_code=400)
        response.text = '{"error":{"message":"provider rejected request"}}'
        response.json.return_value = {
            "error": {"message": "HTTP 400: " + json.dumps(nested_error)}
        }
        client = AsyncMock()
        client.post.return_value = response
        context_manager = AsyncMock()
        context_manager.__aenter__.return_value = client

        with (
            patch("external.openrouter.httpx.AsyncClient", return_value=context_manager),
            patch("external.openrouter.openrouter_logger.error", new=AsyncMock()) as log_error,
        ):
            with self.assertRaises(OpenRouterVideoError) as raised:
                await submit_video({"model": "video/model", "prompt": "private prompt"})

        self.assertEqual(
            raised.exception.provider_code,
            "InputImageSensitiveContentDetected.PrivacyInformation",
        )
        self.assertIn("real person", raised.exception.provider_message)
        log_error.assert_awaited_once()
        logged_message = log_error.await_args.args[2]
        self.assertNotIn("private prompt", logged_message)
        self.assertIn("prompt_characters", logged_message)


class VideoErrorMessageTests(unittest.TestCase):
    def test_real_person_privacy_rejection_has_actionable_message(self):
        error = OpenRouterVideoError(
            400,
            "The input image may contain real person.",
            "InputImageSensitiveContentDetected.PrivacyInformation",
        )

        message = video_submit_error_message(error)

        self.assertIn("pessoa real", message)
        self.assertIn("sem a foto/menção", message)

    def test_rate_limit_has_retry_later_message(self):
        message = video_submit_error_message(OpenRouterVideoError(429, "rate limited"))

        self.assertIn("Aguarde", message)

    def test_completion_error_maps_timeout_and_provider_safety(self):
        self.assertIn("expirou", video_completion_error_message(TimeoutError("timed out")))
        safety = OpenRouterVideoError(0, "Content policy violation detected", "content_policy")
        self.assertIn("regras de segurança", video_completion_error_message(safety))
        self.assertIn("Não consegui concluir", video_completion_error_message(RuntimeError("boom")))


class VideoCompletionLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_wait_for_video_logs_and_raises_openrouter_video_error_on_failed_job(self):
        failed_job = {
            "id": "job-42",
            "status": "failed",
            "error": {"code": "content_policy", "message": "Rejected by safety filter"},
        }
        with patch("external.openrouter.openrouter_logger.error", new=AsyncMock()) as log_error:
            with self.assertRaises(OpenRouterVideoError) as raised:
                await wait_for_video(failed_job, poll_interval=0, max_attempts=1)

        self.assertEqual(raised.exception.provider_code, "content_policy")
        self.assertIn("Rejected by safety filter", raised.exception.provider_message)
        log_error.assert_awaited_once()
        self.assertEqual(log_error.await_args.args[1], "VideoJob_failed")
        self.assertIn("job-42", log_error.await_args.args[2])
        self.assertIn("Rejected by safety filter", log_error.await_args.args[2])

    async def test_finish_video_logs_provider_detail_without_prompt_and_quotes_user(self):
        err = OpenRouterVideoError(0, "Image download failed from URL", "imagefetch")
        with (
            patch("agents.video_generation.agent.wait_for_video", new=AsyncMock(side_effect=err)),
            patch("agents.video_generation.agent.logger.error", new=AsyncMock()) as log_error,
            patch("agents.video_generation.agent.send_message", new=AsyncMock()) as send,
        ):
            await _finish_video(
                remote_id="chat-1",
                quoted_message_id="msg-1",
                model_openrouter_id="alibaba/wan-3.0",
                user_prompt="secret user prompt",
                job={"id": "job-99"},
            )

        log_error.assert_awaited_once()
        detail = log_error.await_args.args[2]
        self.assertIn("alibaba/wan-3.0", detail)
        self.assertIn("job-99", detail)
        self.assertIn("imagefetch", detail)
        self.assertIn("Image download failed from URL", detail)
        self.assertNotIn("secret user prompt", detail)
        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[0], "chat-1")
        self.assertIn("referência", send.await_args.args[1])
        self.assertEqual(send.await_args.args[2], "msg-1")


if __name__ == "__main__":
    unittest.main()
