from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from datetime import datetime
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from dotenv import dotenv_values
from pydantic import ValidationError
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token
from app.core.config import Settings
from app.database.base import Base
from app.main import app
from app.main import settings as app_settings
from app.mcp_server import auth as mcp_auth
from app.mcp_server import server as mcp_server
from app.models.commerce import Order, Restaurant
from app.models.identity import User
from app.schemas.auth import ProfileInput
from app.services.auth import create_evaluation_user
from app.services.agent import GenieAgent, new_conversation
from scripts.import_dataset import import_dataset
from scripts.validate_dataset import DATA_DIR


def test_r007_rest_mcp_menu_options_and_authoritative_cart_price(mcp_context, monkeypatch):
    from app.database.session import get_db
    from app.schemas.restaurant import RestaurantMenu
    from app.mcp_server.server import GetMenuResult

    factory, _ = mcp_context
    monkeypatch.setattr("app.services.restaurants.kolkata_now", lambda: datetime(2026, 12, 26, 12))

    def session():
        with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    _, token = create_eval_token(factory)

    async def run():
        async with app.router.lifespan_context(app), mcp_client(token) as client:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url=app_settings.mcp_internal_base_url) as http:
                rest = (await http.get("/api/restaurants/R007/menu")).raise_for_status().json()
            result = await client.call_tool("get_menu", {"restaurant_id": "R007"})
            assert not result.isError and result.structuredContent == rest
            rows = rest["dishes"]
            assert len(rows) == len({d["id"] for d in rows}) == 25
            assert all(d["restaurant_id"] == "R007" for d in rows)
            assert [(d["id"], d["price"], d["prep_minutes"]) for d in rows[:5]] == [
                ("D0151", 148, 12), ("D0152", 148, 15), ("D0153", 148, 12),
                ("D0154", 223, 18), ("D0155", 148, 25),
            ]
            assert rows[0]["allergens"] == ["dairy", "tree_nut"]
            assert rows[0]["jain_friendly"] and rows[0]["veg_type"] == "veg"
            for schema in (RestaurantMenu, GetMenuResult):
                data = dict(rest, dishes=rows + [rows[0]])
                assert schema.model_validate(data).model_dump() == rest
                with pytest.raises(ValueError, match="Conflicting"):
                    schema.model_validate(dict(rest, dishes=rows + [dict(rows[0], price=1)]))
            for dish in rows[:5]:
                cart = await client.call_tool("add_to_cart", {"dish_id": dish["id"]})
                assert not cart.isError
                item = next(i for i in cart.structuredContent["items"] if i["dish_id"] == dish["id"])
                assert item["unit_price"] == dish["price"] and item["quantity"] == 1

    asyncio.run(run())


def test_mcp_menu_selection_rechecks_closing_time(mcp_context, monkeypatch):
    factory, _ = mcp_context
    _, token = create_eval_token(factory, diet="nonveg")
    now = datetime(2026, 12, 26, 1, 59)
    monkeypatch.setattr("app.services.restaurants.kolkata_now", lambda: now)

    async def run():
        nonlocal now
        async with app.router.lifespan_context(app), mcp_client(token) as client:
            async def check_catalog(available):
                search = await client.call_tool("search_restaurants", {"is_open": True})
                assert any(r["id"] == "R010" for r in search.structuredContent["restaurants"]) is available
                menu = await client.call_tool("get_menu", {"restaurant_id": "R010"})
                assert menu.structuredContent["restaurant"]["is_open"] is available
                dish = menu.structuredContent["dishes"][0]
                assert dish["restaurant_id"] == "R010"
                return dish["id"]

            selected = await check_catalog(True)
            now = now.replace(hour=2, minute=0)
            rejected = await client.call_tool("add_to_cart", {"dish_id": selected})
            assert rejected.isError and "restaurant_closed" in rejected.content[0].text
            assert (await client.call_tool("view_cart", {})).structuredContent["items"] == []
            await check_catalog(False)
            now = now.replace(hour=18)
            added = await client.call_tool("add_to_cart", {"dish_id": selected})
            assert not added.isError and added.structuredContent["restaurant_id"] == "R010"
            assert added.structuredContent["items"][0]["dish_id"] == selected

    asyncio.run(run())


def test_real_mcp_client_streamable_http_auth_tools_and_commerce(mcp_context) -> None:
    factory, _ = mcp_context
    owner_id, owner_token = create_eval_token(factory)
    stranger_id, stranger_token = create_eval_token(factory)
    _, high_value_token = create_eval_token(factory)
    expired_token = create_access_token(owner_id, is_evaluation_user=True, now=1)

    async def run() -> None:
        async with app.router.lifespan_context(app):
            assert await unauthenticated_status() == 401
            assert await unauthenticated_status({"Authorization": "Bearer invalid"}) == 401
            assert await unauthenticated_status({"Authorization": f"Bearer {expired_token}"}) == 401

            async with mcp_client(owner_token) as owner, mcp_client(stranger_token) as stranger:
                tools = await owner.list_tools()
                by_name = {tool.name: tool for tool in tools.tools}
                assert set(by_name) == {
                    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
                    "preview_order", "place_order", "track_order", "cancel_order",
                }
                expected_inputs = {
                    "search_restaurants": {"city", "cuisine", "vegetarian", "jain_friendly", "min_rating", "min_price_band", "max_price_band", "min_price", "max_price", "is_open", "max_eta_minutes", "delivery_latitude", "delivery_longitude"},
                    "get_menu": {"restaurant_id", "delivery_latitude", "delivery_longitude"},
                    "add_to_cart": {"dish_id", "quantity", "mode"},
                    "view_cart": set(),
                    "preview_order": {"high_value_acknowledgement_id"},
                    "place_order": {"confirmation_id"},
                    "track_order": {"order_id"},
                    "cancel_order": {"order_id"},
                }
                for name, expected in expected_inputs.items():
                    tool = by_name[name]
                    assert set(tool.inputSchema.get("properties", {})) == expected
                    assert "user_id" not in tool.inputSchema.get("properties", {})
                    assert tool.outputSchema is not None
                    assert tool.description
                assert by_name["add_to_cart"].inputSchema["properties"]["quantity"]["minimum"] == 1
                assert by_name["place_order"].inputSchema["required"] == ["confirmation_id"]
                assert by_name["get_menu"].inputSchema["required"] == ["restaurant_id"]

                # Tool discovery and data reads use the real SDK client and Streamable HTTP transport.
                search = await owner.call_tool("search_restaurants", {"city": "Bengaluru", "cuisine": "South Indian"})
                assert not search.isError
                assert any(row["id"] == "R001" for row in search.structuredContent["restaurants"])
                menu = await owner.call_tool("get_menu", {"restaurant_id": "R001"})
                assert not menu.isError and len(menu.structuredContent["dishes"]) == 25

                assert (await stranger.call_tool("view_cart", {})).structuredContent["items"] == []
                invalid = await owner.call_tool("place_order", {"confirmation_id": "forged-confirmation-id"})
                assert invalid.isError
                added = await owner.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 2})
                assert not added.isError and added.structuredContent["total"] == 686
                viewed = await owner.call_tool("view_cart", {})
                assert not viewed.isError and viewed.structuredContent["items"][0]["quantity"] == 2
                set_quantity = await owner.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 3, "mode": "set"})
                assert not set_quantity.isError and set_quantity.structuredContent["items"][0]["quantity"] == 3
                removed = await owner.call_tool("add_to_cart", {"dish_id": "D0001", "mode": "remove"})
                assert not removed.isError and removed.structuredContent["items"] == []
                added = await owner.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 2})
                assert not added.isError and added.structuredContent["items"][0]["quantity"] == 2
                preview = await owner.call_tool("preview_order", {})
                confirmation_id = preview.structuredContent["confirmation_id"]
                assert not preview.isError and confirmation_id
                cross_user_place = await stranger.call_tool("place_order", {"confirmation_id": confirmation_id})
                assert cross_user_place.isError
                placed = await owner.call_tool("place_order", {"confirmation_id": confirmation_id})
                assert not placed.isError and placed.structuredContent["status"] == "PLACED"
                order_id = placed.structuredContent["id"]
                tracked = await owner.call_tool("track_order", {"order_id": order_id})
                assert not tracked.isError and tracked.structuredContent["status"] == "PLACED"
                cross_user_track = await stranger.call_tool("track_order", {"order_id": order_id})
                assert cross_user_track.isError
                reused = await owner.call_tool("place_order", {"confirmation_id": confirmation_id})
                assert reused.isError
                cancelled = await owner.call_tool("cancel_order", {"order_id": order_id})
                assert not cancelled.isError and cancelled.structuredContent["status"] == "CANCELLED"

            # The eight-tool interface supports high-value acknowledgement through a second preview call.
            async with mcp_client(high_value_token) as high_value:
                await high_value.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 6})
                warning = await high_value.call_tool("preview_order", {})
                data = warning.structuredContent
                assert data["high_value_acknowledgement_required"] is True
                assert data["confirmation_id"] is None
                acknowledged = await high_value.call_tool(
                    "preview_order", {"high_value_acknowledgement_id": data["acknowledgement_id"]}
                )
                assert not acknowledged.isError
                final_confirmation = acknowledged.structuredContent["confirmation_id"]
                assert final_confirmation
                order = await high_value.call_tool("place_order", {"confirmation_id": final_confirmation})
                assert not order.isError

    asyncio.run(run())


def test_agent_uses_real_mcp_and_blocks_same_turn_order_placement(mcp_context, monkeypatch) -> None:
    from fastapi.testclient import TestClient
    from app.api.dependencies import get_db
    from app.services.agent import GenieAgent
    from app.services.gemini import GeminiClient

    factory, _ = mcp_context
    owner_id, token = create_eval_token(factory)

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    calls = {"count": 0}

    async def fake_generate(self, contents, tools, system_instruction):
        calls["count"] += 1
        if calls["count"] == 1:
            return {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": "search_restaurants", "args": {"city": "Bengaluru", "vegetarian": True}}}]}}]}
        if calls["count"] == 2:
            return {"candidates": [{"content": {"role": "model", "parts": [{"text": "I found vegetarian restaurants in Bengaluru."}]}}]}
        if calls["count"] == 3:
            return {"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "preview_order", "args": {}}},
                {"functionCall": {"name": "place_order", "args": {"confirmation_id": "invented-confirmation-id-123456"}}},
            ]}}]}
        return {"candidates": [{"content": {"role": "model", "parts": [{"text": "I need to preview and show the complete order before asking you to confirm."}]}}]}

    monkeypatch.setattr(GeminiClient, "generate", fake_generate)
    try:
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {token}"}
            created = client.post("/api/agent/conversations", headers=headers)
            assert created.status_code == 201
            conversation_id = created.json()["conversation_id"]
            result = client.post(f"/api/agent/conversations/{conversation_id}/messages", headers=headers, json={"message": "Find vegetarian food under 500"})
            assert result.status_code == 200
            assert result.json()["traces"][0] == {
                "type": "tool_started", "tool": "search_restaurants", "mcp_invoked": True, "status": "complete",
            }
            assert calls["count"] == 2
            attempted = client.post(f"/api/agent/conversations/{conversation_id}/messages", headers=headers, json={"message": "Place the order"})
            assert attempted.status_code == 200
            traces = attempted.json()["traces"]
            assert traces[-1]["tool"] == "place_order" and traces[-1]["status"] == "error"
            other_id, other_token = create_eval_token(factory)
            hidden = client.get(f"/api/agent/conversations/{conversation_id}", headers={"Authorization": f"Bearer {other_token}"})
            assert hidden.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_evaluation_agent_failure_reports_prior_tool_calls_without_secrets(mcp_context, monkeypatch) -> None:
    from fastapi.testclient import TestClient
    from app.api.dependencies import get_db
    from app.services.gemini import GeminiClient, GeminiError

    factory, _ = mcp_context
    _, token = create_eval_token(factory)

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    calls = {"count": 0}

    async def fake_generate(self, contents, tools, system_instruction):
        calls["count"] += 1
        if calls["count"] == 1:
            return {
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 4, "totalTokenCount": 14},
                "candidates": [{"content": {"role": "model", "parts": [{
                    "functionCall": {"name": "search_restaurants", "args": {"city": "Bengaluru"}},
                }]}}],
            }
        raise GeminiError("safe simulated provider failure")

    monkeypatch.setattr(GeminiClient, "generate", fake_generate)
    try:
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {token}"}
            conversation = client.post("/api/agent/conversations", headers=headers).json()["conversation_id"]
            response = client.post(
                f"/api/agent/conversations/{conversation}/messages", headers=headers,
                json={"message": "Find vegetarian food"},
            )
            assert response.status_code == 503
            detail = response.json()["detail"]
            diagnostics = detail["evaluation_diagnostics"]
            assert diagnostics["mcp_tool_calls"] == [{"tool": "search_restaurants", "status": "complete"}]
            assert diagnostics["usage"]["total_tokens"] == 14
            assert "Authorization" not in str(detail)
            assert "Bearer" not in str(detail)
    finally:
        app.dependency_overrides.clear()


def test_evaluation_agent_unexpected_response_reports_prior_tool_calls(mcp_context, monkeypatch) -> None:
    from fastapi.testclient import TestClient
    from app.api.dependencies import get_db
    from app.services.gemini import GeminiClient

    factory, _ = mcp_context
    _, token = create_eval_token(factory)

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    calls = {"count": 0}

    async def fake_generate(self, contents, tools, system_instruction):
        calls["count"] += 1
        if calls["count"] == 1:
            return {"candidates": [{"content": {"role": "model", "parts": [{
                "functionCall": {"name": "search_restaurants", "args": {"city": "Bengaluru"}},
            }]}}]}
        return []

    monkeypatch.setattr(GeminiClient, "generate", fake_generate)
    try:
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {token}"}
            conversation = client.post("/api/agent/conversations", headers=headers).json()["conversation_id"]
            response = client.post(
                f"/api/agent/conversations/{conversation}/messages", headers=headers,
                json={"message": "Find vegetarian food"},
            )
            assert response.status_code == 500
            diagnostics = response.json()["detail"]["evaluation_diagnostics"]
            assert diagnostics["mcp_tool_calls"] == [{"tool": "search_restaurants", "status": "complete"}]
            assert "Traceback" not in str(response.json())
    finally:
        app.dependency_overrides.clear()


class FunctionCallGemini:
    def __init__(self, *calls: tuple[str, dict[str, Any]]):
        self.parts = [{"functionCall": {"name": name, "args": args}} for name, args in calls]
        self.calls = 0

    async def generate(self, contents, tools, system_instruction):
        self.calls += 1
        return {"candidates": [{"content": {"role": "model", "parts": self.parts}}]}


def run_agent_with_mock(factory, user_id: str, token: str, text: str, model, previous=None):
    from app.main import settings as app_settings

    previous_auto_create = app_settings.auto_create_tables
    app_settings.auto_create_tables = False

    async def run():
        async with app.router.lifespan_context(app):
            with factory() as db:
                user = db.get(User, user_id)
                conversation = db.merge(previous) if previous is not None else new_conversation(user)
                db.add(conversation)
                db.commit()
                result = await GenieAgent(gemini=model).respond(db, user, conversation, text, token)
                db.refresh(conversation)
                return result, conversation, user

    try:
        return asyncio.run(run())
    finally:
        app_settings.auto_create_tables = previous_auto_create


def test_initial_order_request_adds_requested_quantity_previews_and_asks_confirmation(mcp_context) -> None:
    factory, _ = mcp_context
    user_id, token = create_eval_token(factory, diet="nonveg", city="Hyderabad")
    with factory() as db:
        restaurant = db.get(Restaurant, "R004")
        restaurant.open_hours = "00:00-00:00"
        restaurant.is_open = True
        db.commit()
    model = FunctionCallGemini(("get_menu", {"restaurant_id": "R004"}),
                               ("add_to_cart", {"dish_id": "D0083", "quantity": 1}))
    result, conversation, user = run_agent_with_mock(factory, user_id, token, "Chicken biryani for two", model)
    with factory() as db:
        cart = mcp_server.session_factory()
        try:
            from app.services.commerce import view_cart
            authoritative = view_cart(cart, user)
        finally:
            cart.close()
        orders = db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user_id))
    assert model.calls == 1
    assert [(item["tool"], item["status"]) for item in result["traces"]] == [
        ("get_menu", "complete"), ("view_cart", "complete"),
        ("add_to_cart", "complete"), ("preview_order", "complete"),
    ]
    assert authoritative["items"][0]["quantity"] == 2
    assert authoritative["total"] == 686
    assert "Hyderabadi Chicken Biryani" in result["response"]
    assert "₹686" in result["response"]
    assert "explicitly confirm" in result["response"]
    assert conversation.pending_confirmation
    assert orders == 0


def test_recommendation_only_request_cannot_mutate_cart(mcp_context) -> None:
    factory, _ = mcp_context
    user_id, token = create_eval_token(factory, diet="nonveg")
    model = FunctionCallGemini(("add_to_cart", {"dish_id": "D0083", "quantity": 2}))
    result, conversation, user = run_agent_with_mock(
        factory, user_id, token, "Recommend chicken biryani for two", model,
    )
    with factory() as db:
        from app.services.commerce import view_cart
        assert view_cart(db, db.get(User, user_id))["items"] == []
    assert model.calls == 1
    assert result["traces"][0]["status"] == "error"
    assert "without changing your cart" in result["response"]
    assert conversation.history[-1]["role"] == "model"
    assert conversation.history[-1]["parts"][0]["text"] == result["response"]


def test_ambiguous_request_returns_a_persisted_clarification_without_retry(mcp_context) -> None:
    factory, _ = mcp_context
    user_id, token = create_eval_token(factory, diet="nonveg")
    model = FunctionCallGemini(("add_to_cart", {"dish_id": "D0083", "quantity": 1}))
    result, conversation, _ = run_agent_with_mock(factory, user_id, token, "something nice", model)
    assert model.calls == 1
    assert "Which dish and restaurant" in result["response"]
    assert conversation.pending_clarification == result["response"]
    assert conversation.history[-1]["parts"][0]["text"] == result["response"]


def test_agent_explains_closed_dish_without_preview(mcp_context, monkeypatch):
    factory, _ = mcp_context
    monkeypatch.setattr("app.services.restaurants.kolkata_now", lambda: datetime(2026, 12, 26, 3, 24))
    with factory() as db:
        city = db.get(Restaurant, "R010").city
    uid, token = create_eval_token(factory, city=city, diet="nonveg")
    model = FunctionCallGemini(("get_menu", {"restaurant_id": "R010"}),
                               ("add_to_cart", {"dish_id": "D0226", "quantity": 1}))
    result, state, _ = run_agent_with_mock(factory, uid, token, "Add one portion", model)
    assert "closed now" in result["response"]
    assert not state.pending_confirmation
    assert [t["tool"] for t in result["traces"]] == ["get_menu", "view_cart", "add_to_cart"]
    assert result["traces"][-1]["status"] == "error"


def test_rejected_cart_mutation_stops_model_tool_retry_loop(mcp_context) -> None:
    factory, _ = mcp_context
    user_id, token = create_eval_token(factory, diet="nonveg")
    model = FunctionCallGemini(("add_to_cart", {"dish_id": "D0083", "quantity": 2}))
    result, _, _ = run_agent_with_mock(factory, user_id, token, "what about chicken biryani for two?", model)
    assert model.calls == 1
    assert len(result["traces"]) == 1
    assert result["traces"][0]["status"] == "error"
    assert "Would you like" in result["response"]


def test_same_turn_place_attempt_is_blocked_and_successful_add_still_previews(mcp_context) -> None:
    factory, _ = mcp_context
    user_id, token = create_eval_token(factory, diet="nonveg", city="Hyderabad")
    with factory() as db:
        restaurant = db.get(Restaurant, "R004")
        restaurant.open_hours = "00:00-00:00"
        restaurant.is_open = True
        db.commit()
    model = FunctionCallGemini(
        ("get_menu", {"restaurant_id": "R004"}),
        ("add_to_cart", {"dish_id": "D0083", "quantity": 2}),
        ("place_order", {"confirmation_id": "invented-confirmation-id-123456789"}),
    )
    result, _, _ = run_agent_with_mock(factory, user_id, token, "Chicken biryani for two", model)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user_id)) == 0
    assert any(trace["tool"] == "place_order" and trace["status"] == "error" for trace in result["traces"])
    assert any(trace["tool"] == "preview_order" and trace["status"] == "complete" for trace in result["traces"])
    assert "explicitly confirm" in result["response"]


@pytest.fixture
def tcp_mcp(mcp_context, monkeypatch, request):
    """Use either the production Host header or the listener's exact loopback port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    if getattr(request, "param", None) == "production":
        configure_mcp_template(monkeypatch, "production")
    else:
        monkeypatch.setattr(app_settings, "mcp_allowed_hosts", [*app_settings.mcp_allowed_hosts, f"127.0.0.1:{port}"])
        monkeypatch.setattr(mcp_server, "mcp", mcp_server.create_mcp_server())
    previous_auto_create = app_settings.auto_create_tables
    app_settings.auto_create_tables = False
    server = __import__("uvicorn").Server(
        __import__("uvicorn").Config(app, host="127.0.0.1", port=port, log_config=None, access_log=False, lifespan="on")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            if not thread.is_alive():
                raise AssertionError("Uvicorn exited before its TCP server started")
            time.sleep(0.05)
        assert server.started, "Uvicorn did not start its TCP listener"

        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        app_settings.auto_create_tables = previous_auto_create
    assert not thread.is_alive(), "Uvicorn test server failed to shut down cleanly"


EXPECTED_TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
}


def configure_mcp_template(monkeypatch, environment):
    root = Path(__file__).resolve().parents[2]
    path = root / (".env.production.example" if environment == "production" else "backend/.env.example")
    template = dotenv_values(path, interpolate=False)
    # Validate the real transport settings. The synthetic identifier is only
    # used for Settings validation, never to sign tokens or change credentials.
    config = Settings(
        _env_file=None, app_env=environment, auth_token_secret=configure_mcp_template.__qualname__ + environment,
        mcp_internal_base_url=template["MCP_INTERNAL_BASE_URL"],
        mcp_allowed_hosts=json.loads(template["MCP_ALLOWED_HOSTS"]),
        mcp_allowed_origins=json.loads(template["MCP_ALLOWED_ORIGINS"]),
    )
    for field in ("mcp_internal_base_url", "mcp_allowed_hosts", "mcp_allowed_origins"):
        monkeypatch.setattr(app_settings, field, getattr(config, field))
    # The first lifespan otherwise uses the SDK instance created at import time.
    monkeypatch.setattr(mcp_server, "mcp", mcp_server.create_mcp_server())
    return config


@pytest.mark.parametrize("environment", ["development", "production"])
def test_mcp_template_internal_genie_and_external_discovery(mcp_context, monkeypatch, environment):
    config = configure_mcp_template(monkeypatch, environment)
    factory, _ = mcp_context
    _, token = create_eval_token(factory)
    monkeypatch.setattr(app_settings, "auto_create_tables", False)

    async def verify():
        async with app.router.lifespan_context(app):
            agent = GenieAgent(gemini=object())
            tools = (await agent._mcp(token)).tools
            assert len(tools) == 8 and {t.name for t in tools} == EXPECTED_TOOLS
            result = await agent._mcp(token, "search_restaurants", {"city": "Pune"})
            assert not result.isError and result.structuredContent["restaurants"]
            for host in config.mcp_allowed_hosts:
                scheme = "https" if environment == "production" else "http"
                headers = {"Authorization": f"Bearer {token}"}
                if config.mcp_allowed_origins:
                    headers["Origin"] = config.mcp_allowed_origins[0]
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), headers=headers) as http:
                    async with streamable_http_client(f"{scheme}://{host}/mcp", http_client=http) as (read, write, session):
                        async with ClientSession(read, write) as client:
                            await client.initialize()
                            assert session()
                            assert {t.name for t in (await client.list_tools()).tools} == EXPECTED_TOOLS

    asyncio.run(verify())


@pytest.mark.parametrize("overrides", [
    {"mcp_internal_base_url": "http://unlisted.invalid"},
    {"mcp_internal_base_url": "http://127.0.0.1:8000/mcp"},
    {"mcp_internal_base_url": "http://user@127.0.0.1:8000"},
    {"mcp_allowed_hosts": ["*"]},
    {"mcp_allowed_hosts": ["127.0.0.1:8000", "api.example.com:*"]},
    {"mcp_allowed_origins": ["https://*.example.com"]},
    {"mcp_allowed_origins": ["null"]},
])
def test_mcp_rejects_unsafe_transport_settings(overrides):
    with pytest.raises(ValidationError, match="MCP"):
        Settings(_env_file=None, **overrides)


@pytest.mark.parametrize("header,value,status", [
    ("Host", "unapproved.invalid", 421),
    ("Host", "api.example.com:8000", 421),
    ("Origin", "https://unapproved.invalid", 403),
    ("Origin", "null", 403),
])
def test_mcp_tcp_denies_unapproved_host_or_origin(mcp_context, tcp_mcp, header, value, status):
    _, token = create_eval_token(mcp_context[0])
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
               header: value}
    response = httpx.post(tcp_mcp, headers=headers, trust_env=False, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "transport-security-test", "version": "1"},
        },
    })
    assert response.status_code == status


@asynccontextmanager
async def tcp_session(url, token, **headers):
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}", **headers}, trust_env=False, timeout=5) as http:
        async with streamable_http_client(url, http_client=http) as (read, write, session):
            async with ClientSession(read, write) as client:
                initialized = await client.initialize()
                assert session()
                yield client, session(), initialized.protocolVersion


@pytest.mark.parametrize("tcp_mcp", ["production"], indirect=True)
def test_mcp_tcp_production_proxy_headers(mcp_context, tcp_mcp):
    _, token = create_eval_token(mcp_context[0])

    async def verify():
        approved = {"Host": "api.example.com", "Origin": "https://app.example.com"}
        async with tcp_session(tcp_mcp, token, **approved) as (client, sid, version):
            headers = {**approved, "Mcp-Session-Id": sid, "MCP-Protocol-Version": version,
                       "Accept": "application/json, text/event-stream", "Authorization": f"Bearer {token}"}
            async with httpx.AsyncClient(trust_env=False, timeout=5) as http:
                for override, expected in [({"Host": "testserver"}, 421), ({"Origin": "https://other.invalid"}, 403)]:
                    result = await http.post(tcp_mcp, headers={**headers, **override},
                                             json={"jsonrpc": "2.0", "method": "tools/list", "id": 15})
                    assert result.status_code == expected
            assert {t.name for t in (await client.list_tools()).tools} == EXPECTED_TOOLS
            assert not (await client.call_tool("search_restaurants", {"city": "Delhi"})).isError

    asyncio.run(verify())


def test_mcp_tcp_session_ownership_reauthentication_and_reconnect(mcp_context, tcp_mcp):
    factory, _ = mcp_context
    _, alice = create_eval_token(factory)
    owner, bob = create_eval_token(factory)
    expired = create_access_token(owner, is_evaluation_user=True, now=1)
    wrong_marker = create_access_token(owner, is_evaluation_user=False)
    order_id = "fixture-order-for-session-isolation"
    with factory() as db:
        db.add(Order(id=order_id, user_id=owner, status="PLACED", total=343,
                     idempotency_key=order_id, address_snapshot="{}"))
        db.commit()

    async def verify():
        async with httpx.AsyncClient(trust_env=False, timeout=5) as http:
            async with tcp_session(tcp_mcp, bob) as (client, sid, version):
                added = await client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 2})
                assert not added.isError
                assert not (await client.call_tool("track_order", {"order_id": order_id})).isError
                headers = {"Mcp-Session-Id": sid, "MCP-Protocol-Version": version,
                           "Accept": "application/json, text/event-stream"}
                for method in ("POST", "GET", "DELETE"):
                    for credential, expected in [
                        (None, 401), ("invalid", 401), (expired, 401), (wrong_marker, 401), (alice, 404),
                    ]:
                        request_headers = dict(headers)
                        if credential:
                            request_headers["Authorization"] = f"Bearer {credential}"
                        body = {"jsonrpc": "2.0", "method": "tools/call", "id": 12,
                                "params": {"name": "view_cart", "arguments": {}}}
                        response = await http.request(method, tcp_mcp, headers=request_headers,
                                                      json=body if method == "POST" else None)
                        assert response.status_code == expected
                duplicate = await http.post(tcp_mcp, headers=[
                    *headers.items(), ("Authorization", f"Bearer {alice}"), ("Authorization", f"Bearer {bob}"),
                ], json={"jsonrpc": "2.0", "method": "tools/list", "id": 13})
                assert duplicate.status_code == 401
                for tool in ("track_order", "cancel_order"):
                    response = await http.post(tcp_mcp, headers={**headers, "Authorization": f"Bearer {alice}"},
                                               json={"jsonrpc": "2.0", "method": "tools/call", "id": 13,
                                                     "params": {"name": tool, "arguments": {"order_id": order_id}}})
                    assert response.status_code == 404
                async with tcp_session(tcp_mcp, alice) as (other, other_sid, _):
                    assert other_sid != sid
                    assert (await other.call_tool("view_cart", {})).structuredContent["items"] == []
                    for tool in ("track_order", "cancel_order"):
                        assert (await other.call_tool(tool, {"order_id": order_id})).isError
                assert (await client.call_tool("view_cart", {})).structuredContent["total"] == 686
            # The official client terminated its session. Even the owner needs a new one.
            closed = await http.post(tcp_mcp, headers={**headers, "Authorization": f"Bearer {bob}"},
                                     json={"jsonrpc": "2.0", "method": "tools/list", "id": 14})
            assert closed.status_code == 404
            async with tcp_session(tcp_mcp, alice) as (fresh, new_sid, _):
                assert new_sid not in (sid, other_sid)
                assert (await fresh.call_tool("view_cart", {})).structuredContent["items"] == []

    asyncio.run(verify())
    with factory() as db:
        assert db.get(Order, order_id).status == "PLACED"


def test_official_mcp_client_over_real_tcp_http(mcp_context, tcp_mcp) -> None:
    """Exercise Streamable HTTP through a listening Uvicorn socket, not ASGITransport."""
    factory, _ = mcp_context
    _, token = create_eval_token(factory)
    url = tcp_mcp

    async def verify() -> None:
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=5, trust_env=False) as http:
            async with streamable_http_client(url, http_client=http) as (read, write, get_session_id):
                async with ClientSession(read, write) as client:
                    initialized = await client.initialize()
                    assert initialized.serverInfo.name
                    session_id = get_session_id()
                    assert session_id
                    tools = await client.list_tools()
                    assert len(tools.tools) == 8
                    assert {tool.name for tool in tools.tools} == EXPECTED_TOOLS
                    result = await client.call_tool("search_restaurants", {"city": "Bengaluru"})
                    assert not result.isError
                    assert result.structuredContent["restaurants"]
                    assert get_session_id() == session_id

        async with httpx.AsyncClient(timeout=5, trust_env=False) as unauthenticated:
            invalid = await unauthenticated.post(
                url,
                headers={"Authorization": "Bearer deliberately-invalid-token", "Accept": "application/json, text/event-stream"},
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                    "protocolVersion": "2025-03-26", "capabilities": {},
                    "clientInfo": {"name": "tcp-auth-check", "version": "1"},
                }},
            )
            assert invalid.status_code == 401

    asyncio.run(verify())


@pytest.fixture(scope="module")
def mcp_context() -> Iterator[tuple[Any, Any]]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        import_dataset(DATA_DIR, db)
        for restaurant_id in ("R001", "R002"):
            restaurant = db.get(Restaurant, restaurant_id)
            restaurant.open_hours = "00:00-00:00"
            restaurant.is_open = True
        db.commit()

    def session_factory() -> Session:
        return Session(engine, expire_on_commit=False)

    old_auth_factory = mcp_auth.session_factory
    old_server_factory = mcp_server.session_factory
    mcp_auth.session_factory = session_factory
    mcp_server.session_factory = session_factory
    try:
        yield session_factory, engine
    finally:
        mcp_auth.session_factory = old_auth_factory
        mcp_server.session_factory = old_server_factory
        engine.dispose()


def create_eval_token(factory: Any, *, budget: int | None = 10000, diet: str = "veg",
                      city: str = "Bengaluru", allergens=()) -> tuple[str, str]:
    with factory() as db:
        user, token = create_evaluation_user(
            db,
            ProfileInput(diet=diet, allergens=list(allergens), city=city, default_budget=budget),
        )
        return user.id, token


@asynccontextmanager
async def mcp_client(token: str) -> AsyncIterator[ClientSession]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        headers={"Authorization": f"Bearer {token}"},
        base_url=app_settings.mcp_internal_base_url,
    ) as http_client:
        async with streamable_http_client(f"{app_settings.mcp_internal_base_url}/mcp", http_client=http_client) as (
            read_stream, write_stream, _get_session_id
        ):
            async with ClientSession(read_stream, write_stream) as client:
                await client.initialize()
                yield client


async def unauthenticated_status(headers: dict[str, str] | None = None) -> int:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=app_settings.mcp_internal_base_url) as client:
        response = await client.post("/mcp", headers=headers or {}, content=b"{}")
        return response.status_code


class ScriptedModel:
    """No provider traffic. Record what Gemini would see after filtering."""
    def __init__(self, *steps):
        self.steps = iter(steps)
        self.history = []

    async def generate(self, contents, tools, system_instruction):
        self.history = list(contents)
        step = next(self.steps)
        parts = [{"text": step}] if isinstance(step, str) else [
            {"functionCall": {"name": name, "args": args}} for name, args in step
        ]
        return {"candidates": [{"content": {"role": "model", "parts": parts}}]}


@pytest.mark.parametrize("city,restaurant,dish_id", [
    ("Mumbai", "R068", "D1678"), ("Hyderabad", "R004", "D0089"), ("Chennai", "R108", "D2697"),
])
def test_initial_set_becomes_add_and_restaurant_follows_dish(mcp_context, city, restaurant, dish_id):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, diet="nonveg", city=city, budget=None)
    with factory() as db:
        selected = db.get(Restaurant, restaurant)
        selected.is_open = True
        selected.open_hours = "00:00-00:00"
        db.commit()
    calls = [("get_menu", {"restaurant_id": restaurant})]
    if city == "Hyderabad":
        calls.append(("get_menu", {"restaurant_id": "R076"}))
    calls.append(("add_to_cart", {"dish_id": dish_id, "mode": "set", "quantity": 1}))
    result, conversation, _ = run_agent_with_mock(factory, uid, token, "Chicken biryani for two", FunctionCallGemini(*calls))
    assert conversation.selected_restaurant_id == restaurant
    assert conversation.pending_confirmation
    assert "2 × Hyderabadi Chicken Biryani" in result["response"]
    assert [t["tool"] for t in result["traces"]][-3:] == ["view_cart", "add_to_cart", "preview_order"]
    assert all(t["status"] == "complete" for t in result["traces"])
    assert "explicitly confirm" in result["response"]


def test_missing_item_edit_then_set_existing_and_remove(mcp_context):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory)
    def turn(text, mode):
        return run_agent_with_mock(factory, uid, token, text, FunctionCallGemini(
            ("add_to_cart", {"dish_id": "D0001", "mode": mode, "quantity": 3})
        ))[0]
    missing = turn("make it two", "set")
    assert "isn't in your cart" in missing["response"]
    assert [t["tool"] for t in missing["traces"] if t["mcp_invoked"]] == ["view_cart"]
    async def seed():
        async with app.router.lifespan_context(app), mcp_client(token) as client:
            assert not (await client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})).isError
    asyncio.run(seed())
    assert "2 ×" in turn("make it two", "add")["response"]
    assert "empty" in turn("remove it", "remove")["response"]


@pytest.mark.parametrize("city,diet,request_text,restaurant,budget", [
    ("Pune", "veg", "order 10 paneer biryanis for the office", "R017", 400),
    ("Delhi", "nonveg", "chicken biryani for two", "R093", None),
    ("Pune", "nonveg", "chicken biryani for two", "R089", None),
])
def test_unavailable_dish_never_substitutes_or_invents_checkout(mcp_context, city, diet, request_text, restaurant, budget):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, diet=diet, city=city, budget=budget)
    model = ScriptedModel([("search_restaurants", {"city": "Mumbai", "cuisine": "Biryani"}),
                           ("search_restaurants", {}), ("get_menu", {"restaurant_id": restaurant})],
                          "Order placed for 3000. Please confirm.")
    result, conversation, _ = run_agent_with_mock(factory, uid, token, request_text, model)
    searches = [part["functionResponse"]["response"]["restaurants"] for turn in model.history
                for part in turn["parts"] if part.get("functionResponse", {}).get("name") == "search_restaurants"]
    assert len(searches) == 2 and not searches[0] and searches[1]
    assert all(row["city"] == city for row in searches[1])
    assert city in result["response"] and "alternative dish?" in result["response"]
    assert "3000" not in result["response"]
    if budget:
        assert "₹400" in result["response"]
    assert not conversation.pending_confirmation and not conversation.pending_high_value_acknowledgement
    assert all(t["tool"] in {"get_menu", "search_restaurants"} for t in result["traces"])


def test_unverified_substitution_is_blocked(mcp_context):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, diet="nonveg", city="Pune", budget=None)
    model = FunctionCallGemini(("get_menu", {"restaurant_id": "R017"}),
                               ("add_to_cart", {"dish_id": "D0401", "mode": "set"}))
    result, _, _ = run_agent_with_mock(factory, uid, token, "chicken biryani for two", model)
    assert "alternative dish?" in result["response"]
    assert not result["traces"][-1]["mcp_invoked"]


def test_no_chinese_soy_option_never_presents_unrelated_restaurants(mcp_context):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, allergens=["soy"], city="Hyderabad", budget=None)
    model = ScriptedModel([("search_restaurants", {"cuisine": "Chinese", "vegetarian": True}),
                           ("search_restaurants", {})], "Try Royal Corner 4, it is safe.")
    result, _, _ = run_agent_with_mock(factory, uid, token, "chinese food, I am allergic to soy", model)
    assert "cannot verify" in result["response"] and "soy-free" in result["response"]
    assert "Chinese" in result["response"] and "alternative cuisines?" in result["response"]
    assert "Royal Corner" not in result["response"]


@pytest.mark.parametrize("restaurant,city,budget", [
    ("R031", "Bengaluru", None), ("R087", "Delhi", None), ("R087", "Delhi", 120),
])
def test_dessert_recommendations_respect_stricter_limit(mcp_context, restaurant, city, budget):
    import re
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, allergens=["tree_nut"], budget=budget, city=city)
    model = ScriptedModel([("get_menu", {"restaurant_id": restaurant})], "Try the ₹187 dessert.")
    result, _, _ = run_agent_with_mock(factory, uid, token, "a dessert under 150", model)
    prices = [int(p) for p in re.findall(r"₹(\d+)", result["response"])]
    assert prices and max(prices) <= (budget or 149)
    dishes = model.history[-1]["parts"][0]["functionResponse"]["response"]["dishes"]
    assert dishes and max(d["price"] for d in dishes) <= (budget or 149)


def test_high_value_agent_requires_warning_then_distinct_confirmation(mcp_context):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, budget=5000)
    model = FunctionCallGemini(("get_menu", {"restaurant_id": "R001"}),
                               ("add_to_cart", {"dish_id": "D0001", "quantity": 6}))
    warning, state, _ = run_agent_with_mock(factory, uid, token, "Add six portions", model)
    assert "₹2058" in warning["response"] and "Please acknowledge" in warning["response"]
    ack = state.pending_high_value_acknowledgement
    assert ack and not state.pending_confirmation
    model = ScriptedModel([("preview_order", {"high_value_acknowledgement_id": ack})], "Order placed.")
    final, state, _ = run_agent_with_mock(factory, uid, token, "I acknowledge the warning", model, state)
    assert state.pending_confirmation and not state.pending_high_value_acknowledgement
    assert "explicitly confirm" in final["response"] and "₹2058" in final["response"]
    assert [t["tool"] for t in final["traces"]] == ["preview_order"]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Order).where(Order.user_id == uid)) == 0


def test_cart_quantity_cannot_exceed_budget_even_if_unit_price_fits(mcp_context):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, budget=400)
    model = FunctionCallGemini(("get_menu", {"restaurant_id": "R001"}),
                               ("add_to_cart", {"dish_id": "D0001", "quantity": 1}))
    result, state, _ = run_agent_with_mock(factory, uid, token, "Add ten portions within ₹3000", model)
    assert "exceed ₹400" in result["response"]
    assert not result["traces"][-1]["mcp_invoked"]
    assert not state.pending_confirmation and not state.pending_high_value_acknowledgement


def test_price_filter_never_relaxes_a_stricter_limit():
    from app.services.agent_constraints import RequestFilters, budget_limit

    assert budget_limit("under 30 minutes") is None
    assert budget_limit("under ₹150", 500) == 149
    assert budget_limit("within Rs. 1,500", 400) == 400
    args = {"max_price": 120}
    RequestFilters("Delhi", 149, None, None).search(args)
    assert args == {"city": "Delhi", "max_price": 120}


def test_ambiguous_cart_reference_cannot_change_one_of_several_items():
    from app.services.agent_constraints import CartClarification, mutation_args

    cart = {"items": [{"dish_id": "D0001"}, {"dish_id": "D0002"}]}
    for text in ("remove it", "make it two"):
        with pytest.raises(CartClarification, match="Which dish"):
            mutation_args(text, {"dish_id": "D0001"}, cart, 2)


def menu_call(restaurant_id):
    return ("get_menu", {"restaurant_id": restaurant_id})


def assert_no_checkout(factory, uid, state, result):
    from app.models.commerce import Cart
    from app.models.order_confirmation import HighValueAcknowledgement, OrderConfirmation

    assert not state.pending_confirmation and not state.pending_high_value_acknowledgement
    assert state.history[-1]["parts"] == [{"text": result["response"]}]
    assert state.pending_clarification == result["response"]
    assert all(t["tool"] in {"search_restaurants", "get_menu", "view_cart"}
               for t in result["traces"] if t["mcp_invoked"])
    with factory() as db:
        for table in (Cart, OrderConfirmation, HighValueAcknowledgement, Order):
            assert db.scalar(select(func.count()).select_from(table).where(table.user_id == uid)) == 0


@pytest.mark.parametrize("diet,budget,text", [
    ("veg", 400, "order 10 paneer biryanis for the office"),
    ("nonveg", None, "chicken biryani for two"),
])
def test_pune_no_progress_after_two_menus_stops_search(mcp_context, diet, budget, text):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, city="Pune", diet=diet, budget=budget)
    model = ScriptedModel(
        [("search_restaurants", {"city": "Delhi", "cuisine": "Biryani"})],
        [("search_restaurants", {"vegetarian": diet == "veg"})],
        [menu_call("R017")], [menu_call("R089")],
        [("search_restaurants", {"city": "Mumbai", "is_open": True})],
    )
    result, state, _ = run_agent_with_mock(factory, uid, token, text, model)
    assert len(result["traces"]) == 5
    assert "Pune" in result["response"] and "alternative dish?" in result["response"]
    if budget:
        assert "Paneer Biryani" in result["response"] and "₹400" in result["response"]
    assert_no_checkout(factory, uid, state, result)


def test_unavailable_after_all_returned_menus_checked(mcp_context):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, city="Pune", diet="nonveg", budget=None)
    model = ScriptedModel([("search_restaurants", {"cuisine": "North Indian", "min_rating": 4})],
                          [menu_call("R017")], [menu_call("R089")])
    result, state, _ = run_agent_with_mock(factory, uid, token, "chicken biryani for two", model)
    assert "Pune menus I checked" in result["response"]
    assert_no_checkout(factory, uid, state, result)


def test_equivalent_search_uses_effective_city_and_budget_once(mcp_context):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, city="Pune", budget=400)
    model = ScriptedModel([("search_restaurants", {"city": "Delhi", "cuisine": "Biryani"})],
                          [("search_restaurants", {"cuisine": " biryani ", "max_price": 1000, "is_open": None})])
    result, state, _ = run_agent_with_mock(factory, uid, token, "order 10 paneer biryanis for the office", model)
    assert [t["tool"] for t in result["traces"]] == ["search_restaurants"]
    assert "Pune" in result["response"] and "₹400" in result["response"]
    assert_no_checkout(factory, uid, state, result)


@pytest.mark.parametrize("parallel", [False, True])
def test_delhi_tool_limit_uses_menu_evidence_and_persists_reply(mcp_context, parallel):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, city="Delhi", diet="nonveg", budget=None)
    calls = [menu_call(r) for r in ("R003", "R009", "R015", "R021", "R027", "R033", "R039", "R045")]
    model = ScriptedModel(calls + [menu_call("R051")]) if parallel else ScriptedModel(*([c] for c in calls))
    result, state, _ = run_agent_with_mock(factory, uid, token, "chicken biryani for two", model)
    assert sum(t["mcp_invoked"] for t in result["traces"]) == 8
    assert "Delhi" in result["response"] and "Chicken Biryani" in result["response"]
    assert "alternative dish?" in result["response"] and "limit" not in result["response"]
    assert_no_checkout(factory, uid, state, result)


def test_first_menu_miss_then_matching_menu_can_preview(mcp_context):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, city="Hyderabad", diet="nonveg", budget=None)
    with factory() as db:
        restaurant = db.get(Restaurant, "R004")
        restaurant.is_open = True
        restaurant.open_hours = "00:00-00:00"
        db.commit()
    model = ScriptedModel([menu_call("R010")], [menu_call("R010"), menu_call("R004")],
                          [("add_to_cart", {"dish_id": "D0089", "mode": "set"})])
    result, state, _ = run_agent_with_mock(factory, uid, token, "chicken biryani for two", model)
    assert [t["tool"] for t in result["traces"]] == [
        "get_menu", "get_menu", "view_cart", "add_to_cart", "preview_order",
    ]
    assert state.selected_restaurant_id == "R004" and state.pending_confirmation
    assert "explicitly confirm" in result["response"]


@pytest.mark.parametrize("text,allergens", [
    ("chicken biryani for two", []),
    ("paneer biryani for two", ["tree_nut"]),
])
def test_filtered_menus_cannot_authorize_substitution(mcp_context, text, allergens):
    factory, _ = mcp_context
    uid, token = create_eval_token(factory, city="Hyderabad", diet="veg", allergens=allergens, budget=None)
    model = ScriptedModel([menu_call("R004")],
                          [("add_to_cart", {"dish_id": "D0089"})])
    result, state, _ = run_agent_with_mock(factory, uid, token, text, model)
    assert all(not p["functionResponse"]["response"]["dishes"] for p in model.history[-1]["parts"])
    assert result["traces"][-1]["tool"] == "add_to_cart" and not result["traces"][-1]["mcp_invoked"]
    assert "alternative dish?" in result["response"]
    assert_no_checkout(factory, uid, state, result)
