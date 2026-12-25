"""Online migrations use the same validated settings as the application."""
from alembic import context
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import NullPool

from app import models  # noqa: F401 - register all application tables
from app.core.config import get_settings
from app.database.base import Base

settings = get_settings()
settings.validate_evaluation_database()
if settings.app_env.casefold() == "evaluation":
    raise RuntimeError("Migrations are disabled on the evaluation database.")

engine = create_engine(settings.database_url, poolclass=NullPool, hide_parameters=True)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        tables = set(inspect(connection).get_table_names())
        if tables.intersection(Base.metadata.tables) and not context.get_context().get_current_revision():
            raise RuntimeError("Unversioned application tables detected. Back up and review the schema before adoption.")
        context.run_migrations()
engine.dispose()
