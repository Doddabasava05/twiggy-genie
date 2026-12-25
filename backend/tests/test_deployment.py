"""Offline deployment contracts. Every Alembic invocation targets a new test file."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.database.base import Base
from app.services.commerce import _as_utc


def production(**changes):
    options = dict(
        app_env="production", auth_token_secret="isolated-migration-transport-check-fixture-only",
        gemini_api_key="synthetic-no-provider-calls-fixture", gemini_model="gemini-model",
        auto_create_tables=False, mcp_internal_base_url="https://genie.invalid",
        mcp_allowed_hosts=["genie.invalid"], mcp_allowed_origins=[],
        cors_allowed_origins=["https://genie.invalid"],
        postgres_user="local", postgres_db="local", postgres_password="fixture-only:/@?#%+-value",
    )
    return Settings(_env_file=None, **(options | changes))


def test_compose_builds_escaped_private_psycopg_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = production()
    settings.validate_deployment()
    url = make_url(settings.database_url)
    assert (url.drivername, url.host, url.port) == ("postgresql+psycopg", "db", 5432)
    assert url.password == settings.postgres_password
    assert "fixture" not in repr(settings)
    assert {"postgres_password", "database_url"}.isdisjoint(settings.model_dump())


@pytest.mark.parametrize("changes,field", [
    ({"app_env": "produciton"}, "APP_ENV"),
    ({"database_url": "sqlite:///:memory:"}, "postgresql"),
    ({"database_url": "broken-fixture"}, "DATABASE_URL"),
    ({"postgres_password": None}, "POSTGRES"),
    ({"postgres_password": "replace-this-value-fixture"}, "postgresql"),
    ({"gemini_api_key": ""}, "GEMINI_API_KEY"),
    ({"gemini_api_key": "your-gemini-api-key-fixture"}, "GEMINI_API_KEY"),
    ({"gemini_model": " "}, "GEMINI_MODEL"),
    ({"auto_create_tables": True}, "AUTO_CREATE_TABLES"),
    ({"cors_allowed_origins": ["*"]}, "CORS"),
    ({"cors_allowed_origins": ["https://app.example.com"]}, "CORS"),
    ({"cors_allowed_origins": ["https://genie.invalid:invalid"]}, "CORS"),
])
def test_deployment_rejects_unsafe_configuration(monkeypatch, changes, field):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match=field) as exc:
        production(**changes).validate_deployment()
    assert "fixture" not in str(exc.value)


def test_missing_explicit_production_options(monkeypatch):
    monkeypatch.delenv("MCP_ALLOWED_ORIGINS", raising=False)
    settings = Settings(_env_file=None, app_env="production",
                        auth_token_secret="isolated-migration-transport-check-fixture-only")
    with pytest.raises(ValueError, match="MCP_ALLOWED_ORIGINS"):
        settings.validate_deployment()


def test_expiry_comparison_supports_sqlite_and_postgres():
    naive = datetime(2026, 1, 1)
    local = datetime(2026, 1, 1, 5, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert _as_utc(naive) == _as_utc(local) == naive.replace(tzinfo=timezone.utc)


@pytest.fixture
def isolated_migrations(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    settings = Settings(_env_file=None, database_url=url, app_env="test")
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    engine = create_engine(url)
    try:
        yield Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), engine
    finally:
        engine.dispose()


def test_fresh_upgrade_and_repeated_upgrade_match_models(isolated_migrations):
    config, engine = isolated_migrations
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.check(config)
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}


def test_upgrade_refuses_unversioned_tables_before_writing(isolated_migrations):
    config, engine = isolated_migrations
    with engine.begin() as db:
        db.execute(text("CREATE TABLE users (id INTEGER)"))
        db.execute(text("INSERT INTO users VALUES (123)"))
    with pytest.raises(RuntimeError, match="Unversioned"):
        command.upgrade(config, "head")
    assert inspect(engine).get_table_names() == ["users"]
    with engine.connect() as db:
        assert db.scalar(text("SELECT id FROM users")) == 123
