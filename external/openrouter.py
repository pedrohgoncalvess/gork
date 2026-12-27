import asyncio
import json
from dataclasses import dataclass
from datetime import datetime
from email.message import Message

import httpx

from log import openrouter_logger
from utils import get_env_var


OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1"


class OpenRouterVideoError(RuntimeError):
    def __init__(
        self,
        status_code: int,
        message: str,
        provider_code: str | None = None,
    ):
        self.status_code = status_code
        self.provider_code = provider_code
        self.provider_message = message
        super().__init__(
            f"OpenRouter video request failed with HTTP {status_code}"
            + (f" ({provider_code})" if provider_code else "")
            + f": {message}"
        )


def _parse_video_error(error: object, fallback: str) -> tuple[str | None, str]:
    if isinstance(error, dict):
        code = error.get("code")
        message = str(error.get("message") or fallback)
    elif error:
        code = None
        message = str(error)
    else:
        code = None
        message = fallback

    # Providers sometimes serialize their own JSON error inside OpenRouter's
    # message, prefixed by e.g. "HTTP 400: ". Recover its stable error code.
    nested_start = message.find("{")
    if nested_start >= 0:
        try:
            nested_payload = json.loads(message[nested_start:])
            nested_error = nested_payload.get("error")
            if isinstance(nested_error, dict):
                code = nested_error.get("code") or code
                message = str(nested_error.get("message") or message)
        except ValueError:
            pass

    return str(code) if code is not None else None, message[:2000]


def _video_error_details(response: httpx.Response) -> tuple[str | None, str]:
    try:
        payload = response.json()
    except ValueError:
        return None, response.text[:2000]

    error = payload.get("error") if isinstance(payload, dict) else None
    return _parse_video_error(error, response.text[:2000])


def _video_payload_for_log(payload: dict) -> dict:
    sanitized = _payload_for_log(payload)
    prompt = payload.get("prompt")
    if isinstance(prompt, str):
        sanitized["prompt_characters"] = len(prompt)
    return sanitized


async def get_models() -> list[dict]:
    """Return the complete OpenRouter catalog, including non-text models."""
    headers = {"Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}"}
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{OPENROUTER_ENDPOINT}/models",
            params={"output_modalities": "all"},
            headers=headers,
        )
        response.raise_for_status()
        payload = response.json()
        return payload.get("data", [])


async def get_credits() -> dict:
    """Return account-level credit totals and usage from OpenRouter."""
    headers = {"Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}"}
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            f"{OPENROUTER_ENDPOINT}/credits",
            headers=headers,
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data")
        return data if isinstance(data, dict) else {}


async def get_video_models() -> list[dict]:
    headers = {"Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}"}
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{OPENROUTER_ENDPOINT}/videos/models",
            headers=headers,
        )
        response.raise_for_status()
        return response.json().get("data", [])


async def get_image_models() -> list[dict]:
    headers = {"Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}"}
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{OPENROUTER_ENDPOINT}/images/models",
            headers=headers,
        )
        response.raise_for_status()
        return response.json().get("data", [])


async def submit_video(payload: dict) -> dict:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}",
    }
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            f"{OPENROUTER_ENDPOINT}/videos",
            json=payload,
            headers=headers,
        )
        if response.status_code >= 400:
            provider_code, provider_message = _video_error_details(response)
            await openrouter_logger.error(
                "OpenRouter",
                f"VideoHTTPError_{response.status_code}",
                f"Provider code: {provider_code or 'unknown'}. "
                f"Metadata: {_video_payload_for_log(payload)}",
            )
            raise OpenRouterVideoError(
                response.status_code,
                provider_message,
                provider_code,
            )
        response.raise_for_status()
        return response.json()


async def wait_for_video(
    job: dict,
    poll_interval: int = 30,
    max_attempts: int = 20,
) -> dict:
    headers = {"Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}"}
    current = job
    async with httpx.AsyncClient(timeout=120) as client:
        for _ in range(max_attempts):
            status = str(current.get("status", "")).lower()
            if status == "completed":
                return current
            if status in {"failed", "cancelled", "expired"}:
                provider_code, provider_message = _parse_video_error(
                    current.get("error"),
                    f"Video job ended as {status}",
                )
                job_id = current.get("id") or job.get("id")
                await openrouter_logger.error(
                    "OpenRouter",
                    f"VideoJob_{status}",
                    f"Job: {job_id}. Provider code: {provider_code or 'unknown'}. "
                    f"Detail: {provider_message}",
                )
                raise OpenRouterVideoError(0, provider_message, provider_code)

            await asyncio.sleep(poll_interval)
            polling_url = current.get("polling_url")
            if not polling_url:
                job_id = current.get("id")
                polling_url = f"{OPENROUTER_ENDPOINT}/videos/{job_id}"
            elif str(polling_url).startswith("/"):
                polling_url = f"https://openrouter.ai{polling_url}"

            response = await client.get(polling_url, headers=headers)
            response.raise_for_status()
            current = response.json()

    raise TimeoutError("Video generation did not finish within 10 minutes")


async def download_video(job_id: str) -> bytes:
    headers = {"Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}"}
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.get(
            f"{OPENROUTER_ENDPOINT}/videos/{job_id}/content",
            params={"index": 0},
            headers=headers,
        )
        response.raise_for_status()
        return response.content


def _payload_for_log(payload: dict) -> dict:
    """Allow only operational metadata; never retain request content."""
    metadata = {"model": payload.get("model")}
    messages = payload.get("messages")
    if isinstance(messages, list):
        metadata["message_count"] = len(messages)
    references = payload.get("input_references")
    if isinstance(references, list):
        metadata["image_count"] = len(references)
    return metadata


@dataclass(frozen=True)
class SpeechAudio:
    data: bytes
    sample_rate: int = 24000
    channels: int = 1


async def generate_speech_audio(payload: dict) -> SpeechAudio:
    """Preserve PCM stream metadata; HeyGen may return 44.1 kHz rather than 24 kHz."""
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}",
    }
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            f"{OPENROUTER_ENDPOINT}/audio/speech", json=payload, headers=headers,
        )
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").split(";", 1)[0].strip()
        expected_type = {"mp3": "audio/mpeg", "pcm": "audio/pcm"}.get(payload.get("response_format"))
        if not expected_type or content_type != expected_type or not response.content:
            raise RuntimeError("OpenRouter returned no valid speech audio.")
        content_header = Message()
        content_header["content-type"] = response.headers.get("content-type", "")
        sample_rate = int(content_header.get_param("rate") or 24000)
        channels = int(content_header.get_param("channels") or 1)
        if not 8000 <= sample_rate <= 192000 or channels not in (1, 2):
            raise RuntimeError("OpenRouter returned invalid PCM stream metadata.")
        return SpeechAudio(response.content, sample_rate=sample_rate, channels=channels)


async def generate_speech(payload: dict) -> bytes:
    """Call the speech endpoint, returning audio bytes for existing adapters."""
    return (await generate_speech_audio(payload)).data


async def completions(payload: dict, is_online: bool = False) -> dict:
    start = datetime.now()
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}",
    }

    if is_online:
        tools = payload.get("tools", [])
        if not any(t.get("type") == "openrouter:web_search" for t in tools if isinstance(t, dict)):
            payload = {**payload, "tools": tools + [{"type": "openrouter:web_search"}]}

    log_payload = _payload_for_log(payload)

    async with httpx.AsyncClient(timeout=120) as client:
        try:
            response = await client.post(f"{OPENROUTER_ENDPOINT}/chat/completions", json=payload, headers=headers)
            if response.status_code >= 400:
                minutes = (datetime.now() - start).total_seconds() / 60
                await openrouter_logger.error(
                    "OpenRouter",
                    f"HTTPError_{response.status_code}",
                    f"Model: {payload.get('model')} - Time took: {minutes:.2f}. Status: {response.status_code}. Metadata: {log_payload}"
                )
            response.raise_for_status()
            return response.json()
        except Exception as error:
            minutes = (datetime.now() - start).total_seconds() / 60
            await openrouter_logger.error(
                "OpenRouter",
                "ConversationError",
                f"Model: {payload.get('model')} - Time took: {minutes:.2f}. Error: {type(error).__name__}"
            )
            raise


async def generate_images(payload: dict) -> dict:
    start = datetime.now()
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}",
    }
    log_payload = _payload_for_log(payload)

    async with httpx.AsyncClient(timeout=120) as client:
        try:
            response = await client.post(
                f"{OPENROUTER_ENDPOINT}/images",
                json=payload,
                headers=headers,
            )
            minutes = (datetime.now() - start).total_seconds() / 60
            if response.status_code >= 400:
                await openrouter_logger.error(
                    "OpenRouter",
                    f"ImageHTTPError_{response.status_code}",
                    f"Model: {payload.get('model')} - Time took: {minutes:.2f}. "
                    f"Status: {response.status_code}. "
                    f"Metadata: {log_payload}",
                )
            response.raise_for_status()
            return response.json()
        except Exception as error:
            minutes = (datetime.now() - start).total_seconds() / 60
            await openrouter_logger.error(
                "OpenRouter",
                "ImageGenerationError",
                f"Model: {payload.get('model')} - Time took: {minutes:.2f}. "
                f"Error: {type(error).__name__}",
            )
            raise


async def embeddings(text: str | list[str], model: str) -> dict:
    start = datetime.now()
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {get_env_var('OPENROUTER_KEY')}",
    }

    payload = {
      "model": model,
      "input": text,
      "encodingFormat": "float"
    }

    async with httpx.AsyncClient(timeout=120) as client:
        try:
            response = await client.post(f"{OPENROUTER_ENDPOINT}/embeddings", json=payload, headers=headers)
            response.raise_for_status()
            return response.json()
        except Exception as error:
            minutes = (datetime.now() - start).total_seconds() / 60
            await openrouter_logger.error(
                "OpenRouter",
                "EmbeddingError",
                f"Model: {payload.get('model')} - Time took: {minutes:.2f}. Error: {type(error).__name__}"
            )
            raise
