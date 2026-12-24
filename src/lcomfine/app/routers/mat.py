"""MAT 자재·입고 — MAT-010 원자재 입고 · MAT-020 불출 · MAT-030 제품 입고 · MAT-040 입고·불출 내역 (개발2).

추적 척추의 앞 두 고리를 만든다(`db-schema.md` §3):
  원자재 LOT(`numbering.next("MLOT")`) → 불출 행(`material_issue_line.work_order_id`) → 지시
  지시 → 제품 LOT(`numbering.next("PLOT")` · `product_lot.work_order_id` = 입고의 지시 — 복합 FK)
입고 LOT · 제품 LOT 은 `lot_stock` 에 검사대기로 잡힌다(D-510). 검사대기 · 보류 LOT 의 불출은 422(G-09).
입고 · 불출 · 제품 입고의 취소는 지우지 않고 `canceled_at` 표시로 남긴다(MAT-040).
"""

from __future__ import annotations

from uuid import UUID, uuid4
import csv
import io
from urllib.parse import urlencode
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from psycopg.types.json import Jsonb

from ...db import conn
from .. import nav, notify, numbering, rbac, receipt_close, templating
from ..util import audit, barcode, http
from ..util.forms import _bad, date_in, id_in, num_in, path_id, qs, text_in
from ..lookups import location_in, locations, open_work_orders, work_order_in

router = APIRouter()

TRUTHY = ("1", "on", "true", "Y", "y")


def _rows(*cols: list[str]) -> list[tuple]:
    """같은 이름으로 여러 번 온 폼 칸들을 행으로 묶는다. 칸 수가 다르면 422."""
    n = max((len(c) for c in cols), default=0)
    if any(len(c) not in (0, n) for c in cols):
        raise http.validation_error("행 입력의 칸 수가 맞지 않습니다", fields=[{"name": "행", "reason": "칸 수 불일치"}])
    return [tuple((c[i] if c else "") for c in cols) for i in range(n)]


RECEIPT_TYPES = {"raw": "원자재", "auxiliary": "부자재", "consumables": "소모품", "outsourcing": "외주가공"}


def _receipt_items(kind: str) -> list[dict]:
    return conn.q("""select id, item_code, item_name, spec, unit, inspection_required from item
                      where item_type = %s and use_yn = 'Y' order by item_code""", (RECEIPT_TYPES[kind],))


def _item_in(value: str, name: str = "품목", *, item_type: str = "원자재") -> dict:
    iid = id_in(value, name)
    row = conn.q1("select id, item_code, item_name, item_type, use_yn from item where id = %s", (iid,))
    if row is None:
        raise _bad(name, f"없는 품목입니다: {iid}")
    if row["item_type"] != item_type:
        raise _bad(name, f"{item_type} 품목이 아닙니다: {row['item_code']}")
    if row["use_yn"] != "Y":
        raise _bad(name, f"사용 중지 품목은 고를 수 없습니다: {row['item_code']}")
    return row


# ── MAT-010 원자재 입고 ────────────────────────────────────────────────────
RECEIPT_KINDS = {
    "raw": "원자재 입고",
    "auxiliary": "부자재 입고",
    "consumables": "소모품 입고",
    "outsourcing": "외주가공",
}
RECEIPT_STATES = ("검사대기", "가용", "보류", "소진", "취소")


def _receipt_url(kind: str, **params) -> str:
    if kind != "raw":
        params["tab"] = kind
    path = nav.path_of("MAT-010")
    return f"{path}?{urlencode(params)}" if params else path


def _receipt_kind(kind: str) -> str:
    if kind not in RECEIPT_KINDS:
        raise _bad("입고 구분", "등록할 수 없는 입고 구분입니다")
    return kind


_RECEIPT_BASE = """with base as (
    select r.id, r.supplier_name, r.received_on, r.note, r.canceled_at, r.created_by, m.id as lot_id, m.lot_no, m.qty, m.unit_price, m.inspection_required, m.requested_qty, r.outsource_process, r.outsource_ref,
           mc.month_start is not null as month_closed,
           m.supplier_lot_no, i.item_code, i.item_name, i.unit, st.status as stock_status, st.locations,
           count(*) over (partition by r.id) as lot_count,
           case when r.canceled_at is not null then '취소' when st.status is null then '소진'
                when st.status like '%%검사대기%%' then '검사대기' when st.status like '%%보류%%' then '보류' else '가용' end as state
      from material_receipt r
      join material_lot m on m.receipt_id = r.id and m.parent_lot_id is null
      join item i on i.id = m.item_id
      left join material_receipt_close mc on mc.month_start = date_trunc('month', r.received_on::timestamp)::date
      left join lateral (select string_agg(distinct s.status, '·') as status, string_agg(distinct l.location_code, ' · ') as locations
                           from lot_stock s join location l on l.id = s.location_id
                          where s.lot_kind = '원자재' and s.lot_id = m.id and s.qty > 0) st on true
     where r.receipt_kind = %(kind)s
), found as (
    select * from base
     where (%(q)s::text is null or supplier_name ilike %(q)s or lot_no ilike %(q)s or supplier_lot_no ilike %(q)s
            or item_code ilike %(q)s or item_name ilike %(q)s or outsource_ref ilike %(q)s or outsource_process ilike %(q)s)
       and (%(supplier)s::text is null or supplier_name ilike %(supplier)s)
       and (%(lot)s::text is null or lot_no ilike %(lot)s)
       and (%(receipt)s::bigint is null or id = %(receipt)s)
       and (not %(unpriced)s or (unit_price is null and canceled_at is null)))"""


def _receipt_lots(rid: int) -> list[dict]:
    """입고 한 건의 LOT (분할 전)."""
    return conn.q("""select r.id as receipt_id, r.receipt_kind, r.supplier_name, r.received_on, r.note, r.canceled_at, m.id as lot_id,
                            m.lot_no, m.qty, m.unit_price, mc.month_start is not null as month_closed,
                            m.supplier_lot_no, i.item_code, i.item_name, i.unit
                       from material_lot m join material_receipt r on r.id = m.receipt_id join item i on i.id = m.item_id
                       left join material_receipt_close mc on mc.month_start = date_trunc('month', r.received_on::timestamp)::date
                      where r.id = %s and m.parent_lot_id is null order by m.lot_no""", (rid,))


def _labels(request: Request, title: str, labels: list[dict], screen_id: str = "MAT-010", *, receipt_kind: str = "raw"):
    """인쇄용 라벨 한 장 — labels: [{group, code, name, lines}]. 「…로」 단추는 그 화면으로 돌아간다."""
    return templating.render(request, "mat/labels.html", {
        "title": title, "back_url": _receipt_url(receipt_kind) if screen_id == "MAT-010" else nav.path_of(screen_id),
        "back_label": RECEIPT_KINDS[receipt_kind] if screen_id == "MAT-010" else nav.by_id(screen_id).name,
        "labels": [{**x, "barcode": barcode.svg(x["code"])} for x in labels]},
        screen_id=screen_id)


def _receipt_costs(request: Request, user: rbac.User):
    f = {k: qs(request, k) for k in ("q", "from", "to", "kind")}
    start, end = date_in(f["from"], "시작일"), date_in(f["to"], "종료일")
    if start and end and start > end:
        raise _bad("기간", "시작일이 종료일보다 늦습니다")
    kind = _receipt_kind(f["kind"]) if f["kind"] else None
    rows = conn.q("""
        select i.item_code, i.item_name, i.unit, r.receipt_kind, sum(m.qty) as qty,
               count(*) filter (where m.unit_price is null) as unpriced,
               sum(m.qty) filter (where m.unit_price is not null) as priced_qty,
               sum(m.qty * m.unit_price) as amount,
               sum(m.qty * m.unit_price) / nullif(sum(m.qty) filter (where m.unit_price is not null), 0) as avg_price
          from material_receipt r join material_lot m on m.receipt_id = r.id
          join item i on i.id = m.item_id
         where r.canceled_at is null and m.canceled_at is null and m.parent_lot_id is null
           and (%(start)s::date is null or r.received_on >= %(start)s)
           and (%(end)s::date is null or r.received_on <= %(end)s)
           and (%(kind)s::text is null or r.receipt_kind = %(kind)s)
           and (%(q)s::text is null or i.item_code ilike %(q)s or i.item_name ilike %(q)s)
         group by i.id, r.receipt_kind
         order by i.item_code, r.receipt_kind
        """, {"start": start, "end": end, "kind": kind, "q": f"%{f['q']}%" if f["q"] else None})
    today = date.today()
    priced = [r["amount"] for r in rows if r["amount"] is not None]
    totals = {"amount": sum(priced) if priced else None, "items": len({r["item_code"] for r in rows}),
              "unpriced": sum(r["unpriced"] for r in rows),
              "unpriced_by_kind": {k: sum(r["unpriced"] for r in rows if r["receipt_kind"] == k) for k in RECEIPT_KINDS}}
    closed_months = conn.q("select * from material_receipt_close order by month_start desc")
    return templating.render(request, "mat/receipt_costs.html", {
        "rows": rows, "f": f, "totals": totals, "tab": "cost", "receipt_kinds": RECEIPT_KINDS, "receipt_url": _receipt_url,
        "closed_months": closed_months,
        "can_close": user.role_code == "ADM" and rbac.can_do(user, "F-MAT-014"),
        "default_month": (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"),
        "max_month": today.strftime("%Y-%m"),
    }, screen_id="MAT-010")


def _receipt_corrections(request: Request):
    receipt = qs(request, "receipt")
    rid = path_id(receipt) if receipt else None
    before = qs(request, "before")
    cursor = path_id(before) if before else None
    rows = conn.q("""select c.*, r.receipt_kind, r.supplier_name, r.received_on, r.canceled_at as receipt_canceled_at,
                            (select string_agg(m.lot_no, ' · ' order by m.lot_no) from material_lot m
                              where m.receipt_id = r.id and m.parent_lot_id is null) as lot_nos
                       from material_receipt_correction c join material_receipt r on r.id = c.receipt_id
                      where (%s::bigint is null or c.receipt_id = %s)
                        and (%s::bigint is null or c.id < %s)
                      order by c.id desc limit 51""", (rid, rid, cursor, cursor))
    return templating.render(request, "mat/receipt_corrections.html", {
        "rows": rows[:50], "next_before": rows[49]["id"] if len(rows) > 50 else None, "receipt": receipt,
        "tab": "corrections", "receipt_kinds": RECEIPT_KINDS, "receipt_url": _receipt_url,
    }, screen_id="MAT-010")


@router.get(nav.path_of("MAT-010"), response_class=HTMLResponse)
def receipts(request: Request, user: rbac.User = rbac.require_screen("MAT-010")):
    """F-MAT-013 — 입고 목록. `label=<입고 id>` LOT 라벨 · `codes=1` 품목·위치 바코드표(둘 다 인쇄용) · `receipt` 방금 등록한 입고 · `edit` 수정."""
    tab = qs(request, "tab") or "raw"
    if tab == "cost":
        return _receipt_costs(request, user)
    if tab == "corrections":
        return _receipt_corrections(request)
    kind = _receipt_kind(tab)
    f = {k: qs(request, k) for k in ("q", "state", "supplier", "lot", "receipt", "price")}
    if qs(request, "label"):
        lots = _receipt_lots(path_id(qs(request, "label")))
        if not lots:
            raise http.not_found()
        return _labels(request, "LOT 라벨", [
            {"code": x["lot_no"], "name": x["item_name"], "lines": [
                f"{x['item_code']} · {x['qty'].normalize():f} {x['unit'] or ''}".strip(),
                f"{x['supplier_name']} · {x['received_on']}" + (f" · 공급사 LOT {x['supplier_lot_no']}" if x["supplier_lot_no"] else ""),
                *(["취소된 입고입니다"] if x["canceled_at"] else [])]} for x in lots], receipt_kind=lots[0]["receipt_kind"])
    items, locs = _receipt_items(kind), locations()
    if qs(request, "codes"):
        return _labels(request, "바코드표", [
            *({"code": i["item_code"], "name": i["item_name"], "lines": ["원자재 품목" + (f" · {i['spec']}" if i["spec"] else "")]} for i in items),
            *({"code": x["location_code"], "name": x["location_name"] or x["location_code"],
               "lines": [f"입고 위치 · {x['warehouse_name']}"]} for x in locs)], receipt_kind=kind)
    if f["state"] and f["state"] not in RECEIPT_STATES:
        raise _bad("상태", f"{' · '.join(RECEIPT_STATES)} 중 하나여야 합니다")
    if f["price"] and f["price"] != "missing":
        raise _bad("단가", "missing 만 쓸 수 있습니다")
    params = {"kind": kind, "receipt": path_id(f["receipt"]) if f["receipt"] else None, "state": f["state"] or None,
              "unpriced": f["price"] == "missing",
              **{k: f"%{f[k]}%" if f[k] else None for k in ("q", "supplier", "lot")}}
    rows = conn.q(f"""{_RECEIPT_BASE} select * from found where (%(state)s::text is null or state = %(state)s)
                       order by received_on desc, id desc, lot_no limit 500""", params)
    counts = {r["state"]: r["n"] for r in conn.q(f"{_RECEIPT_BASE} select state, count(*) as n from found group by state", params)}
    edit = None
    if qs(request, "edit"):
        edit = _receipt_lots(path_id(qs(request, "edit")))
        if not edit or edit[0]["canceled_at"] or edit[0]["receipt_kind"] != kind:
            raise http.not_found()
        if edit[0]["month_closed"] and user.role_code != "ADM":
            raise http.forbidden("월마감 건입니다. 관리자에게 정정을 요청하세요.")
    suppliers = conn.q("select supplier_name from material_receipt where receipt_kind = %s group by 1 order by max(id) desc limit 200", (kind,))
    return templating.render(request, "mat/receipts.html", {
        "rows": rows, "f": f, "items": items, "locations": locs, "edit": edit, "suppliers": suppliers,
        "states": RECEIPT_STATES, "counts": {k: counts.get(k, 0) for k in RECEIPT_STATES}, "total": sum(counts.values()),
        "submission_id": str(uuid4()), "item_type": RECEIPT_TYPES[kind], "today": date.today().isoformat(), "tab": kind, "receipt_kinds": RECEIPT_KINDS, "receipt_url": _receipt_url,
        "is_admin": user.role_code == "ADM", "from_corrections": qs(request, "from_corrections") == "1",
        "next_lot": numbering.peek(numbering.MLOT) if numbering.rule(numbering.MLOT) else None,
        "can_w": rbac.can(user, "MAT-010", "W")}, screen_id="MAT-010")


@router.post("/mat/receipts")
def create_receipt(request: Request, submission_id: UUID | None = Form(None),
                   outsource_process: str = Form(""), outsource_ref: str = Form(""), requested_qty: list[str] = Form([]),
                   supplier_name: str = Form(""), received_on: str = Form(""), note: str = Form(""),
                   item_id: list[str] = Form([]), qty: list[str] = Form([]), location_id: list[str] = Form([]),
                   supplier_lot_no: list[str] = Form([]), unit_price: list[str] = Form([]), receipt_kind: str = Form("raw"),
                   user: rbac.User = rbac.require_fn("F-MAT-011")):
    kind = _receipt_kind(receipt_kind)
    supplier = text_in(supplier_name, "공급사", required=True)
    on = date_in(received_on, "입고일")
    memo = text_in(note, "비고")
    lines = []
    for n, (it, q, loc, slot, price, requested) in enumerate(_rows(item_id, qty, location_id, supplier_lot_no, unit_price, requested_qty), start=1):
        if not (it.strip() or q.strip() or price.strip()):
            continue                                    # 빈 행
        lines.append({"item": _item_in(it, f"{n}행 품목", item_type=RECEIPT_TYPES[kind]),
                      "requested": num_in(requested, f"{n}행 의뢰 수량", required=False) if kind == "outsourcing" else None, "qty": num_in(q, f"{n}행 수량"),
                      "loc": location_in(loc, f"{n}행 위치"), "slot": text_in(slot, f"{n}행 공급사 LOT"),
                      "price": num_in(price, f"{n}행 입고 단가", required=False, allow_zero=True)})
    if not lines:
        raise _bad("LOT 행", "필수 입력입니다", "입고 LOT 행을 하나 이상 입력하세요")
    with conn.tx() as cur:
        receipt_close.lock_writes(cur)
        if on is None:
            cur.execute("select current_date as today")
            on = cur.fetchone()["today"]
        closed = receipt_close.closed_month(cur, on)
        if closed:
            raise _bad("입고일", f"{closed:%Y-%m} 월마감이 완료되어 입고를 등록할 수 없습니다")
        cur.execute("""insert into material_receipt (supplier_name, received_on, note, created_by, receipt_kind,
                                                    submission_id, outsource_process, outsource_ref)
                       values (%s,%s,%s,%s,%s,%s,%s,%s) on conflict (submission_id) do nothing returning id""",
                    (supplier, on, memo, user.login_id, kind, submission_id,
                     text_in(outsource_process, "가공 공정") if kind == "outsourcing" else None,
                     text_in(outsource_ref, "의뢰번호") if kind == "outsourcing" else None))
        saved = cur.fetchone()
        if not saved:
            raise _bad("입고", "이미 등록된 요청입니다. 입고 목록을 확인하세요.")
        rid = saved["id"]
        lot_nos, pending = [], []
        for ln in lines:
            cur.execute("select item_type, inspection_required, use_yn from item where id=%s for share", (ln["item"]["id"],))
            policy = cur.fetchone()
            if not policy or policy["use_yn"] != "Y" or policy["item_type"] != RECEIPT_TYPES[kind]:
                raise _bad("품목", "품목 정보가 변경되었습니다. 다시 조회하세요.")
            inspect = kind not in ("auxiliary", "consumables") or policy["inspection_required"]
            no = numbering.next(numbering.MLOT, cur)
            cur.execute("""insert into material_lot (lot_no, receipt_id, item_id, qty, supplier_lot_no, created_by, unit_price,
                                                     inspection_required, requested_qty)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
                        (no, rid, ln["item"]["id"], ln["qty"], ln["slot"], user.login_id, ln["price"], inspect, ln["requested"]))
            lot_id = cur.fetchone()["id"]
            cur.execute("""insert into lot_stock (lot_kind, lot_id, location_id, qty, status, created_by)
                           values ('원자재', %s, %s, %s, %s, %s)""",
                        (lot_id, ln["loc"]["id"], ln["qty"], "검사대기" if inspect else "가용", user.login_id))
            lot_nos.append(no)
            if inspect:
                pending.append(no)
        if pending:
            notify.emit(cur, "material_received", link=f"{nav.path_of('QC-010')}?receipt={rid}",
                        dedupe_key=f"material_received:{pending[0]}",
                        text=f"{RECEIPT_KINDS[kind]} {len(pending)} LOT ({pending[0]}) — 입고검사 대기")
    resp = http.saved(request, f"{RECEIPT_KINDS[kind]} 등록을 완료했습니다 — LOT {', '.join(lot_nos)}", back=_receipt_url(kind, receipt=rid),
                      data={"receipt_id": rid, "lot_nos": lot_nos})
    audit.log_change(request, user, "F-MAT-011", f"material_receipt:{rid}", f"입고 {supplier} LOT {', '.join(lot_nos)}")
    return resp


@router.post("/mat/receipts/month-close")
def close_receipt_month(request: Request, month: str = Form(""), user: rbac.User = rbac.require_fn("F-MAT-014")):
    if user.role_code != "ADM":
        raise http.forbidden("월마감은 관리자만 처리할 수 있습니다.")
    month = month.strip()
    start = date_in(f"{month}-01", "마감 월", required=True)
    if month != start.isoformat()[:7] or start > date.today().replace(day=1):
        raise _bad("마감 월", "이번 달까지의 월을 YYYY-MM 형식으로 입력하세요")
    with conn.tx() as cur:
        created = receipt_close.close(cur, start, user.login_id)
    message = f"{month} 자재 입고를 마감했습니다" if created else f"{month} 자재 입고는 이미 마감되었습니다"
    if created:
        audit.log_change(request, user, "F-MAT-014", f"material_receipt_close:{month}", message)
    return http.saved(request, message, back=_receipt_url("cost"))


def _lot_untouched(cur, kind: str, lot_id: int, lot_qty: Decimal) -> str | None:
    """입고 그대로인가 — 불출 · 이동 · 분할 · 할당 · 출하가 없으면 None, 있으면 사유."""
    cur.execute("select count(*) as n, coalesce(sum(qty), 0) as qty, coalesce(sum(allocated_qty), 0) as alloc "
                "from lot_stock where lot_kind = %s and lot_id = %s", (kind, lot_id))
    s = cur.fetchone()
    cur.execute("select count(*) as n from stock_move where lot_kind = %s and (lot_id = %s or source_lot_id = %s)",
                (kind, lot_id, lot_id))
    moves = cur.fetchone()["n"]
    if moves or s["n"] != 1 or s["qty"] != lot_qty or s["alloc"]:
        return "이미 불출 · 이동 · 분할 · 할당 · 조정된 LOT 입니다"
    if kind == "원자재":
        cur.execute("select count(*) as n from material_issue_line where material_lot_id = %s", (lot_id,))
    else:
        cur.execute("select count(*) as n from shipment_line where product_lot_id = %s", (lot_id,))
    if cur.fetchone()["n"]:
        return "이미 불출 · 출하에 쓰인 LOT 입니다"
    return None


@router.post("/mat/receipts/{id}")
def update_receipt(request: Request, id: str, supplier_name: str = Form(""), received_on: str = Form(""),
                   note: str = Form(""), cancel: str = Form(""),
                   lot_id: list[str] = Form([]), qty: list[str] = Form([]), supplier_lot_no: list[str] = Form([]),
                   unit_price: list[str] = Form([]), correction_reason: str = Form(""),
                   user: rbac.User = rbac.require_fn("F-MAT-012")):
    rid = path_id(id)
    is_cancel = (cancel or "").strip() in TRUTHY
    supplier_new = text_in(supplier_name, "공급사")
    on_new = date_in(received_on, "입고일")
    memo = text_in(note, "비고")
    edits = []
    for n, (lid, q, slot, price) in enumerate(_rows(lot_id, qty, supplier_lot_no, unit_price), start=1):
        if not lid.strip():
            continue
        edits.append((id_in(lid, f"{n}행 LOT"), num_in(q, f"{n}행 수량", required=False), text_in(slot, f"{n}행 공급사 LOT"),
                      num_in(price, f"{n}행 입고 단가", required=False, allow_zero=True)))
    with conn.tx() as cur:
        receipt_close.lock_writes(cur)
        cur.execute("select * from material_receipt where id = %s for update", (rid,))
        rec = cur.fetchone()
        if rec is None:
            raise http.not_found()
        if rec["canceled_at"]:
            raise _bad("입고", "취소된 입고는 고칠 수 없습니다")
        target_on = rec["received_on"] if is_cancel else on_new or rec["received_on"]
        closed = receipt_close.closed_month(cur, rec["received_on"], target_on)
        reason = receipt_close.correction_reason(closed, user.role_code, correction_reason) if closed else None
        if not is_cancel and supplier_new is None and on_new is None and memo is None and not edits:
            raise _bad("수정", "고칠 항목이 없습니다 — 공급사 · 입고일 · 비고 · LOT 행 중 하나 이상",
                       "고칠 항목이 없습니다 — 공급사 · 입고일 · 비고 · LOT 행 중 하나 이상")
        cur.execute("""select id, lot_no, qty, unit_price, supplier_lot_no from material_lot
                        where receipt_id = %s and parent_lot_id is null for update""", (rid,))
        lots = {r["id"]: r for r in cur.fetchall()}
        if is_cancel:
            for lot in lots.values():
                why = _lot_untouched(cur, "원자재", lot["id"], lot["qty"])
                if why:
                    raise _bad("취소", f"{lot['lot_no']}: {why} — 취소할 수 없습니다")
            cur.execute("update material_receipt set canceled_at = now(), canceled_by = %s, updated_at = now(), updated_by = %s "
                        "where id = %s", (user.login_id, user.login_id, rid))
            cur.execute("update material_lot set canceled_at = now(), canceled_by = %s, updated_at = now(), updated_by = %s "
                        "where receipt_id = %s", (user.login_id, user.login_id, rid))
            cur.execute("delete from lot_stock where lot_kind = '원자재' and lot_id = any(%s)", (list(lots),))
        else:
            cur.execute("""update material_receipt set supplier_name = %s, received_on = %s, note = coalesce(%s, note),
                                  updated_at = now(), updated_by = %s where id = %s""",
                        (supplier_new or rec["supplier_name"], target_on, memo, user.login_id, rid))
            for lid, q, slot, price in edits:
                lot = lots.get(lid)
                if lot is None:
                    raise _bad("LOT", f"이 입고의 LOT 이 아닙니다: {lid}")
                if q is not None and q != lot["qty"]:
                    why = _lot_untouched(cur, "원자재", lid, lot["qty"])
                    if why:
                        raise _bad("수량", f"{lot['lot_no']}: {why} — 수량을 고칠 수 없습니다 (재고 조정은 INV-030)")
                    cur.execute("update lot_stock set qty = %s, updated_at = now(), updated_by = %s "
                                "where lot_kind = '원자재' and lot_id = %s", (q, user.login_id, lid))
                cur.execute("""update material_lot set qty = coalesce(%s, qty), supplier_lot_no = coalesce(%s, supplier_lot_no),
                                      unit_price = case when %s then %s else unit_price end,
                                      updated_at = now(), updated_by = %s where id = %s""",
                            (q, slot, bool(unit_price), price, user.login_id, lid))
        if reason:
            receipt_close.record_correction(cur, rec, lots, user.login_id, reason)
    resp = http.saved(request, "입고를 취소했습니다" if is_cancel else "입고를 고쳤습니다", back=_receipt_url(rec["receipt_kind"]),
                      data={"receipt_id": rid})
    audit.log_change(request, user, "F-MAT-012", f"material_receipt:{rid}", "입고 취소" if is_cancel else "입고 수정")
    return resp


# ── MAT-020 불출 ──────────────────────────────────────────────────────────
def _issuable(source_id: int | None = None) -> list[dict]:
    """불출 화면의 LOT 목록 — 원자재 재고 행 전부(상태 함께). 가용이 먼저, 같은 품목 안에서는 먼저 들어온 LOT 부터(`first` = 그 품목의 가장 오래된 가용 LOT)."""
    return conn.q("""select * from (select s.id as stock_id, m.lot_no, m.supplier_lot_no, i.item_code, i.item_name, i.unit, l.id as location_id,
                            l.location_code, r.received_on, s.qty, s.allocated_qty, s.qty - s.allocated_qty as available_qty, s.status,
                            s.status = '가용' and s.qty > s.allocated_qty as issuable,
                            s.status = '가용' and s.qty > s.allocated_qty and row_number() over (partition by m.item_id, (s.status = '가용' and s.qty > s.allocated_qty)
                                                                      order by r.received_on, m.lot_no, l.location_code) = 1 as first
                       from lot_stock s join material_lot m on m.id = s.lot_id join material_receipt r on r.id = m.receipt_id
                       join item i on i.id = m.item_id join location l on l.id = s.location_id
                      where s.lot_kind = '원자재' and s.qty > 0 and m.canceled_at is null
                    ) stock where (%(source)s::bigint is null or stock_id = %(source)s)
                    order by status <> '가용', item_name, received_on, lot_no, location_code""", {"source": source_id})


#: 불출할 지시 고르기 — 한 번에 보이는 수
ISSUE_PICK = 30
_ISSUE_ORDERS = """select w.id, w.work_order_no, w.qty, w.status, w.equipment_code, w.note, i.item_code, i.item_name, c.customer_name,
                          r.request_no, r.due_date, (r.due_date - current_date) as d_day,
                          (select count(*) from material_issue_line l join material_issue h on h.id = l.issue_id and h.canceled_at is null
                            where l.work_order_id = w.id) as issued_lines
                     from work_order w join item i on i.id = w.item_id join production_request r on r.id = w.request_id
                     join customer c on c.id = r.customer_id"""


@router.get(nav.path_of("MAT-020"), response_class=HTMLResponse)
def issues(request: Request, user: rbac.User = rbac.require_screen("MAT-020")):
    """F-MAT-023 — 불출 목록. `wo=<지시번호>` 그 지시로 불출(목록도 그 지시만) · `pq` 지시 찾기 · `done=<불출 id>` 방금 한 불출."""
    f = {k: qs(request, k) for k in ("wo", "lot", "q", "pq", "done", "pending")}
    picked = conn.q1(_ISSUE_ORDERS + " where w.work_order_no = %s", (f["wo"],)) if f["wo"] else None
    params = {"wo": (f["wo"] if picked else f"%{f['wo']}%") if f["wo"] else None,
              "lot": f"%{f['lot']}%" if f["lot"] else None, "q": f"%{f['q']}%" if f["q"] else None}
    rows = conn.q("""select h.id as issue_id, h.issued_on, h.note, h.canceled_at, h.created_by, l.id as line_id, w.work_order_no,
                            wi.item_name as product_name, m.lot_no, i.item_code, i.item_name, i.unit, loc.location_code, l.qty,
                            count(*) over (partition by h.id) as line_count
                       from material_issue h
                       join material_issue_line l on l.issue_id = h.id
                       join work_order w on w.id = l.work_order_id join item wi on wi.id = w.item_id
                       join material_lot m on m.id = l.material_lot_id
                       join item i on i.id = m.item_id
                       join location loc on loc.id = l.location_id
                      where (%(wo)s::text is null or w.work_order_no ilike %(wo)s)
                        and (%(lot)s::text is null or m.lot_no ilike %(lot)s)
                        and (%(q)s::text is null or w.work_order_no ilike %(q)s or m.lot_no ilike %(q)s or i.item_name ilike %(q)s
                             or i.item_code ilike %(q)s or wi.item_name ilike %(q)s)
                      order by h.issued_on desc, h.id desc, l.id limit 500""", params)
    found = []
    if picked and f["done"]:
        f["done"] = bool(conn.q1("""select 1 from material_issue h join material_issue_line l on l.issue_id = h.id
                                    where h.id::text = %s and h.canceled_at is null and l.work_order_id = %s limit 1""",
                                 (f["done"], picked["id"])))
    if not picked:
        found = conn.q("select * from (" + _ISSUE_ORDERS + """ where w.status in ('발행', '진행')
                          and (%(q)s::text is null or w.work_order_no ilike %(q)s or r.request_no ilike %(q)s or i.item_code ilike %(q)s
                               or i.item_name ilike %(q)s or c.customer_name ilike %(q)s)
                        ) candidates where not %(pending)s or issued_lines = 0
                        order by (issued_lines > 0), due_date, id
                        limit %(lim)s""", {"pending": f["pending"] == "1", "q": f"%{f['pq']}%" if f["pq"] else None, "lim": ISSUE_PICK})
    source_id = path_id(qs(request, "source")) if qs(request, "source") else None
    if source_id == 0:
        raise http.not_found()
    source = _issuable(source_id) if source_id else []
    active = picked and picked["status"] in ("발행", "진행")
    stock = (source if source_id else _issuable()) if active else []
    return templating.render(request, "mat/issues.html", {
        "source_id": source_id, "source": source[0] if source else None,
        "rows": rows, "f": f, "picked": picked, "found": found, "pick_limit": ISSUE_PICK,
        "stock": stock,
        "today": date.today().isoformat(), "can_w": rbac.can(user, "MAT-020", "W")}, screen_id="MAT-020")


@router.post("/mat/issues")
def create_issue(request: Request, work_order_id: str = Form(""), work_order_no: str = Form(""),
                 issued_on: str = Form(""), note: str = Form(""),
                 lot_no: list[str] = Form([]), location_id: list[str] = Form([]), qty: list[str] = Form([]),
                 user: rbac.User = rbac.require_fn("F-MAT-021")):
    wo = work_order_in(work_order_id, work_order_no)
    on = date_in(issued_on, "불출일")
    memo = text_in(note, "비고")
    wanted = []
    for n, (no, loc, q) in enumerate(_rows(lot_no, location_id, qty), start=1):
        if not q.strip():
            continue                                   # 수량을 비운 행 = 고르지 않은 LOT
        no = text_in(no, f"{n}행 LOT 번호", required=True)
        wanted.append({"no": no, "loc": id_in(loc, f"{n}행 위치", required=False), "qty": num_in(q, f"{n}행 수량"), "n": n})
    if not wanted:
        raise _bad("불출 LOT", "필수 선택입니다", "불출할 LOT 과 수량을 하나 이상 입력하세요")
    with conn.tx() as cur:
        cur.execute("insert into material_issue (issued_on, note, created_by) values (coalesce(%s, current_date), %s, %s) "
                    "returning id", (on, memo, user.login_id))
        iid = cur.fetchone()["id"]
        done = []
        for w in wanted:
            label = f"{w['n']}행 LOT"
            cur.execute("select id, lot_no, canceled_at from material_lot where lot_no = %s", (w["no"],))
            lot = cur.fetchone()
            if lot is None:
                raise _bad(label, f"없는 원자재 LOT 번호입니다: {w['no']}")
            if lot["canceled_at"]:
                raise _bad(label, f"취소된 LOT 입니다: {w['no']}")
            if w["loc"] is None:
                cur.execute("select * from lot_stock where lot_kind = '원자재' and lot_id = %s and qty > 0 for update", (lot["id"],))
                cand = cur.fetchall()
                if len(cand) != 1:
                    raise _bad(label, f"{w['no']} 의 재고가 {'없습니다' if not cand else '여러 위치에 있습니다 — 위치를 고르세요'}")
                st = cand[0]
            else:
                cur.execute("select * from lot_stock where lot_kind = '원자재' and lot_id = %s and location_id = %s for update",
                            (lot["id"], w["loc"]))
                st = cur.fetchone()
                if st is None:
                    raise _bad(label, f"{w['no']} 의 재고가 그 위치에 없습니다")
            if st["status"] == "검사대기":
                raise _bad(label, f"검사대기 LOT 은 불출할 수 없습니다 — 입고검사(QC-010) 합격 뒤 불출합니다: {w['no']}")
            if st["status"] == "보류":
                raise _bad(label, f"보류(입고검사 불합격) LOT 은 불출할 수 없습니다: {w['no']}")
            avail = st["qty"] - st["allocated_qty"]
            if w["qty"] > avail:
                raise _bad(label, f"{w['no']} 의 가용 수량 {avail} 을(를) 넘습니다")
            cur.execute("""insert into material_issue_line (issue_id, material_lot_id, work_order_id, location_id, qty, created_by)
                           values (%s, %s, %s, %s, %s, %s) returning id""",
                        (iid, lot["id"], wo["id"], st["location_id"], w["qty"], user.login_id))
            line_id = cur.fetchone()["id"]
            cur.execute("update lot_stock set qty = qty - %s, updated_at = now(), updated_by = %s where id = %s",
                        (w["qty"], user.login_id, st["id"]))
            cur.execute("""insert into stock_move (move_kind, lot_kind, lot_id, from_location_id, qty, ref_table, ref_id, created_by)
                           values ('불출', '원자재', %s, %s, %s, 'material_issue_line', %s, %s)""",
                        (lot["id"], st["location_id"], w["qty"], line_id, user.login_id))
            done.append(w["no"])
        # 지시 발행 알림을 눌러 연 불출 화면에서 처리하면 닫힌다 (D-511 · notify.handle_by_link)
        for link in (f"{nav.path_of('MAT-020')}?wo={wo['work_order_no']}", nav.path_of("MAT-020")):
            notify.handle_by_link(cur, link, user)
    resp = http.saved(request, f"{wo['work_order_no']} 에 {len(done)} LOT 을 불출했습니다",
                      back=f"{nav.path_of('MAT-020')}?{urlencode({'wo': wo['work_order_no'], 'done': iid})}", data={"issue_id": iid, "lot_nos": done, "work_order_no": wo["work_order_no"]})
    audit.log_change(request, user, "F-MAT-021", f"material_issue:{iid}", f"불출 {wo['work_order_no']} ← {', '.join(done)}")
    return resp


@router.post("/mat/issues/{id}")
def update_issue(request: Request, id: str, issued_on: str = Form(""), note: str = Form(""), cancel: str = Form(""),
                 user: rbac.User = rbac.require_fn("F-MAT-022")):
    """불출 수정 — 불출일 · 비고, 또는 취소(지우지 않고 표시 · 재고를 되돌리고 `불출 취소` 이동 행). LOT 을 바꾸려면 취소 뒤 다시 불출한다."""
    iid = path_id(id)
    head = conn.q1("select * from material_issue where id = %s", (iid,))
    if head is None:
        raise http.not_found()
    if head["canceled_at"]:
        raise _bad("불출", "취소된 불출은 고칠 수 없습니다")
    is_cancel = (cancel or "").strip() in TRUTHY
    on = date_in(issued_on, "불출일")
    memo = text_in(note, "비고")
    if not is_cancel and on is None and memo is None:
        raise _bad("수정", "고칠 항목이 없습니다 — 불출일 · 비고 중 하나 이상 (LOT 을 바꾸려면 취소 뒤 다시 불출)",
                   "고칠 항목이 없습니다 — 불출일 · 비고 중 하나 이상 (LOT 을 바꾸려면 취소 뒤 다시 불출)")
    with conn.tx() as cur:
        if is_cancel:
            cur.execute("select * from material_issue_line where issue_id = %s", (iid,))
            for ln in cur.fetchall():
                cur.execute("update lot_stock set qty = qty + %s, updated_at = now(), updated_by = %s "
                            "where lot_kind = '원자재' and lot_id = %s and location_id = %s",
                            (ln["qty"], user.login_id, ln["material_lot_id"], ln["location_id"]))
                if cur.rowcount != 1:
                    raise _bad("취소", "되돌릴 재고 행이 없습니다")
                cur.execute("""insert into stock_move (move_kind, lot_kind, lot_id, to_location_id, qty, ref_table, ref_id, created_by)
                               values ('불출 취소', '원자재', %s, %s, %s, 'material_issue_line', %s, %s)""",
                            (ln["material_lot_id"], ln["location_id"], ln["qty"], ln["id"], user.login_id))
            cur.execute("update material_issue set canceled_at = now(), canceled_by = %s, updated_at = now(), updated_by = %s "
                        "where id = %s", (user.login_id, user.login_id, iid))
        else:
            cur.execute("""update material_issue set issued_on = coalesce(%s, issued_on), note = coalesce(%s, note),
                                  updated_at = now(), updated_by = %s where id = %s""", (on, memo, user.login_id, iid))
    resp = http.saved(request, "불출을 취소했습니다" if is_cancel else "불출을 고쳤습니다", data={"issue_id": iid})
    audit.log_change(request, user, "F-MAT-022", f"material_issue:{iid}", "불출 취소" if is_cancel else "불출 수정")
    return resp


# ── MAT-030 제품 입고 ──────────────────────────────────────────────────────
def default_receipt_qty(work_order_id: int) -> Decimal:
    """기본값 = 생산일보 완료(양품) 수량 합 − 이미 입고한 수량(취소 제외)."""
    row = conn.q1("""select (select coalesce(sum(good_qty), 0) from production_daily where work_order_id = %s)
                          - (select coalesce(sum(qty), 0) from product_receipt where work_order_id = %s and canceled_at is null)
                            as qty""", (work_order_id, work_order_id))
    return row["qty"]


#: 제품 입고 목록의 상태 (재고 상태에서 — 분할한 LOT 은 자식 LOT 재고까지 본다)
PRODUCT_STATES = ("검사대기", "가용", "보류", "출하·소진", "취소")
_PRODUCT_BASE = """with base as (
    select pr.id, pr.received_on, pr.qty, pr.note, pr.canceled_at, pr.created_by, w.work_order_no, p.id as lot_id, p.lot_no,
           i.item_code, i.item_name, i.unit, c.customer_name, loc.location_code, st.status as stock_status, st.locations,
           case when pr.canceled_at is not null then '취소' when st.status is null then '출하·소진'
                when st.status like '%%검사대기%%' then '검사대기' when st.status like '%%보류%%' then '보류' else '가용' end as state
      from product_receipt pr
      join work_order w on w.id = pr.work_order_id join production_request r on r.id = w.request_id
      join customer c on c.id = r.customer_id
      join product_lot p on p.id = pr.product_lot_id
      join item i on i.id = p.item_id
      join location loc on loc.id = pr.location_id
      left join lateral (select string_agg(distinct s.status, '·') as status, string_agg(distinct l.location_code, ' · ') as locations
                           from lot_stock s join location l on l.id = s.location_id join product_lot x on x.id = s.lot_id
                          where s.lot_kind = '제품' and (x.id = p.id or x.parent_lot_id = p.id) and s.qty > 0) st on true
), found as (
    select * from base
     where (%(q)s::text is null or lot_no ilike %(q)s or work_order_no ilike %(q)s or item_code ilike %(q)s
            or item_name ilike %(q)s or customer_name ilike %(q)s)
       and (%(wo)s::text is null or work_order_no ilike %(wo)s)
       and (%(lot)s::text is null or lot_no ilike %(lot)s))"""

#: 입고할 지시 — 생산일보 양품 · 이미 입고한 수량 · 남은 수량
_RECEIVE_ORDERS = """select * from (
    select w.id, w.work_order_no, w.qty, w.status, w.equipment_code, i.item_code, i.item_name, i.unit, c.customer_name,
           r.request_no, r.due_date, (r.due_date - current_date) as d_day,
           (select coalesce(sum(good_qty), 0) from production_daily d where d.work_order_id = w.id) as good_qty,
           (select coalesce(sum(qty), 0) from product_receipt x where x.work_order_id = w.id and x.canceled_at is null) as received_qty
      from work_order w join item i on i.id = w.item_id join production_request r on r.id = w.request_id
      join customer c on c.id = r.customer_id) o"""
PRODUCT_PICK = 30


def _product_receipt(prid: int) -> dict | None:
    return conn.q1(f"""{_PRODUCT_BASE} select * from base where id = %(id)s""",
                   {"id": prid, "q": None, "wo": None, "lot": None})


@router.get(nav.path_of("MAT-030"), response_class=HTMLResponse)
def product_receipts(request: Request, user: rbac.User = rbac.require_screen("MAT-030")):
    """F-MAT-033 — 제품 입고 목록. `wo=<지시번호>` 그 지시로 입고 · `pq` 지시 찾기(지시번호를 그대로 찍으면 바로 연다)
    · `done=<입고 id>` 방금 한 입고 · `label=<입고 id>` 제품 LOT 라벨 · `edit=<입고 id>` 수정 · `state` · `q` 목록 찾기."""
    path = nav.path_of("MAT-030")
    f = {k: qs(request, k) for k in ("wo", "lot", "q", "pq", "state", "done", "ready")}
    if qs(request, "label"):
        x = _product_receipt(path_id(qs(request, "label")))
        if x is None:
            raise http.not_found()
        return _labels(request, "제품 LOT 라벨", [{"code": x["lot_no"], "name": x["item_name"], "lines": [
            f"{x['item_code']} · {x['qty'].normalize():f} {x['unit'] or ''}".strip(),
            f"{x['customer_name']} · 지시 {x['work_order_no']}", f"입고 {x['received_on']} · {x['location_code']}",
            *(["취소된 입고입니다"] if x["canceled_at"] else [])]}], screen_id="MAT-030")
    if f["ready"] != "1" and f["pq"] and conn.q1("select 1 from work_order where work_order_no = %s", (f["pq"].strip(),)):
        return RedirectResponse(f"{path}?{urlencode({'wo': f['pq'].strip()})}", status_code=303)
    if f["state"] and f["state"] not in PRODUCT_STATES:
        raise _bad("상태", f"{' · '.join(PRODUCT_STATES)} 중 하나여야 합니다")
    picked = conn.q1(_RECEIVE_ORDERS + " where work_order_no = %s", (f["wo"],)) if f["wo"] else None
    if picked:
        picked["default_qty"] = picked["good_qty"] - picked["received_qty"]
        last = conn.q1("""select pr.location_id from product_receipt pr join product_lot p on p.id = pr.product_lot_id
                           where p.item_id = (select item_id from work_order where id = %s) and pr.canceled_at is null
                           order by pr.id desc limit 1""", (picked["id"],)) \
            or conn.q1("select location_id from product_receipt where canceled_at is null order by id desc limit 1")
        picked["last_location"] = last["location_id"] if last else None
    params = {"q": f"%{f['q']}%" if f["q"] else None, "lot": f"%{f['lot']}%" if f["lot"] else None,
              "wo": (f["wo"] if picked else f"%{f['wo']}%") if f["wo"] else None, "state": f["state"] or None}
    rows = conn.q(f"""{_PRODUCT_BASE} select * from found where (%(state)s::text is null or state = %(state)s)
                       order by received_on desc, id desc limit 500""", params)
    counts = {r["state"]: r["n"] for r in conn.q(f"{_PRODUCT_BASE} select state, count(*) as n from found group by state", params)}
    found = []
    if not picked:          # 입고할 양품이 남은 지시부터 납기 순으로
        found = conn.q(_RECEIVE_ORDERS + """ where status in ('발행', '진행')
                          and (%(q)s::text is null or work_order_no ilike %(q)s or request_no ilike %(q)s or item_code ilike %(q)s
                               or item_name ilike %(q)s or customer_name ilike %(q)s)
                          and (not %(ready)s or good_qty > received_qty)
                        order by good_qty - received_qty <= 0, due_date, id limit %(lim)s""",
                       {"q": f"%{f['pq']}%" if f["pq"] else None, "lim": PRODUCT_PICK, "ready": f["ready"] == "1"})
    edit = None
    if qs(request, "edit"):
        edit = _product_receipt(path_id(qs(request, "edit")))
        if edit is None or edit["canceled_at"]:
            raise http.not_found()
    done = _product_receipt(path_id(f["done"])) if picked and f["done"] and not edit else None
    if done and (done["canceled_at"] or done["work_order_no"] != picked["work_order_no"]):
        done = None
    daily = None
    if picked and qs(request, "daily") and rbac.can(user, "PRD-010"):
        daily = conn.q1("""select id, work_date, equipment_code from production_daily
                          where id = %s and work_order_id = %s""", (path_id(qs(request, "daily")), picked["id"]))
    return templating.render(request, "mat/product_receipts.html", {
        "rows": rows, "f": f, "picked": picked, "found": found, "pick_limit": PRODUCT_PICK, "locations": locations(),
        "done": done, "daily": daily, "edit": edit,
        "states": PRODUCT_STATES, "counts": {k: counts.get(k, 0) for k in PRODUCT_STATES}, "total": sum(counts.values()),
        "today": date.today().isoformat(), "can_w": rbac.can(user, "MAT-030", "W")}, screen_id="MAT-030")


@router.post("/mat/product-receipts")
def create_product_receipt(request: Request, work_order_id: str = Form(""), work_order_no: str = Form(""),
                           qty: str = Form(""), location_id: str = Form(""), received_on: str = Form(""),
                           note: str = Form(""),
                           user: rbac.User = rbac.require_fn("F-MAT-031")):
    wo = work_order_in(work_order_id, work_order_no)
    q = num_in(qty, "수량", required=False)
    if q is None:                                   # 비우면 일보 완료 수량 기본값
        q = default_receipt_qty(wo["id"])
        if q <= 0:
            raise _bad("수량", "생산일보 완료 수량(기존 입고 제외)이 없습니다 — 수량을 입력하세요")
    loc = location_in(location_id, "입고 위치")
    on = date_in(received_on, "입고일")
    memo = text_in(note, "비고")
    with conn.tx() as cur:
        no = numbering.next(numbering.PLOT, cur)
        cur.execute("""insert into product_lot (lot_no, item_id, work_order_id, qty, created_by)
                       values (%s, %s, %s, %s, %s) returning id""", (no, wo["item_id"], wo["id"], q, user.login_id))
        lot_id = cur.fetchone()["id"]
        cur.execute("""insert into product_receipt (work_order_id, product_lot_id, location_id, qty, received_on, note, created_by)
                       values (%s, %s, %s, %s, coalesce(%s, current_date), %s, %s) returning id""",
                    (wo["id"], lot_id, loc["id"], q, on, memo, user.login_id))
        prid = cur.fetchone()["id"]
        cur.execute("""insert into lot_stock (lot_kind, lot_id, location_id, qty, status, created_by)
                       values ('제품', %s, %s, %s, '검사대기', %s)""", (lot_id, loc["id"], q, user.login_id))
        notify.emit(cur, "product_received", link=f"{nav.path_of('QC-020')}?lot={no}", dedupe_key=f"product_received:{no}",
                    text=f"제품 입고 {no} ({wo['work_order_no']} · {q}) — 제품검사 대기")
    resp = http.saved(request, f"제품 입고를 등록했습니다 — 제품 LOT {no}",
                      back=f"{nav.path_of('MAT-030')}?{urlencode({'wo': wo['work_order_no'], 'done': prid})}", data={"product_receipt_id": prid, "product_lot_id": lot_id, "lot_no": no, "qty": str(q)})
    audit.log_change(request, user, "F-MAT-031", f"product_receipt:{no}", f"제품 입고 {wo['work_order_no']} {q}")
    return resp


@router.post("/mat/product-receipts/{id}")
def update_product_receipt(request: Request, id: str, qty: str = Form(""), received_on: str = Form(""),
                           note: str = Form(""), cancel: str = Form(""),
                           user: rbac.User = rbac.require_fn("F-MAT-032")):
    prid = path_id(id)
    rec = conn.q1("""select pr.*, p.lot_no, p.qty as lot_qty from product_receipt pr join product_lot p on p.id = pr.product_lot_id
                      where pr.id = %s""", (prid,))
    if rec is None:
        raise http.not_found()
    if rec["canceled_at"]:
        raise _bad("제품 입고", "취소된 입고는 고칠 수 없습니다")
    is_cancel = (cancel or "").strip() in TRUTHY
    q = num_in(qty, "수량", required=False)
    on = date_in(received_on, "입고일")
    memo = text_in(note, "비고")
    if not is_cancel and q is None and on is None and memo is None:
        raise _bad("수정", "고칠 항목이 없습니다 — 수량 · 입고일 · 비고 중 하나 이상",
                   "고칠 항목이 없습니다 — 수량 · 입고일 · 비고 중 하나 이상")
    with conn.tx() as cur:
        if is_cancel or (q is not None and q != rec["qty"]):
            why = _lot_untouched(cur, "제품", rec["product_lot_id"], rec["lot_qty"])
            if why:
                raise _bad("제품 LOT", f"{rec['lot_no']}: {why} — {'취소' if is_cancel else '수량 수정'}할 수 없습니다")
        if is_cancel:
            cur.execute("update product_receipt set canceled_at = now(), canceled_by = %s, updated_at = now(), updated_by = %s "
                        "where id = %s", (user.login_id, user.login_id, prid))
            cur.execute("delete from lot_stock where lot_kind = '제품' and lot_id = %s", (rec["product_lot_id"],))
        else:
            if q is not None and q != rec["qty"]:
                cur.execute("update product_lot set qty = %s, updated_at = now(), updated_by = %s where id = %s",
                            (q, user.login_id, rec["product_lot_id"]))
                cur.execute("update lot_stock set qty = %s, updated_at = now(), updated_by = %s "
                            "where lot_kind = '제품' and lot_id = %s", (q, user.login_id, rec["product_lot_id"]))
            cur.execute("""update product_receipt set qty = coalesce(%s, qty), received_on = coalesce(%s, received_on),
                                  note = coalesce(%s, note), updated_at = now(), updated_by = %s where id = %s""",
                        (q, on, memo, user.login_id, prid))
    resp = http.saved(request, "제품 입고를 취소했습니다" if is_cancel else "제품 입고를 고쳤습니다",
                      back=nav.path_of("MAT-030"), data={"product_receipt_id": prid})
    audit.log_change(request, user, "F-MAT-032", f"product_receipt:{rec['lot_no']}",
                     "제품 입고 취소" if is_cancel else "제품 입고 수정")
    return resp


# ── MAT-040 입고·불출 내역 ──────────────────────────────────────────────────
HISTORY_RECEIPT_TABS = {label: kind for kind, label in RECEIPT_KINDS.items()}
HISTORY_KINDS = (*HISTORY_RECEIPT_TABS, "불출", "제품 입고")
HISTORY_SQL = """
select * from (
  select (%(receipt_kinds)s::jsonb ->> r.receipt_kind) as kind, r.received_on as on_date, m.lot_no, i.item_code, i.item_name, i.unit, r.supplier_name,
         null::text as work_order_no, null::text as product_name, l.location_code, m.qty, r.canceled_at is not null as canceled,
         r.created_by, r.id as ref_id
    from material_receipt r join material_lot m on m.receipt_id = r.id and m.parent_lot_id is null
    join item i on i.id = m.item_id
    left join lateral (select string_agg(distinct x.location_code, ' · ') as location_code from lot_stock s
                         join location x on x.id = s.location_id where s.lot_kind = '원자재' and s.lot_id = m.id) l on true
  union all
  select '불출', h.issued_on, m.lot_no, i.item_code, i.item_name, i.unit, r.supplier_name, w.work_order_no, wi.item_name,
         loc.location_code, l.qty, h.canceled_at is not null, h.created_by, h.id
    from material_issue h join material_issue_line l on l.issue_id = h.id
    join material_lot m on m.id = l.material_lot_id join material_receipt r on r.id = m.receipt_id
    join item i on i.id = m.item_id join work_order w on w.id = l.work_order_id join item wi on wi.id = w.item_id
    join location loc on loc.id = l.location_id
  union all
  select '제품 입고', pr.received_on, p.lot_no, i.item_code, i.item_name, i.unit, null, w.work_order_no, null,
         loc.location_code, pr.qty, pr.canceled_at is not null, pr.created_by, pr.id
    from product_receipt pr join product_lot p on p.id = pr.product_lot_id
    join item i on i.id = p.item_id join work_order w on w.id = pr.work_order_id
    join location loc on loc.id = pr.location_id
) h where (%(from)s::date is null or h.on_date >= %(from)s) and (%(to)s::date is null or h.on_date <= %(to)s)
  and (%(item)s::text is null or h.item_code ilike %(item)s or h.item_name ilike %(item)s)
  and (%(supplier)s::text is null or h.supplier_name ilike %(supplier)s)
  and (%(q)s::text is null or h.lot_no ilike %(q)s or h.item_code ilike %(q)s or h.item_name ilike %(q)s
       or h.supplier_name ilike %(q)s or h.work_order_no ilike %(q)s or h.product_name ilike %(q)s)"""

HISTORY_COLS = [("kind", "구분"), ("on_date", "일자"), ("lot_no", "LOT"), ("item_code", "품목 코드"), ("item_name", "품목명"),
                ("supplier_name", "공급사"), ("work_order_no", "작업지시"), ("qty", "수량"), ("canceled", "취소")]
#: 기간 빠른 선택 — 시작일 · 종료일을 비우면 「최근 30일」
HISTORY_PERIODS = (("today", "오늘"), ("7d", "최근 7일"), ("30d", "최근 30일"), ("month", "이번 달"), ("90d", "최근 3개월"),
                   ("all", "전체 기간"))
HISTORY_LIMIT = 2000


def _history_period(period: str, d_from, d_to) -> tuple:
    today = date.today()
    if d_from or d_to:
        return d_from, d_to, ""
    if period not in dict(HISTORY_PERIODS):
        raise _bad("기간", f"{' · '.join(k for k, _ in HISTORY_PERIODS)} 중 하나여야 합니다")
    start = {"today": today, "7d": today - timedelta(days=6), "30d": today - timedelta(days=29),
             "month": today.replace(day=1), "90d": today - timedelta(days=89), "all": None}[period]
    return start, (today if start else None), period


@router.get(nav.path_of("MAT-040"), response_class=HTMLResponse)
def history(request: Request, user: rbac.User = rbac.require_screen("MAT-040")):
    """F-MAT-041 — 원자재 입고 · 불출 · 제품 입고를 한 줄씩 날짜순으로. `period` 빠른 기간(기본 최근 30일) 또는 `from`/`to`
    · `kind` 구분 · `q` LOT · 품목 · 공급사 · 지시번호 · `item`/`supplier`(옛 조건) · `format=csv` 같은 조건의 엑셀."""
    f = {k: qs(request, k) for k in ("from", "to", "item", "supplier", "kind", "format", "q", "period", "completion", "product", "record")}
    if f["record"] not in ("", "active", "canceled"):
        raise _bad("처리 상태", "정상 또는 취소를 선택해 주세요")
    if f["kind"] and f["kind"] not in HISTORY_KINDS:
        raise _bad("구분", f"{' · '.join(HISTORY_KINDS)} 중 하나여야 합니다")
    d_from, d_to = date_in(f["from"], "시작일"), date_in(f["to"], "종료일")
    if d_from and d_to and d_from > d_to:
        raise _bad("기간", "시작일이 종료일보다 늦습니다")
    d_from, d_to, f["period"] = _history_period(f["period"] or "30d", d_from, d_to)
    params = {"from": d_from, "to": d_to, "receipt_kinds": Jsonb(RECEIPT_KINDS),
              **{k: f"%{f[k]}%" if f[k] else None for k in ("item", "supplier", "q")}}
    history_sql = HISTORY_SQL
    completion = None
    if f["completion"]:
        cid = path_id(f["completion"])
        completion = conn.q1("select customer_name from customer where id = %s", (cid,))
        if not completion or not f["product"]:
            raise http.not_found()
        f["kind"] = "제품 입고"
        params.update(customer=cid, product=f["product"])
        history_sql += """ and h.kind = '제품 입고' and not h.canceled and h.item_code = %(product)s
                          and exists (select 1 from work_order w join production_request r on r.id = w.request_id
                                      where w.work_order_no = h.work_order_no and r.customer_id = %(customer)s)"""
    if f["record"] and not completion:
        history_sql += " and h.canceled = %(canceled)s"
        params["canceled"] = f["record"] == "canceled"
    counts = {r["kind"]: r for r in conn.q(f"""select kind, count(*) filter (where not canceled) as n,
                                                    count(*) filter (where canceled) as canceled
                                               from ({history_sql}) x group by kind""", params)}
    rows = conn.q(f"select * from ({history_sql}) x where (%(kind)s::text is null or kind = %(kind)s) "
                  "order by on_date desc, ref_id desc, kind, lot_no limit %(lim)s",
                  {**params, "kind": f["kind"] or None, "lim": HISTORY_LIMIT})
    if f["format"] == "csv":                       # 엑셀 — 같은 조건의 CSV (엑셀이 연다 · UTF-8 BOM)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([c[1] for c in HISTORY_COLS])
        for r in rows:
            w.writerow([("취소" if r[k] else "") if k == "canceled" else ("" if r[k] is None else r[k])
                        for k, _ in HISTORY_COLS])
        audit.write_log(log_type=audit.VIEW, login_id=user.login_id, role_code=user.role_code, method="GET",
                        path=request.url.path, screen_id="MAT-040", function_id="F-MAT-041", detail="CSV 내려받기",
                        ip=audit.client_ip(request))
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=mat-history.csv"})
    if f["format"]:
        raise _bad("형식", f"모르는 형식입니다: {f['format'][:20]}")
    return templating.render(request, "mat/history.html", {
        "rows": rows, "f": f, "d_from": d_from, "d_to": d_to, "kinds": HISTORY_KINDS, "periods": HISTORY_PERIODS,
        "completion": completion, "counts": {k: counts.get(k, {"n": 0, "canceled": 0}) for k in HISTORY_KINDS}, "limit": HISTORY_LIMIT,
        "weekdays": "월화수목금토일", "receipt_tabs": HISTORY_RECEIPT_TABS, "receipt_url": _receipt_url}, screen_id="MAT-040")
