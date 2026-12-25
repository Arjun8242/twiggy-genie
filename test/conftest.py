import socket
from contextlib import contextmanager
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.catalog.importer import import_catalog
from backend.app.config import ROOT, dataset_path
from backend.app.db import make_engine
from backend.app.main import create_app


@pytest.fixture
def migrated_engine():
    admin = make_engine()
    schema = f"twiggy_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(
        admin.url,
        hide_parameters=True,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    try:
        config = Config(str(ROOT / "alembic.ini"))
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


@contextmanager
def _serve(engine, **options):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(engine, **options),
                log_level="warning",
                lifespan="on",
                ws="none",
            )
        )
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = monotonic() + 15
            while not server.started:
                if not worker.is_alive() or monotonic() >= deadline:
                    pytest.fail("Loopback MCP HTTP server did not start.")
                sleep(0.02)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=15)
            assert not worker.is_alive()


@pytest.fixture
def live_server(migrated_engine):
    import_catalog(migrated_engine, dataset_path())
    return lambda **options: _serve(migrated_engine, **options)


@pytest.fixture
def live_url(live_server):
    with live_server() as url:
        yield url
