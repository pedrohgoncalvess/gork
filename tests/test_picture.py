import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from api.routes.webhook.waha.handles.image import handle_picture_command
from api.routes.webhook.waha.handles.image.picture import get_pictures


PICTURE_MODULE = "api.routes.webhook.waha.handles.image.picture"
IMAGE_HANDLER_MODULE = "api.routes.webhook.waha.handles.image"


class PictureCommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot_without_photo = SimpleNamespace(
            id=1,
            name="Gork",
            phone_number="5511888888888",
            src_id="123456789012345",
            profile_pic_path=None,
        )
        self.bot_with_photo = SimpleNamespace(
            id=1,
            name="Gork",
            phone_number="5511888888888",
            src_id="123456789012345",
            profile_pic_path="bot.jpg",
        )
        self.target_with_photo = SimpleNamespace(
            id=2,
            name="Pedro",
            phone_number="5511999999999",
            src_id="987654321098765",
            profile_pic_path="pedro.jpg",
        )
        self.target_without_photo = SimpleNamespace(
            id=3,
            name="Joao",
            phone_number="5511777777777",
            src_id="555666777888999",
            profile_pic_path=None,
        )
        self.settings_mock = AsyncMock(
            return_value={
                "principal_user_id": 1,
                "phone_number": "5511888888888",
                "lid": "123456789012345",
            }
        )
        self.enterContext(patch("services.setup.settings", new=self.settings_mock))
        self.enterContext(
            patch(
                f"{PICTURE_MODULE}.get_instance_number",
                new=AsyncMock(return_value="5511888888888"),
            )
        )

    async def test_ignores_bot_mention_even_when_bot_has_no_saved_photo(self):
        s3_instance = AsyncMock()
        s3_instance.connect = AsyncMock()
        s3_instance.get_image_base64 = AsyncMock(return_value="pedro-b64")

        with patch(f"{PICTURE_MODULE}.S3Client", return_value=s3_instance):
            pictures = await get_pictures([self.bot_without_photo, self.target_with_photo])

        self.assertEqual(pictures, [("picture", "pedro-b64")])
        s3_instance.connect.assert_awaited_once()
        s3_instance.get_image_base64.assert_awaited_once_with("whatsapp", "pedro.jpg")

    async def test_ignores_bot_mention_when_bot_has_photo_and_target_has_none(self):
        with patch(f"{PICTURE_MODULE}.S3Client") as s3_class:
            pictures = await get_pictures([self.bot_with_photo, self.target_without_photo])

        self.assertEqual(pictures, [(None, "O vagabundo Joao não tem foto salva.")])
        s3_class.assert_not_called()

    async def test_ignores_lid_only_bot_row_using_app_settings_lid(self):
        bot_lid_only = SimpleNamespace(
            id=99,
            name="Gork",
            phone_number=None,
            src_id="123456789012345@lid",
            profile_pic_path=None,
        )
        with patch(f"{PICTURE_MODULE}.S3Client") as s3_class:
            pictures = await get_pictures([bot_lid_only, self.target_without_photo])

        self.assertEqual(pictures, [(None, "O vagabundo Joao não tem foto salva.")])
        s3_class.assert_not_called()

    async def test_ignores_bot_row_with_brazilian_ninth_digit_mismatch(self):
        self.settings_mock.return_value = {
            "principal_user_id": None,
            "phone_number": "554899865556",
            "lid": None,
        }
        bot_with_ninth_digit = SimpleNamespace(
            id=50,
            name="Gork",
            phone_number="5548999865556",
            src_id="777777777777777",
            profile_pic_path=None,
        )
        with patch(f"{PICTURE_MODULE}.S3Client") as s3_class:
            pictures = await get_pictures([bot_with_ninth_digit, self.target_without_photo])

        self.assertEqual(pictures, [(None, "O vagabundo Joao não tem foto salva.")])
        s3_class.assert_not_called()

    async def test_ignores_bot_lid_resolved_via_db_user_repository_when_settings_lid_missing(self):
        self.settings_mock.return_value = {
            "principal_user_id": None,
            "phone_number": "5511888888888",
            "lid": None,
        }
        bot_lid_only = SimpleNamespace(
            id=99,
            name="Gork",
            phone_number=None,
            src_id="123456789012345",
            profile_pic_path=None,
        )
        db = Mock()
        with (
            patch(
                f"{PICTURE_MODULE}.UserRepository.find_by_phone",
                new=AsyncMock(return_value=self.bot_without_photo),
            ),
            patch(f"{PICTURE_MODULE}.S3Client") as s3_class,
        ):
            pictures = await get_pictures([bot_lid_only, self.target_without_photo], db=db)

        self.assertEqual(pictures, [(None, "O vagabundo Joao não tem foto salva.")])
        s3_class.assert_not_called()

    async def test_handle_picture_command_only_sends_other_person_photo(self):
        s3_instance = AsyncMock()
        s3_instance.connect = AsyncMock()
        s3_instance.get_image_base64 = AsyncMock(return_value="pedro-b64")

        with (
            patch(f"{PICTURE_MODULE}.S3Client", return_value=s3_instance),
            patch(f"{IMAGE_HANDLER_MODULE}.send_image", new=AsyncMock()) as send_image,
            patch(f"{IMAGE_HANDLER_MODULE}.send_message", new=AsyncMock()) as send_message,
        ):
            await handle_picture_command(
                "group@g.us",
                [self.bot_without_photo, self.target_with_photo],
            )

        send_image.assert_awaited_once_with("group@g.us", "pedro-b64")
        send_message.assert_not_awaited()

    async def test_handle_picture_command_replies_nobody_mentioned_when_only_bot_mentioned(self):
        with (
            patch(f"{IMAGE_HANDLER_MODULE}.send_image", new=AsyncMock()) as send_image,
            patch(f"{IMAGE_HANDLER_MODULE}.send_message", new=AsyncMock()) as send_message,
        ):
            await handle_picture_command("group@g.us", [self.bot_without_photo])

        send_image.assert_not_awaited()
        send_message.assert_awaited_once_with("group@g.us", "Ninguém foi mencionado.")
