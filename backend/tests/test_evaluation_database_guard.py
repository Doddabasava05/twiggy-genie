from pathlib import Path
import asyncio

import httpx
import pytest

from app.core.config import Settings
from scripts.evaluate_intents import verify_evaluation_environment


def test_evaluation_database_accepts_only_the_designated_sqlite_file() -> None:
    approved = Path(__file__).resolve().parents[1] / "evaluation-data" / "twiggy-evaluation.sqlite3"
    settings = Settings(
        app_env="evaluation", database_url=f"sqlite:///{approved.as_posix()}",
        evaluation_database_path=approved,
    )
    settings.validate_evaluation_database()
    assert settings.isolated_evaluation_database is True


@pytest.mark.parametrize("database_url", [
    "sqlite:///./twiggy.db",
    "sqlite:///:memory:",
    "postgresql+psycopg://user:password@db.example/twiggy",
])
def test_evaluation_database_refuses_development_memory_and_postgres_targets(database_url: str) -> None:
    settings = Settings(app_env="evaluation", database_url=database_url)
    with pytest.raises(RuntimeError):
        settings.validate_evaluation_database()


def test_evaluation_database_path_cannot_be_repointed_to_an_existing_user_database(tmp_path: Path) -> None:
    settings = Settings(
        app_env="evaluation", database_url="sqlite:///./twiggy.db",
        evaluation_database_path=tmp_path / "twiggy.db",
    )
    with pytest.raises(RuntimeError):
        settings.validate_evaluation_database()


def test_live_runner_accepts_only_a_verified_loopback_evaluation_backend() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/health"
        return httpx.Response(200, json={
            "environment": "evaluation", "database_backend": "sqlite",
            "database_name": "twiggy-evaluation.sqlite3", "isolated_evaluation_database": True,
        })

    result = asyncio.run(verify_evaluation_environment(
        "http://127.0.0.1:8001", transport=httpx.MockTransport(handler),
    ))
    assert result == {
        "environment": "evaluation", "database_backend": "sqlite",
        "database_name": "twiggy-evaluation.sqlite3", "isolated": True,
    }


def test_live_runner_rejects_remote_backend_before_requesting_health() -> None:
    with pytest.raises(RuntimeError, match="loopback"):
        asyncio.run(verify_evaluation_environment("https://production.example"))


def test_live_runner_refuses_development_or_postgres_health_response() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "environment": "development", "database_backend": "sqlite",
            "database_name": "twiggy.db", "isolated_evaluation_database": False,
        })

    with pytest.raises(RuntimeError, match="Refusing evaluation"):
        asyncio.run(verify_evaluation_environment(
            "http://localhost:8001", transport=httpx.MockTransport(handler),
        ))
