import json
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from agents._shared.conversation import conversation_agent

GROUP_ID = 4
GORK_LID = "85942698266853"
GORK_PHONE = "553192793203"
PARTICIPANT_LID = "275956145098759"


def _message(message_id, sender, content, quoted_id=None, media_id=None):
    return SimpleNamespace(
        id=message_id, sender=sender, user_id=sender.id, content=content,
        quoted_message_id=quoted_id, group_id=GROUP_ID, media_id=media_id,
        created_at=datetime(2026, 12, 21, 10, message_id % 60),
    )


class GroupAddressingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.participant = SimpleNamespace(id=2, src_id=PARTICIPANT_LID, name="Marcus")

    async def _envelope(self, current, *, gork_name="Gork", history=(), stored=(), media=()):
        gork = SimpleNamespace(id=1, src_id=GORK_LID, name=gork_name)
        messages = {message.id: message for message in (*history, *stored, current)}
        payloads = []

        async def complete_with_mcp(payload, *args, **kwargs):
            payloads.append(payload)
            return {"choices": [{"message": {"content": "{}"}}]}

        users = Mock()
        users.find_by_phone = AsyncMock(return_value=gork)
        users.find_by_id = AsyncMock(return_value=self.participant)
        users.find_users_by_group_id = AsyncMock(return_value=[self.participant])

        message_repo = Mock()
        message_repo.find_by_id = AsyncMock(side_effect=messages.get)
        message_repo.find_by_group = AsyncMock(return_value=[*history, current])
        message_repo.find_by_ids = AsyncMock(
            side_effect=lambda ids: [messages[i] for i in ids if i in messages]
        )

        media_repo = Mock()
        media_repo.find_by_ids = AsyncMock(
            side_effect=lambda ids: [item for item in media if item.id in ids]
        )

        agents = Mock()
        agents.find_by_name = AsyncMock(return_value=SimpleNamespace(
            id=3, name="conversation-group", prompt="", response_format=None,
            disable_system_prompt=False,
        ))
        models = Mock()
        models.resolve_agent_model = AsyncMock(
            return_value=SimpleNamespace(id=15, openrouter_id="test/model")
        )

        module = "agents._shared.conversation"
        with (
            patch(f"{module}.UserRepository", return_value=users),
            patch(f"{module}.MessageRepository", return_value=message_repo),
            patch(f"{module}.MediaRepository", return_value=media_repo),
            patch(f"{module}.AgentRepository", return_value=agents),
            patch(f"{module}.ModelConversationRepository", return_value=models),
            patch(f"{module}.get_instance_number", new=AsyncMock(return_value=GORK_PHONE)),
            patch("services.mcp_runtime.complete_with_mcp", new=complete_with_mcp),
        ):
            await conversation_agent(
                db=Mock(), user_id=self.participant.id, last_message_id=current.id,
                group_id=GROUP_ID, agent_name="conversation-group",
            )

        self.assertEqual(len(payloads), 1)
        return json.loads(payloads[0]["messages"][-1]["content"])

    async def test_first_mention_in_group_where_gork_never_spoke_is_addressed(self):
        current = _message(10, self.participant, f"@{GORK_LID}")

        envelope = await self._envelope(current)

        self.assertIs(envelope["addressed_to_you"], True)
        self.assertIn("@Gork", envelope["message"])
        self.assertNotIn(GORK_LID, envelope["message"])

    async def test_mention_by_gork_phone_number_is_addressed_and_named(self):
        current = _message(10, self.participant, f"@{GORK_PHONE}")

        envelope = await self._envelope(current)

        self.assertIs(envelope["addressed_to_you"], True)
        self.assertIn("@Gork", envelope["message"])
        self.assertNotIn(GORK_PHONE, envelope["message"])

    async def test_mention_follows_gork_whatsapp_display_name(self):
        current = _message(10, self.participant, f"@{GORK_LID}")

        envelope = await self._envelope(current, gork_name="Zé")

        self.assertIs(envelope["addressed_to_you"], True)
        self.assertIn("@Zé", envelope["message"])

    async def test_reply_to_gork_text_without_mention_is_addressed(self):
        gork = SimpleNamespace(id=1, name="Gork")
        quoted = _message(5, gork, "Bom dia, pessoal")
        current = _message(10, self.participant, "concordo", quoted_id=quoted.id)

        envelope = await self._envelope(current, stored=[quoted])

        self.assertIs(envelope["addressed_to_you"], True)

    async def test_reply_to_gork_image_is_not_addressed(self):
        gork = SimpleNamespace(id=1, name="Gork")
        quoted = _message(5, gork, "", media_id=50)
        current = _message(10, self.participant, "deixa mais azul", quoted_id=quoted.id)

        envelope = await self._envelope(
            current, stored=[quoted], media=[SimpleNamespace(id=50, type="image", description=None)],
        )

        self.assertIs(envelope["addressed_to_you"], False)

    async def test_reply_to_gork_video_or_sticker_is_not_addressed(self):
        gork = SimpleNamespace(id=1, name="Gork")
        for media_type in ("video", "sticker", "audio", "document"):
            with self.subTest(media_type=media_type):
                quoted = _message(5, gork, "", media_id=51)
                current = _message(10, self.participant, "kkkkk muito bom", quoted_id=quoted.id)
                envelope = await self._envelope(
                    current, stored=[quoted], media=[SimpleNamespace(id=51, type=media_type, description=None)],
                )
                self.assertIs(envelope["addressed_to_you"], False)

    async def test_ordinary_auto_message_turn_is_not_addressed(self):
        history = [_message(8, self.participant, "olha esse vídeo")]
        current = _message(10, self.participant, "kkkkk")

        envelope = await self._envelope(current, history=history)

        self.assertIs(envelope["addressed_to_you"], False)

    async def test_mention_of_another_participant_is_not_addressed(self):
        current = _message(10, self.participant, f"@{PARTICIPANT_LID} olha isso")

        envelope = await self._envelope(current)

        self.assertIs(envelope["addressed_to_you"], False)
        self.assertIn("@Marcus", envelope["message"])


if __name__ == "__main__":
    unittest.main()
