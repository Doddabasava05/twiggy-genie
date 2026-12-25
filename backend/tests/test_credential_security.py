from pathlib import Path

import pytest
from dotenv import dotenv_values
from pydantic import ValidationError

from app.core import security
from app.core.config import Settings


def test_backend_template_leaves_credentials_blank():
    template = dotenv_values(Path(__file__).resolve().parents[1] / ".env.example", interpolate=False)
    for field in ("GEMINI_API_KEY", "AUTH_TOKEN_SECRET"):
        if template.get(field) != "":
            pytest.fail(f"{field} must be an empty assignment in the example file")


@pytest.mark.parametrize("environment", ["production", " PROD "])
def test_production_requires_explicit_signing_configuration(monkeypatch, environment):
    monkeypatch.delenv("AUTH_TOKEN_SECRET", raising=False)
    monkeypatch.setenv("APP_ENV", environment)
    with pytest.raises(ValidationError, match="AUTH_TOKEN_SECRET"):
        Settings(_env_file=None)


@pytest.mark.parametrize("case", [
    "empty", "whitespace", "short", "repeated", "sequence", "placeholder", "shared",
])
def test_production_rejects_unsafe_signing_inputs_without_echoing_them(case):
    # Public pytest identifiers exercise validation only. No token is issued.
    sample = test_production_rejects_unsafe_signing_inputs_without_echoing_them.__name__
    invalid = {
        "empty": "",
        "whitespace": " " * 40,
        "short": sample[:25],
        "repeated": sample * 2,
        "sequence": "abcdefghijklmnopqrstuvwxyz0123456789",
        "placeholder": "REPLACE-WITH-" + sample,
        "shared": sample,
    }[case]
    provider = sample if case == "shared" else "offline-provider-marker"
    with pytest.raises(ValidationError, match="AUTH_TOKEN_SECRET") as error:
        Settings(_env_file=None, app_env="production", auth_token_secret=invalid, gemini_api_key=provider)
    message = str(error.value)
    assert provider not in message
    if invalid.strip():
        assert invalid not in message


def test_production_accepts_explicit_configuration_and_hides_sensitive_fields(monkeypatch):
    sample = test_production_accepts_explicit_configuration_and_hides_sensitive_fields.__name__
    monkeypatch.setenv("APP_ENV", "Production")
    monkeypatch.setenv("AUTH_TOKEN_SECRET", sample)
    monkeypatch.setenv("GEMINI_API_KEY", "offline-provider-marker")
    settings = Settings(_env_file=None)
    assert sample not in repr(settings)
    assert "offline-provider-marker" not in repr(settings)
    assert {"auth_token_secret", "gemini_api_key"}.isdisjoint(settings.model_dump())


@pytest.mark.parametrize("environment", ["development", "evaluation"])
def test_unconfigured_local_settings_never_use_an_empty_or_generated_key(monkeypatch, environment):
    monkeypatch.delenv("AUTH_TOKEN_SECRET", raising=False)
    settings = Settings(_env_file=None, app_env=environment)
    assert not settings.auth_token_secret
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    with pytest.raises(RuntimeError, match="AUTH_TOKEN_SECRET"):
        security.create_access_token("test", is_evaluation_user=False)
    assert security.decode_access_token("invalid") is None
