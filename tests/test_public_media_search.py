import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

import httpx

from external.firecrawl import search_web_images
from external.youtube import search_youtube_videos
from services.mcp_runtime import complete_with_mcp
from services.public_media_search import search_public_media
from services.search_progress import search_progress


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_image_search_returns_real_image_and_page_links(self):
        photo = {"title": "Cidade costeira", "imageUrl": "https://images.example/coast.jpg",
                 "url": "https://example.org/gallery/coast"}
        async_client = httpx.AsyncClient

        def respond(request):
            self.assertEqual(str(request.url), "https://api.firecrawl.dev/v2/search")
            self.assertEqual(request.headers["Authorization"], "Bearer test-key")
            body = json.loads(request.content)
            self.assertEqual((body["query"], body["sources"], body["limit"]), ("cidade costeira", ["images"], 3))
            self.assertTrue(body["safe"])
            return httpx.Response(200, json={"success": True, "data": {"images": [
                photo, photo, {"imageUrl": "file:///tmp/image.png"},
            ]}})

        with patch("external.firecrawl.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
            transport=httpx.MockTransport(respond), **kwargs,
        )):
            results = await search_web_images("cidade costeira", 3, api_key="test-key")

        self.assertEqual(results, [{"title": photo["title"], "image_url": photo["imageUrl"], "source_url": photo["url"]}])

    async def test_image_search_can_run_without_a_key(self):
        async_client = httpx.AsyncClient

        def respond(request):
            self.assertNotIn("Authorization", request.headers)
            return httpx.Response(200, json={"success": True, "data": {"images": []}})

        with patch("external.firecrawl.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
            transport=httpx.MockTransport(respond), **kwargs,
        )):
            self.assertEqual(await search_web_images("cidade costeira", 1), [])

    async def test_youtube_search_uses_flat_metadata_without_downloading(self):
        entry = {"id": "abcdefghijk", "title": "Como ajustar o freio", "channel": "Oficina", "duration": 90}
        with patch("yt_dlp.YoutubeDL") as client:
            downloader = client.return_value.__enter__.return_value
            downloader.extract_info.return_value = {"entries": [entry, entry, {"id": "invalid", "title": "Inválido"}]}
            results = await search_youtube_videos("ajuste de freio de bicicleta", 3)

        downloader.extract_info.assert_called_once_with("ytsearch3:ajuste de freio de bicicleta", download=False)
        self.assertEqual(client.call_args.args[0]["extract_flat"], "in_playlist")
        self.assertEqual(results, [{"title": entry["title"], "url": "https://www.youtube.com/watch?v=abcdefghijk",
                                    "channel": "Oficina", "duration_seconds": 90}])


class PublicMediaToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_web_search_blocks_both_providers(self):
        with (
            patch("services.public_media_search.get_disabled_command_message", return_value="Busca desativada.") as check,
            patch("services.public_media_search.search_web_images") as images,
            patch("services.public_media_search.search_youtube_videos") as youtube,
        ):
            for source in ("images", "youtube"):
                result = await search_public_media(Mock(), {"source": source, "query": "cidade costeira"}, user_id=7)
                self.assertEqual(result["error"], "Busca desativada.")

        self.assertEqual(check.await_args.kwargs["command"], "web_search")
        images.assert_not_awaited()
        youtube.assert_not_awaited()

    async def test_public_searches_share_one_notice_and_feed_results_to_agent(self):
        events = []
        photo = {"image_url": "https://example.org/city.jpg"}
        video = {"url": "https://www.youtube.com/watch?v=abcdefghijk"}

        async def send(message):
            events.append(message)

        async def images(query, _limit, **_kwargs):
            events.append(query)
            return [photo]

        async def youtube(query, _limit):
            events.append(query)
            return [video]

        def call(source, query, progress):
            return {"choices": [{"message": {"tool_calls": [{
                "id": source, "type": "function", "function": {"name": "search_public_media", "arguments": json.dumps({
                    "source": source, "query": query, "progress_message": progress,
                })},
            }]}}]}

        async def complete(request):
            tool_messages = [message for message in request["messages"] if message["role"] == "tool"]
            if not tool_messages:
                self.assertIn("search_public_media", [tool["function"]["name"] for tool in request["tools"]])
                return call("images", "fotos da cidade", "Vou procurar imagens e vídeos dessa cidade.")
            if len(tool_messages) == 1:
                self.assertEqual(json.loads(tool_messages[0]["content"])["results"], [photo])
                return call("youtube", "vídeos da cidade", "Este segundo aviso deve ser ignorado.")
            self.assertEqual(json.loads(tool_messages[1]["content"])["results"], [video])
            return {"choices": [{"message": {"content": json.dumps({"actions": [{
                "action": "message", "content": f"Achei esta foto {photo['image_url']} e este vídeo {video['url']}",
            }]})}}]}

        with (
            search_progress(send),
            patch("services.mcp_runtime.available_bindings", return_value=({}, [])),
            patch("services.public_media_search.get_disabled_command_message", return_value=None),
            patch("services.public_media_search.get_env_var", return_value="test-key"),
            patch("services.public_media_search.search_web_images", side_effect=images),
            patch("services.public_media_search.search_youtube_videos", side_effect=youtube),
        ):
            response = await complete_with_mcp({"messages": []}, Mock(), user_id=7, group_id=None, message_id=8,
                                               completion=complete, record_response=AsyncMock())

        self.assertIn(video["url"], response["choices"][0]["message"]["content"])
        self.assertEqual(events, ["Vou procurar imagens e vídeos dessa cidade.", "fotos da cidade", "vídeos da cidade"])
