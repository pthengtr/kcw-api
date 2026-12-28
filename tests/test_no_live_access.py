"""A test run must not reach PARTS9 / Supabase, even from a shell with production config."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import psycopg
import pytest

REPO = Path(__file__).resolve().parents[1]


def test_real_connections_are_refused():
    pyodbc = pytest.importorskip("pyodbc")
    for call in (
        lambda: pyodbc.connect("SERVER=KSS"),
        lambda: psycopg.connect("host=localhost"),
        lambda: psycopg.Connection.connect("host=localhost"),
        lambda: socket.create_connection(("127.0.0.1", 1433), timeout=1),
    ):
        with pytest.raises(ConnectionError, match="tests may not open real connections"):
            call()
    with pytest.raises(httpx.ConnectError):
        httpx.post("http://127.0.0.1:9/rest/v1/receipts", json={})


def test_production_config_is_ignored(tmp_path):
    """Same values in the shell and in .env, as on the HQ server."""
    live = {
        "HQ_RECEIVE_PIMAS_WRITE_ENABLED": "true",
        "SUPABASE_URL": "https://live.example",
        "SUPABASE_DB_HOST": "live.example",
        "POS_MSSQL_WRITER_USERNAME": "live_writer",
    }
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in live.items()))
    code = (
        "import runpy, sys; runpy.run_path(sys.argv[1]);"
        "from src.hq_receive.config import get_hq_receive_settings as hq;"
        "from src.transfer.config import get_transfer_settings as tr;"
        "from src.db.config import DB_HOST;"
        "print(hq().write_enabled, hq().supabase_url, tr().pos_mssql_writer_username or '-', DB_HOST)"
    )
    for env in (live, {}):
        out = subprocess.run(
            [sys.executable, "-c", code, str(REPO / "tests" / "conftest.py")],
            cwd=tmp_path, env={**os.environ, **env, "PYTHONPATH": str(REPO)},
            capture_output=True, text=True, check=True,
        ).stdout.split()
        assert out == ["False", "https://placeholder.supabase.co", "-", "localhost"]
