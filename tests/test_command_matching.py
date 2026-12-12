import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from api.routes.webhook.waha.handles.core import clean_text, get_explicit_command_feature
from api.routes.webhook.waha.processors.common import process_commands


class CommandMatchingTests(unittest.TestCase):
    def test_cleans_mixed_case_and_misspelled_sticker_commands(self):
        for command in ("!sTicKer", "!sitker"):
            with self.subTest(command=command):
                text = f"{command} :no-color=t Minha Legenda"
                self.assertEqual(get_explicit_command_feature(text), "sticker")
                self.assertEqual(clean_text(text), "Minha Legenda")

    def test_exact_match_takes_precedence_over_a_typo(self):
        self.assertEqual(get_explicit_command_feature("!mode !sTicKer"), "sticker")

    def test_tied_or_unrelated_tokens_are_left_as_text(self):
        for text in ("!isage", "!modelos", "https://example.com/!sticker", "sticker"):
            with self.subTest(text=text):
                self.assertIsNone(get_explicit_command_feature(text))


class CommandDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_misspelled_model_uses_the_same_feature_for_permissions_and_dispatch(self):
        module = "api.routes.webhook.waha.processors.common"
        db = Mock()
        with (
            patch(f"{module}.get_disabled_command_message", new=AsyncMock(return_value=None)) as lookup,
            patch(f"{module}.handle_model_command", new=AsyncMock()) as handler,
        ):
            await process_commands(
                "!MoDe", "chat", "message", SimpleNamespace(id=7), {}, 3, db, Mock(), {}, Mock(),
            )

        lookup.assert_awaited_once_with(db=db, command="model", user_id=7, group_id=3)
        handler.assert_awaited_once_with("chat", "message", db, user_id=7, group_id=3)
