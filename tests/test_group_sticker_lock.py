import unittest
from contextlib import ExitStack, nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from api.routes.webhook.waha.processors.group import process_group_message
from api.routes.webhook.waha.processors.personal import process_private_message


MODULE = "api.routes.webhook.waha.processors.group."
PERSONAL_MODULE = "api.routes.webhook.waha.processors.personal."


class GroupStickerLockTests(unittest.IsolatedAsyncioTestCase):
    async def _process(
        self,
        content,
        *,
        blocked=False,
        mentioned=True,
        quoted_message=None,
        media_quote_key=None,
        reply_to_media_quote=False,
    ):
        user = SimpleNamespace(id=7)
        gork = SimpleNamespace(id=1, src_id="gork-lid")
        group = SimpleNamespace(
            id=1, name="Grupo", auto_message=False, reply_to_media_quote=reply_to_media_quote,
        )
        body = {"data": {"key": {"participant": "participant@lid", "id": "command-id"},
                         "pushName": "Nome", "messageTimestamp": 1791577704}}
        media_context = {"text_message": content}
        if mentioned:
            media_context["mentions"] = ["5511000000000"]
        if quoted_message is not None:
            media_context["quoted_message"] = "quoted-ext-id"
        if media_quote_key:
            media_context[media_quote_key] = "quoted-ext-id"
        with ExitStack() as stack:
            def mock(name, **kwargs):
                return stack.enter_context(patch(MODULE + name, **kwargs))

            mock("is_message_too_old", new=AsyncMock(return_value=False))
            mock("verifiy_media", return_value=media_context)
            user_repo = AsyncMock()
            user_repo.find_by_phone.return_value = gork
            user_repo.find_or_create.return_value = user
            mock("UserRepository", return_value=user_repo)
            group_repo = AsyncMock()
            group_repo.find_or_create.return_value = group
            mock("GroupRepository", return_value=group_repo)
            whitelist = AsyncMock()
            whitelist.is_whitelisted.return_value = True
            mock("WhiteListRepository", return_value=whitelist)
            message_repo = AsyncMock()
            message_repo.find_by_message_id.return_value = quoted_message
            mock("MessageRepository", return_value=message_repo)
            mock("save_profile_pic", new=AsyncMock())
            mock("get_instance_number", new=AsyncMock(return_value="5511000000000"))
            mock("is_feature_blocked", new=AsyncMock(return_value=blocked))
            mock("log_blocked_request", new=AsyncMock())
            send = mock("send_message", new=AsyncMock())
            dispatch = mock("process_commands", new=AsyncMock())
            lock = mock("serialize_group_conversation", return_value=nullcontext())
            if "!sticker" in content or "!ban" in content:
                lock.side_effect = TimeoutError("conversation lock is still held")
            await process_group_message(body, "group-id", Mock(), Mock())
        return dispatch, lock, send

    async def test_reply_to_gork_media_with_plain_text_is_ignored(self):
        gork_media = SimpleNamespace(id=50, user_id=1, media_id=99)
        for quote_key in ("image_quote", "video_quote", "sticker_quote", "audio_quote"):
            with self.subTest(quote_key=quote_key):
                dispatch, lock, send = await self._process(
                    "kkkkk ficou muito bom",
                    mentioned=False,
                    quoted_message=gork_media,
                    media_quote_key=quote_key,
                )
                dispatch.assert_not_awaited()
                lock.assert_not_called()
                send.assert_not_awaited()

    async def test_reply_to_gork_media_with_media_command_is_allowed_without_mention(self):
        gork_media = SimpleNamespace(id=50, user_id=1, media_id=99)
        for content, quote_key in (
            ("!sticker", "image_quote"),
            ("!video anima isso", "image_quote"),
            ("!tag", "video_quote"),
            ("!image deixa em preto e branco", "image_quote"),
        ):
            with self.subTest(content=content):
                dispatch, _, _ = await self._process(
                    content,
                    mentioned=False,
                    quoted_message=gork_media,
                    media_quote_key=quote_key,
                )
                dispatch.assert_awaited_once()

    async def test_reply_to_gork_media_with_unrelated_command_is_ignored(self):
        gork_media = SimpleNamespace(id=50, user_id=1, media_id=99)
        dispatch, lock, send = await self._process(
            "!resume",
            mentioned=False,
            quoted_message=gork_media,
            media_quote_key="video_quote",
        )
        dispatch.assert_not_awaited()
        lock.assert_not_called()
        send.assert_not_awaited()

    async def test_reply_to_gork_media_with_plain_text_is_allowed_when_enabled(self):
        gork_media = SimpleNamespace(id=50, user_id=1, media_id=99)
        dispatch, _, _ = await self._process(
            "kkkkk ficou muito bom",
            mentioned=False,
            quoted_message=gork_media,
            media_quote_key="video_quote",
            reply_to_media_quote=True,
        )
        dispatch.assert_awaited_once()

    async def test_reply_to_other_users_media_with_command_still_requires_mention(self):
        other_media = SimpleNamespace(id=51, user_id=99, media_id=100)
        dispatch, lock, send = await self._process(
            "!video anima isso",
            mentioned=False,
            quoted_message=other_media,
            media_quote_key="image_quote",
        )
        dispatch.assert_not_awaited()
        lock.assert_not_called()
        send.assert_not_awaited()

    async def test_tweet_sticker_runs_even_when_agent_conversation_lock_is_held(self):
        dispatch, lock, _ = await self._process(
            "!sticker :tweet=https://x.com/gdois__/status/2095335085763371454?s=20"
        )
        dispatch.assert_awaited_once()
        lock.assert_not_called()

    async def test_normal_sticker_also_does_not_wait_for_agent(self):
        dispatch, lock, _ = await self._process("!sticker teste")
        dispatch.assert_awaited_once()
        lock.assert_not_called()

    async def test_misspelled_sticker_with_mention_does_not_wait_for_agent(self):
        dispatch, lock, _ = await self._process("!sitker teste")
        dispatch.assert_awaited_once()
        lock.assert_not_called()

    async def test_explicit_commands_without_mention_or_reply_are_ignored(self):
        for content in ("!video um gato", "!sticker teste", "!sitker teste", "!resume"):
            with self.subTest(content=content):
                dispatch, lock, send = await self._process(content, mentioned=False)
                dispatch.assert_not_awaited()
                lock.assert_not_called()
                send.assert_not_awaited()

    async def test_ban_does_not_wait_for_an_agent_conversation_lock(self):
        dispatch, lock, _ = await self._process('@Gork !ban @222 :expiration=5')
        dispatch.assert_awaited_once()
        lock.assert_not_called()

    async def test_other_commands_still_use_conversation_lock(self):
        dispatch, lock, _ = await self._process("!resume")
        dispatch.assert_awaited_once()
        lock.assert_called_once_with(1)

    async def test_blocked_sticker_does_not_bypass_access_check(self):
        dispatch, lock, send = await self._process("!sticker :tweet", blocked=True)
        dispatch.assert_not_awaited()
        lock.assert_not_called()
        send.assert_awaited_once()


class PrivateMediaQuoteTests(unittest.IsolatedAsyncioTestCase):
    async def _process_dm(
        self,
        content,
        *,
        quoted_message=None,
        media_quote_key=None,
        reply_to_media_quote=False,
    ):
        user = SimpleNamespace(id=7, reply_to_media_quote=reply_to_media_quote)
        gork = SimpleNamespace(id=1, src_id="gork-lid")
        event_data = {
            "key": {"id": "dm-msg-1"},
            "pushName": "Pedro",
            "messageTimestamp": 1791577704,
        }
        media_context = {"text_message": content}
        if quoted_message is not None:
            media_context["quoted_message"] = "quoted-ext-id"
        if media_quote_key:
            media_context[media_quote_key] = "quoted-ext-id"

        with ExitStack() as stack:
            def mock(name, **kwargs):
                return stack.enter_context(patch(PERSONAL_MODULE + name, **kwargs))

            mock("is_message_too_old", new=AsyncMock(return_value=False))
            mock("verifiy_media", return_value=media_context)
            user_repo = AsyncMock()
            user_repo.find_or_create.return_value = user
            user_repo.find_by_phone.return_value = gork
            mock("UserRepository", return_value=user_repo)
            whitelist = AsyncMock()
            whitelist.is_whitelisted.return_value = True
            mock("WhiteListRepository", return_value=whitelist)
            message_repo = AsyncMock()
            message_repo.find_by_message_id.return_value = quoted_message
            message_repo.find_or_create.return_value = SimpleNamespace(id=10, message_id="dm-msg-1")
            mock("MessageRepository", return_value=message_repo)
            mock("save_profile_pic", new=AsyncMock())
            mock("get_instance_number", new=AsyncMock(return_value="5511000000000"))
            stack.enter_context(
                patch("services.setup.settings", new=AsyncMock(return_value={"test_mode": False, "test_number": ""}))
            )
            dispatch = mock("process_commands", new=AsyncMock())
            await process_private_message({}, event_data, "user-lid", "5511999999999", Mock(), Mock())
        return dispatch

    async def test_dm_reply_to_gork_media_with_plain_text_is_ignored_when_disabled(self):
        gork_media = SimpleNamespace(id=50, user_id=1, media_id=99)
        dispatch = await self._process_dm(
            "kkkkk bom demais",
            quoted_message=gork_media,
            media_quote_key="video_quote",
            reply_to_media_quote=False,
        )
        dispatch.assert_not_awaited()

    async def test_dm_reply_to_gork_media_with_media_command_runs_when_disabled(self):
        gork_media = SimpleNamespace(id=50, user_id=1, media_id=99)
        dispatch = await self._process_dm(
            "!sticker",
            quoted_message=gork_media,
            media_quote_key="image_quote",
            reply_to_media_quote=False,
        )
        dispatch.assert_awaited_once()

    async def test_dm_reply_to_gork_media_with_plain_text_runs_when_enabled(self):
        gork_media = SimpleNamespace(id=50, user_id=1, media_id=99)
        dispatch = await self._process_dm(
            "kkkkk bom demais",
            quoted_message=gork_media,
            media_quote_key="video_quote",
            reply_to_media_quote=True,
        )
        dispatch.assert_awaited_once()
