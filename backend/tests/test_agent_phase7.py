from collections.abc import Iterator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.agent_routes import get_genie_agent
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.mcp_server import auth as mcp_auth
from app.mcp_server import server as mcp_server
from app.models.commerce import Restaurant
from app.models.identity import UserProfile
from app.services.agent import GenieAgent, _build_recommendations, _checkout_authorization
from app.services.agent_constraints import RequestFilters
from scripts.demo_assistant import DemoAssistant
from scripts.import_dataset import import_dataset
from scripts.validate_dataset import DATA_DIR


class _StubGemini:
    def __init__(self, responses):
        self._responses = list(responses)
        self.metrics = {"calls": 0}

    async def generate(self, history, tools, system_instruction):
        self.metrics["calls"] += 1
        return self._responses.pop(0)


@pytest.fixture(scope="module")
def agent_ctx() -> Iterator[tuple[TestClient, object]]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        import_dataset(DATA_DIR, db)
        for rid in ("R001", "R002", "R003"):
            rest = db.get(Restaurant, rid)
            if rest:
                rest.open_hours = "00:00-00:00"
                rest.is_open = True
        db.commit()

    def override_get_db() -> Iterator[Session]:
        with Session(engine, expire_on_commit=False) as db:
            yield db

    original_auth_factory = mcp_auth.session_factory
    original_server_factory = mcp_server.session_factory
    test_factory = lambda: Session(engine, expire_on_commit=False)
    mcp_auth.session_factory = test_factory
    mcp_server.session_factory = test_factory
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.clear()
    mcp_auth.session_factory = original_auth_factory
    mcp_server.session_factory = original_server_factory
    engine.dispose()


def test_request_filters_parses_cuisine_and_strict_budget() -> None:
    profile = UserProfile(user_id="u1", diet="veg", city="Bengaluru", default_budget=500)
    south = RequestFilters.parse("Find South Indian under ₹200", profile)
    assert south.cuisine == "South Indian"
    assert south.budget == 199

    biryani = RequestFilters.parse("Suggest chicken biryani in Bengaluru", profile)
    assert biryani.dish == "Chicken Biryani"
    assert biryani.budget == 500


def test_build_recommendations_uses_only_verified_mcp_observations() -> None:
    profile = UserProfile(user_id="u1", diet="jain", city="Bengaluru", default_budget=300)
    filters = RequestFilters(city="Bengaluru", budget=300, dish=None, cuisine=None)
    observations = [
        ("search_restaurants", {
            "restaurants": [
                {"id": "R001", "name": "Green Table", "cuisine": "South Indian", "rating": 4.5, "is_open": True, "price_band": 2, "estimated_eta_minutes": 25, "eta_is_fallback": False},
            ]
        }),
        ("get_menu", {
            "restaurant": {"id": "R001", "name": "Green Table", "cuisine": "South Indian", "rating": 4.5, "is_open": True, "price_band": 2, "estimated_eta_minutes": 25, "eta_is_fallback": False},
            "dishes": [
                {"id": "D0001", "name": "Masala Dosa", "price": 180, "veg_type": "veg", "jain_friendly": True, "estimated_eta_minutes": 22, "eta_is_fallback": False},
                {"id": "D0002", "name": "Expensive Platter", "price": 450, "veg_type": "veg", "jain_friendly": True, "estimated_eta_minutes": 30, "eta_is_fallback": False},
            ],
        }),
    ]
    cards = _build_recommendations(observations, profile, filters, ["peanut"])
    assert len(cards) == 1
    assert cards[0]["kind"] == "dish"
    assert cards[0]["dish_id"] == "D0001"
    assert "Jain-friendly" in cards[0]["match_reason"]
    assert "Within ₹300" in cards[0]["match_reason"]
    assert "Allergen-checked" in cards[0]["match_reason"]


def test_agent_recommendations_persisted_and_user_isolated(agent_ctx, monkeypatch) -> None:
    client, _ = agent_ctx
    monkeypatch.setattr("app.services.restaurants.kolkata_now", lambda: datetime.fromisoformat("2026-12-26T12:00:00+05:30"))

    user_a = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
    user_b = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
    headers_a = {"Authorization": f"Bearer {user_a}"}
    headers_b = {"Authorization": f"Bearer {user_b}"}

    conv_id = client.post("/api/agent/conversations", headers=headers_a).json()["conversation_id"]

    stub = _StubGemini([
        {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": "search_restaurants", "args": {"city": "Bengaluru", "is_open": True}}}]}}]},
        {"candidates": [{"content": {"role": "model", "parts": [{"text": "Here are open vegetarian restaurants in Bengaluru."}]}}]},
    ])
    app.dependency_overrides[get_genie_agent] = lambda: GenieAgent(gemini=stub)
    try:
        res = client.post(f"/api/agent/conversations/{conv_id}/messages", headers=headers_a, json={"message": "Find open restaurants"})
        assert res.status_code == 200
        body = res.json()
        assert body["recommendations"]
        assert body["recommendations"][0]["kind"] == "restaurant"

        # History restores recommendations for owner A, but rejects user B
        hist = client.get(f"/api/agent/conversations/{conv_id}", headers=headers_a).json()
        assert hist["messages"][-1]["recommendations"]
        assert client.get(f"/api/agent/conversations/{conv_id}", headers=headers_b).status_code == 404
        assert client.post(f"/api/agent/conversations/{conv_id}/messages", headers=headers_b, json={"message": "Hi"}).status_code == 404
    finally:
        app.dependency_overrides.pop(get_genie_agent, None)


def test_vague_approval_never_authorizes_checkout_and_offline_demo_works_without_gemini(agent_ctx, monkeypatch) -> None:
    client, _ = agent_ctx
    monkeypatch.setattr("app.services.restaurants.kolkata_now", lambda: datetime.fromisoformat("2026-12-26T12:00:00+05:30"))
    token = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    conv_id = client.post("/api/agent/conversations", headers=headers).json()["conversation_id"]

    # Vague statement must not authorize checkout
    class _FakeConv:
        history = [{"role": "user", "parts": []}, {"role": "model", "parts": []}]
        pending_confirmation = "conf-123"
        pending_high_value_acknowledgement = None
        updated_at = None

    assert _checkout_authorization(_FakeConv(), "looks good") is None

    # Offline DemoAssistant runs without Gemini credentials
    app.dependency_overrides[get_genie_agent] = lambda: DemoAssistant()
    try:
        res = client.post(f"/api/agent/conversations/{conv_id}/messages", headers=headers, json={"message": "Find South Indian restaurants"})
        assert res.status_code == 200
        assert res.json()["demo"]["picks"]
    finally:
        app.dependency_overrides.pop(get_genie_agent, None)


def test_alternative_summary_preserves_same_price_options_and_ids():
    from types import SimpleNamespace
    from app.services.agent import allergy_reply

    dish = {"name": "Rasmalai", "id": "D0151", "price": 148}
    menu = {"restaurant": {"name": "Dosa Junction 7", "id": "R007"},
            "dishes": [dish, dish, dict(dish, id="D0152")]}
    reply = allergy_reply([("get_menu", menu)], SimpleNamespace(default_budget=None))
    assert reply.count("Rasmalai") == 1
    assert reply.count("D0151") == reply.count("D0152") == 1
