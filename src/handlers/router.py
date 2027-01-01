from src.handlers.product import (
    handle_product_query_response,
    is_retired_scan_command,
    retired_scan_reply,
)
from src.handlers.sales import handle_sales_query
from src.handlers.tar_transfer import (
    handle_tar_transfer_command,
    is_tar_transfer_command,
)
from src.handlers.job import handle_job_query, is_job_request
from src.handlers.history import handle_history_query, is_history_request
from src.handlers.ai_chat import is_ai_chat_request
from src.ai.openai_kb import build_kb_quick_reply_result
from src.handlers.message import GREETING_MESSAGE, is_help_request
from src.handlers.image import (
    is_image_command,
    handle_image_command,
    handle_image_session_text,
)
from src.handlers.product_snapshot import is_product_snapshot_request
from src.access.helper import can_execute
from src.handlers.location import is_location_request, handle_location_query
from src.handlers.check import is_check_request, handle_check_response
from src.handlers.stock_check_entry import (
    is_stock_check_command,
    handle_stock_check_command,
)
from src.handlers.explorer_entry import (
    is_explorer_command,
    handle_explorer_command,
)
from src.handlers.companion_entry import (
    is_companion_command,
    handle_companion_command,
)
from src.handlers.ops_entry import (
    OPS_COMMAND,
    is_ops_command,
    handle_ops_command,
)
from src.handlers.pay_notes_entry import (
    is_pay_notes_command,
    handle_pay_notes_command,
)
from src.handlers.receive_notes_entry import (
    is_receive_notes_command,
    handle_receive_notes_command,
)
from src.handlers.transfer_entry import (
    is_transfer_command,
    handle_transfer_command,
)
from src.handlers.hq_po_entry import (
    is_hq_po_command,
    handle_hq_po_command,
)
from src.handlers.hq_receive_entry import (
    is_hq_receive_command,
    handle_hq_receive_command,
    is_hq_transport_command,
    handle_hq_transport_command,
    is_hq_putaway_command,
    handle_hq_putaway_command,
)
from src.handlers.to_bill_entry import (
    is_to_bill_command,
    handle_to_bill_command,
)
from src.handlers.online_sale_entry import (
    is_online_sale_command,
    handle_online_sale_command,
)
from src.handlers.counter_sale_entry import (
    is_counter_sale_command,
    handle_counter_sale_command,
    counter_sale_path,
)
from src.handlers.services_menu import (
    is_services_menu_request,
    handle_services_menu,
)
from src.staff_shell.access_log import record_service_menu_usage
from src.staff_shell.catalog import resolve_line_menu_service_id
from src.handlers.expense_cash import (
    handle_expense_cash_admin_command,
    handle_expense_cash_intent,
    handle_expense_cash_session_text,
    is_expense_cash_admin_command,
    is_expense_cash_intent,
)
from src.handlers.expense_cash_return import (
    handle_expense_cash_return_intent,
    handle_expense_cash_return_session_text,
    is_expense_cash_return_intent,
)


def route_user_text(
    engine,
    user_text: str,
    access: dict,
    line_user_id: str | None = None,
) -> dict:
    text = (user_text or "").strip()

    # Image upload/delete session should block normal text routing until user types "เสร็จ".
    image_session_reply = handle_image_session_text(
        line_user_id,
        text,
        access=access,
        engine=engine,
    )
    if image_session_reply is not None:
        return image_session_reply

    # Expense cash request / admin-note sessions (+ needs_info free-text reply).
    expense_cash_session_reply = handle_expense_cash_session_text(
        engine,
        line_user_id,
        text,
        access=access,
    )
    if expense_cash_session_reply is not None:
        return expense_cash_session_reply

    # คืนเงินเบิก session (short-code → amount → Flex send).
    expense_cash_return_session_reply = handle_expense_cash_return_session_text(
        engine,
        line_user_id,
        text,
        access=access,
    )
    if expense_cash_return_session_reply is not None:
        return expense_cash_return_session_reply

    if is_services_menu_request(text):
        return handle_services_menu()

    # Phase 2 prep: count menu taps / primary service commands per user.
    menu_service_id = resolve_line_menu_service_id(text)
    if menu_service_id and line_user_id:
        record_service_menu_usage(
            line_user_id=line_user_id,
            service_id=menu_service_id,
        )

    if is_help_request(user_text):
        return {"type": "text", "text": GREETING_MESSAGE}

    if is_expense_cash_intent(text):
        return handle_expense_cash_intent(
            engine,
            line_user_id=line_user_id or "unknown",
            access=access,
        )

    if is_expense_cash_return_intent(text):
        return handle_expense_cash_return_intent(
            line_user_id=line_user_id or "unknown",
            access=access,
        )

    if is_expense_cash_admin_command(text):
        return handle_expense_cash_admin_command(
            engine,
            text,
            line_user_id=line_user_id or "unknown",
            access=access,
        )

    if is_stock_check_command(text):
        return handle_stock_check_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_explorer_command(text):
        return handle_explorer_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_companion_command(text):
        return handle_companion_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_ops_command(text):
        if not can_execute(access["access_group"], OPS_COMMAND):
            return {"type": "text", "text": "บัญชีนี้ไม่มีสิทธิ์ใช้คำสั่งนี้ครับ"}
        return handle_ops_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
            user_text=text,
        )

    if is_pay_notes_command(text):
        return handle_pay_notes_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_receive_notes_command(text):
        return handle_receive_notes_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_to_bill_command(text):
        return handle_to_bill_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_online_sale_command(text):
        return handle_online_sale_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_counter_sale_command(text):
        path = counter_sale_path(text)
        titles = {
            "/sale-cash/": "ขายสด",
            "/sale-credit/": "ขายเชื่อ",
            "/sale-special/": "สั่งพิเศษ",
            "/sale-backorder/": "รอสินค้า",
        }
        return handle_counter_sale_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
            path=path,
            title=titles.get(path, "ขายหน้าร้าน"),
        )

    if is_hq_po_command(text):
        return handle_hq_po_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_hq_transport_command(text):
        return handle_hq_transport_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_hq_putaway_command(text):
        return handle_hq_putaway_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_hq_receive_command(text):
        return handle_hq_receive_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_transfer_command(text):
        return handle_transfer_command(
            engine,
            line_user_id=line_user_id or "unknown",
            display_name=(access or {}).get("display_name")
            or (access or {}).get("line_display_name")
            or line_user_id,
            access=access,
        )

    if is_image_command(text):
        return handle_image_command(text, line_user_id=line_user_id, engine=engine)

    if is_job_request(text):
        return handle_job_query(engine, text, access=access)

    if is_tar_transfer_command(text):
        access_row = dict(access or {})
        if line_user_id and not access_row.get("line_user_id"):
            access_row["line_user_id"] = line_user_id
        return handle_tar_transfer_command(engine, text, access_row)

    if text.startswith("ยอดขาย"):
        cmd = "ยอดขาย"
        if not can_execute(access["access_group"], cmd):
            return {"type": "text", "text": "บัญชีนี้ไม่มีสิทธิ์ใช้คำสั่งนี้ครับ"}

        return {
            "type": "text",
            "text": handle_sales_query(engine, text),
        }

    if is_history_request(text):
        cmd = "ประวัติสินค้า"
        if not can_execute(access["access_group"], cmd):
            return {"type": "text", "text": "บัญชีนี้ไม่มีสิทธิ์ใช้คำสั่งนี้ครับ"}

        return {
            "type": "text",
            "text": handle_history_query(engine, text),
        }

    if is_ai_chat_request(text):
        return build_kb_quick_reply_result(text)

    if is_product_snapshot_request(text):
        # Backward-compatible alias:
        # "สินค้า {bcode}" now returns the merged เช็ค response.
        return handle_check_response(engine, text)

    if is_location_request(text):
        cmd = "ที่เก็บ"
        if not can_execute(access["access_group"], cmd):
            return {"type": "text", "text": "บัญชีนี้ไม่มีสิทธิ์ใช้คำสั่งนี้ครับ"}

        return {
            "type": "text",
            "text": handle_location_query(engine, text),
        }

    if is_check_request(text):
        return handle_check_response(engine, text)

    if is_retired_scan_command(text):
        return retired_scan_reply()

    # Free-text product search against the Supabase ICMAS copy.
    # The LINE webhook runs on Railway and cannot reach shop-LAN PARTS9 SQL.
    return handle_product_query_response(engine, text, access=access)