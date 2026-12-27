"""Standalone public contest demo with a disposable synthetic SQLite catalog."""
from contextlib import chdir, contextmanager
from datetime import datetime, time
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from app.core.config import Settings
from app.services.availability_clock import IST
from scripts.contest_catalog import catalog
from scripts.run_demo import demo_site


@contextmanager
def contest_site(ui: Path, port: int, public_url: str):
    parsed = urlsplit(public_url)
    if parsed.scheme != "https" or not parsed.hostname or not parsed.hostname.endswith(".onrender.com") or public_url != f"https://{parsed.hostname}":
        raise ValueError("Set the exact HTTPS Render service origin")
    instant = datetime.combine(datetime.now(IST).date(), time(12), tzinfo=IST)
    with TemporaryDirectory(prefix="twiggy-contest-") as folder, chdir(folder):
        for key in list(os.environ):
            if key.lower() in Settings.model_fields:
                del os.environ[key]
        local = f"127.0.0.1:{port}"
        os.environ.update(
            APP_ENV="development", APP_NAME="Twiggy Genie Public Simulator",
            DATABASE_URL=f"sqlite:///{(Path(folder) / 'demo.sqlite3').as_posix()}",
            AUTH_TOKEN_SECRET=secrets.token_urlsafe(48), AUTO_CREATE_TABLES="false",
            GEMINI_API_KEY="", MCP_INTERNAL_BASE_URL=f"http://{local}",
            MCP_ALLOWED_HOSTS=json.dumps([local, parsed.hostname]),
            MCP_ALLOWED_ORIGINS=json.dumps([public_url]), CORS_ALLOWED_ORIGINS=json.dumps([public_url]),
        )
        from app.database.base import Base
        from app.database.session import engine, SessionLocal
        from app.main import app
        from scripts.import_dataset import _import_verified

        try:
            if engine.url.get_backend_name() != "sqlite":
                raise RuntimeError("Contest demo requires an isolated SQLite database")
            Base.metadata.create_all(engine)
            with SessionLocal() as db:
                summary = _import_verified(catalog(), db)
            print(f"Synthetic catalog ready: {summary['restaurant_count']} restaurants, {summary['dish_count']} dishes", flush=True)
            yield demo_site(app, ui, instant, public_host=parsed.hostname)
        finally:
            engine.dispose()


def main():
    port = int(os.environ.get("PORT", "10000"))
    with contest_site(Path("/ui"), port, os.environ["RENDER_EXTERNAL_URL"]) as site:
        uvicorn.run(site, host="0.0.0.0", port=port, workers=1, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
