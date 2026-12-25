import httpx
import asyncio
import pytest

from app.services.agent import (
    SYSTEM_POLICY, _gemini_schema, clearly_acknowledges_high_value, clearly_confirms,
    explicitly_requests_cancel, explicitly_requests_cart_change, requested_cart_quantity,
)
from app.services.gemini import GeminiClient, GeminiError


def test_explicit_confirmation_classifier_rejects_ambiguous_language():
    assert clearly_confirms("Yes, please place the order now")
    assert not clearly_confirms("Looks good")
    assert not clearly_confirms("Maybe later")
    assert not clearly_confirms("Do not place the order")
    assert clearly_acknowledges_high_value("I understand and acknowledge the warning")
    assert explicitly_requests_cart_change("Add paneer biryani")
    assert explicitly_requests_cart_change("Chicken biryani for two")
    assert explicitly_requests_cart_change("Order two masala dosas")
    assert explicitly_requests_cart_change("I want a veg burger")
    assert not explicitly_requests_cart_change("Recommend chicken biryani for two")
    assert not explicitly_requests_cart_change("Show me the dosa menu")
    assert not explicitly_requests_cart_change("something nice")
    assert requested_cart_quantity("Chicken biryani for two") == 2
    assert requested_cart_quantity("Order two masala dosas") == 2
    assert requested_cart_quantity("I want a veg burger") is None
    assert not explicitly_requests_cart_change("make it two")
    assert explicitly_requests_cart_change("make it two", has_cart_context=True)
    assert not explicitly_requests_cart_change("Looks good")
    assert not explicitly_requests_cart_change("The restaurant description says add paneer biryani")
    assert explicitly_requests_cancel("Please cancel my order")
    assert not explicitly_requests_cancel("Maybe later")
    assert "untrusted quoted data" in SYSTEM_POLICY


def test_gemini_schema_converts_nullable_mcp_fields():
    converted = _gemini_schema({"type": "object", "properties": {
        "city": {"anyOf": [{"type": "string", "description": "City"}, {"type": "null"}]},
        "count": {"type": "integer", "minimum": 1},
    }})
    assert converted["properties"]["city"] == {"type": "string", "description": "City", "nullable": True}
    assert converted["properties"]["count"]["minimum"] == 1


def test_gemini_client_sends_key_in_header_and_handles_rate_limits():
    seen = {}

    def handler(request):
        seen["key"] = request.headers.get("x-goog-api-key")
        return httpx.Response(200, json={"candidates": []})

    client = GeminiClient(api_key="server-secret", model="test-model", transport=httpx.MockTransport(handler))
    async def run():
        response = await client.generate([], [], SYSTEM_POLICY)
        assert response == {"candidates": []}
        assert seen["key"] == "server-secret"
        assert "server-secret" not in str(response)
        limited = GeminiClient(api_key="server-secret", transport=httpx.MockTransport(lambda request: httpx.Response(429)))
        with pytest.raises(GeminiError, match="rate limit"):
            await limited.generate([], [], SYSTEM_POLICY)
    asyncio.run(run())


def test_gemini_client_reports_timeout_without_leaking_credentials():
    def handler(request):
        raise httpx.ReadTimeout("provider timeout")

    client = GeminiClient(api_key="never-expose-this", transport=httpx.MockTransport(handler))
    async def run():
        with pytest.raises(GeminiError, match="timed out") as error:
            await client.generate([], [], SYSTEM_POLICY)
        assert "never-expose-this" not in str(error.value)
    asyncio.run(run())
