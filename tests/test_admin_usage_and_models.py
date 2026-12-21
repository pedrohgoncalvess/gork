from datetime import date, datetime
from decimal import Decimal
import os
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import FastAPI
import httpx

from api.admin.router import get_db, router
from services import openrouter_catalog


class OpenRouterCatalogTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        openrouter_catalog.clear_catalog_cache()

    def tearDown(self):
        openrouter_catalog.clear_catalog_cache()

    async def test_catalog_caches_results_and_filters_by_modality_and_query(self):
        chat_models = [
            {
                "id": "openai/gpt-4o",
                "name": "OpenAI: GPT-4o",
                "architecture": {"output_modalities": ["text"]},
                "context_length": 128000,
                "pricing": {"prompt": "0.0000025", "completion": "0.00001"},
            },
            {
                "id": "anthropic/claude-3.5-sonnet",
                "name": "Anthropic: Claude 3.5 Sonnet",
                "architecture": {"output_modalities": ["text"]},
                "context_length": 200000,
                "pricing": {"prompt": "0.000003", "completion": "0.000015"},
            },
        ]
        video_models = [{"id": "google/veo-2", "name": "Veo 2", "pricing_skus": {"default": "0.5"}}]
        image_models = [{"id": "black-forest-labs/flux", "name": "FLUX"}]

        with (
            patch("services.openrouter_catalog.get_models", new=AsyncMock(return_value=chat_models)) as fetch_chat,
            patch("services.openrouter_catalog.get_video_models", new=AsyncMock(return_value=video_models)),
            patch("services.openrouter_catalog.get_image_models", new=AsyncMock(return_value=image_models)),
        ):
            first = await openrouter_catalog.search_openrouter_models(q="claude", output_modality="text")
            second = await openrouter_catalog.search_openrouter_models(output_modality="video")
            third = await openrouter_catalog.search_openrouter_models(output_modality="image")
            refreshed = await openrouter_catalog.search_openrouter_models(q="gpt", force_refresh=True)

        self.assertEqual(fetch_chat.await_count, 2)
        self.assertEqual([item["openrouter_id"] for item in first["items"]], ["anthropic/claude-3.5-sonnet"])
        self.assertEqual([item["openrouter_id"] for item in second["items"]], ["google/veo-2"])
        self.assertEqual([item["openrouter_id"] for item in third["items"]], ["black-forest-labs/flux"])
        self.assertEqual([item["openrouter_id"] for item in refreshed["items"]], ["openai/gpt-4o"])

    async def test_find_openrouter_model_refreshes_on_cache_miss(self):
        with (
            patch(
                "services.openrouter_catalog.get_models",
                new=AsyncMock(
                    side_effect=[
                        [{"id": "openai/gpt-4o", "name": "GPT-4o", "architecture": {"output_modalities": ["text"]}}],
                        [
                            {"id": "openai/gpt-4o", "name": "GPT-4o", "architecture": {"output_modalities": ["text"]}},
                            {"id": "google/gemini-2.5-pro", "name": "Gemini 2.5 Pro", "architecture": {"output_modalities": ["text"]}},
                        ],
                    ]
                ),
            ) as fetch_chat,
            patch("services.openrouter_catalog.get_video_models", new=AsyncMock(return_value=[])),
            patch("services.openrouter_catalog.get_image_models", new=AsyncMock(return_value=[])),
        ):
            found = await openrouter_catalog.find_openrouter_model("google/gemini-2.5-pro")

        self.assertEqual(fetch_chat.await_count, 2)
        self.assertIsNotNone(found)
        self.assertEqual(found["name"], "Gemini 2.5 Pro")


class AdminUsageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.env = patch.dict(
            os.environ,
            {"ADMIN_PASSWORD": "test-only-password", "ADMIN_SESSION_SECRET": "test-only-secret"},
        )
        self.env.start()
        self.app = FastAPI()
        self.app.include_router(router)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test")

    async def asyncTearDown(self):
        self.app.dependency_overrides.clear()
        await self.client.aclose()
        self.env.stop()

    async def login(self):
        response = await self.client.post("/admin/api/login", json={"password": "test-only-password"})
        self.assertEqual(response.status_code, 200)
        return response.json()["csrf_token"]

    async def test_usage_endpoint_returns_daily_series_and_group_breakdown(self):
        await self.login()
        daily_result = Mock()
        daily_result.all.return_value = [
            SimpleNamespace(day=date(2026, 12, 19), cost=Decimal("0.25"), interactions=3, tokens=1200),
            SimpleNamespace(day=date(2026, 12, 21), cost=Decimal("0.75"), interactions=7, tokens=3800),
        ]
        model_result = Mock()
        model_result.all.return_value = [
            SimpleNamespace(model_id=1, model_name="GPT-4o", openrouter_id="openai/gpt-4o", cost=Decimal("0.70"), interactions=6, tokens=3500),
            SimpleNamespace(model_id=2, model_name="Claude 3.5", openrouter_id="anthropic/claude-3.5-sonnet", cost=Decimal("0.30"), interactions=4, tokens=1500),
        ]
        group_result = Mock()
        group_result.all.return_value = [
            SimpleNamespace(group_id=10, cost=Decimal("0.75"), interactions=7, tokens=3800),
            SimpleNamespace(group_id=None, cost=Decimal("0.25"), interactions=3, tokens=1200),
        ]
        names_result = Mock()
        names_result.all.return_value = [(10, "Equipe de Produto", "120363000001")]
        user_ids_result = Mock()
        user_ids_result.all.return_value = [(20,)]
        users_result = Mock()
        users_result.all.return_value = [(20, "Ana Costa", "5511999999999", "20@lid")]
        agents_result = Mock()
        agents_result.all.return_value = [(1, "conversation-dm"), (2, "conversation-group")]

        db = SimpleNamespace(
            execute=AsyncMock(
                side_effect=[
                    daily_result,
                    model_result,
                    group_result,
                    names_result,
                    user_ids_result,
                    users_result,
                    agents_result,
                ]
            )
        )

        async def override_db():
            yield db

        self.app.dependency_overrides[get_db] = override_db

        class FixedDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 21, 12, 0, 0, tzinfo=tz)

        with (
            patch("api.admin.usage.datetime", FixedDatetime),
            patch(
                "api.admin.usage.get_credits",
                new=AsyncMock(return_value={"total_credits": 25.0, "total_usage": 12.34}),
            ),
        ):
            response = await self.client.get("/admin/api/usage?days=3")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["days"], 3)
        self.assertEqual(payload["start_date"], "2026-12-19")
        self.assertEqual(payload["end_date"], "2026-12-21")
        self.assertEqual(payload["openrouter"], {"total_credits": 25.0, "total_usage": 12.34, "remaining": 12.66})
        self.assertEqual(len(payload["daily"]), 3)
        self.assertEqual(payload["daily"][0], {"date": "2026-12-19", "cost": 0.25, "interactions": 3, "tokens": 1200})
        self.assertEqual(payload["daily"][1], {"date": "2026-12-20", "cost": 0.0, "interactions": 0, "tokens": 0})
        self.assertEqual(payload["daily"][2], {"date": "2026-12-21", "cost": 0.75, "interactions": 7, "tokens": 3800})
        self.assertEqual(payload["summary"]["total_cost"], 1.0)
        self.assertEqual(payload["summary"]["total_interactions"], 10)
        self.assertEqual(payload["summary"]["total_tokens"], 5000)
        self.assertEqual(payload["summary"]["active_groups"], 1)
        self.assertEqual(payload["summary"]["active_models"], 2)
        self.assertEqual(payload["by_model"][0]["openrouter_id"], "openai/gpt-4o")
        self.assertEqual(payload["by_model"][0]["share"], 70.0)
        self.assertEqual(payload["by_group"][0]["group_name"], "Equipe de Produto")
        self.assertEqual(payload["by_group"][0]["share"], 75.0)
        self.assertTrue(payload["by_group"][1]["is_dm"])
        self.assertEqual(payload["by_group"][1]["group_name"], "Conversas privadas (DM)")
        self.assertEqual(payload["by_group"][1]["share"], 25.0)
        self.assertEqual(payload["filters"]["groups"], [{"id": 10, "name": "Equipe de Produto"}])
        self.assertEqual(payload["filters"]["users"], [{"id": 20, "name": "Ana Costa"}])
        self.assertEqual(len(payload["filters"]["agents"]), 2)

    async def test_agents_and_overrides_flag_models_missing_from_openrouter(self):
        await self.login()
        agents_result = Mock()
        agents_result.mappings.return_value = [
            {
                "id": 1,
                "name": "conversation-dm",
                "prompt": "p",
                "model_id": 10,
                "model_managed": True,
                "prompt_managed": False,
                "disable_system_prompt": False,
                "model_name": "Active Model",
                "openrouter_id": "openai/gpt-4o",
            },
            {
                "id": 2,
                "name": "conversation-group",
                "prompt": "p",
                "model_id": 11,
                "model_managed": True,
                "prompt_managed": False,
                "disable_system_prompt": False,
                "model_name": "Removed Model",
                "openrouter_id": "legacy/removed-model",
            },
        ]
        overrides_result = Mock()
        overrides_result.mappings.return_value = [
            {
                "id": 5,
                "agent_id": 1,
                "model_id": 11,
                "user_id": 3,
                "group_id": None,
                "agent_name": "conversation-dm",
                "model_name": "Removed Model",
                "openrouter_id": "legacy/removed-model",
                "user_name": "Ana",
                "group_name": None,
            }
        ]
        db = SimpleNamespace(execute=AsyncMock(side_effect=[agents_result, overrides_result, agents_result]))

        async def override_db():
            yield db

        self.app.dependency_overrides[get_db] = override_db

        with patch(
            "api.admin.router.get_available_openrouter_ids",
            new=AsyncMock(return_value={"openai/gpt-4o"}),
        ):
            agents_resp = await self.client.get("/admin/api/agents")
            overrides_resp = await self.client.get("/admin/api/overrides")

        self.assertEqual(agents_resp.status_code, 200)
        agents_data = agents_resp.json()
        self.assertIs(agents_data[0]["model_available"], True)
        self.assertIs(agents_data[1]["model_available"], False)

        self.assertEqual(overrides_resp.status_code, 200)
        self.assertIs(overrides_resp.json()[0]["model_available"], False)

        # When OpenRouter is unreachable, model_available is None (no false alerts).
        with patch(
            "api.admin.router.get_available_openrouter_ids",
            new=AsyncMock(return_value=None),
        ):
            fallback_resp = await self.client.get("/admin/api/agents")
        self.assertEqual(fallback_resp.status_code, 200)
        self.assertIsNone(fallback_resp.json()[0]["model_available"])
        self.assertIsNone(fallback_resp.json()[1]["model_available"])


if __name__ == "__main__":
    unittest.main()
