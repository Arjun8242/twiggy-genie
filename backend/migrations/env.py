from alembic import context

from backend.app.catalog import models  # noqa: F401 (register catalog metadata)
from backend.app.commerce import models as commerce_models  # noqa: F401
from backend.app.config import database_url
from backend.app.db import Base, make_engine
from backend.app.identity import models as identity_models  # noqa: F401

config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(), target_metadata=target_metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()


def run_with_connection(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    existing_connection = config.attributes.get("connection")
    if existing_connection is not None:
        run_with_connection(existing_connection)
        return
    engine = make_engine()
    try:
        with engine.connect() as connection:
            run_with_connection(connection)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
