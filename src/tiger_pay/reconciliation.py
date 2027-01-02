"""Daily Tiger Pay ↔ sales-system reconciliation (สรุปกระทบยอดรายวัน).

Read-only. It never touches payments, the Z-report (``cash_inventory``) or any
stored daily close.

Three layers, so the sales system can change without touching the maths:

* sales feed   – ``src/companion/sales_source.py`` (PARTS9 today, V2 later)
* Tiger feed   – ``fetch_tiger_day`` below (Supabase ``tiger_pay`` tables)
* calculation  – ``reconcile`` (pure functions, no I/O)

Sign convention: ``diff = tiger - sales``. Sales-only bills therefore push the
difference negative; front cash and external transfers are the amounts that
legitimately explain that gap, and ``rounding`` is the (signed) satang that
Tiger floors/ceils to whole baht on bills present on both sides::

    remaining = diff_before + front_cash + external_transfer + tr_qr - rounding

``matched`` is only ever returned when both feeds were read in full, nothing is
still pending, and ``remaining`` is zero.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.companion.config import front_cash_prefixes, get_companion_bill_settings
from src.companion.sales_source import (
    SalesLine,
    SalesSource,
    SalesSourceError,
    get_sales_source,
)
from src.tiger_pay import (
    cash_repos,
    cloud_qr_repos,
    external_transfer_repos,
    repos,
    voucher_repos,
)
from src.tiger_pay.config import get_tiger_pay_settings
from src.tiger_pay.normalize import BANGKOK_TZ

logger = logging.getLogger("kcw.tiger_pay.reconciliation")

_CENT = Decimal("0.01")
_ZERO = Decimal("0")
_ONE_BAHT = Decimal("1")

GROUP_MATCHED = "matched"
GROUP_ROUNDING = "rounding"
GROUP_FRONT_CASH = "front_cash"
GROUP_EXTERNAL = "external_transfer"
GROUP_TR_QR = "tr_qr"
GROUP_MISSING_TIGER = "missing_tiger"
GROUP_TIGER_ONLY = "tiger_only"
GROUP_AMOUNT_MISMATCH = "amount_mismatch"

GROUP_LABELS = {
    GROUP_MATCHED: "ตรงกัน",
    GROUP_ROUNDING: "ปัดเศษ",
    GROUP_FRONT_CASH: "เงินสดหน้าร้าน",
    GROUP_EXTERNAL: "โอนนอกระบบ",
    GROUP_TR_QR: "QR โอนบิล TR (K SHOP)",
    GROUP_MISSING_TIGER: "มียอดขาย ไม่พบใน Tiger",
    GROUP_TIGER_ONLY: "มีใน Tiger ไม่พบยอดขายของวันนี้",
    GROUP_AMOUNT_MISMATCH: "ยอดไม่ตรงกัน",
}
_REMAINING_GROUPS = (GROUP_MISSING_TIGER, GROUP_TIGER_ONLY, GROUP_AMOUNT_MISMATCH)


@dataclass(frozen=True)
class TigerLine:
    """Tiger-side money for one bill. ``amount`` is signed (CN vouchers negative)."""

    bill_id: str
    bill_number: str
    amount: Decimal
    kind: str  # device | cloud_qr | cn_voucher


@dataclass
class TigerDay:
    lines: list[TigerLine] = field(default_factory=list)
    # Anything that stops us from claiming the day is fully verified.
    issues: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Tiger feed
# ---------------------------------------------------------------------------


def _dec(value: Any) -> Decimal:
    if value is None or value == "":
        return _ZERO
    return Decimal(str(value))


def _bangkok_day_of(value: Any) -> date | None:
    if isinstance(value, str) and value.strip():
        try:
            value = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(BANGKOK_TZ).date()
    return None


def _transaction_amounts(
    engine: Engine, tiger_payment_ids: list[int]
) -> dict[int, Decimal]:
    """What Tiger itself recorded (cash is floored to whole baht)."""
    if not tiger_payment_ids:
        return {}
    sql = text(
        """
        select tiger_payment_id, amount
        from tiger_pay.payment_transaction
        where tiger_payment_id = any(:ids)
          and lower(status) = 'success'
          and amount is not null
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(sql, {"ids": list(tiger_payment_ids)}).all()
    return {int(row[0]): _dec(row[1]) for row in rows}


def fetch_tiger_day(
    engine: Engine, day: date, *, shop_code: str | None = None
) -> TigerDay:
    from src.expense_cash.tiger import is_expense_cash_pos_bill_id

    shop = (shop_code or get_tiger_pay_settings().tiger_pay_default_shop_code or "1").strip() or "1"
    out = TigerDay()

    attempts = [
        row
        for row in repos.list_successful_attempts_for_biz_day(engine, day)
        if not is_expense_cash_pos_bill_id(row.get("pos_bill_id"))
    ]
    ids = [int(row["tiger_payment_id"]) for row in attempts if row.get("tiger_payment_id")]
    tiger_amounts = _transaction_amounts(engine, ids)
    reversed_ids = _reversed_tiger_payment_ids(engine, day, shop)
    missing_txn = 0
    for row in attempts:
        pid = row.get("tiger_payment_id")
        if pid is not None and int(pid) in reversed_ids:
            # Cash was returned by a manager withdrawal. The sale, if any, is the slip.
            continue
        amount = tiger_amounts.get(int(pid)) if pid else None
        if amount is None:
            # No Tiger-confirmed amount: fall back to the bill amount but say so.
            missing_txn += 1
            amount = _dec(row.get("amount"))
        out.lines.append(
            TigerLine(
                bill_id=str(row["pos_bill_id"]),
                bill_number=str(row.get("pos_bill_number") or ""),
                amount=amount,
                kind="device",
            )
        )
    if missing_txn:
        out.issues.append(
            f"มี {missing_txn} รายการชำระผ่านเครื่องที่ยังไม่พบยอดยืนยันจาก Tiger"
        )

    for row in cloud_qr_repos.list_successful_cloud_qr_for_biz_day(engine, day):
        if is_expense_cash_pos_bill_id(row.get("pos_bill_id")):
            continue
        paid = row.get("paid_amount")
        out.lines.append(
            TigerLine(
                bill_id=str(row["pos_bill_id"]),
                bill_number=str(row.get("pos_bill_number") or ""),
                amount=_dec(paid if paid is not None else row.get("amount")),
                kind="cloud_qr",
            )
        )

    for row in voucher_repos.list_voucher_attempts_for_biz_day(engine, day):
        if is_expense_cash_pos_bill_id(row.get("pos_bill_id")):
            continue
        if str(row.get("status") or "").lower() != "used":
            continue
        out.lines.append(
            TigerLine(
                bill_id=str(row["pos_bill_id"]),
                bill_number=str(row.get("pos_bill_number") or ""),
                amount=-_dec(row.get("amount")),
                kind="cn_voucher",
            )
        )

    # Still in flight on this day → the total can still change.
    pending = 0
    for rows in (
        repos.list_active_payment_attempts(engine),
        cloud_qr_repos.list_active_cloud_qr_payments(engine),
        voucher_repos.list_active_voucher_attempts(engine),
    ):
        pending += sum(
            1
            for row in rows
            if _bangkok_day_of(row.get("created_at")) == day
            and not is_expense_cash_pos_bill_id(row.get("pos_bill_id"))
        )
    if pending:
        out.issues.append(f"มี {pending} รายการชำระ/คืนเงินที่ยังไม่เสร็จ")

    # Tiger took money that no companion attempt explains.
    linked = set(ids)
    orphans = [
        row
        for row in cash_repos.list_payment_transactions_for_day(
            engine, biz_day=day, shop_code=shop
        )
        if str(row.get("status") or "").lower() == "success"
        and row.get("tiger_payment_id") is not None
        and int(row["tiger_payment_id"]) not in linked
        and int(row["tiger_payment_id"]) not in reversed_ids
    ]
    if orphans:
        total = sum((_dec(r.get("amount")) for r in orphans), _ZERO)
        out.issues.append(
            f"มี {len(orphans)} รายการใน Tiger ที่ไม่ผูกกับบิล ({total:,.2f} บาท)"
        )
    return out


def _reversed_tiger_payment_ids(engine: Engine, day: date, shop_code: str) -> set[int]:
    """Successful cash payments a manager withdrawal returned in full."""
    from src.tiger_pay.cash_withdraw import reversed_success_payment_nos

    try:
        txns = cash_repos.list_payment_transactions_for_day(
            engine, biz_day=day, shop_code=shop_code
        )
        withdrawals = cash_repos.list_cash_withdrawals_for_day(
            engine, biz_day=day, shop_code=shop_code
        )
    except Exception:
        logger.exception("cash withdrawal load failed for %s", day)
        return set()
    reversed_nos = reversed_success_payment_nos(txns, withdrawals)
    ids: set[int] = set()
    for row in txns:
        if str(row.get("payment_no") or "").strip() not in reversed_nos:
            continue
        if row.get("tiger_payment_id") is None:
            continue
        ids.add(int(row["tiger_payment_id"]))
    return ids


def fetch_external_transfers(
    engine: Engine, bill_ids: list[str]
) -> dict[str, dict[str, Any]]:
    return external_transfer_repos.list_latest_by_bill_ids(engine, bill_ids)


# ---------------------------------------------------------------------------
# Calculation (pure)
# ---------------------------------------------------------------------------


def _money(value: Decimal) -> float:
    return float(value.quantize(_CENT))


def _sum_by_bill(rows: list[Any], amount_of) -> dict[str, tuple[str, Decimal]]:
    out: dict[str, tuple[str, Decimal]] = {}
    for row in rows:
        number, total = out.get(row.bill_id, (row.bill_number, _ZERO))
        out[row.bill_id] = (number or row.bill_number, total + amount_of(row))
    return out


def _is_front_cash(bill_number: str, prefixes: tuple[str, ...]) -> bool:
    return bool(prefixes) and bill_number.upper().startswith(prefixes)


def _transfer_issue(transfer: dict[str, Any], sales_amount: Decimal) -> str | None:
    amount_off = abs(_dec(transfer.get("bill_amount")) - sales_amount) >= Decimal("0.005")
    admin_ok = bool(transfer.get("admin_confirmed_at"))
    ai_unverified = (not transfer.get("amount_match")) or str(
        transfer.get("ai_status") or "ok"
    ) != "ok"
    if amount_off or (ai_unverified and not admin_ok):
        if external_transfer_repos.is_tr_qr(transfer):
            return "หลักฐาน QR โอนบิล TR บางบิลยังไม่ผ่านการตรวจสอบ"
        return "สลิปโอนนอกระบบบางบิลยังไม่ผ่านการตรวจสอบ"
    return None


def reconcile(
    *,
    day: date,
    sales_source: str,
    sales: list[SalesLine] | None,
    tiger: list[TigerLine] | None,
    external: dict[str, dict[str, Any]] | None = None,
    front_cash_bill_prefixes: tuple[str, ...] = (),
    issues: list[str] | None = None,
    errors: list[str] | None = None,
) -> dict[str, Any]:
    """Build the reconciliation payload. ``sales``/``tiger`` ``None`` = unreadable."""
    external = external or {}
    reasons = list(issues or [])
    errs = list(errors or [])

    sales_by = _sum_by_bill(sales or [], lambda r: r.amount)
    tiger_by = _sum_by_bill(tiger or [], lambda r: r.amount)
    sales_known = sales is not None
    tiger_known = tiger is not None

    bills: list[dict[str, Any]] = []
    rounding = front_cash = external_in = tr_qr_in = _ZERO
    if sales_known and tiger_known:
        ordered = sorted(
            set(sales_by) | set(tiger_by),
            key=lambda b: (sales_by.get(b) or tiger_by.get(b))[0],
        )
        for bill_id in ordered:
            s_row = sales_by.get(bill_id)
            t_row = tiger_by.get(bill_id)
            number = (s_row or t_row)[0]
            s_amt = s_row[1] if s_row else None
            t_amt = t_row[1] if t_row else None
            if s_amt is not None and t_amt is not None:
                diff = t_amt - s_amt
                if diff == 0:
                    group = GROUP_MATCHED
                elif abs(diff) < _ONE_BAHT:
                    group = GROUP_ROUNDING
                    rounding += diff
                else:
                    group = GROUP_AMOUNT_MISMATCH
                if bill_id in external:
                    reasons.append("บางบิลมีทั้งการชำระผ่าน Tiger และโอนนอกระบบ")
            elif s_amt is not None:
                transfer = external.get(bill_id) if s_amt > 0 else None
                if transfer is not None:
                    if external_transfer_repos.is_tr_qr(transfer):
                        group = GROUP_TR_QR
                        tr_qr_in += s_amt
                    else:
                        group = GROUP_EXTERNAL
                        external_in += s_amt
                    issue = _transfer_issue(transfer, s_amt)
                    if issue:
                        reasons.append(issue)
                elif s_amt > 0 and _is_front_cash(number, front_cash_bill_prefixes):
                    group = GROUP_FRONT_CASH
                    front_cash += s_amt
                else:
                    group = GROUP_MISSING_TIGER
            else:
                group = GROUP_TIGER_ONLY
            bills.append(
                {
                    "bill_id": bill_id,
                    "bill_number": number,
                    "sales_amount": _money(s_amt) if s_amt is not None else None,
                    "tiger_amount": _money(t_amt) if t_amt is not None else None,
                    "diff": _money((t_amt or _ZERO) - (s_amt or _ZERO)),
                    "group": group,
                    "group_label": GROUP_LABELS[group],
                }
            )

    tiger_net = sum((a for _, a in tiger_by.values()), _ZERO) if tiger_known else None
    sales_net = sum((a for _, a in sales_by.values()), _ZERO) if sales_known else None
    both = tiger_net is not None and sales_net is not None
    diff_before = tiger_net - sales_net if both else None
    remaining = (
        diff_before + front_cash + external_in + tr_qr_in - rounding if diff_before is not None else None
    )

    def ids(*groups: str) -> list[str]:
        return [b["bill_id"] for b in bills if b["group"] in groups]

    def line(key: str, label: str, amount: Decimal | None, bill_ids: list[str]) -> dict[str, Any]:
        return {
            "key": key,
            "label": label,
            "amount": _money(amount) if amount is not None else None,
            "bill_ids": bill_ids,
        }

    lines = [
        line("tiger_net", "ยอดรับชำระสุทธิ Tiger", tiger_net, [b["bill_id"] for b in bills if b["tiger_amount"] is not None]),
        line("sales_net", "ยอดขายสุทธิจากระบบขาย", sales_net, [b["bill_id"] for b in bills if b["sales_amount"] is not None]),
        line("diff_before", "ยอดต่างก่อนกระทบยอด", diff_before, [b["bill_id"] for b in bills if b["group"] != GROUP_MATCHED]),
        line("front_cash", "เงินสดหน้าร้านที่ต้องแยกออก", front_cash if both else None, ids(GROUP_FRONT_CASH)),
        line("external_transfer", "โอนนอกระบบ", external_in if both else None, ids(GROUP_EXTERNAL)),
        line("tr_qr", GROUP_LABELS[GROUP_TR_QR], tr_qr_in if both else None, ids(GROUP_TR_QR)),
        line("rounding", "ส่วนต่างจากการปัดเศษ", rounding if both else None, ids(GROUP_ROUNDING)),
        line("remaining", "ยอดต่างคงเหลือ", remaining, ids(*_REMAINING_GROUPS)),
    ]

    if sales_known and tiger_known and not sales_by and not tiger_by:
        reasons.append("ไม่มีรายการขายและรายการ Tiger ในวันนี้")
    # De-duplicate reasons, keep order.
    reasons = list(dict.fromkeys(reasons))
    if errs:
        status, label = "unverified", "ตรวจสอบไม่ได้"
    elif remaining is not None and abs(remaining) >= Decimal("0.005"):
        status, label = "mismatch", "ยอดไม่ตรง"
    elif reasons:
        status, label = "unverified", "ตรวจสอบไม่ครบ"
    else:
        status, label = "matched", "ยอดตรง"
    tone = {"matched": "green", "mismatch": "red"}.get(status, "gray")

    return {
        "day": day.isoformat(),
        "sales_source": sales_source,
        "status": status,
        "status_label": label,
        "tone": tone,
        "errors": errs,
        "reasons": reasons,
        "lines": lines,
        "bills": bills,
        "front_cash_rule_configured": bool(front_cash_bill_prefixes),
    }


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def build_daily_reconciliation(
    engine: Engine,
    day: date,
    *,
    sales_source: SalesSource | None = None,
    shop_code: str | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    sales: list[SalesLine] | None = None
    source_name = "unknown"
    try:
        source = sales_source or get_sales_source()
        source_name = source.name
        sales = source.fetch_day(day)
    except SalesSourceError as exc:
        errors.append(str(exc))
    except Exception as exc:  # defensive: never raise a 500 for a status page
        logger.exception("sales source failed for %s", day)
        errors.append(f"อ่านข้อมูลระบบขายไม่สำเร็จ: {exc}")

    tiger: TigerDay | None = None
    try:
        tiger = fetch_tiger_day(engine, day, shop_code=shop_code)
    except Exception:
        logger.exception("tiger day load failed for %s", day)
        errors.append("อ่านข้อมูล Tiger ไม่สำเร็จ")

    external: dict[str, dict[str, Any]] = {}
    if sales:
        try:
            external = fetch_external_transfers(engine, [line.bill_id for line in sales])
        except Exception:
            logger.exception("external transfer load failed for %s", day)
            errors.append("อ่านข้อมูลโอนนอกระบบไม่สำเร็จ")

    return reconcile(
        day=day,
        sales_source=source_name,
        sales=sales,
        tiger=tiger.lines if tiger else None,
        external=external,
        front_cash_bill_prefixes=front_cash_prefixes(get_companion_bill_settings()),
        issues=tiger.issues if tiger else None,
        errors=errors,
    )
