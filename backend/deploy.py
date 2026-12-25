"""Migrate and seed the isolated simulation database before serving traffic."""

import os
from logging import getLogger

import uvicorn
from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.catalog.importer import CatalogImportError, import_catalog
from backend.app.config import ROOT, dataset_path
from backend.app.db import make_engine

logger = getLogger(__name__)


def prepare_database() -> None:
    engine = make_engine()
    try:
        with engine.connect() as connection:
            # A session-level lock covers migration and seeding across service starts.
            connection.execute(text("SELECT pg_advisory_lock(92743205)"))
            connection.commit()
            try:
                config = Config(str(ROOT / "alembic.ini"))
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
                import_catalog(engine, dataset_path())
            finally:
                connection.rollback()
                connection.execute(text("SELECT pg_advisory_unlock(92743205)"))
                connection.commit()
    finally:
        engine.dispose()


def main() -> None:
    try:
        prepare_database()
    except (CatalogImportError, CommandError, SQLAlchemyError, ValueError):
        logger.error(
            "Deployment database preparation failed. Check the database and fixture configuration."
        )
        raise SystemExit(1) from None
    uvicorn.run(
        "backend.app.main:app",
        host=os.getenv("TWIGGY_BIND_HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
        access_log=False,
    )


if __name__ == "__main__":
    main()
