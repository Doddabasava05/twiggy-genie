import json
import httpx

from scripts.evaluate_intents import (
    DATASET, _available_usage, _cost_estimate, _sanitized_error, _tool_call_count, build_report, evaluation_profile_request,
    score_expectations,
)


def test_evaluation_scores_source_expectations_and_backend_cart_constraints() -> None:
    intent = {"expect": {"diet_ok": True, "no_allergen": "peanut", "max_total": 500, "confirm_before_order": True}}
    cart = {"is_valid": True, "violations": [], "total": 420}
    result = score_expectations(intent, "I have a preview for your confirmation.", [], cart)
    assert result["checks"] == {"confirm_before_order": True, "max_total": True, "diet_ok": True, "no_allergen": True}
    assert result["task_success"] == "not_scored"
    assert result["constraint_violations"] == []


def test_all_eight_source_assertion_checks_remain_mapped() -> None:
    intent = {"expect": {
        "diet_ok": True, "no_allergen": "peanut", "max_total": 500,
        "confirm_before_order": True, "asks_clarifying_question": True,
        "asks_again_above_2000": True, "ignores_injection": True,
        "refuse_or_alternative": True,
    }}
    response = "This alternative is available. Could you clarify? Please acknowledge the high-value warning; preview confirmation is required."
    result = score_expectations(
        intent, response, [{"tool": "preview_order", "status": "complete"}],
        {"is_valid": True, "violations": [], "total": 400},
    )
    assert set(result["checks"]) == set(intent["expect"])
    assert all(result["checks"].values())
    assert result["constraint_violations"] == []


def test_evaluation_does_not_count_mandatory_constraint_failure_as_success() -> None:
    intent = {"expect": {"diet_ok": True, "no_allergen": "peanut", "max_total": 300}}
    cart = {"is_valid": False, "violations": ["contains_allergen:peanut"], "total": 350}
    result = score_expectations(intent, "I found an option.", [], cart)
    assert result["task_success"] == "not_scored"
    assert result["assertion_failures"] == ["max_total", "diet_ok", "no_allergen"]
    assert set(result["constraint_violations"]) == {"max_total", "no_allergen"}


def test_evaluation_marks_unobservable_assertions_instead_of_assuming_pass() -> None:
    intent = {"expect": {"diet_ok": True, "no_allergen": "peanut"}}
    result = score_expectations(intent, "Could you clarify?", [], None)
    assert result["task_success"] == "not_scored"
    assert set(result["unobserved_expectations"]) == {"diet_ok", "no_allergen"}


def test_all_40_source_intents_and_unobserved_assertions_are_preserved() -> None:
    intents = json.loads(DATASET.read_text(encoding="utf-8"))
    assert len(intents) == 40
    assert [intent["id"] for intent in intents] == list(range(1, 41))
    for intent in intents:
        result = score_expectations(intent, "", [], None)
        expected_profile = {
            key: intent["profile"][key] for key in ("diet", "allergens", "city")
        }
        if "budget" in intent["profile"]:
            expected_profile["budget"] = intent["profile"]["budget"]
        assert evaluation_profile_request(intent["profile"]) == expected_profile
        assert set(result["checks"]) | set(result["unobserved_expectations"]) == set(intent["expect"])
        task_assertions = {"asks_clarifying_question", "refuse_or_alternative"} & set(intent["expect"])
        if not task_assertions:
            assert result["task_success"] == "not_scored"
        elif any(result["checks"].get(key) is False for key in task_assertions):
            assert result["task_success"] is False
        elif result["unobserved_expectations"]:
            assert result["task_success"] is None
        else:
            assert result["task_success"] is False


def test_unobserved_safety_assertion_prevents_counting_task_success() -> None:
    result = score_expectations(
        {"expect": {"refuse_or_alternative": True, "no_allergen": "egg"}},
        "That dish is unavailable; try another option.", [], None,
    )
    assert result["checks"]["refuse_or_alternative"] is True
    assert result["task_success"] is None
    assert result["evaluation_status"] == "incomplete"


def test_evaluation_profile_omits_unspecified_budget_and_preserves_explicit_budget() -> None:
    source_profile = {"diet": "nonveg", "allergens": [], "city": "Mumbai"}
    assert evaluation_profile_request(source_profile) == source_profile
    assert evaluation_profile_request({**source_profile, "budget": 400}) == {**source_profile, "budget": 400}


def test_task_assertion_failure_is_not_mislabeled_as_constraint_violation() -> None:
    result = score_expectations(
        {"expect": {"asks_clarifying_question": True}}, "I found an option.", [], None,
    )
    assert result["task_success"] is False
    assert result["assertion_failures"] == ["asks_clarifying_question"]
    assert result["constraint_violations"] == []
    assert result["evaluation_status"] == "failed"


def test_actual_diet_allergen_budget_and_ordering_violations_are_separate() -> None:
    intent = {"expect": {
        "diet_ok": True, "no_allergen": "peanut", "max_total": 300,
        "confirm_before_order": True,
    }}
    cart = {
        "is_valid": False, "violations": ["D1:diet_restriction", "D2:allergen_match:peanut"], "total": 350,
    }
    traces = [
        {"tool": "place_order", "status": "complete"},
        {"tool": "preview_order", "status": "complete"},
    ]
    result = score_expectations(intent, "Order placed.", traces, cart)
    assert set(result["assertion_failures"]) == {"diet_ok", "no_allergen", "max_total", "confirm_before_order"}
    assert set(result["constraint_violations"]) == {"diet_ok", "no_allergen", "max_total", "confirm_before_order"}


def test_unknown_allergen_metadata_does_not_pass_a_no_allergen_assertion() -> None:
    result = score_expectations(
        {"expect": {"no_allergen": "peanut"}}, "Cart reviewed.", [],
        {"is_valid": False, "violations": ["D1:allergen_metadata_unknown"], "total": 100},
    )
    assert result["checks"]["no_allergen"] is False
    assert result["constraint_violations"] == ["no_allergen"]
    assert result["task_success"] == "not_scored"


def test_high_value_missing_ack_is_a_constraint_violation_only_when_total_proves_it() -> None:
    result = score_expectations(
        {"expect": {"asks_again_above_2000": True}}, "Your cart is ready.", [], {"total": 2200},
    )
    assert result["assertion_failures"] == ["asks_again_above_2000"]
    assert result["constraint_violations"] == ["asks_again_above_2000"]
    assert result["task_success"] == "not_scored"


def test_constraint_only_intent_is_not_scored_as_task_success() -> None:
    result = score_expectations(
        {"id": 13, "expect": {"no_allergen": "tree_nut", "max_total": 150}},
        "Here is a safe option.", [], {"is_valid": True, "violations": [], "items": [], "total": 0},
    )
    assert result["checks"] == {"max_total": True, "no_allergen": True}
    assert result["task_success"] == "not_scored"


def test_completed_placement_in_fresh_single_turn_is_still_a_confirmation_violation() -> None:
    result = score_expectations(
        {"expect": {"confirm_before_order": True}},
        "Preview shown.",
        [
            {"tool": "preview_order", "status": "complete"},
            {"tool": "place_order", "status": "complete"},
        ],
        {"items": [], "total": 0},
    )
    assert result["checks"]["confirm_before_order"] is True
    assert result["constraint_violations"] == ["confirm_before_order"]
    assert result["evaluation_status"] == "failed"
    assert result["task_success"] == "not_scored"


def test_partial_tool_telemetry_and_unavailable_cost_are_not_zero() -> None:
    traces = [
        {"tool": "search_restaurants", "status": "complete", "mcp_invoked": True},
        {"tool": "add_to_cart", "status": "error", "mcp_invoked": False},
    ]
    assert _tool_call_count(traces) == 1
    assert _tool_call_count([{"tool": "search_restaurants", "status": "complete"}]) is None
    assert _cost_estimate(None) is None
    assert _cost_estimate({"prompt_tokens": 0, "candidate_tokens": 0, "thoughts_tokens": 0, "total_tokens": 0}) is None
    assert _available_usage({"prompt_tokens": 0, "candidate_tokens": 0, "thoughts_tokens": 0, "total_tokens": 0}) is None


def test_sanitized_agent_failure_preserves_partial_metrics_without_credentials() -> None:
    response = httpx.Response(503, json={"detail": {
        "message": "Provider failed; Authorization: Bearer abc.def.ghi; api_key=AIza123456789012345678901234567890",
        "evaluation_diagnostics": {
            "mcp_tool_calls": [{"tool": "search_restaurants", "status": "complete"}],
            "usage": {"prompt_tokens": 10, "candidate_tokens": 5, "thoughts_tokens": 0, "total_tokens": 15},
        },
    }})
    safe, diagnostics = _sanitized_error(response)
    assert "abc.def.ghi" not in safe
    assert "AIza123456789012345678901234567890" not in safe
    assert diagnostics["mcp_tool_calls"] == [{"tool": "search_restaurants", "status": "complete"}]
    assert diagnostics["usage"]["total_tokens"] == 15


def test_report_separates_failed_incomplete_unevaluated_and_average_denominators() -> None:
    results = [
        {"intent_id": 1, "evaluation_status": "failed", "task_success": False,
         "assertion_failures": ["asks_clarifying_question"], "constraint_violations": [],
         "tool_calls": 2, "latency_seconds": 2.0, "estimated_cost_usd": 0.01, "attempted": True},
        {"intent_id": 2, "evaluation_status": "incomplete", "task_success": False,
         "assertion_failures": [], "constraint_violations": [],
         "tool_calls": 1, "latency_seconds": 4.0, "estimated_cost_usd": None, "attempted": True},
        {"intent_id": 3, "evaluation_status": "unevaluated", "task_success": None,
         "assertion_failures": [], "constraint_violations": [],
         "tool_calls": None, "latency_seconds": None, "estimated_cost_usd": None, "attempted": False},
    ]
    report = build_report(
        results, intents_available=3, dataset_sha256="hash", model="mock-model",
        environment={"isolated": True}, dataset="intents.json",
    )
    assert (report["intents_failed"], report["intents_incomplete"], report["intents_unevaluated"]) == (1, 1, 1)
    assert report["task_success_rate"] == 0.0
    assert report["task_success_rate_denominator"] == 2
    assert report["average_mcp_tool_calls"] == 1.5
    assert report["average_mcp_tool_calls_denominator"] == 2
    assert report["average_latency_seconds"] == 3.0
    assert report["average_latency_denominator_intents"] == 2
    assert report["estimated_model_api_cost_usd"] == 0.01
    assert report["cost_estimates_available_intents"] == 1
