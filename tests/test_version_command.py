import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from api.routes.webhook.waha.handles import utility
from api.routes.webhook.waha.handles.core import get_explicit_command_feature
from api.routes.webhook.waha.processors.common import process_commands


class VersionCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_replies_with_the_running_build_tag_and_link(self):
        with TemporaryDirectory() as directory:
            tag_file = Path(directory) / ".gork-release-tag"
            tag_file.write_text("v0.1.0\n", encoding="utf-8")
            with (
                patch.object(utility, "RELEASE_TAG_FILE", tag_file),
                patch.object(utility, "send_message", new_callable=AsyncMock) as send,
                patch(
                    "api.routes.webhook.waha.processors.common.get_disabled_command_message",
                    new=AsyncMock(return_value=None),
                ) as lookup,
            ):
                await process_commands(
                    "@Gork !VERSION", "chat", "message", SimpleNamespace(id=7),
                    {}, 3, Mock(), Mock(), {}, Mock(),
                )

        self.assertEqual(lookup.await_args.kwargs["command"], "version")
        send.assert_awaited_once_with(
            "chat", "Gork v0.1.0\nhttps://github.com/pedrohgoncalvess/gork/tree/v0.1.0", "message",
        )

    async def test_reports_untagged_build_when_metadata_is_missing_or_empty(self):
        with TemporaryDirectory() as directory:
            tag_file = Path(directory) / ".gork-release-tag"
            empty_file = Path(directory) / "empty-tag"
            empty_file.write_text("\n", encoding="utf-8")
            for path in (tag_file, empty_file):
                with (
                    self.subTest(path=path),
                    patch.object(utility, "RELEASE_TAG_FILE", path),
                    patch.object(utility, "send_message", new_callable=AsyncMock) as send,
                ):
                    await utility.handle_version_command("chat", "message")
                    send.assert_awaited_once_with(
                        "chat", "Este build do Gork está sem tag de versão.", "message",
                    )

    def test_requires_a_complete_command_name(self):
        self.assertIsNone(get_explicit_command_feature("!versioning"))
