import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from api.routes.webhook.waha.handles.chat import handle_conversation_agent
from services.mcp_runtime import complete_with_mcp
from services.search_progress import before_search, search_progress


def _response(*actions):
    return json.dumps({"reasoning": "Use the available results.", "queries": [], "actions": actions})


def _media_call(call_id, query, **parameters):
    return {"choices": [{"message": {"tool_calls": [{
        "id": call_id, "type": "function", "function": {
            "name": "search_media", "arguments": json.dumps({"query": query, "mode": "text", **parameters}),
        },
    }]}}]}


class SearchProgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_notice_precedes_lookup_and_is_shared_by_tool_retries(self):
        events = []
        responses = iter([
            _media_call("missing", "figurinha do jogador"),
            _media_call("first", "figurinha do jogador", progress_message="Vou conferir as figurinhas que tenho."),
            _media_call("repeated", "figurinha do jogador", progress_message="Este aviso também não deve repetir."),
            _media_call("second", "velho ainda joga", progress_message="Mais um aviso que não deve chegar."),
            {"choices": [{"message": {"content": _response({"action": "message", "content": "Não encontrei essa versão."})}}]},
        ])
        rows = Mock()
        rows.scalars.return_value = []
        rows.all.return_value = []

        async def execute(_statement):
            events.append("consulta")
            return rows

        async def send(message):
            events.append(message)

        async def complete(request):
            result = next(responses)
            calls = result["choices"][0]["message"].get("tool_calls", [])
            if calls and calls[0]["id"] == "first":
                self.assertIn("progress_message", json.loads(request["messages"][-1]["content"])["error"])
            return result

        db = SimpleNamespace(execute=AsyncMock(side_effect=execute))
        with patch("services.mcp_runtime.available_bindings", return_value=({}, [])), search_progress(send):
            await complete_with_mcp({"messages": []}, db, user_id=3, group_id=None, message_id=8,
                                    completion=complete, record_response=AsyncMock())

        self.assertEqual(events, ["Vou conferir as figurinhas que tenho."] + ["consulta"] * 4)

    async def test_web_chain_can_send_a_message_then_search_and_use_both_results(self):
        events = []

        async def send(_chat, content, *_args, **_kwargs):
            events.append(content)

        async def web_search(_db, _user, query, _group):
            events.append(f"pesquisa {query}")
            return f"resultado {query}"

        async def agent(**kwargs):
            context = kwargs.get("additional_context", "")
            if "resultado segunda" in context:
                self.assertIn("resultado primeira", context)
                return _response({"action": "message", "content": "Combinei os dados das duas fontes."})
            if "resultado primeira" in context:
                return _response({"action": "web_search", "parameters": {
                    "query": "segunda", "progress_message": "Vou conferir outra fonte.",
                }})
            return _response({"action": "message", "content": "Esse evento tem duas datas possíveis."},
                             {"action": "web_search", "parameters": {
                                 "query": "primeira", "progress_message": "Vou verificar o calendário oficial.",
                             }})

        await self._turn(agent, send, web_search)

        self.assertEqual(events, ["Esse evento tem duas datas possíveis.", "Vou verificar o calendário oficial.",
                                 "pesquisa primeira", "pesquisa segunda", "Combinei os dados das duas fontes."])

    async def test_a_media_notice_also_covers_a_web_search_in_the_same_request(self):
        sent = AsyncMock()

        async def agent(**kwargs):
            if kwargs.get("additional_context"):
                return _response({"action": "message", "content": "Eis o que encontrei."})
            await before_search("Vou procurar a imagem primeiro.")
            return _response({"action": "web_search", "parameters": {"query": "origem da imagem"}})

        web_search = AsyncMock(return_value="resultado")
        await self._turn(agent, sent, web_search)
        await self._turn(agent, sent, web_search)

        self.assertEqual([call.args[1] for call in sent.await_args_list], [
            "Vou procurar a imagem primeiro.", "Eis o que encontrei.",
            "Vou procurar a imagem primeiro.", "Eis o que encontrei.",
        ])
        self.assertEqual(web_search.await_count, 2)

    async def test_candidate_web_search_without_a_notice_is_replanned_before_execution(self):
        send = AsyncMock()
        search = AsyncMock(side_effect=RuntimeError("provider unavailable"))

        async def agent(**kwargs):
            context = kwargs.get("additional_context", "")
            if "The search failed" in context:
                self.assertNotIn("Web search has not started", context)
                return _response({"action": "message", "content": "A pesquisa falhou agora."})
            parameters = {"query": "calendário"}
            if "Web search has not started" in context:
                parameters["progress_message"] = "Vou conferir as datas."
            return _response({"action": "web_search", "parameters": parameters})

        with patch("api.routes.webhook.waha.handles.chat.logger.warning"):
            await self._turn(agent, send, search)

        search.assert_awaited_once()
        self.assertEqual([call.args[1] for call in send.await_args_list], [
            "Vou conferir as datas.", "A pesquisa falhou agora.",
        ])

    async def _turn(self, agent, send, web_search):
        module = "api.routes.webhook.waha.handles.chat"
        message = SimpleNamespace(id=8, message_id="request", group_id=None)
        with (
            patch(f"{module}.conversation_agent", side_effect=agent),
            patch(f"{module}.send_message", side_effect=send),
            patch(f"{module}._run_web_search", side_effect=web_search),
            patch(f"{module}._persist_sent_text_response", return_value=None),
            patch(f"{module}.get_disabled_command_message", return_value=None),
        ):
            await handle_conversation_agent("chat", SimpleNamespace(id=3), message, Mock(), Mock(), {})
