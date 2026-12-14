import base64
import json
from typing import Optional

from agents.transcriber.parser import audio_format, parse_transcription
from services.agent_settings import apply_prompt_setting, prompt_disabled
from database import PgConnection
from database.models.manager import Command, Interaction
from database.operations.manager import AgentRepository, CommandRepository, InteractionRepository, ModelConversationRepository
from external import completions
from external.waha import download_media

async def transcribe_audio(webhook_data: dict, user_id: int, group_id: Optional[int], command: bool = False) -> str:
    async with PgConnection() as db:
        event_data = webhook_data["data"]
        context_info = event_data.get("contextInfo", {}) if event_data.get("contextInfo") is not None else {}

        audio_message = event_data.get("message", {}).get("audioMessage")
        if audio_message:
            message_id = event_data["key"]["id"]
        else:
            message_id = context_info.get("stanzaId")
            if not message_id:
                message_id = (
                    event_data.get("message", {})
                    .get("ephemeralMessage", {})
                    .get("message", {})
                    .get("extendedTextMessage", {})
                    .get("contextInfo", {})
                    .get("stanzaId")
                )
        if not message_id:
            return ""
        base64_audio, filename = await download_media(message_id)
        if not base64_audio:
            return ""
        return await transcribe_audio_data(
            db, user_id, group_id, message_id, base64_audio, filename, command=command,
        )


async def transcribe_audio_data(db, user_id, group_id, message_id, base64_audio, filename, *, command=False):
    agent_repo = AgentRepository(db)
    model_conversation_repo = ModelConversationRepository(db)

    transcriber_agent = await agent_repo.find_by_name("transcriber")
    if not transcriber_agent:
        return ""

    audio_model = await model_conversation_repo.resolve_agent_model(
        transcriber_agent,
        user_id=user_id,
        group_id=group_id,
    )
    if not audio_model:
        return ""

    audio_bytes = base64.b64decode(base64_audio, validate=True)
    format_name = audio_format(audio_bytes, filename)

    payload = {
        "model": audio_model.openrouter_id,
        "messages": [
            {
                "role": "user",
                "content": [
                    *([] if prompt_disabled(transcriber_agent) else [{"type": "text", "text": transcriber_agent.prompt}]),
                    {
                        "type": "input_audio",
                        "input_audio": {
                            "data": base64_audio,
                            "format": format_name
                        }
                    }
                ]
            }
        ]
    }

    if transcriber_agent.response_format:
        try:
            payload["response_format"] = json.loads(transcriber_agent.response_format)
        except Exception:
            pass

    apply_prompt_setting(payload, transcriber_agent)
    req = await completions(payload)
    resp = req["choices"][0]["message"].get("content") or ""
    resp = parse_transcription(resp, bool(transcriber_agent.response_format))

    if command:
        command_repo = CommandRepository(Command, db)
        new_command = await command_repo.create_command(
            "transcribe",
            user_id,
            group_id=group_id,
        )
    else:
        new_command = None

    usage = req.get("usage") or {}
    interaction_repo = InteractionRepository(Interaction, db)
    _ = await interaction_repo.create_interaction(
        model_id=audio_model.id,
        user_id=user_id,
        agent_id=transcriber_agent.id,
        command_id=new_command.id if new_command else None,
        user_prompt=f"Transcribe audio: {message_id}",
        response=resp,
        group_id=group_id,
        input_tokens=usage.get("prompt_tokens", 0),
        output_tokens=usage.get("completion_tokens", 0)
    )

    return resp
