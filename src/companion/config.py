from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"

DEFAULT_CSV_PATH = (
    r"G:\Shared drives\KCW-Data\kcw_analytics\01_raw\raw_hq_simas_sales_bills.csv"
)


class CompanionBillSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        populate_by_name=True,
    )

    # mock | csv | mssql
    pos_bill_source: str = Field(default="mock", validation_alias="POS_BILL_SOURCE")
    pos_bills_csv_path: str = Field(
        default=DEFAULT_CSV_PATH,
        validation_alias="POS_BILLS_CSV_PATH",
    )
    # latest = newest N matching rows (testing)
    # today = only today's bills (production-shaped)
    pos_bills_mode: str = Field(default="latest", validation_alias="POS_BILLS_MODE")
    pos_bills_limit: int = Field(default=10, validation_alias="POS_BILLS_LIMIT")

    # Local SIMAS / SQL Server (used when POS_BILL_SOURCE=mssql)
    pos_mssql_server: str = Field(default="KSS", validation_alias="POS_MSSQL_SERVER")
    pos_mssql_database: str = Field(default="PARTS9", validation_alias="POS_MSSQL_DATABASE")
    pos_mssql_username: str = Field(default="python_reader", validation_alias="POS_MSSQL_USERNAME")
    pos_mssql_password: str = Field(default="", validation_alias="POS_MSSQL_PASSWORD")
    pos_mssql_driver: str = Field(
        default="ODBC Driver 17 for SQL Server",
        validation_alias="POS_MSSQL_DRIVER",
    )
    # Example: dbo.SalesBills  (set to your real bill-header table/view)
    pos_mssql_bills_table: str = Field(default="", validation_alias="POS_MSSQL_BILLS_TABLE")

    # Daily reconciliation (src/tiger_pay/reconciliation.py).
    # Sales system feeding it: parts9 today; a "v2" adapter plugs in later.
    recon_sales_source: str = Field(default="parts9", validation_alias="RECON_SALES_SOURCE")
    # Comma-separated bill-number prefixes of counter-cash sales that never go
    # through Tiger. Empty = no bill is assumed to be front cash.
    recon_front_cash_prefixes: str = Field(
        default="", validation_alias="RECON_FRONT_CASH_PREFIXES"
    )

    # Static K SHOP Thai QR of the HQ company account; amount is filled per bill.
    kshop_qr_template: str = Field(
        default=(
            "00020101021130810016A00000067701011201150107536000315010214"
            "KB0000020912340320KPS004KB00000209123431690016A000000677010113"
            "01030040214KB0000020912340420KPS004KB00000209123453037645802TH63042231"
        ),
        validation_alias="KSHOP_QR_TEMPLATE",
    )
    kshop_qr_payee_name: str = Field(
        default="บจก. เกียรติชัยอะไหล่ยนต์ 2007",
        validation_alias="KSHOP_QR_PAYEE_NAME",
    )

    @field_validator("pos_bill_source", "pos_bills_mode", "recon_sales_source")
    @classmethod
    def normalize_choice(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator(
        "pos_bills_csv_path",
        "pos_mssql_server",
        "pos_mssql_database",
        "pos_mssql_username",
        "pos_mssql_password",
        "pos_mssql_driver",
        "pos_mssql_bills_table",
        "recon_front_cash_prefixes",
    )
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip().strip('"').strip("'")

    @field_validator("pos_bills_limit")
    @classmethod
    def positive_limit(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("must be greater than zero")
        return value


def front_cash_prefixes(settings: CompanionBillSettings) -> tuple[str, ...]:
    return tuple(
        p.strip().upper()
        for p in settings.recon_front_cash_prefixes.split(",")
        if p.strip()
    )


@lru_cache
def get_companion_bill_settings() -> CompanionBillSettings:
    return CompanionBillSettings()
