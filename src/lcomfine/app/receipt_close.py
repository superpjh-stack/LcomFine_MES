"""자재 입고 월마감과 사유가 있는 관리자 정정."""

from datetime import date
from decimal import Decimal

from psycopg.types.json import Jsonb

from .util import http
from .util.forms import _bad, text_in


def lock_writes(cur):
    # 입고끼리는 병렬 처리하며, 월마감과 입고 변경은 서로 완료를 기다린다.
    cur.execute("select pg_advisory_xact_lock_shared(hashtext('material_receipt_close'))")


def closed_month(cur, *days: date) -> date | None:
    cur.execute("""select month_start from material_receipt_close
                    where month_start = any(%s) order by month_start limit 1""",
                ([day.replace(day=1) for day in days],))
    row = cur.fetchone()
    return row["month_start"] if row else None


def close(cur, month: date, changed_by: str) -> bool:
    cur.execute("select pg_advisory_xact_lock(hashtext('material_receipt_close'))")
    cur.execute("""insert into material_receipt_close (month_start, closed_by)
                    values (%s, %s) on conflict (month_start) do nothing""", (month, changed_by))
    return cur.rowcount == 1


def correction_reason(month: date, role: str, reason: str) -> str:
    if role != "ADM":
        raise http.forbidden(f"{month:%Y-%m} 월마감 건입니다. 관리자에게 정정을 요청하세요.")
    return text_in(reason, "변경 사유", required=True)


def _changes(before: dict, after: dict, labels: dict) -> list[dict]:
    return [{"field": label, "before": str(before[key]) if before[key] is not None else None,
             "after": str(after[key]) if after[key] is not None else None}
            for key, label in labels.items() if before[key] != after[key]]


def _amount(receipt: dict, lots: dict) -> tuple[Decimal | None, int]:
    if receipt["canceled_at"]:
        return Decimal(0), 0
    priced = [lot["qty"] * lot["unit_price"] for lot in lots.values() if lot["unit_price"] is not None]
    return (sum(priced, Decimal(0)) if priced else None), len(lots) - len(priced)


def record_correction(cur, rec: dict, lots: dict, user_id: str, reason: str):
    cur.execute("select supplier_name, received_on, note, canceled_at from material_receipt where id = %s", (rec["id"],))
    after = cur.fetchone()
    cur.execute("""select id, lot_no, qty, unit_price, supplier_lot_no from material_lot
                    where receipt_id = %s and parent_lot_id is null order by id""", (rec["id"],))
    new_lots = {lot["id"]: lot for lot in cur.fetchall()}
    changes = _changes(rec, after, {"supplier_name": "공급사", "received_on": "입고일", "note": "비고"})
    if after["canceled_at"]:
        changes.append({"field": "입고 상태", "before": "등록", "after": "취소"})
    for lot_id, lot in new_lots.items():
        labels = {field: f"{lot['lot_no']} · {label}" for field, label in
                  {"qty": "수량", "unit_price": "입고 단가 (원)", "supplier_lot_no": "공급사 LOT"}.items()}
        changes.extend(_changes(lots[lot_id], lot, labels))
    if not changes:
        raise _bad("정정", "변경된 항목이 없습니다")
    before_amount, before_unpriced = _amount(rec, lots)
    after_amount, after_unpriced = _amount(after, new_lots)
    cur.execute("""insert into material_receipt_correction
                        (receipt_id, changed_by, reason, changes, before_amount, after_amount, before_unpriced, after_unpriced)
                    values (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (rec["id"], user_id, reason, Jsonb(changes), before_amount, after_amount, before_unpriced, after_unpriced))
