from __future__ import annotations

import logging
import re
from datetime import date
from functools import lru_cache
from urllib.parse import quote_plus

import pandas as pd
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import Engine

from src.companion.bill_mapping import (
    OPTIONAL_STATUS_COLUMNS,
    OPTIONAL_TENDER_COLUMNS,
    REQUIRED_COLUMNS,
    frames_to_bills,
    row_to_bill,
)
from src.companion.bills import PosBill
from src.companion.config import CompanionBillSettings, get_companion_bill_settings
from src.db.mssql_host import pick_mssql_server

logger = logging.getLogger("kcw.companion.mssql_bills")

_TABLE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")


def _quote_table_name(table_name: str) -> str:
    cleaned = table_name.strip().strip("[]")
    if not _TABLE_RE.fullmatch(cleaned):
        raise ValueError(
            "POS_MSSQL_BILLS_TABLE must look like TableName or schema.TableName"
        )
    return ".".join(f"[{part}]" for part in cleaned.split("."))


def build_mssql_odbc_url(settings: CompanionBillSettings) -> str:
    driver = settings.pos_mssql_driver
    odbc_str = (
        f"DRIVER={{{driver}}};"
        f"SERVER={pick_mssql_server(settings.pos_mssql_server)};"
        f"DATABASE={settings.pos_mssql_database};"
        f"UID={settings.pos_mssql_username};"
        f"PWD={settings.pos_mssql_password};"
        "TrustServerCertificate=yes;"
    )
    return "mssql+pyodbc:///?odbc_connect=" + quote_plus(odbc_str)


@lru_cache(maxsize=1)
def get_mssql_engine() -> Engine:
    settings = get_companion_bill_settings()
    if not settings.pos_mssql_server or not settings.pos_mssql_database:
        raise ValueError("POS_MSSQL_SERVER and POS_MSSQL_DATABASE are required")
    if not settings.pos_mssql_username:
        raise ValueError("POS_MSSQL_USERNAME is required")
    if not settings.pos_mssql_password:
        raise ValueError("POS_MSSQL_PASSWORD is required when POS_BILL_SOURCE=mssql")
    return create_engine(build_mssql_odbc_url(settings), pool_pre_ping=True)


def clear_mssql_engine_cache() -> None:
    get_mssql_engine.cache_clear()


def _select_columns_sql() -> str:
    # Same shape as the SIMAS CSV export; SALE is optional at the app layer
    # but expected on the bill-header table/view (NULL is fine).
    # CASHAMT/CHKAMT drive Companion cash vs QR list split (Part9 tender).
    cols = (
        list(REQUIRED_COLUMNS)
        + ["SALE"]
        + list(OPTIONAL_TENDER_COLUMNS)
        + list(OPTIONAL_STATUS_COLUMNS)
    )
    return ", ".join(f"[{c}]" for c in cols)


def _base_where_sql(
    *, today_only: bool, payout: bool = False, any_sign: bool = False
) -> str:
    clauses = [
        # Voided in Part9 — never list as unsent / returnable.
        "UPPER(LTRIM(RTRIM(COALESCE([CANCELED], '')))) <> 'Y'",
        "UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE 'TF%'",
        "UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE 'SA%'",
        "UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE '3SA%'",
    ]
    if any_sign:
        # Daily reconciliation: collect and payout bills, either tender state.
        clauses.extend(
            [
                "UPPER(LTRIM(RTRIM(COALESCE([CASHED], '')))) = 'Y'",
                "[AFTERTAX] <> 0",
            ]
        )
    elif payout:
        # Cash returns: any cashed negative bill (KCN, 6K, 5K, 8K, …).
        # Transfer and online CN subtypes stay off this list.
        clauses.extend(
            [
                "[AFTERTAX] < 0",
                "UPPER(LTRIM(RTRIM(COALESCE([CASHED], '')))) = 'Y'",
                "UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE 'CNTF%'",
                "UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE '3CNTF%'",
                "UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE 'CNTAD%'",
                "UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE '3CNTAD%'",
            ]
        )
    else:
        clauses.extend(
            [
                "UPPER(LTRIM(RTRIM(COALESCE([CASHED], '')))) = 'Y'",
                # Collect = positive amounts only. Zero is not payable
                # (Tiger rejects QR amount 0). Negatives are the payout list.
                "[AFTERTAX] > 0",
            ]
        )
    if today_only:
        # Assumes SQL Server local clock matches shop timezone (Thailand).
        clauses.append("CONVERT(date, [BILLDATE]) = CONVERT(date, GETDATE())")
    return " AND ".join(clauses)


def list_mssql_bills(
    settings: CompanionBillSettings | None = None,
    *,
    engine: Engine | None = None,
) -> list[PosBill]:
    settings = settings or get_companion_bill_settings()
    if not settings.pos_mssql_bills_table:
        raise ValueError("POS_MSSQL_BILLS_TABLE is required when POS_BILL_SOURCE=mssql")

    table_sql = _quote_table_name(settings.pos_mssql_bills_table)
    today_only = settings.pos_bills_mode == "today"
    limit = int(settings.pos_bills_limit)

    sql = text(
        f"""
        SELECT TOP ({limit})
            {_select_columns_sql()}
        FROM {table_sql}
        WHERE {_base_where_sql(today_only=today_only, payout=False)}
        ORDER BY [BILLDATE] DESC, [BILLTIME] DESC
        """
    )

    eng = engine or get_mssql_engine()
    frame = pd.read_sql(sql, eng)
    if frame.empty:
        return []
    return frames_to_bills(frame, kind="collect")


def list_mssql_cn_bills(
    settings: CompanionBillSettings | None = None,
    *,
    engine: Engine | None = None,
) -> list[PosBill]:
    settings = settings or get_companion_bill_settings()
    if not settings.pos_mssql_bills_table:
        raise ValueError("POS_MSSQL_BILLS_TABLE is required when POS_BILL_SOURCE=mssql")

    table_sql = _quote_table_name(settings.pos_mssql_bills_table)
    today_only = settings.pos_bills_mode == "today"
    limit = int(settings.pos_bills_limit)

    sql = text(
        f"""
        SELECT TOP ({limit})
            {_select_columns_sql()}
        FROM {table_sql}
        WHERE {_base_where_sql(today_only=today_only, payout=True)}
        ORDER BY [BILLDATE] DESC, [BILLTIME] DESC
        """
    )

    eng = engine or get_mssql_engine()
    frame = pd.read_sql(sql, eng)
    if frame.empty:
        return []
    return frames_to_bills(frame, kind="payout")


def list_mssql_bills_for_day(
    day: date,
    settings: CompanionBillSettings | None = None,
    *,
    engine: Engine | None = None,
) -> list[PosBill]:
    """Every cashed, non-voided bill (collect and payout) dated ``day``.

    Read-only feed for the daily reconciliation. Uses the same exclusions as the
    Companion lists (no TF/SA, no CANCELED) but keeps both signs so net sales can
    be computed. No row limit: a truncated day would fake a mismatch.
    """
    settings = settings or get_companion_bill_settings()
    if not settings.pos_mssql_bills_table:
        raise ValueError("POS_MSSQL_BILLS_TABLE is required for the Part9 sales source")

    table_sql = _quote_table_name(settings.pos_mssql_bills_table)
    where_sql = _base_where_sql(today_only=False, any_sign=True)
    sql = text(
        f"""
        SELECT {_select_columns_sql()}
        FROM {table_sql}
        WHERE {where_sql}
          AND CONVERT(date, [BILLDATE]) = :day
        ORDER BY [BILLDATE] ASC, [BILLTIME] ASC
        """
    )
    eng = engine or get_mssql_engine()
    frame = pd.read_sql(sql, eng, params={"day": day})
    if frame.empty:
        return []
    return frames_to_bills(frame)


def get_mssql_bill(
    pos_bill_id: str,
    settings: CompanionBillSettings | None = None,
    *,
    engine: Engine | None = None,
) -> PosBill | None:
    settings = settings or get_companion_bill_settings()
    if not settings.pos_mssql_bills_table:
        raise ValueError("POS_MSSQL_BILLS_TABLE is required when POS_BILL_SOURCE=mssql")

    table_sql = _quote_table_name(settings.pos_mssql_bills_table)
    # Lookup by id without CASHED/PAID list filters so pay + voucher actions work.
    sql = text(
        f"""
        SELECT TOP (1)
            {_select_columns_sql()}
        FROM {table_sql}
        WHERE UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE 'TF%'
          AND UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE 'SA%'
          AND UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) NOT LIKE '3SA%'
          AND LTRIM(RTRIM(CONVERT(varchar(64), [ID]))) = :pos_bill_id
        """
    )
    eng = engine or get_mssql_engine()
    frame = pd.read_sql(sql, eng, params={"pos_bill_id": str(pos_bill_id).strip()})
    if frame.empty:
        return None
    return row_to_bill(frame.iloc[0])


def list_mssql_canceled_bill_ids(
    pos_bill_ids: list[str],
    settings: CompanionBillSettings | None = None,
    *,
    engine: Engine | None = None,
) -> set[str]:
    """Subset of ``pos_bill_ids`` that Part9 now marks CANCELED = 'Y'."""
    ids = [str(i).strip() for i in pos_bill_ids if str(i).strip()]
    if not ids:
        return set()
    settings = settings or get_companion_bill_settings()
    if not settings.pos_mssql_bills_table:
        raise ValueError("POS_MSSQL_BILLS_TABLE is required when POS_BILL_SOURCE=mssql")

    table_sql = _quote_table_name(settings.pos_mssql_bills_table)
    sql = text(
        f"""
        SELECT LTRIM(RTRIM(CONVERT(varchar(64), [ID]))) AS [ID]
        FROM {table_sql}
        WHERE LTRIM(RTRIM(CONVERT(varchar(64), [ID]))) IN :ids
          AND UPPER(LTRIM(RTRIM(COALESCE([CANCELED], '')))) = 'Y'
        """
    ).bindparams(bindparam("ids", expanding=True))

    eng = engine or get_mssql_engine()
    frame = pd.read_sql(sql, eng, params={"ids": ids})
    if frame.empty:
        return set()
    return {str(v).strip() for v in frame["ID"].tolist()}


def list_mssql_tr_transfer_bills(
    settings: CompanionBillSettings | None = None,
    *,
    engine: Engine | None = None,
) -> list[PosBill]:
    """SQL mirror of ``PosBill.is_tr_transfer``."""
    settings = settings or get_companion_bill_settings()
    if not settings.pos_mssql_bills_table:
        raise ValueError("POS_MSSQL_BILLS_TABLE is required when POS_BILL_SOURCE=mssql")

    table_sql = _quote_table_name(settings.pos_mssql_bills_table)
    today_only = settings.pos_bills_mode == "today"
    limit = int(settings.pos_bills_limit)
    sql = text(
        f"""
        SELECT TOP ({limit})
            {_select_columns_sql()}
        FROM {table_sql}
        WHERE {_base_where_sql(today_only=today_only, payout=False)}
          AND [CHKAMT] > 0
          AND UPPER(LTRIM(RTRIM(COALESCE([BILLNO], '')))) LIKE 'TR[0-9]%'
        ORDER BY [BILLDATE] DESC, [BILLTIME] DESC
        """
    )
    eng = engine or get_mssql_engine()
    frame = pd.read_sql(sql, eng)
    if frame.empty:
        return []
    return [b for b in frames_to_bills(frame, kind="collect") if b.is_tr_transfer()]
