"""QC 품질 검사 — QC-010 입고검사 · QC-020 제품검사 판정 · QC-030 검사 이력 (개발2).

판정은 고치지 않고 차수(seq) 새 행으로 남긴다 — LOT 의 판정 = 가장 큰 seq (D-515).
쓰기 경계 예외: `lot_stock.status` 만 바꾼다 — 합격 → 가용 · 불합격 → 보류 (D-510 · db-schema §2.2).
판정은 그 LOT 과, 자기 판정이 없는 분할 자식 LOT 의 재고 행에 함께 적용한다(분할 LOT 은 원 LOT 의 판정을 따른다 — trace 와 같은 규칙).
출하 확정 뒤의 재판정은 나간 출하를 바꾸지 않는다 — 남은 재고 상태만 바꾸고 trace 가 「출하 후 불합격」을 보인다(D-515).
경로의 `{id}` 는 재판정할 **LOT 의 id**(QC-010 은 material_lot.id · QC-020 은 product_lot.id) 다.
"""

from __future__ import annotations

import json
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from ...db import conn
from .. import nav, notify, rbac, templating, trace
from ..util import audit, http
from ..util.forms import _bad, date_in, id_in, num_in, path_id, qs, text_in
from .ins import _check as _defect_total, _defects_in, defect_types

router = APIRouter()

RESULTS = ("합격", "불합격")
STATUS_OF = {"합격": "가용", "불합격": "보류"}
STOCK_STATUSES = ("검사대기", "가용", "보류")   # lot_stock_status_chk


def _status_in(value: str) -> None:
    """조회 조건 `status` — 재고 상태 셋 중 하나. 그 밖은 422(조회 조건의 형식 오류)."""
    if value and value not in STOCK_STATUSES:
        raise _bad("재고 상태", f"검사대기 · 가용 · 보류 중 하나입니다: {value}")

KIND = {   # 구분 → (LOT 테이블, 판정 테이블, 판정 FK, lot_stock.lot_kind, 화면)
    "원자재": ("material_lot", "incoming_inspection", "material_lot_id", "원자재", "QC-010"),
    "제품": ("product_lot", "product_inspection", "product_lot_id", "제품", "QC-020"),
}


def _result_in(value: str | None) -> str:
    v = (value or "").strip()
    if v not in RESULTS:
        raise _bad("판정", "합격 또는 불합격을 고르세요")
    return v


def _items_in(names: list[str], values: list[str]) -> dict:
    if len(names) != len(values):
        raise http.validation_error("검사 항목의 칸 수가 맞지 않습니다", fields=[{"name": "검사 항목", "reason": "칸 수 불일치"}])
    out = {}
    for n, (k, v) in enumerate(zip(names, values), start=1):
        k = text_in(k, f"{n}행 검사 항목", max_len=100)
        v = text_in(v, f"{n}행 값", max_len=200)
        if k is None and v is None:
            continue
        if k is None:
            raise _bad(f"{n}행 검사 항목", "항목 이름을 입력하세요")
        out[k] = v
    return out


def _lot_for(cur, kind: str, lot_id: int | None, lot_no: str | None, *, lock: bool = True) -> dict:
    table = KIND[kind][0]
    if lot_id is not None:
        cur.execute(f"select * from {table} where id = %s" + (" for update" if lock else ""), (lot_id,))
    else:
        cur.execute(f"select * from {table} where lot_no = %s" + (" for update" if lock else ""), (lot_no,))
    lot = cur.fetchone()
    if lot is None:
        raise _bad("LOT", f"없는 {kind} LOT 입니다: {lot_id if lot_id is not None else lot_no}")
    if lot.get("canceled_at"):
        raise _bad("LOT", f"취소된 LOT 입니다: {lot['lot_no']}")
    return lot


def _judge(cur, kind: str, lot: dict, result: str, items: dict, note: str | None, user, *, rejudge: bool) -> dict:
    """판정 한 행 + 재고 상태. 같은 트랜잭션 안에서 부른다. 반환 = {seq, status, lots(상태를 바꾼 LOT id)}."""
    table, insp, fk, lot_kind, _sid = KIND[kind]
    cur.execute(f"select coalesce(max(seq), 0) as seq from {insp} where {fk} = %s", (lot["id"],))
    last = cur.fetchone()["seq"]
    cur.execute("select status from lot_stock where lot_kind = %s and lot_id = %s", (lot_kind, lot["id"]))
    statuses = {r["status"] for r in cur.fetchall()}
    if rejudge:
        if last == 0:
            raise _bad("재판정", f"{lot['lot_no']} 은(는) 아직 판정이 없습니다 — 먼저 판정합니다")
    else:
        if last > 0 or (statuses and statuses != {"검사대기"}):
            raise _bad("판정", f"검사대기 LOT 이 아닙니다: {lot['lot_no']} — 이미 판정한 LOT 은 재판정합니다")
        if not statuses:
            raise _bad("판정", f"{lot['lot_no']} 의 재고 행이 없습니다")
    seq = last + 1
    cur.execute(f"""insert into {insp} ({fk}, seq, result, items, inspector, note, created_by)
                    values (%s, %s, %s, %s::jsonb, %s, %s, %s) returning id, inspected_at""",
                (lot["id"], seq, result, json.dumps(items, ensure_ascii=False), user.login_id, note, user.login_id))
    row = cur.fetchone()
    # 분할 자식 중 자기 판정이 없는 LOT 은 원 LOT 의 판정을 따른다
    cur.execute(f"""with recursive down as (
                        select id from {table} where id = %s
                        union all
                        select t.id from down join {table} t on t.parent_lot_id = down.id
                         where not exists (select 1 from {insp} q where q.{fk} = t.id)
                    ) select id from down""", (lot["id"],))
    ids = [r["id"] for r in cur.fetchall()]
    status = STATUS_OF[result]
    cur.execute("update lot_stock set status = %s, updated_at = now(), updated_by = %s "
                "where lot_kind = %s and lot_id = any(%s)", (status, user.login_id, lot_kind, ids))
    return {"seq": seq, "status": status, "lots": ids, "inspection_id": row["id"], "inspected_at": row["inspected_at"]}


# ── QC-010 입고검사 ────────────────────────────────────────────────────────
@router.get(nav.path_of("QC-010"), response_class=HTMLResponse)
def incoming(request: Request, user: rbac.User = rbac.require_screen("QC-010")):
    f = {k: qs(request, k) for k in ("receipt", "lot", "status")}
    _status_in(f["status"])
    sql = """select m.id, m.parent_lot_id, m.lot_no, m.qty, m.supplier_lot_no, r.id as receipt_id, r.supplier_name, r.received_on,
                    i.item_code, i.item_name,
                    (select string_agg(distinct s.status, '·') from lot_stock s where s.lot_kind = '원자재' and s.lot_id = m.id) as status,
                    q.seq, q.result, q.inspected_at, q.inspector, q.note
               from material_lot m
               join material_receipt r on r.id = m.receipt_id
               join item i on i.id = m.item_id
               left join lateral (select seq, result, inspected_at, inspector, note from incoming_inspection
                                   where material_lot_id = m.id order by seq desc limit 1) q on true
              where m.canceled_at is null and m.inspection_required"""
    params: list = []
    if f["receipt"]:
        sql += " and r.id = %s"
        params.append(path_id(f["receipt"]))
    if f["lot"]:
        sql += " and m.lot_no ilike %s"
        params.append(f"%{f['lot']}%")
    if f["status"]:   # HOME 카드 `?status=검사대기` — 그 재고 상태의 행이 있는 LOT 만
        sql += " and exists (select 1 from lot_stock s where s.lot_kind = '원자재' and s.lot_id = m.id and s.status = %s)"
        params.append(f["status"])
    rows = conn.q(sql + " order by q.seq is not null, r.received_on desc, m.lot_no limit 500", params)
    edit = qs(request, "edit")
    selected = next((r for r in rows if str(r["id"]) == edit), None)
    inherited = trace.lot_judgements("원자재", [r["id"] for r in rows if r["parent_lot_id"] and not r["seq"]])
    for row in rows:
        row["inherited"] = inherited.get(row["id"])
    direct = [r for r in rows if not r["inherited"]]
    list_url = nav.path_of("QC-010") + "?" + urlencode({k: v for k, v in f.items() if v})
    for row in rows:
        row["select_url"] = list_url + ("&" if not list_url.endswith("?") else "") + urlencode({"edit": row["id"]}) + "#inspection-editor"
    return templating.render(request, "qc/incoming.html", {
        "selected": selected, "selection_missing": bool(edit and not selected), "list_url": list_url,
        "counts": {"대기": sum(r["seq"] is None for r in direct),
                   "합격": sum(r["result"] == "합격" for r in rows),
                   "불합격": sum(r["result"] == "불합격" for r in rows)},
        "pending": [r for r in direct if r["seq"] is None], "inherited": [r for r in rows if r["inherited"]], "judged": [r for r in rows if r["seq"] is not None],
        "f": f, "results": RESULTS, "can_w": rbac.can(user, "QC-010", "W")}, screen_id="QC-010")


def _inspection_receipt(request, kind, lot, out, result):
    """보류 재고에서 왔다면 실제 판정 적용 대상인 위치에만 복귀한다."""
    if not http.wants_html(request) or not hasattr(request, "session"):
        return
    receipt = {"kind": kind, "no": lot["lot_no"], "seq": out["seq"], "result": result,
               "status": out["status"], "affected": len(out["lots"])}
    stock = qs(request, "stock")
    if stock.isascii() and stock.isdigit() and len(stock) <= 18:
        table = KIND[kind][0]
        row = conn.q1(f"""select s.id, l.lot_no from lot_stock s join {table} l on l.id = s.lot_id
                          where s.id = %s and s.lot_kind = %s and s.lot_id = any(%s)""",
                      (int(stock), kind, out["lots"]))
        if row:
            receipt["stock"] = row
    request.session[http.FLASH_KEY]["inspection"] = receipt


def _incoming_write(request, user, fn_id: str, lot_id: int | None, lot_no: str | None, result: str, items: dict,
                    note: str | None, *, rejudge: bool):
    with conn.tx() as cur:
        lot = _lot_for(cur, "원자재", lot_id, lot_no)
        out = _judge(cur, "원자재", lot, result, items, note, user, rejudge=rejudge)
        # 입고 알림을 눌러 연 화면 — 그 입고의 LOT 이 모두 판정되면 닫힌다
        cur.execute("""select count(*) as n from material_lot m where m.receipt_id = %s and m.canceled_at is null and m.inspection_required
                          and not exists (select 1 from incoming_inspection q where q.material_lot_id = m.id)""",
                    (lot["receipt_id"],))
        if cur.fetchone()["n"] == 0:
            notify.handle_by_link(cur, f"{nav.path_of('QC-010')}?receipt={lot['receipt_id']}", user)
    verb = "재판정" if rejudge else "판정"
    resp = http.saved(request, f"{lot['lot_no']} 입고검사 {verb}: {result} → 재고 {out['status']}",
                      back=nav.path_of("QC-010"),
                      data={"lot_no": lot["lot_no"], "seq": out["seq"], "status": out["status"]})
    _inspection_receipt(request, "원자재", lot, out, result)
    audit.log_change(request, user, fn_id, f"incoming_inspection:{lot['lot_no']}#{out['seq']}", f"입고검사 {verb} {result}")
    return resp


@router.post("/qc/incoming")
def create_incoming(request: Request, material_lot_id: str = Form(""), lot_no: str = Form(""), result: str = Form(""),
                    item_name: list[str] = Form([]), item_value: list[str] = Form([]), note: str = Form(""),
                    user: rbac.User = rbac.require_fn("F-QC-011")):
    lid = id_in(material_lot_id, "원자재 LOT", required=False)
    no = text_in(lot_no, "LOT 번호")
    if lid is None and no is None:
        raise _bad("원자재 LOT", "필수 선택입니다", "판정할 원자재 LOT 을 고르세요")
    return _incoming_write(request, user, "F-QC-011", lid, no, _result_in(result), _items_in(item_name, item_value),
                           text_in(note, "비고"), rejudge=False)


@router.post("/qc/incoming/{id}")
def rejudge_incoming(request: Request, id: str, result: str = Form(""),
                     item_name: list[str] = Form([]), item_value: list[str] = Form([]), note: str = Form(""),
                     user: rbac.User = rbac.require_fn("F-QC-012")):
    lid = path_id(id)
    if conn.q1("select 1 from material_lot where id = %s", (lid,)) is None:
        raise http.not_found()
    return _incoming_write(request, user, "F-QC-012", lid, None, _result_in(result), _items_in(item_name, item_value),
                           text_in(note, "비고"), rejudge=True)


# ── QC-020 제품검사 판정 ──────────────────────────────────────────────────
@router.get(nav.path_of("QC-020"), response_class=HTMLResponse)
def product(request: Request, user: rbac.User = rbac.require_screen("QC-020")):
    f = {k: qs(request, k) for k in ("lot", "wo", "status")}
    _status_in(f["status"])
    sql = """select p.id, p.lot_no, p.qty, p.parent_lot_id, w.work_order_no, i.item_code, i.item_name,
                    (select string_agg(distinct s.status, '·') from lot_stock s where s.lot_kind = '제품' and s.lot_id = p.id) as status,
                    (select coalesce(sum(s.allocated_qty), 0) from lot_stock s where s.lot_kind = '제품' and s.lot_id = p.id) as allocated_qty,
                    q.seq, q.result, q.inspected_at, q.inspector, q.note, q.inspected_qty, q.defect_qty, q.defects,
                    (select count(distinct so.id) from shipment_line sl join shipment_order so on so.id = sl.shipment_order_id
                      where sl.product_lot_id = p.id and so.status = '확정') as shipped_n
               from product_lot p
               join work_order w on w.id = p.work_order_id
               join item i on i.id = p.item_id
               left join lateral (select seq, result, inspected_at, inspector, note, inspected_qty, defect_qty, defects from product_inspection
                                   where product_lot_id = p.id order by seq desc limit 1) q on true
              where not exists (select 1 from product_receipt pr where pr.product_lot_id = p.id and pr.canceled_at is not null)"""
    params: list = []
    if f["lot"]:
        sql += " and p.lot_no ilike %s"
        params.append(f"%{f['lot']}%")
    if f["wo"]:
        sql += " and w.work_order_no ilike %s"
        params.append(f"%{f['wo']}%")
    if f["status"]:   # HOME 카드 `?status=검사대기`
        sql += " and exists (select 1 from lot_stock s where s.lot_kind = '제품' and s.lot_id = p.id and s.status = %s)"
        params.append(f["status"])
    rows = conn.q(sql + " order by q.seq is not null, p.created_at desc, p.lot_no limit 500", params)
    edit = qs(request, "edit")
    selected = next((r for r in rows if str(r["id"]) == edit), None)
    if selected:
        selected["source_no"] = selected["lot_no"]
        if selected["parent_lot_id"] and not selected["seq"]:
            inherited = trace.lot_judgements("제품", [selected["id"]]).get(selected["id"])
            if inherited:
                selected["source_no"] = inherited["source_no"]
                selected["inherited"] = inherited
        if selected["seq"]:
            # 재판정과 같은 범위로 계산한다. 자체 판정이 있는 분할 LOT 아래는 제외한다.
            selected["impact"] = conn.q1("""with recursive affected as (
                    select id from product_lot where id = %s
                    union all
                    select p.id from affected a join product_lot p on p.parent_lot_id = a.id
                     where not exists (select 1 from product_inspection q where q.product_lot_id = p.id)
                )
                select (select count(*) - 1 from affected) as children,
                       (select coalesce(sum(allocated_qty), 0) from lot_stock
                         where lot_kind = '제품' and lot_id in (select id from affected)) as allocated,
                       count(distinct o.id) as confirmed
                  from shipment_line l join shipment_order o on o.id = l.shipment_order_id
                 where o.status = '확정' and l.product_lot_id in (select id from affected)""", (selected["id"],))
    list_url = nav.path_of("QC-020") + "?" + urlencode({k: v for k, v in f.items() if v})
    for row in rows:
        row["select_url"] = list_url + ("&" if not list_url.endswith("?") else "") + urlencode({"edit": row["id"]}) + "#inspection-editor"
    return templating.render(request, "qc/product.html", {
        "selected": selected, "selection_missing": bool(edit and not selected), "list_url": list_url,
        "counts": {"대기": sum(r["seq"] is None and not r["parent_lot_id"] for r in rows),
                   "합격": sum(r["result"] == "합격" for r in rows),
                   "불합격": sum(r["result"] == "불합격" for r in rows)},
        "pending": [r for r in rows if r["seq"] is None and not r["parent_lot_id"]],
        "inherited": [r for r in rows if r["seq"] is None and r["parent_lot_id"]],
        "judged": [r for r in rows if r["seq"] is not None],
        "f": f, "results": RESULTS, "can_w": rbac.can(user, "QC-020", "W"),
        "defect_types": [d for d in defect_types() if d["use_yn"] == "Y"],
        "defect_names": {d["code"]: d["code_name"] for d in defect_types()}}, screen_id="QC-020")


def _qty_in(inspected_qty: str, defect_qty: str, codes: list[str], qtys: list[str]) -> dict:
    """최종검수 수량 · 불량 수량 · 불량유형별 수량(D-538) — 모두 선택. 불량 = 유형 합(적지 않으면 합으로) ≤ 검사 수량."""
    inspected = num_in(inspected_qty, "검사 수량", required=False, allow_zero=True)
    defect = num_in(defect_qty, "불량 수량", required=False, allow_zero=True)
    defects = _defects_in(codes, qtys)
    if defect is None and not defects:
        return {"inspected_qty": inspected, "defect_qty": None, "defects": {}}
    return {"inspected_qty": inspected, "defect_qty": _defect_total(inspected, defect, defects), "defects": defects}


def _product_write(request, user, fn_id: str, lot_id: int | None, lot_no: str | None, result: str, items: dict,
                   note: str | None, *, rejudge: bool, qty: dict | None = None):
    with conn.tx() as cur:
        lot = _lot_for(cur, "제품", lot_id, lot_no)
        out = _judge(cur, "제품", lot, result, items, note, user, rejudge=rejudge)
        if qty and (qty["inspected_qty"] is not None or qty["defect_qty"] is not None):
            if qty["inspected_qty"] is not None and qty["inspected_qty"] > lot["qty"]:
                raise _bad("검사 수량", f"검사 수량 {qty['inspected_qty']} 이 LOT 수량 {lot['qty']} 을(를) 넘습니다")
            cur.execute("""update product_inspection set inspected_qty = %s, defect_qty = %s, defects = %s::jsonb
                            where id = %s""",                      # 방금 넣은 판정 행 — 같은 트랜잭션 (D-538)
                        (qty["inspected_qty"], qty["defect_qty"], json.dumps(qty["defects"], ensure_ascii=False), out["inspection_id"]))
        verb = "재판정" if rejudge else "판정"
        notify.emit(cur, "judged", link=f"{nav.path_of('SHP-010')}?lot={lot['lot_no']}",
                    dedupe_key=f"judged:{lot['lot_no']}:{out['seq']}",
                    text=f"제품검사 {verb} {lot['lot_no']} {result}" + (" — 출하 확정 불가" if result == "불합격" else " — 출하 가능"))
        notify.handle_by_link(cur, f"{nav.path_of('QC-020')}?lot={lot['lot_no']}", user)
        cur.execute("""select count(distinct so.id) as n from shipment_line sl join shipment_order so on so.id = sl.shipment_order_id
                        where sl.product_lot_id = any(%s) and so.status = '확정'""", (out["lots"],))
        shipped = cur.fetchone()["n"]
    msg = f"{lot['lot_no']} 제품검사 {verb}: {result} → 재고 {out['status']}"
    if shipped and result == "불합격":
        msg += f" — 이미 확정된 출하 {shipped}건은 유지됩니다. 반품·정정 여부를 확인하세요."
    resp = http.saved(request, msg, back=nav.path_of("QC-020"), data={"lot_no": lot["lot_no"], "seq": out["seq"], "status": out["status"],
                                          "shipped_after": bool(shipped)})
    _inspection_receipt(request, "제품", lot, out, result)
    audit.log_change(request, user, fn_id, f"product_inspection:{lot['lot_no']}#{out['seq']}", f"제품검사 {verb} {result}")
    return resp


@router.post("/qc/product")
def create_product(request: Request, product_lot_id: str = Form(""), lot_no: str = Form(""), result: str = Form(""),
                   item_name: list[str] = Form([]), item_value: list[str] = Form([]), note: str = Form(""),
                   inspected_qty: str = Form(""), defect_qty: str = Form(""),
                   defect_code: list[str] = Form([]), defect_code_qty: list[str] = Form([]),
                   user: rbac.User = rbac.require_fn("F-QC-021")):
    lid = id_in(product_lot_id, "제품 LOT", required=False)
    no = text_in(lot_no, "LOT 번호")
    if lid is None and no is None:
        raise _bad("제품 LOT", "필수 선택입니다", "판정할 제품 LOT 을 고르세요")
    return _product_write(request, user, "F-QC-021", lid, no, _result_in(result), _items_in(item_name, item_value),
                          text_in(note, "비고"), rejudge=False,
                          qty=_qty_in(inspected_qty, defect_qty, defect_code, defect_code_qty))


@router.post("/qc/product/{id}")
def rejudge_product(request: Request, id: str, result: str = Form(""),
                    item_name: list[str] = Form([]), item_value: list[str] = Form([]), note: str = Form(""),
                    inspected_qty: str = Form(""), defect_qty: str = Form(""),
                    defect_code: list[str] = Form([]), defect_code_qty: list[str] = Form([]),
                    user: rbac.User = rbac.require_fn("F-QC-022")):
    lid = path_id(id)
    if conn.q1("select 1 from product_lot where id = %s", (lid,)) is None:
        raise http.not_found()
    return _product_write(request, user, "F-QC-022", lid, None, _result_in(result), _items_in(item_name, item_value),
                          text_in(note, "비고"), rejudge=True,
                          qty=_qty_in(inspected_qty, defect_qty, defect_code, defect_code_qty))


# ── QC-030 검사 이력 ──────────────────────────────────────────────────────
HISTORY_SQL = """
select * from (
  select '입고검사' as kind, q.id as inspection_id, m.id as lot_id, null::numeric as inspected_qty, null::numeric as defect_qty, null::jsonb as defects, m.lot_no, i.item_code, i.item_name, q.seq, q.result, q.inspected_at, q.inspector, q.note, q.items,
         lag(q.result) over (partition by q.material_lot_id order by q.seq) as prev_result,
         lag(q.inspected_at) over (partition by q.material_lot_id order by q.seq) as prev_at,
         q.seq = max(q.seq) over (partition by q.material_lot_id) as is_latest
    from incoming_inspection q join material_lot m on m.id = q.material_lot_id join item i on i.id = m.item_id
  union all
  select '제품검사', q.id, p.id, q.inspected_qty, q.defect_qty, q.defects, p.lot_no, i.item_code, i.item_name, q.seq, q.result, q.inspected_at, q.inspector, q.note, q.items,
         lag(q.result) over (partition by q.product_lot_id order by q.seq),
         lag(q.inspected_at) over (partition by q.product_lot_id order by q.seq),
         q.seq = max(q.seq) over (partition by q.product_lot_id)
    from product_inspection q join product_lot p on p.id = q.product_lot_id join item i on i.id = p.item_id
) h where true"""


@router.get(nav.path_of("QC-030"), response_class=HTMLResponse)
def history(request: Request, user: rbac.User = rbac.require_screen("QC-030")):
    f = {k: qs(request, k) for k in ("from", "to", "item", "result", "kind", "lot", "exact")}
    d_from, d_to = date_in(f["from"], "시작일"), date_in(f["to"], "종료일")
    if d_from and d_to and d_from > d_to:
        raise _bad("조회 기간", "종료일은 시작일과 같거나 이후여야 합니다")
    if f["kind"] and f["kind"] not in ("입고검사", "제품검사"):
        raise _bad("검사 구분", "입고검사 또는 제품검사를 고르세요")
    if f["result"] and f["result"] not in RESULTS:
        raise _bad("판정", f"모르는 판정입니다: {f['result'][:20]}")
    sql, params = HISTORY_SQL, []
    if d_from:
        sql += " and h.inspected_at >= %s"
        params.append(d_from)
    if d_to:
        sql += " and h.inspected_at < %s::date + 1"
        params.append(d_to)
    if f["item"]:
        sql += " and (h.item_code ilike %s or h.item_name ilike %s)"
        params += [f"%{f['item']}%"] * 2
    if f["result"]:
        sql += " and h.result = %s"
        params.append(f["result"])
    if f["kind"]:
        sql += " and h.kind = %s"
        params.append(f["kind"])
    if f["lot"]:
        exact = f["exact"] == "1"
        sql += " and h.lot_no = %s" if exact else " and h.lot_no ilike %s"
        params.append(f["lot"] if exact else f"%{f['lot']}%")
    rows = conn.q(sql + " order by h.inspected_at desc, h.lot_no, h.seq desc limit 1000", params)
    base = nav.path_of("QC-030")
    filters = {k: v for k, v in f.items() if v}
    list_url = base + ("?" + urlencode(filters) if filters else "")
    detail = qs(request, "detail")
    selected = None
    for row in rows:
        row["detail_key"] = f"{row['kind']}:{row['inspection_id']}"
        row["detail_url"] = base + "?" + urlencode({**filters, "detail": row["detail_key"]}) + "#history-detail"
        if row["detail_key"] == detail:
            selected = row
    result_links = {result: base + "?" + urlencode({**filters, "result": result}) for result in ("", *RESULTS)}
    return templating.render(request, "qc/history.html", {
        "rows": rows, "f": f, "results": RESULTS, "result_links": result_links,
        "defect_names": {d["code"]: d["code_name"] for d in defect_types()} if selected and selected["defects"] else {},
        "selected": selected, "selection_missing": bool(detail and not selected), "list_url": list_url,
        "counts": {"전체 이력": len(rows), "합격": sum(r["result"] == "합격" for r in rows),
                   "불합격": sum(r["result"] == "불합격" for r in rows)},
    }, screen_id="QC-030")
