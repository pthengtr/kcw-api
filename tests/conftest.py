import os
import socket

import dotenv
import psycopg
import pytest

# --- Tests never reach live systems -----------------------------------------------
# Shells on the HQ server carry the production config (write flags on), and .env holds
# it too. Tests ran with it and wrote into Supabase. Drop that config, then refuse every
# connection, so a test that forgets a mock fails or falls back instead of writing.
# This must stay above the first ``src`` import.
_LIVE_CONFIG = (
    "COMPANION_", "COUNTER_SALE_", "EXPENSE_CASH_", "HQ_", "KCW_", "KSS_", "LINE_", "ONLINE_SALE_",
    "OPENAI_", "PARTS9_", "PAY_NOTES_", "POS_", "PRODUCT_INSIGHTS_", "PUBLIC_BASE_URL",
    "QTYOH2_", "RECEIVE_NOTES_", "STOCK_CHECK_", "SUPABASE_", "SUPPORT_", "TAR_TRANSFER_",
    "TELEGRAM_", "TIGER_", "TO_BILL_", "TRANSFER_", "WORKER_",
)
for _name in [k for k in os.environ if k.startswith(_LIVE_CONFIG)]:
    del os.environ[_name]
dotenv.load_dotenv = lambda *_a, **_kw: False
dotenv.dotenv_values = lambda *_a, **_kw: {}  # what pydantic-settings reads env_file with


class LiveAccessBlocked(ConnectionError):
    """A test tried to open a real connection. Mock that call."""


def _blocked(*_args, **_kwargs):
    raise LiveAccessBlocked("tests may not open real connections — mock this call")


_socket_connect = socket.socket.connect


def _local_only_connect(self, address):
    if self.family == getattr(socket, "AF_UNIX", None):
        return _socket_connect(self, address)
    return _blocked()


socket.socket.connect = _local_only_connect  # Supabase REST, LINE, OpenAI, Tiger, printers
socket.socket.connect_ex = _local_only_connect
psycopg.connect = psycopg.Connection.connect = _blocked  # libpq does not use Python sockets
try:
    import pyodbc
except ImportError:  # no ODBC driver here, so PARTS9 is unreachable anyway
    pass
else:
    pyodbc.connect = _blocked

os.environ.update(
    {
        "TIGER_PAY_CLIENT_SECRET": "test-tiger-pay-secret",
        "TIGER_PAY_CLIENT_ID": "test-client-id",
        "TIGER_PAY_API_HOST": "",
        "SUPABASE_URL": "https://placeholder.supabase.co",
        "SUPABASE_DB_URL": "https://placeholder.supabase.co",
        "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key",
        "TIGER_PAY_MAX_BODY_BYTES": "5242880",
        "OPENAI_API_KEY": "placeholder",
        "SUPABASE_DB_HOST": "localhost",
        "SUPABASE_DB_PORT": "5432",
        "SUPABASE_DB_PASSWORD": "placeholder",
        "COMPANION_REQUIRE_LINE_AUTH": "false",
        "STOCK_CHECK_TOKEN_SECRET": "test-stock-check-secret",
    }
)

from src.tiger_pay.config import get_tiger_pay_settings

get_tiger_pay_settings.cache_clear()

@pytest.fixture(autouse=True)
def reset_tiger_pay_caches():
    get_tiger_pay_settings.cache_clear()
    from src.tiger_pay.client import get_tiger_pay_supabase_client
    from src.tiger_pay.open_api import get_open_api_client
    from src.tiger_pay.voucher_api import get_voucher_api_client

    get_tiger_pay_supabase_client.cache_clear()
    get_open_api_client.cache_clear()
    get_voucher_api_client.cache_clear()
    yield
    get_tiger_pay_settings.cache_clear()
    get_tiger_pay_supabase_client.cache_clear()
    get_open_api_client.cache_clear()
    get_voucher_api_client.cache_clear()


@pytest.fixture(autouse=True)
def no_external_transfer_guard_by_default(monkeypatch):
    """Cash/QR send guards hit Supabase; tests use a MagicMock engine."""
    from src.tiger_pay import external_transfer_repos

    monkeypatch.setattr(
        external_transfer_repos,
        "has_recorded_external_transfer",
        lambda engine, pos_bill_id: False,
    )
    from src.tiger_pay import tr_transfer_qr_repos

    monkeypatch.setattr(
        tr_transfer_qr_repos, "has_pending_tr_qr", lambda engine, pos_bill_id: False
    )
    monkeypatch.setattr(
        tr_transfer_qr_repos, "list_pending_by_bill_ids", lambda engine, bill_ids: {}
    )
    yield


@pytest.fixture(autouse=True)
def no_bill_process_lock_by_default(monkeypatch):
    """Bill locks hit Supabase; tests use a MagicMock engine."""
    from src.tiger_pay import bill_lock

    monkeypatch.setattr(
        bill_lock,
        "acquire_bill_process_lock",
        lambda *args, **kwargs: "test-bill-lock",
    )
    monkeypatch.setattr(
        bill_lock,
        "release_bill_process_lock",
        lambda *args, **kwargs: None,
    )
    yield
