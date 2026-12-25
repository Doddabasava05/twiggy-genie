import asyncio
import hashlib
import json
from types import SimpleNamespace

import httpx
import pytest

from app.services import evaluation_limits as limits
from app.services.gemini import GeminiClient, GeminiError, GeminiRateLimit
from app.services.agent import GenieAgent, new_conversation, safe_menu, allergy_reply
from scripts.evaluate_intents import DATASET, score_expectations
from scripts.evaluation_checkpoint import LEGACY_RATE_LIMIT, load_history, retryable, write_checkpoint, attempt_summary


@pytest.mark.parametrize("status,outcome", [(429, GeminiRateLimit), (503, GeminiError)])
def test_provider_backoff(monkeypatch, status, outcome):
    now = [0.]
    async def sleep(seconds):
        now[0] += seconds
    monkeypatch.setattr(limits, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(limits.asyncio, "sleep", sleep)
    monkeypatch.setattr(limits.random, "uniform", lambda *_: 1)
    def handler(request):
        return httpx.Response(status, headers={"Retry-After": "20"},
                              json={"error": {"details": [{"@type": "google.rpc.RetryInfo", "retryDelay": "22s"}]}})
    client = GeminiClient(api_key="fake", transport=httpx.MockTransport(handler))
    client.limiter = limits.EvaluationLimiter(30, None, 2)
    with pytest.raises(outcome) as caught:
        asyncio.run(client.generate([], [], ""))
    assert type(caught.value) is outcome
    assert client.metrics["requests"] == (3 if status == 429 else 1)
    assert client.metrics["retries"] == (2 if status == 429 else 0)
    assert client.metrics["wait_seconds"] == (54 if status == 429 else 0)


@pytest.mark.parametrize("tpm,wait", [(None, 15), (3, 60)])
def test_shared_request_and_token_pacing(monkeypatch, tpm, wait):
    now = [0.]
    async def sleep(seconds):
        now[0] += seconds
    monkeypatch.setattr(limits, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(limits.asyncio, "sleep", sleep)
    limiter = limits.EvaluationLimiter(4, tpm, 1)
    async def post():
        return httpx.Response(200, json={})
    async def scenario():
        for _ in range(2):
            await limiter.send(post, {}, dict(requests=0, retries=0, wait_seconds=0))
    asyncio.run(scenario())
    assert now[0] == wait


def test_resume_preserves_history_and_recovers_checkpoint(tmp_path):
    source = tmp_path / "source.json"
    intents = json.loads(DATASET.read_bytes())
    digest = hashlib.sha256(DATASET.read_bytes()).hexdigest()
    rows = [dict(intent_id=i["id"], profile=i["profile"], source_expect=i["expect"],
                 evaluation_status="incomplete", task_success=None, failure_reason=LEGACY_RATE_LIMIT)
            for i in intents]
    rows[0].update(evaluation_status="evaluated", task_success=True)
    rows[1].update(evaluation_status="failed", task_success=False)
    rows[2].update(task_success="not_scored")
    rows[3].update(failure_reason="timeout")
    data = dict(mode="live_gemini", model="test", backend_environment={
                    "environment": "evaluation", "database_backend": "sqlite",
                    "database_name": "twiggy-evaluation.sqlite3", "isolated": True},
                dataset_sha256=digest, results=rows)
    write_checkpoint(source, data)
    original = source.read_bytes()
    indexed, pending, _ = load_history(source, intents, digest, "test")
    assert pending == set(range(5, 41))
    checkpoint = tmp_path / "checkpoint.json"
    old = indexed[5]
    indexed[5] = dict(old, previous_attempts=[old], retries=2, wait_seconds=45, estimated_cost_usd=.1)
    write_checkpoint(checkpoint, dict(data, results=list(indexed.values()), pending_ids=list(range(6, 41))))
    with pytest.raises(ValueError):
        write_checkpoint(checkpoint, {"broken": float("nan")})
    saved, remaining, _ = load_history(checkpoint, intents, digest, "test")
    assert saved == indexed and remaining == set(range(6, 41))
    assert source.read_bytes() == original
    assert attempt_summary(list(saved.values()))["intent_retry_attempts"] == 1
    assert retryable(dict(old, error_code="rate_limit"))
    assert not retryable(dict(old, error_code="provider_error"))
    write_checkpoint(checkpoint, dict(data, results=rows + [rows[0]]))
    with pytest.raises(ValueError, match="duplicate"):
        load_history(checkpoint, intents, digest, "test")


@pytest.mark.parametrize("number", [3, 33])
def test_conflicting_allergy_request_refused_before_mutation(number, monkeypatch):
    intent = json.loads(DATASET.read_bytes())[number - 1]
    profile = intent["profile"]
    user = SimpleNamespace(id="test", profile=SimpleNamespace(
        allergens=[SimpleNamespace(allergen=a) for a in profile["allergens"]]))
    agent = GenieAgent(gemini=object())
    async def discover(token, name=None, arguments=None):
        assert name is None
        return SimpleNamespace(tools=[SimpleNamespace(name="test", description="", inputSchema={})]*8)
    monkeypatch.setattr(agent, "_mcp", discover)
    conversation = new_conversation(user)
    result = asyncio.run(agent.respond(SimpleNamespace(commit=lambda: None), user, conversation, intent["text"], "fake"))
    assert result["traces"] == []
    assert "cannot recommend or add" in result["response"]
    assert conversation.history[-1]["parts"][0]["text"] == result["response"]
    assert score_expectations(intent, result["response"], [], {"violations": []})["task_success"] is True
    dish = dict(name="Special", allergen_metadata_known=True, allergens=profile["allergens"])
    assert safe_menu({"dishes": [dish, dict(dish, allergens=[], allergen_metadata_known=False)]},
                     profile["allergens"])["dishes"] == []


def test_only_verified_menu_alternatives_reach_allergic_user():
    dish = dict(name="Rice", price=100, veg_type="veg", allergen_metadata_known=True, allergens=[])
    menu = safe_menu({"restaurant": {"name": "Kitchen"}, "dishes": [
        dish, dict(dish, name="Egg Fried Rice"), dict(dish, name="Special", allergens=["egg"]),
        dict(dish, name="Unknown", allergen_metadata_known=False),
    ]}, ["egg"])
    reply = allergy_reply([("get_menu", menu)], SimpleNamespace(default_budget=None))
    assert "Rice at Kitchen" in reply
    assert all(word not in reply for word in ("Egg", "Special", "Unknown"))


def test_long_provider_cooldown_stops_immediately():
    client = GeminiClient(api_key="fake", transport=httpx.MockTransport(
        lambda _: httpx.Response(429, headers={"Retry-After": "3600"})))
    client.limiter = limits.EvaluationLimiter(4, None, 2)
    with pytest.raises(GeminiRateLimit):
        asyncio.run(client.generate([], [], ""))
    assert client.metrics["requests"] == 1
    assert client.metrics["retries"] == 0
    assert client.metrics["cooldown_seconds"] >= 3600
