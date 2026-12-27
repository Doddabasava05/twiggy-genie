"""Local, disposable menu demo. Run in a fresh process, never as a production app."""
import argparse
from contextlib import chdir, contextmanager
from datetime import datetime, time
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
import uvicorn

from app.core.config import Settings, get_settings
from app.services.availability_clock import IST, clock as availability_clock

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
HOST = "127.0.0.1"
PORT = 8765
ORIGIN = f"http://{HOST}:{PORT}"


def ist_time(value: str) -> time:
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise argparse.ArgumentTypeError("Use HH:MM in IST, for example 12:00.")
    return time.fromisoformat(value)


def build_ui(output: Path) -> None:
    node = shutil.which("node")
    vite = FRONTEND / "node_modules/vite/bin/vite.js"
    if not node or not vite.is_file():
        raise SystemExit("Install Node and run npm ci in frontend/ before launching the demo.")
    subprocess.run(
        [node, str(vite), "build", "--outDir", str(output)],
        cwd=FRONTEND, check=True, env={**os.environ, "VITE_API_BASE_URL": "/"},
    )


@contextmanager
def demo(clock: time, *, container: bool = False):
    # Only this standalone process can select a clock. No app setting or HTTP override.
    if get_settings.cache_info().currsize or "app.database.session" in sys.modules:
        raise RuntimeError("Launch the demo in a fresh Python process.")
    fixed = datetime.combine(datetime.now(IST).date(), clock, tzinfo=IST)
    with TemporaryDirectory(prefix="twiggy-demo-") as folder, chdir(folder):
        root = Path.cwd()
        # No project .env in this working directory. Discard inherited app configuration.
        for key in list(os.environ):
            if key.lower() in Settings.model_fields:
                del os.environ[key]
        if container:
            if not Path("/.dockerenv").is_file() or not Path("/demo").is_mount():
                raise RuntimeError("Container demo needs a dedicated volume mounted at /demo.")
            ui, data = Path("/ui"), Path("/demo")
        else:
            ui, data = root / "ui", root
            build_ui(ui)
        db_path = data / "demo.sqlite3"
        marker = data / ".twiggy-demo-v1"
        if db_path.is_symlink() or (db_path.exists() and not marker.is_file()):
            raise RuntimeError("Refusing to use an unidentified database.")
        allowed_hosts = [f"{HOST}:{PORT}", "localhost:9443"] if container else [f"{HOST}:{PORT}"]
        origins = [ORIGIN, "https://localhost:9443"] if container else [ORIGIN]
        os.environ.update(
            APP_NAME="Twiggy Genie Local Demo", APP_ENV="development",
            DATABASE_URL=f"sqlite:///{db_path.as_posix()}", AUTH_TOKEN_SECRET=secrets.token_urlsafe(48),
            AUTO_CREATE_TABLES="false", GEMINI_API_KEY="", MCP_INTERNAL_BASE_URL=ORIGIN,
            MCP_ALLOWED_HOSTS=json.dumps(allowed_hosts), MCP_ALLOWED_ORIGINS=json.dumps(origins),
            CORS_ALLOWED_ORIGINS=json.dumps(origins),
        )
        from app.database.session import engine, SessionLocal
        from app.database.base import Base
        from scripts.import_dataset import DATA_DIR, import_dataset
        from app.main import app

        try:
            if (engine.url.drivername != "sqlite" or Path(engine.url.database).resolve() != db_path
                    or get_settings().gemini_api_key or get_settings().production):
                raise RuntimeError("Refusing to start outside a fresh, offline SQLite demo.")
            marker.touch()
            Base.metadata.create_all(engine)
            with SessionLocal() as db:
                summary = import_dataset(Path("/dataset") if container else DATA_DIR, db)
                print("Verified demo catalog:", summary["restaurant_count"], "restaurants,", summary["dish_count"], "dishes")
            yield demo_site(app, ui, fixed)
        finally:
            engine.dispose()


class DemoClock:
    def __init__(self, app, instant: datetime):
        self.app = app
        self.instant = instant

    async def __call__(self, scope, receive, send):
        token = availability_clock.set(lambda: self.instant)
        try:
            await self.app(scope, receive, send)
        finally:
            availability_clock.reset(token)


def demo_site(app, ui: Path, fixed: datetime, *, public_host: str | None = None) -> Starlette:
    from app.api.agent_routes import get_genie_agent
    from scripts.demo_assistant import DemoAssistant

    app.dependency_overrides[get_genie_agent] = DemoAssistant
    label = "Public contest simulator · Fictional catalog · No real orders or payments" if public_host else "Local demo"
    banner = ('<div style="background:#12382c;color:white;text-align:center;padding:8px;font:600 14px system-ui">'
              f'{label} · Simulated {fixed:%Y-%m-%d %H:%M} IST fixed · Synthetic accounts only · Twiggy Demo Genie — Offline Mode</div>')
    page = (ui / "index.html").read_text(encoding="utf-8").replace("<body>", '<body data-assistant="offline">' + banner)

    async def index(request):
        return HTMLResponse(page, headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
        })

    async def offline(request):
        return JSONResponse({"detail": "Evaluation tokens are disabled in this demo."}, status_code=404)

    site = Starlette(lifespan=lambda _: app.router.lifespan_context(app), routes=[
        *(Route(path, index) for path in ("/", "/login", "/register", "/profile", "/orders")),
        Mount("/assets", app=StaticFiles(directory=ui / "assets")),
        Route("/api/eval/token", offline, methods=["POST"]),
        Mount("/", app=app),
    ])
    site.add_middleware(DemoClock, instant=fixed)
    site.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost", *([public_host] if public_host else [])])
    return site


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--time", type=ist_time, required=True, help="Fixed restaurant time in IST (HH:MM)")
    parser.add_argument("--container", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    with demo(args.time, container=args.container) as site:
        print(f"Disposable demo at {ORIGIN} | {args.time:%H:%M} IST | Ctrl+C to stop")
        uvicorn.run(site, host="0.0.0.0" if args.container else HOST, port=PORT,
                    workers=1, access_log=False, proxy_headers=False)
