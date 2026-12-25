import asyncio
import socket

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from backend.app.main import create_app
from scripts.qualify_mcp import QualificationError, check_server_logs, qualify


@pytest.mark.postgres
def test_database_readiness_tracks_connection_health(migrated_engine):
    with TestClient(create_app(migrated_engine, simulator_interval=3600)) as api:
        ready = api.get("/health")
        assert ready.status_code == 200
        assert ready.json() == {"status": "ok"}

    with socket.socket() as unserved:
        unserved.bind(("127.0.0.1", 0))
        unavailable = create_engine(
            migrated_engine.url.set(host="127.0.0.1", port=unserved.getsockname()[1]),
            connect_args={"connect_timeout": 2},
            hide_parameters=True,
        )
        try:
            with TestClient(create_app(unavailable, simulator_interval=3600)) as api:
                ready = api.get("/health")
                assert ready.status_code == 503
                assert ready.json() == {"status": "unavailable"}
        finally:
            unavailable.dispose()


@pytest.mark.parametrize("content", [b"", b" \n\t", b"previous run\n"])
def test_empty_or_unchanged_log_exports_fail(tmp_path, content):
    export = tmp_path / "server.log"
    export.write_bytes(content)
    offset = len(content) if content == b"previous run\n" else 0

    with pytest.raises(QualificationError, match="no entries from this run"):
        check_server_logs({export: offset}, ("synthetic-confirmation",))


def test_sanitized_log_check_scans_appended_entries(tmp_path):
    export = tmp_path / "server.log"
    secret = "synthetic-confirmation"
    previous = f"Entry from previous run: {secret}\n".encode()
    export.write_bytes(previous + b"Fresh sanitized entry\n")
    offsets = {export: len(previous)}
    check_server_logs(offsets, (secret,))

    with export.open("ab") as log:
        log.write(secret.encode())
    with pytest.raises(QualificationError, match="A sensitive value appeared") as error:
        check_server_logs(offsets, (secret,))
    assert secret not in str(error.value)


@pytest.mark.postgres
def test_mcp_qualification_over_loopback(live_url, capsys):
    asyncio.run(qualify(live_url, []))
    output = capsys.readouterr().out
    assert "Eight required tools" in output
    assert "not checked (no server logs supplied)" in output
