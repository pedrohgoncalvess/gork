import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from api.routes.webhook.waha.handles import utility
from api.routes.webhook.waha.processors.common import process_commands


CHANGELOG = """# Changelog

## [Unreleased]

- Em preparação.

## [1.2.10] - 2026-12-12

### Adicionado

- Comando novo.

### Corrigido

- Correção de exemplo.

## [0.2.1] - 2026-11-29

### Adicionado

- Primeiras notas.
"""


class ChangeLogCommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.changelog = root / "CHANGELOG.md"
        self.changelog.write_text(CHANGELOG, encoding="utf-8")
        self.release_tag = root / ".gork-release-tag"
        self.enterContext(patch.object(utility, "CHANGELOG_FILE", self.changelog))
        self.enterContext(patch.object(utility, "RELEASE_TAG_FILE", self.release_tag))
        self.send = self.enterContext(patch.object(utility, "send_message", new_callable=AsyncMock))

    async def test_lists_published_versions_with_markdown_groups_and_bullets(self):
        await utility.handle_change_log_command("chat", "message", "!change-log")

        response = self.send.await_args.args[1]
        self.assertIn("*1.2.10*:\n*Adicionado*\n\n• Comando novo.", response)
        self.assertIn("*Corrigido*\n\n• Correção de exemplo.", response)
        self.assertLess(response.index("*1.2.10*"), response.index("*0.2.1*"))
        self.assertNotIn("Em preparação", response)

    async def test_shorthand_uses_the_running_major_without_losing_digits(self):
        self.release_tag.write_text("v1.8.0\n", encoding="utf-8")
        with patch(
            "api.routes.webhook.waha.processors.common.get_disabled_command_message",
            new=AsyncMock(return_value=None),
        ) as lookup:
            await process_commands(
                "!CHANGE-LOG :VERSION=2.10", "chat", "message", SimpleNamespace(id=7),
                {}, 3, Mock(), Mock(), {}, Mock(),
            )

        self.assertEqual(lookup.await_args.kwargs["command"], "change-log")
        response = self.send.await_args.args[1]
        self.assertIn("*1.2.10*", response)
        self.assertNotIn("*0.2.1*", response)

    async def test_exact_version_and_untagged_shorthand_return_the_same_notes(self):
        with patch.object(utility, "read_project_version", return_value="0.3.0"):
            await utility.handle_change_log_command("chat", "message", "!change-log :version=2.1")
        await utility.handle_change_log_command("chat", "message", "!change-log :version=0.2.1")

        shorthand, full = (call.args[1] for call in self.send.await_args_list)
        self.assertEqual(shorthand, full)
        self.assertIn("*0.2.1*", full)
        self.assertNotIn("*1.2.10*", full)

    async def test_invalid_and_unknown_versions_return_guidance(self):
        await utility.handle_change_log_command("chat", "message", "!change-log :version=")
        self.assertIn("Use `!change-log :version=0.2.1`", self.send.await_args.args[1])

        await utility.handle_change_log_command("chat", "message", "!change-log :version=2.3.4")
        self.assertIn("Não encontrei notas para a versão 2.3.4", self.send.await_args.args[1])

    async def test_long_changelog_sends_every_release_in_order(self):
        with patch.object(utility, "CHANGELOG_MESSAGE_LENGTH", 75):
            await utility.handle_change_log_command("chat", "message", "!change-log")

        messages = [call.args[1] for call in self.send.await_args_list]
        self.assertGreater(len(messages), 1)
        self.assertTrue(all(len(message) <= 75 for message in messages))
        self.assertIn("*1.2.10*", messages[0])
        self.assertIn("*0.2.1*", messages[-1])
        self.assertIn("• Primeiras notas.", messages[-1])
        self.assertTrue(self.send.await_args_list[0].kwargs["is_first"])
        self.assertFalse(self.send.await_args_list[-1].kwargs["is_first"])
