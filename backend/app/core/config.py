import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url


def _weak_signing_secret(value: str) -> bool:
    """Reject obvious defaults and predictable values. Randomness must come from the operator."""
    if len(value) < 32 or value != value.strip() or len(set(value)) < 12:
        return True
    compact = re.sub(r"[^a-z0-9]", "", value.casefold())
    markers = (
        "changeme", "changethis", "changebefore", "replace", "placeholder",
        "yourauth", "yoursecret", "yourtoken", "yourjwt", "yourrandom", "insertsecret",
        "example", "password", "default", "dummy", "development", "twiggygenie",
        "supersecret", "insecure", "secretkey", "mysecret", "testsecret", "jwtsecret",
        "abcdefghijklmnopqrstuvwxyz", "0123456789", "1234567890", "qwertyuiop",
    )
    return (
        any(marker in compact for marker in markers)
        or value in (value + value)[1:-1]  # Multiple copies of the same shorter string.
        or len(set(compact)) < 10
    )


class Settings(BaseSettings):
    app_name: str = "Twiggy Genie API"
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = Field(default="sqlite:///./twiggy.db", repr=False, exclude=True)
    postgres_db: str | None = None
    postgres_user: str | None = None
    postgres_password: str | None = Field(default=None, repr=False, exclude=True)
    evaluation_database_path: Path = Path(__file__).resolve().parents[2] / "evaluation-data" / "twiggy-evaluation.sqlite3"
    auto_create_tables: bool = True
    auth_token_secret: str = Field(default="", repr=False, exclude=True)
    auth_token_ttl_seconds: int = 60 * 60 * 24
    average_travel_speed_kmh: float = Field(default=25.0, gt=0, le=120)
    order_confirmation_ttl_seconds: int = Field(default=600, ge=30, le=3600)
    mcp_internal_base_url: str = "http://127.0.0.1:8000"
    mcp_allowed_hosts: list[str] = Field(default_factory=lambda: ["localhost:8000", "127.0.0.1:8000"])
    mcp_allowed_origins: list[str] = Field(default_factory=list)
    gemini_api_key: str | None = Field(default=None, repr=False, exclude=True)
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = Field(default=30.0, ge=1, le=120)
    evaluation_rpm: int = Field(default=4, ge=1)
    evaluation_tpm: int | None = Field(default=None, ge=1)
    evaluation_max_retries: int = Field(default=2, ge=0, le=4)
    cors_allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True,
    )

    @model_validator(mode="after")
    def validate_production_signing_secret(self):
        if self.app_env.strip().casefold() in {"production", "prod"}:
            if _weak_signing_secret(self.auth_token_secret) or self.auth_token_secret == self.gemini_api_key:
                raise ValueError(
                    "Production requires a private, unique AUTH_TOKEN_SECRET of at least 32 characters. "
                    "Use a random value independent of provider credentials."
                )
        return self

    @model_validator(mode="after")
    def validate_mcp_transport(self):
        # Narrow legacy local port patterns without editing existing private .env files.
        if self.app_env.strip().casefold() in {"development", "test", "evaluation"}:
            self.mcp_allowed_hosts = [
                host[:-1] + "8000" if host in {"localhost:*", "127.0.0.1:*"} else host
                for host in self.mcp_allowed_hosts
            ]
        for host in self.mcp_allowed_hosts:
            if not re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::[0-9]{1,5})?", host):
                raise ValueError("MCP_ALLOWED_HOSTS requires exact hostnames with optional ports.")
        for origin in [self.mcp_internal_base_url, *self.mcp_allowed_origins]:
            parsed = urlsplit(origin)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or origin != f"{parsed.scheme}://{parsed.netloc}"
                    or parsed.username is not None or "*" in origin or "\\" in origin
                    or any(c.isspace() for c in origin)):
                raise ValueError("MCP URLs must be exact HTTP(S) origins without credentials, paths or wildcards.")
            try:
                authority = httpx.URL(origin).netloc.decode("ascii")
            except httpx.InvalidURL:
                raise ValueError("Invalid MCP host or port.") from None
            if authority != parsed.netloc:
                raise ValueError("Use canonical MCP origins without explicit default ports.")
        if urlsplit(self.mcp_internal_base_url).netloc not in self.mcp_allowed_hosts:
            raise ValueError("MCP_INTERNAL_BASE_URL must have an exact Host entry in MCP_ALLOWED_HOSTS.")
        return self

    @property
    def production(self) -> bool:
        return self.app_env.strip().casefold() in {"production", "prod"}

    def validate_deployment(self) -> None:
        """Startup boundary for HTTP, migration and importer processes."""
        if self.app_env.casefold() not in {"development", "test", "evaluation"} and not self.production:
            raise ValueError("Unknown APP_ENV. Use development, test, evaluation or production.")
        if not self.production:
            return
        required = {"mcp_allowed_hosts", "mcp_internal_base_url", "mcp_allowed_origins",
                    "cors_allowed_origins", "gemini_model", "auto_create_tables"}
        missing = required - self.model_fields_set
        if missing:
            raise ValueError("Set explicit production options: " + ", ".join(sorted(k.upper() for k in missing)))
        if self.auto_create_tables:
            raise ValueError("Set AUTO_CREATE_TABLES=false and run Alembic before starting production.")

        def placeholder(value: str) -> bool:
            compact = re.sub(r"[^a-z0-9]", "", value.casefold())
            return (not value or any(c.isspace() for c in value) or
                    any(marker in compact for marker in (
                        "replace", "placeholder", "changeme", "example", "yourkey", "yourapi",
                        "yourgemini", "dummy", "password", "inserthere", "offlinetest", "changethis")))

        key = self.gemini_api_key or ""
        if placeholder(key) or len(key) < 24 or len(set(key)) < 8 or placeholder(self.gemini_model):
            raise ValueError("Set a private GEMINI_API_KEY and a valid GEMINI_MODEL.")
        for origin in [self.mcp_internal_base_url, *self.mcp_allowed_origins, *self.cors_allowed_origins]:
            try:
                parsed = urlsplit(origin)
                authority = httpx.URL(origin).netloc.decode("ascii")
            except (ValueError, httpx.InvalidURL):
                raise ValueError("Invalid production MCP or CORS origin.") from None
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or origin != "https://" + parsed.netloc or "*" in origin
                    or authority != parsed.netloc or placeholder(parsed.netloc) or "\\" in origin):
                raise ValueError("Production MCP and CORS origins require exact HTTPS deployment URLs.")
        if any(placeholder(host) for host in self.mcp_allowed_hosts):
            raise ValueError("Replace sample MCP_ALLOWED_HOSTS with deployment hosts.")
        if "database_url" not in self.model_fields_set:
            if not (self.postgres_db and self.postgres_user and self.postgres_password):
                raise ValueError("Configure PostgreSQL via DATABASE_URL or the three Compose POSTGRES_* settings.")
            # SQLAlchemy escapes reserved characters in passwords before building the DSN.
            self.database_url = URL.create(
                "postgresql+psycopg", username=self.postgres_user, password=self.postgres_password,
                host="db", port=5432, database=self.postgres_db,
            ).render_as_string(hide_password=False)
        try:
            url = make_url(self.database_url)
        except Exception:
            raise ValueError("Invalid PostgreSQL DATABASE_URL.") from None
        password = url.password or ""
        if (url.drivername != "postgresql+psycopg" or not url.host or not url.database or not url.username
                or placeholder(password) or len(password) < 16 or len(set(password)) < 8
                or password in {key, self.auth_token_secret}):
            raise ValueError("Use postgresql+psycopg with a dedicated user, database and independent private password.")

    def validate_evaluation_database(self) -> None:
        """Fail closed if evaluation mode is pointed at any other database."""
        if self.app_env.casefold() != "evaluation":
            return
        approved_path = Path(__file__).resolve().parents[2] / "evaluation-data" / "twiggy-evaluation.sqlite3"
        if self.evaluation_database_path.resolve() != approved_path.resolve():
            raise RuntimeError("EVALUATION_DATABASE_PATH must be the dedicated backend/evaluation-data SQLite file.")
        url = make_url(self.database_url)
        if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
            raise RuntimeError("Evaluation environment requires its dedicated file-backed SQLite database.")
        configured_path = Path(url.database).resolve()
        if configured_path != approved_path.resolve():
            raise RuntimeError("Evaluation DATABASE_URL does not match EVALUATION_DATABASE_PATH.")

    @property
    def database_backend(self) -> str:
        return make_url(self.database_url).get_backend_name()

    @property
    def database_name(self) -> str | None:
        url = make_url(self.database_url)
        if url.get_backend_name() == "sqlite" and url.database:
            return Path(url.database).name
        return url.database

    @property
    def isolated_evaluation_database(self) -> bool:
        try:
            self.validate_evaluation_database()
        except (RuntimeError, ValueError):
            return False
        return self.app_env.casefold() == "evaluation"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_deployment()
    return settings
