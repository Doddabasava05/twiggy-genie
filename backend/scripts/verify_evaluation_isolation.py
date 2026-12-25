"""Verify the isolated SQLite evaluation app using one deterministic mock intent."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import socket
import threading
import time

import httpx
import uvicorn

from app.api.agent_routes import get_genie_agent
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.main import app
from app.services.agent import GenieAgent
from scripts.evaluate_intents import DATASET, score_expectations
from scripts.validate_dataset import verified_file

ROOT = Path(__file__).resolve().parents[2]
DEVELOPMENT_DATABASE = ROOT / "twiggy.db"


def digest(path: Path) -> str | None:
    if not path.exists():
        return None
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


class ClarificationGemini:
    async def generate(self, contents, tools, system_instruction):
        return {"candidates": [{"content": {"role": "model", "parts": [
            {"text": "Which cuisine or city would you like?"}
        ]}}], "usageMetadata": {"promptTokenCount": 0, "candidatesTokenCount": 0}}


def main() -> None:
    settings = get_settings()
    settings.validate_evaluation_database()
    if not settings.isolated_evaluation_database:
        raise SystemExit("Refusing mocked verification outside the approved evaluation SQLite database.")
    before = digest(DEVELOPMENT_DATABASE)
    intents = json.loads(verified_file(DATASET))
    intent = next(row for row in intents if row["id"] == 4)
    agent = GenieAgent(gemini=ClarificationGemini())
    app.dependency_overrides[get_genie_agent] = lambda: agent
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="on"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            if not thread.is_alive():
                raise RuntimeError("Evaluation Uvicorn server exited before startup.")
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("Evaluation Uvicorn server did not become healthy.")
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
            health_response = client.get("/health")
            assert health_response.status_code == 200
            health = health_response.json()
            assert health["environment"] == "evaluation"
            assert health["database_backend"] == "sqlite"
            assert health["isolated_evaluation_database"] is True
            with SessionLocal() as db:
                from sqlalchemy import func, select
                from app.models.commerce import Dish, Restaurant
                assert db.scalar(select(func.count()).select_from(Restaurant)) == 120
                assert db.scalar(select(func.count()).select_from(Dish)) == 3000
            profile = intent["profile"]
            created = client.post("/api/eval/token", json={
                "diet": profile["diet"], "allergens": profile["allergens"], "city": profile["city"],
                "budget": profile.get("budget", 500),
            })
            assert created.status_code == 200
            headers = {"Authorization": f"Bearer {created.json()['token']}"}
            conversation = client.post("/api/agent/conversations", headers=headers)
            assert conversation.status_code == 201
            conversation_id = conversation.json()["conversation_id"]
            response = client.post(
                f"/api/agent/conversations/{conversation_id}/messages", headers=headers,
                json={"message": intent["text"]},
            )
            assert response.status_code == 200, response.text
            payload = response.json()
            cart = client.get("/api/cart", headers=headers).json()
            scored = score_expectations(intent, payload["response"], payload["traces"], cart)
            assert scored["task_success"] is True
            assert scored["checks"] == {"asks_clarifying_question": True}
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        app.dependency_overrides.clear()
    if thread.is_alive():
        raise RuntimeError("Evaluation Uvicorn server failed to shut down cleanly.")
    after = digest(DEVELOPMENT_DATABASE)
    if before != after:
        raise RuntimeError("Development database changed during evaluation isolation verification.")
    print(json.dumps({
        "mode": "mocked_gemini_smoke",
        "intent_id": intent["id"],
        "source_expect": intent["expect"],
        "checks": scored["checks"],
        "task_success": scored["task_success"],
        "evaluation_environment": health["environment"],
        "database_backend": health["database_backend"],
        "database_name": health["database_name"],
        "dataset_counts": {"restaurants": 120, "dishes": 3000},
        "development_database_unchanged": True,
        "payments_or_external_ordering": "not configured in this application",
    }, indent=2))


if __name__ == "__main__":
    main()
