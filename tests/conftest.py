import os

import pytest

os.environ.setdefault("TIGER_PAY_CLIENT_SECRET", "test-tiger-pay-secret")
os.environ.setdefault("TIGER_PAY_CLIENT_ID", "test-client-id")
os.environ.setdefault("TIGER_PAY_API_HOST", "")
os.environ.setdefault("SUPABASE_URL", "https://placeholder.supabase.co")
os.environ.setdefault("SUPABASE_DB_URL", "https://placeholder.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
os.environ.setdefault("TIGER_PAY_MAX_BODY_BYTES", "5242880")
os.environ.setdefault("OPENAI_API_KEY", "placeholder")
os.environ.setdefault("SUPABASE_DB_HOST", "localhost")
os.environ.setdefault("SUPABASE_DB_PASSWORD", "placeholder")
os.environ["COMPANION_REQUIRE_LINE_AUTH"] = "false"
os.environ.setdefault("STOCK_CHECK_TOKEN_SECRET", "test-stock-check-secret")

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
