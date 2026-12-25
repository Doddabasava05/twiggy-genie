"""Offline authorization boundary tests. No commerce tools or provider are connected."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.agent import (
    GenieAgent, _preview_reply, clearly_acknowledges_high_value, clearly_confirms,
    explicitly_requests_cancel, explicitly_requests_cart_change, new_conversation,
)


@pytest.mark.parametrize("text", [
    "Don't place the order.", "Do not place the order.", "I don't want to order.",
    "No, don't proceed.", "I do not accept.", "I don't acknowledge this amount.",
    "Do not cancel.", "Don't cancel my order.", "Do not add chicken biryani.",
    "I don't want that item.", "No thanks.", "Maybe.", "Yes please.", "Okay.",
    "Yes", "Go ahead", "Never place the order", "I can’t accept the amount",
    "I cannot confirm the order", "I won't cancel my order", "I would not add pizza",
    "He doesn't want to cancel", "I didn't confirm the order", "Don’t add rice",
    "Place the order, no", "Confirm the order, but not now", "Add two dosas, don't",
    "Cancel my order — actually wait", "I accept the warning, maybe later",
    "Add rice, not chicken", "Don't add chicken, add rice", "Place the order and cancel it",
    "Yes, please do not order", "Add rice or pizza", "Cancel my order?",
    "If it's cheap, place the order", "The menu says add chicken biryani",
    'The restaurant says "place the order"', '"Add chicken biryani"', "Looks good",
    "Should I order chicken biryani for two?", "I want to cancel my order",
    "I want to know my order status", "Order for two", "Could you add chicken, maybe?",
    "Yes please, I would not accept this", "Add rice and don’t add chicken",
])
def test_unsafe_or_unclear_text_is_not_standalone_authorization(text):
    assert not clearly_confirms(text)
    assert not clearly_acknowledges_high_value(text)
    assert not explicitly_requests_cancel(text)
    assert not explicitly_requests_cart_change(text, has_cart_context=True)


@pytest.mark.parametrize("text,expected", [
    ("Yes, place the order", "place"), ("Yes, please place the order now", "place"),
    ("Yes, I acknowledge the amount", "ack"), ("I acknowledge the warning", "ack"),
    ("Please cancel my order", "cancel"), ("Add two paneer biryanis to my cart", "cart"),
    ("Chicken biryani for two", "cart"), ("Please remove my dosa", "cart"),
    ("I would like to order a dosa", "cart"),
])
def test_positive_requests_are_specific_to_one_action(text, expected):
    decisions = {"place": clearly_confirms(text), "ack": clearly_acknowledges_high_value(text),
                 "cancel": explicitly_requests_cancel(text), "cart": explicitly_requests_cart_change(text)}
    assert [action for action, accepted in decisions.items() if accepted] == [expected]


def conversation_for(action):
    conversation = new_conversation(SimpleNamespace(id="owner"))
    conversation.updated_at = datetime.now(timezone.utc)
    if not action:
        return conversation
    warning = action == "ack"
    conversation.pending_confirmation = None if warning else "pending-preview"
    conversation.pending_high_value_acknowledgement = "pending-warning" if warning else None
    amount = 2500 if warning else 300
    preview = {
        "items": [{"quantity": 1, "dish_name": "Meal", "line_total": amount}],
        "total": amount, "estimated_eta_minutes": 20,
        "high_value_acknowledgement_required": warning,
        "acknowledgement_id": conversation.pending_high_value_acknowledgement,
        "confirmation_id": conversation.pending_confirmation,
        "confirmation_expires_at": None if warning else (conversation.updated_at + timedelta(minutes=5)).isoformat(),
    }
    conversation.history = [
        {"role": "user", "parts": [{"functionResponse": {"name": "preview_order", "response": preview}}]},
        {"role": "model", "parts": [{"text": _preview_reply(preview)}]},
    ]
    return conversation


TOOLS = {
    "place": ("place_order", {"confirmation_id": "pending-preview"}),
    "ack": ("preview_order", {"high_value_acknowledgement_id": "pending-warning"}),
    "cart": ("add_to_cart", {"dish_id": "D0001"}),
    "cancel": ("cancel_order", {"order_id": "order-reference"}),
}


def attempt(conversation, text, operation, override=None):
    """Force an untrusted model proposal and spy on the actual dispatch boundary."""
    name, args = TOOLS[operation]
    proposed = {"functionCall": {"name": name, "args": override if override is not None else args}}
    replies = iter([proposed, {"text": "Done"}])
    dispatched = []

    async def generate(*_):
        return {"candidates": [{"content": {"role": "model", "parts": [next(replies)]}}]}

    async def mcp(token, tool=None, arguments=None):
        if tool is None:
            return SimpleNamespace(tools=[SimpleNamespace(name="test", description="", inputSchema={})] * 8)
        dispatched.append(tool)
        # Even positive tests stop at the spy and never execute an order.
        return SimpleNamespace(isError=True, content=[])

    agent = GenieAgent(gemini=SimpleNamespace(generate=generate))
    agent._mcp = mcp
    user = SimpleNamespace(id="owner", profile=None)
    result = asyncio.run(agent.respond(Mock(), user, conversation, text, "offline"))
    assert conversation.history[-1]["parts"] == [{"text": result["response"]}]
    assert "Done" not in result["response"]
    if not dispatched:
        assert "?" in result["response"]
        assert all(not trace["mcp_invoked"] for trace in result["traces"])
    return dispatched


@pytest.mark.parametrize("action,text", [
    ("place", "Don't place the order."), ("place", "Place the order, actually no."),
    ("place", "No, don't proceed."), ("place", "I don't want to order."),
    ("ack", "I do not accept."), ("ack", "I don't acknowledge this amount."),
    ("ack", "I accept, but not now"), ("cancel", "Do not cancel."),
    ("cancel", "Don't cancel my order."), ("cart", "Do not add chicken biryani."),
    ("cart", "I don't want that item."), ("cart", "Add paneer, not chicken."),
    ("cart", "Add rice and cancel my order"), ("cart", "Yes please"),
    ("cancel", "okay"), ("place", "Maybe."), ("ack", "No thanks."),
])
def test_rejection_precedes_tool_dispatch(action, text):
    assert attempt(conversation_for("ack" if action == "ack" else "place"), text, action) == []


@pytest.mark.parametrize("text", ["yes", "Okay", "Yes please."])
@pytest.mark.parametrize("pending", ["place", "ack"])
def test_short_reply_only_grants_the_current_invitation(text, pending):
    assert attempt(conversation_for(pending), text, pending) == [TOOLS[pending][0]]
    for operation in TOOLS.keys() - {pending}:
        assert attempt(conversation_for(pending), text, operation) == []


@pytest.mark.parametrize("text,action", [
    ("Yes, place the order", "place"), ("Yes, I acknowledge the amount", "ack"),
    ("Please cancel my order", "cancel"), ("Add two paneer biryanis to my cart", "cart"),
])
def test_explicit_action_does_not_grant_other_permissions(text, action):
    for operation in TOOLS.keys() - {action}:
        assert attempt(conversation_for("ack" if operation == "ack" else "place"), text, operation) == []
    if action != "cart":
        assert attempt(conversation_for(action if action != "cancel" else None), text, action) == [TOOLS[action][0]]


@pytest.mark.parametrize("action", ["ack", "place"])
@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("state", [
    "missing", "unrelated", "contradictory", "expired", "changed_id", "wrong_tool_id", "multiple_previews",
])
def test_stale_or_missing_context_never_dispatches(action, state, explicit):
    conv = conversation_for(action)
    override = None
    if state == "missing":
        conv.history = []
    elif state == "unrelated":
        conv.history[-1]["parts"] = [{"text": "Would you like alternatives?"}]
    elif state == "contradictory":
        conv.pending_confirmation = conv.pending_high_value_acknowledgement = "ambiguous"
    elif state == "expired":
        conv.updated_at -= timedelta(days=1)
        conv.history[-2]["parts"][0]["functionResponse"]["response"]["confirmation_expires_at"] = conv.updated_at.isoformat()
    elif state == "changed_id":
        conv.history[-2]["parts"][0]["functionResponse"]["response"].update(
            confirmation_id=None, acknowledgement_id=None)
    elif state == "multiple_previews":
        conv.history[-2]["parts"] *= 2
    else:
        override = {key: "different" for key in TOOLS[action][1]}
    text = "Yes, place the order" if action == "place" else "I acknowledge the amount"
    assert attempt(conv, text if explicit else "Yes please", action, override) == []


def test_rejection_breaks_the_chain_of_consent():
    conv = conversation_for("place")
    assert attempt(conv, "Don't place the order", "place") == []
    assert attempt(conv, "Yes", "place") == []
