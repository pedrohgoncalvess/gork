import asyncio
import base64
from io import BytesIO
import json
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import httpx
from PIL import Image

from agents.describe_image.public_match import match_public_images
from api.routes.webhook.waha.handles.chat import _dispatch_gork_response
from external.public_image import PublicImageUnavailable, download_public_image
from services.mcp_runtime import validate_media_actions
from services.public_image_delivery import public_image_turn
from services.public_media_search import search_public_media


class DownloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_image_uses_checked_address_and_original_tls_hostname(self):
        content = BytesIO()
        Image.new("RGB", (24, 16), "red").save(content, "PNG")
        client = httpx.AsyncClient

        def respond(request):
            self.assertEqual(request.url.host, "93.184.216.34")
            self.assertEqual(request.headers["host"], "photos.example")
            self.assertEqual(request.extensions["sni_hostname"], "photos.example")
            return httpx.Response(200, stream=httpx.ByteStream(content.getvalue()))

        with (
            patch("external.public_image._public_address", return_value="93.184.216.34"),
            patch("external.public_image.httpx.AsyncClient", side_effect=lambda **kwargs: client(
                transport=httpx.MockTransport(respond), **kwargs,
            )),
        ):
            converted = await download_public_image("https://photos.example/picture.png")
        with Image.open(BytesIO(converted)) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (24, 16)))

    async def test_redirect_to_private_address_never_opens_private_connection(self):
        client = httpx.AsyncClient
        requested = []

        async def dns(host, port, **_):
            address = "127.0.0.1" if host == "127.0.0.1" else "93.184.216.34"
            return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, port))]

        def respond(request):
            requested.append(request.url.host)
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/private"})

        with (
            patch.object(asyncio.get_running_loop(), "getaddrinfo", side_effect=dns),
            patch("external.public_image.httpx.AsyncClient", side_effect=lambda **kwargs: client(
                transport=httpx.MockTransport(respond), **kwargs,
            )),
        ):
            with self.assertRaises(PublicImageUnavailable):
                await download_public_image("https://photos.example/picture.jpg")

        self.assertEqual(requested, ["93.184.216.34"])


class PublicImageSelectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_visual_model_checks_candidate_pixels_and_returns_only_valid_indices(self):
        module = "agents.describe_image.public_match"
        details = 'O ator na cena de escritório com a frase "No God Please No".'
        reply = {"choices": [{"message": {"content": '```\n{"matches":[{"index":2,"reason":"Cena e frase confirmadas"},{"index":100,"reason":"Inválido"}]}\n```'}}]}
        with (
            patch(f"{module}.AgentRepository") as agents,
            patch(f"{module}.ModelConversationRepository") as models,
            patch(f"{module}.InteractionRepository") as interactions,
            patch(f"{module}.completions", return_value=reply) as complete,
        ):
            agents.return_value.find_by_name = AsyncMock(return_value=SimpleNamespace(id=2))
            models.return_value.resolve_agent_model = AsyncMock(return_value=SimpleNamespace(id=3, openrouter_id="vision"))
            interactions.return_value.create_interaction = AsyncMock()
            matches = await match_public_images(Mock(), 7, None, details, [({}, b"first"), ({}, b"second")])

        self.assertEqual(matches, {1: "Cena e frase confirmadas"})
        content = complete.await_args.args[0]["messages"][-1]["content"]
        self.assertIn(details, content[0]["text"])
        self.assertEqual([part["image_url"]["url"] for part in content if part["type"] == "image_url"], [
            "data:image/jpeg;base64,Zmlyc3Q=", "data:image/jpeg;base64,c2Vjb25k",
        ])

    async def test_only_visually_confirmed_scene_can_be_sent_as_an_attachment(self):
        module = "services.public_media_search"
        results = [
            {"title": "Mesmo ator em outra cena", "image_url": "https://example.org/wrong.jpg"},
            {"title": "Ator na cena pedida", "image_url": "https://example.org/match.jpg",
             "source_url": "https://example.org/scenes/match"},
        ]
        details = 'Cena no escritório com a frase "No God Please No".'
        with (
            public_image_turn(),
            patch(f"{module}.get_disabled_command_message", return_value=None),
            patch(f"{module}.search_web_images", return_value=results) as search,
            patch(f"{module}.download_public_image", side_effect=[b"wrong-jpeg", b"matching-jpeg"]),
            patch(f"{module}.match_public_images", return_value={1: "A cena e a frase conferem."}) as match,
            patch("services.public_image_delivery.download_public_image") as redundant_download,
            patch("services.public_image_delivery.send_image", new=AsyncMock()) as send,
            patch("api.routes.webhook.waha.handles.chat.get_disabled_command_message", return_value=None),
        ):
            found = await search_public_media(Mock(), {
                "source": "images", "query": 'Steve Carell "No God Please No" The Office',
                "visual_details": details, "limit": 1,
            }, user_id=7)
            self.assertEqual(found["visual_check"], "completed")
            self.assertEqual(search.await_args.args[1], 5)
            self.assertEqual(match.await_args.args[3], details)
            self.assertEqual([item["image_url"] for item in found["results"]], [results[1]["image_url"]])

            image_id = found["results"][0]["image_id"]
            output = json.dumps({"actions": [{"action": "send_public_image", "parameters": {"image_id": image_id}}]})
            await _dispatch_gork_response(
                output, "chat", "request", SimpleNamespace(id=7), Mock(),
                SimpleNamespace(message_id="request"), Mock(), {}, None,
            )
            redundant_download.assert_not_awaited()
            send.assert_awaited_once_with("chat", base64.b64encode(b"matching-jpeg").decode("ascii"),
                                          filename="imagem.jpg", caption=results[1]["source_url"])

        response = {"choices": [{"message": {"content": output}}]}
        self.assertIsNone(await validate_media_actions(response, (), ()))

    async def test_specific_request_does_not_return_unconfirmed_candidates(self):
        module = "services.public_media_search"
        with (
            public_image_turn(),
            patch(f"{module}.get_disabled_command_message", return_value=None),
            patch(f"{module}.search_web_images", return_value=[{"image_url": "https://example.org/wrong.jpg"}]),
            patch(f"{module}.download_public_image", return_value=b"jpeg"),
            patch(f"{module}.match_public_images", return_value={}),
        ):
            result = await search_public_media(Mock(), {
                "source": "images", "query": "cena na chuva", "visual_details": "Na chuva e com um guarda-chuva vermelho",
            }, user_id=7)
        self.assertEqual(result, {"source": "images", "results": [], "visual_check": "completed"})
