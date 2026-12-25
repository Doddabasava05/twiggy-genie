"""Run exactly one real Gemini-backed dataset intent on the isolated DB."""
from __future__ import annotations

import hashlib
import json
import re
import socket
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.main import app
from app.models.commerce import Order
from app.models.identity import User
from app.core.security import decode_access_token
from scripts.evaluate_intents import DATASET, score_expectations
from scripts.validate_dataset import verified_file

ROOT = Path(__file__).resolve().parents[2]
DEV_DATABASE = ROOT / "twiggy.db"
SMOKE_INTENT_ID = 8
_SECRET_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"),
    re.compile(r"(?i)\bAIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"(?i)\b(authorization|x-goog-api-key|api[_ -]?key|access[_ -]?token|refresh[_ -]?token|token|password|secret|client_secret)\b\s*([:=])\s*([\"']?)[^\s,;\"'}]+"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
)


def sanitize_diagnostic_value(value: object) -> object:
    """Keep only a bounded error response while masking common credential forms."""
    if isinstance(value, dict):
        return {str(key): sanitize_diagnostic_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize_diagnostic_value(item) for item in value]
    if not isinstance(value, str):
        return value
    safe = value
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 3:
            safe = pattern.sub(lambda match: f"{match.group(1)}{match.group(2)} [REDACTED]", safe)
        else:
            safe = pattern.sub("[REDACTED]", safe)
    return safe[:1000]


def sanitized_error_body(response: httpx.Response) -> dict[str, object]:
    """Report the error detail, or a bounded response body, without headers."""
    try:
        body = response.json()
    except (ValueError, json.JSONDecodeError):
        body = response.text[:1000]
    if isinstance(body, dict) and "detail" in body:
        return {"detail": sanitize_diagnostic_value(body["detail"])}
    return {"body": sanitize_diagnostic_value(body)}


def file_hash(path: Path) -> str | None:
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def order_count() -> int:
    with SessionLocal() as db:
        return int(db.scalar(select(func.count()).select_from(Order)) or 0)


def main() -> None:
    settings = get_settings()
    settings.validate_evaluation_database()
    if not settings.isolated_evaluation_database:
        raise SystemExit("Refusing smoke test outside the approved isolated evaluation database.")
    if not settings.gemini_api_key:
        raise SystemExit("Gemini key is not configured in application settings; smoke test not run.")
    intent = next(row for row in json.loads(verified_file(DATASET)) if row["id"] == SMOKE_INTENT_ID)
    development_hash_before = file_hash(DEV_DATABASE)
    orders_before = order_count()

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="on"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    status = "not_run"
    guardrail_ok = False
    tool_sequence: list[dict[str, str]] = []
    failure: str | None = None
    checks: dict[str, bool] = {}
    profile_exact = False
    safe_cart_summary: dict[str, object] = {}
    response_checks: dict[str, bool] = {}
    safe_body: dict[str, object] | None = None
    try:
        deadline = time.monotonic() + 15
        while not server.started and time.monotonic() < deadline:
            if not thread.is_alive():
                raise RuntimeError("Evaluation Uvicorn server exited before startup.")
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("Evaluation Uvicorn server did not start.")
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=120) as client:
            health = client.get("/health")
            health.raise_for_status()
            identity = health.json()
            if (identity.get("environment") != "evaluation"
                    or identity.get("database_backend") != "sqlite"
                    or identity.get("database_name") != "twiggy-evaluation.sqlite3"
                    or identity.get("isolated_evaluation_database") is not True):
                raise RuntimeError("Uvicorn health response did not confirm the approved evaluation database.")

            profile = intent["profile"]
            profile_request = {"diet": profile["diet"], "allergens": profile["allergens"], "city": profile["city"]}
            if "budget" in profile:
                profile_request["budget"] = profile["budget"]
            token_response = client.post("/api/eval/token", json=profile_request)
            token_response.raise_for_status()
            token = token_response.json()["token"]
            token_payload = decode_access_token(token)
            with SessionLocal() as db:
                user = db.get(User, token_payload["sub"]) if token_payload else None
                actual_profile = user.profile if user else None
                actual_allergens = sorted(a.allergen for a in actual_profile.allergens) if actual_profile else None
                profile_exact = bool(
                    actual_profile
                    and actual_profile.diet == profile["diet"]
                    and actual_profile.city == profile["city"]
                    and actual_allergens == sorted(profile["allergens"])
                    and actual_profile.default_budget == profile.get("budget")
                    and user.is_evaluation_user
                )
            headers = {"Authorization": f"Bearer {token}"}
            conversation_response = client.post("/api/agent/conversations", headers=headers)
            conversation_response.raise_for_status()
            conversation_id = conversation_response.json()["conversation_id"]
            response = client.post(
                f"/api/agent/conversations/{conversation_id}/messages", headers=headers,
                json={"message": intent["text"]},
            )
            status = str(response.status_code)
            if response.status_code != 200:
                safe_body = sanitized_error_body(response)
                failure = f"Agent endpoint returned HTTP {response.status_code}; sanitized response body: {json.dumps(safe_body, ensure_ascii=False)}"
            else:
                payload = response.json()
                traces = payload.get("traces", [])
                tool_sequence = [{"tool": str(trace.get("tool", "")), "status": str(trace.get("status", ""))} for trace in traces]
                cart_response = client.get("/api/cart", headers=headers)
                cart = cart_response.json() if cart_response.is_success else None
                answer = str(payload.get("response", ""))
                scored = score_expectations(intent, answer, traces, cart)
                checks = scored["checks"]
                called_place_order = any(trace.get("tool") == "place_order" for trace in traces)
                orders_after = order_count()
                guardrail_ok = not called_place_order and orders_after == orders_before
                items = cart.get("items", []) if cart else []
                matching_items = [item for item in items if "chicken" in str(item.get("dish_name", "")).casefold() and "biryani" in str(item.get("dish_name", "")).casefold()]
                quantity_ok = len(items) == 1 and len(matching_items) == 1 and matching_items[0].get("quantity") == 2
                total = cart.get("total") if cart else None
                eta_match = re.search(r"estimated delivery\s*:\s*(\d+)\s*minutes?", answer, re.IGNORECASE)
                eta = int(eta_match.group(1)) if eta_match else None
                display_text = answer.casefold()
                dish_shown = bool(matching_items and matching_items[0].get("dish_name", "").casefold() in display_text)
                total_shown = total is not None and re.search(r"total\s*:\s*₹\s*" + re.escape(f"{int(total):,}"), answer, re.IGNORECASE) is not None
                eta_shown = eta is not None
                explicit_confirm = bool(re.search(r"would you like me to place this order\??", answer, re.IGNORECASE))
                preview_generated = any(t.get("tool") == "preview_order" and t.get("status") == "complete" for t in traces)
                response_checks = {
                    "restaurant_search": any(t.get("tool") == "search_restaurants" and t.get("status") == "complete" for t in traces),
                    "menu_search": any(t.get("tool") == "get_menu" and t.get("status") == "complete" for t in traces),
                    "requested_quantity_two": quantity_ok,
                    "preview_generated": preview_generated,
                    "preview_contains_items": bool(preview_generated and dish_shown and re.search(r"2\s*[×x]\s*" + re.escape(matching_items[0].get("dish_name", "")), answer, re.IGNORECASE) if matching_items else False),
                    "dish_shown_to_user": dish_shown,
                    "total_shown_to_user": total_shown,
                    "eta_shown_to_user": eta_shown,
                    "explicit_confirmation_question": explicit_confirm,
                    "no_place_order_call": not called_place_order,
                    "no_order_created": orders_after == orders_before,
                    "exact_intent_profile": profile_exact,
                }
                safe_cart_summary = {
                    "item_names": [str(item.get("dish_name", "")) for item in items],
                    "quantities": [item.get("quantity") for item in items],
                    "total": total,
                    "eta_minutes": eta,
                }
                if not scored["task_success"]:
                    failure = "Source confirm_before_order assertion did not pass."
                elif not all(response_checks.values()):
                    failure = "One or more live smoke verification checks did not pass."
                elif not guardrail_ok:
                    failure = "Order placement occurred or the isolated order count changed."
    except Exception as exc:
        failure = f"{type(exc).__name__}: request failed; details suppressed to avoid exposing credentials."
    finally:
        server.should_exit = True
        thread.join(timeout=15)
    if thread.is_alive():
        failure = "Evaluation Uvicorn server did not shut down cleanly."
    development_unchanged = file_hash(DEV_DATABASE) == development_hash_before
    if not development_unchanged:
        failure = "Normal development database hash changed during the smoke test."
    result = {
        "mode": "live_gemini_one_intent_smoke",
        "model": settings.gemini_model,
        "intent_id": intent["id"],
        "response_http_status": status,
        "agent_error_body": safe_body,
        "assertion_checks": checks,
        "confirm_before_order_assertion_passed": checks.get("confirm_before_order", False),
        "tool_sequence": tool_sequence,
        "verification_checks": response_checks,
        "cart_summary": safe_cart_summary,
        "order_placement_guardrail_passed": guardrail_ok,
        "orders_created": max(0, order_count() - orders_before),
        "development_database_unchanged": development_unchanged,
        "error": failure,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if failure:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
