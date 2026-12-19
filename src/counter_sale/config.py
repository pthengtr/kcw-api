from __future__ import annotations

import os
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class CounterSaleSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    counter_sale_enabled: bool = Field(default=True, validation_alias="COUNTER_SALE_ENABLED")
    counter_sale_branch: str = Field(
        default="",
        validation_alias="COUNTER_SALE_BRANCH",
        description="HQ or SYP; falls back to STOCK_CHECK_BRANCH",
    )
    counter_sale_listen_port: int = Field(
        default=8798, validation_alias="COUNTER_SALE_LISTEN_PORT"
    )
    counter_sale_public_base_url: str = Field(
        default="", validation_alias="COUNTER_SALE_PUBLIC_BASE_URL"
    )
    counter_sale_tailscale_base_url: str = Field(
        default="", validation_alias="COUNTER_SALE_TAILSCALE_BASE_URL"
    )
    counter_sale_write_enabled: bool = Field(
        default=False, validation_alias="COUNTER_SALE_WRITE_ENABLED"
    )
    counter_sale_catchall_bcode: str = Field(
        default="",
        validation_alias="COUNTER_SALE_CATCHALL_BCODE",
        description="Dedicated ICMAS BCODE for special-order sales",
    )
    companion_public_base_url: str = Field(
        default="", validation_alias="COMPANION_PUBLIC_BASE_URL"
    )
    receive_notes_public_base_url: str = Field(
        default="", validation_alias="RECEIVE_NOTES_PUBLIC_BASE_URL"
    )
    hq_po_public_base_url: str = Field(default="", validation_alias="HQ_PO_PUBLIC_BASE_URL")

    stock_check_branch: str = Field(default="HQ", validation_alias="STOCK_CHECK_BRANCH")
    stock_check_token_secret: str = Field(default="", validation_alias="STOCK_CHECK_TOKEN_SECRET")
    stock_check_token_ttl_seconds: int = Field(
        default=86400, validation_alias="STOCK_CHECK_TOKEN_TTL_SECONDS"
    )

    supabase_url: str = Field(default="", validation_alias="SUPABASE_URL")
    supabase_service_role_key: str = Field(default="", validation_alias="SUPABASE_SERVICE_ROLE_KEY")

    @property
    def token_secret(self) -> str:
        return (self.stock_check_token_secret or "").strip()

    @property
    def branch(self) -> str:
        raw = (self.counter_sale_branch or self.stock_check_branch or "HQ").strip().upper()
        return raw if raw in {"HQ", "SYP"} else "HQ"

    @property
    def catchall_bcode(self) -> str:
        return (self.counter_sale_catchall_bcode or os.getenv("COUNTER_SALE_CATCHALL_BCODE") or "").strip()


@lru_cache
def get_counter_sale_settings() -> CounterSaleSettings:
    return CounterSaleSettings()
