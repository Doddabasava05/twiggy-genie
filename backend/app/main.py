import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.api.routes import router as api_router
from app.api.commerce_routes import router as commerce_router
from app.api.agent_routes import router as agent_router
from app.database.base import Base
from app.database.session import engine, SessionLocal
from app.models import *  # noqa: F403 - registers mapped tables on Base metadata
from app.schemas.health import HealthResponse
from fastapi.routing import Mount
from app.mcp_server import server as mcp_server

configure_logging()
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_evaluation_database()
    if settings.app_env.casefold() == "evaluation":
        settings.evaluation_database_path.parent.mkdir(parents=True, exist_ok=True)
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
    if settings.production:
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
        from pathlib import Path

        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        head = ScriptDirectory.from_config(config).get_current_head()
        with engine.connect() as connection:
            if MigrationContext.configure(connection).get_current_revision() != head:
                raise RuntimeError("Database schema is not current. Run alembic upgrade head.")
    logger.info("Application startup complete")
    runtime = mcp_server.runtime_server_for_startup()
    mount = next(route for route in app.router.routes if isinstance(route, Mount) and route.name == "mcp")
    mount.app = mcp_server.build_mcp_asgi_app(runtime)
    async with runtime.session_manager.run():
        yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(api_router)
app.include_router(commerce_router)
app.include_router(agent_router)


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return HealthResponse(
        status="ok", app=settings.app_name, database="ok", environment=settings.app_env,
        database_backend=settings.database_backend, database_name=settings.database_name,
        isolated_evaluation_database=settings.isolated_evaluation_database,
    )


# Mount last so existing REST routes continue to match first. The nested SDK route is exactly /mcp.
app.mount("/", mcp_server.build_mcp_asgi_app(mcp_server.mcp), name="mcp")
