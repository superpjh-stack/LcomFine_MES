"""SHP 출하 — SHP-010 출하 지시 · SHP-020 출하 확정 · SHP-030 출하 이력 (개발3).

기능 7 (contracts/function-list.md):
  F-SHP-011 POST /shp/orders                 출하 지시 등록 — 가용 안에서 LOT 할당 (`lot_stock.allocated_qty` · 행 잠금)
  F-SHP-012 POST /shp/orders/{id}            출하 지시 수정 — 할당을 풀고 다시 잡는다 · 확정된 출하 422 · 라인 전부 제거 = 지시 취소(Ruling 21)
  F-SHP-013 GET  /shp/orders                 출하 지시 조회 (화면)
  F-SHP-021 POST /shp/confirm/{id}/confirm   출하 확정 — 미판정·불합격 LOT 422 · qty · allocated_qty 함께 감소 · stock_move LOT 라인마다 1행
  F-SHP-022 GET  /shp/confirm                출하 확정 대상 조회 (화면)
  F-SHP-023 POST /shp/confirm/{id}/adjust    반품·정정 등록 — 확정된 출하만 · `shipment_adjust`(불변) · 재고는 바꾸지 않는다 (D-515)
  F-SHP-031 GET  /shp/history                출하 이력 조회 (화면) — 반품·정정을 원 출하 아래에 묶는다

쓰기 경계: `shipment_order` · `shipment_line` · `shipment_adjust` + 예외 `lot_stock`(할당 · 확정 감소) · `stock_move`(확정) · `notification`(notify).
할당의 동시성: 할당할 `lot_stock` 행을 **`select … for update` 로 잠근 뒤** 가용(qty − allocated_qty)을 다시 읽어 판정한다 —
같은 LOT 에 두 지시가 동시에 들어오면 뒤의 것은 앞의 것이 커밋할 때까지 기다렸다가 줄어든 가용으로 판정받는다(422).
잠금 순서는 lot_stock.id 오름차순(교착 방지).
조회·행 잠금은 `app.shipment_queries`에서 가져온다. 쓰기·할당 판정·트랜잭션은 이 라우터가 담당한다.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

from ...db import conn
from .. import nav, notify, numbering, rbac, stats, templating
from ..util import audit, http, xlsx
from ..shipment_queries import (
    _available_stock, _customer, _customers, _judgements, _lock_order, _lock_stock, _order_lines, _request,
)

router = APIRouter()

P_ORDERS = nav.path_of("SHP-010")    # /shp/orders
P_CONFIRM = nav.path_of("SHP-020")   # /shp/confirm
P_HISTORY = nav.path_of("SHP-030")   # /shp/history

#: numeric(14,3) 이 담을 수 있는 가장 큰 수 + 1
_QTY_LIMIT = Decimal("100000000000")
#: 출하 지시 화면의 LOT 할당 입력 줄 수
LINE_SLOTS = 5
ADJUST_KINDS = ("반품", "정정")


# ── 입력 검사 (사람이 읽는 문장으로 먼저 거른다 — 422) ──────────────────────────

def _path_id(raw: str) -> int:
    """경로의 키 — 숫자가 아니면 「그런 대상이 없다」 404 (api-contract §1)."""
    if not raw.isdigit() or len(raw) > 18:
        raise http.not_found()
    return int(raw)


def _qty(raw: str | None, label: str, *, allow_negative: bool = False) -> Decimal:
    text = (raw or "").strip().replace(",", "")
    if not text:
        raise http.validation_error(f"{label}을(를) 입력해 주세요", fields=[{"name": label, "reason": "필수 항목입니다"}])
    try:
        v = Decimal(text)
    except InvalidOperation:
        raise http.validation_error(f"{label}은(는) 숫자여야 합니다",
                                    fields=[{"name": label, "reason": text}]) from None
    if not v.is_finite():
        raise http.validation_error(f"{label}은(는) 숫자여야 합니다", fields=[{"name": label, "reason": text}])
    if v.as_tuple().exponent < -3:
        raise http.validation_error(f"{label}은(는) 소수 셋째 자리까지 입력할 수 있습니다",
                                    fields=[{"name": label, "reason": text}])
    if abs(v) >= _QTY_LIMIT:
        raise http.validation_error(f"{label}이(가) 저장할 수 있는 범위를 넘었습니다",
                                    fields=[{"name": label, "reason": text}])
    if v == 0 or (v < 0 and not allow_negative):
        raise http.validation_error(f"{label}은(는) 0보다 커야 합니다" if not allow_negative else f"{label}은(는) 0 일 수 없습니다",
                                    fields=[{"name": label, "reason": text}])
    return v


def _date(raw: str | None, label: str, *, required: bool) -> date | None:
    text = (raw or "").strip()
    if not text:
        if required:
            raise http.validation_error(f"{label}을(를) 입력해 주세요", fields=[{"name": label, "reason": "필수 항목입니다"}])
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise http.validation_error(f"{label} 형식이 올바르지 않습니다 (YYYY-MM-DD)",
                                    fields=[{"name": label, "reason": text}]) from None


def _opt_id(raw: str | None, label: str) -> int | None:
    text = (raw or "").strip()
    if not text:
        return None
    if not text.isdigit() or len(text) > 18:
        raise http.validation_error(f"{label} 값이 올바르지 않습니다", fields=[{"name": label, "reason": text}])
    return int(text)


FEE_MAX = Decimal("9999999999.99")


def _delivery(cur, customer_id: int, ship_to_id: str | None, method: str | None, ref: str | None, fee: str | None) -> dict:
    """납품처 · 배송 방법 · 송장 · 운임 (D-537). 납품처는 그 거래처의 사용 중인 것만. 운임은 0 이상 금액."""
    sid = _opt_id(ship_to_id, "납품처")
    if sid is not None:
        cur.execute("select customer_id, use_yn from customer_ship_to where id = %s", (sid,))
        hit = cur.fetchone()
        if hit is None or hit["customer_id"] != customer_id:
            raise http.validation_error("그 거래처의 납품처가 아닙니다", fields=[{"name": "납품처", "reason": str(sid)}])
        if hit["use_yn"] != "Y":
            raise http.validation_error("사용 중지된 납품처입니다", fields=[{"name": "납품처", "reason": str(sid)}])
    amount = None
    if (fee or "").strip():
        amount = _qty(fee, "운임")
        if amount < 0 or amount > FEE_MAX or amount != amount.quantize(Decimal("0.01")):
            raise http.validation_error("운임은 0 이상 금액(원 · 소수 둘째 자리까지)입니다",
                                        fields=[{"name": "운임", "reason": str(amount)}])
    return {"ship_to_id": sid, "delivery_method": _text(method, "배송 방법", 50),
            "delivery_ref": _text(ref, "송장 번호", 100), "delivery_fee": amount}


def _ship_tos() -> list[dict]:
    return conn.q("""select t.id, t.customer_id, t.ship_to_name, t.address, c.customer_code, c.customer_name
                       from customer_ship_to t join customer c on c.id = t.customer_id
                      where t.use_yn = 'Y' and c.use_yn = 'Y' order by c.customer_code, t.ship_to_name""")


def _methods() -> list[str]:
    return [r["m"] for r in conn.q("""select delivery_method as m from shipment_order where delivery_method is not null
                                       group by 1 order by count(*) desc, 1 limit 20""")]


def _text(raw: str | None, label: str, limit: int = 1000) -> str | None:
    """글자 입력 — 앞뒤 공백 걷기 · 비면 None · NUL 과 길이 초과는 422 로 항목 이름을 짚는다(api-contract §3 · DEF-QA1-003)."""
    if raw is None:
        return None
    if "\x00" in raw:
        raise http.validation_error(f"{label}: 글자에 NUL(0x00)을 넣을 수 없습니다",
                                    fields=[{"name": label, "reason": "글자에 NUL(0x00)을 넣을 수 없습니다"}])
    text = raw.strip()
    if len(text) > limit:
        raise http.validation_error(f"{label}: {limit}자까지 입력할 수 있습니다",
                                    fields=[{"name": label, "reason": f"{len(text)}자 — {limit}자까지"}])
    return text or None


def _lines(stock_ids: list[str], qtys: list[str], *, allow_empty: bool = False) -> list[tuple[int, Decimal]]:
    """LOT 할당 줄 — (재고 행 id, 수량). 둘 다 빈 줄은 건너뛴다. 한 줄도 없으면 422(누락) —
    단 `allow_empty`(F-SHP-012 · Ruling 21: 라인 전부 제거 = 지시 취소)면 빈 목록을 돌려준다."""
    out: list[tuple[int, Decimal]] = []
    n = max(len(stock_ids), len(qtys))
    for i in range(n):
        sid = (stock_ids[i] if i < len(stock_ids) else "").strip()
        q = (qtys[i] if i < len(qtys) else "").strip()
        if not sid and not q:
            continue
        label = f"{i + 1}번 줄"
        if not sid:
            raise http.validation_error("할당할 LOT 를 골라 주세요", fields=[{"name": label, "reason": "LOT 없음"}])
        stock_id = _opt_id(sid, f"{label} LOT")
        out.append((stock_id, _qty(q, f"{label} 수량")))
    if not out and not allow_empty:
        raise http.validation_error("할당할 LOT 가 없습니다 — LOT 와 수량을 한 줄 이상 입력해 주세요",
                                    fields=[{"name": "LOT 할당", "reason": "필수 항목입니다"}])
    seen: set[int] = set()
    for sid, _ in out:
        if sid in seen:
            raise http.validation_error("같은 LOT·위치를 두 줄에 넣었습니다 — 한 줄로 합쳐 주세요",
                                        fields=[{"name": "LOT 할당", "reason": str(sid)}])
        seen.add(sid)
    return out


# ── 재고 잠금 · 할당 판정 ────────────────────────────────────────────────────


def _check_allocation(stock: dict[int, dict], lines: list[tuple[int, Decimal]]) -> None:
    """잠근 재고 값(이 지시의 이전 할당을 이미 뺀 값)으로 판정한다 — 없는 LOT · 제품 아님 · 가용 아님 · 사용 중지 · 가용 초과는 422."""
    errors = []
    for n, (sid, q) in enumerate(lines, start=1):
        s = stock.get(sid)
        label = f"{n}번 줄"
        if s is None or s["lot_kind"] != "제품" or s["lot_no"] is None:
            errors.append({"name": label, "reason": f"없는 제품 LOT 재고입니다 ({sid})"})
            continue
        if s["status"] != "가용":
            errors.append({"name": f"{label} {s['lot_no']}", "reason": f"재고 상태가 {s['status']} 입니다 — 가용 LOT 만 할당할 수 있습니다"})
            continue
        if s["use_yn"] != "Y":
            errors.append({"name": f"{label} {s['lot_no']}", "reason": f"사용 중지 품목입니다 ({s['item_code']})"})
            continue
        avail = s["qty"] - s["allocated_qty"]
        if q > avail:
            errors.append({"name": f"{label} {s['lot_no']}", "reason": f"가용 {avail:,} < 할당 {q:,}"})
    if errors:
        over = any("가용 " in e["reason"] and "<" in e["reason"] for e in errors)
        raise http.validation_error("가용 수량을 넘는 할당입니다" if over and len(errors) == 1
                                    else "할당할 수 없는 LOT 가 있습니다", fields=errors)


def _ordered_link(shipment_no: str) -> str:
    """`shipment_ordered` 알림의 link — 출하실이 열어 확정하는 화면. 확정하면 이 link 의 알림이 닫힌다."""
    return f"{P_CONFIRM}?no={shipment_no}"


# ── 판정 (D-515: LOT 의 판정 = 그 LOT 의 가장 최근 차수 · 분할 LOT 는 판정이 있는 가장 가까운 원 LOT) ───────


def _judge_label(j: dict | None) -> str:
    if j is None:
        return "미판정"
    return j["result"] if j["seq"] == 1 else f"{j['result']} (재판정 {j['seq']}차)"


# ── 화면 공용 조회 ──────────────────────────────────────────────────────────


def _bad_request_screen(request: Request, template: str, ctx: dict, screen_id: str, exc) -> HTMLResponse:
    """조회 조건이 틀린 GET — 화면을 422 로 다시 그리고 사유를 위에 보인다(입력칸 유지)."""
    detail = exc.detail
    ctx["notice"] = {"message": detail.get("message"), "fields": detail.get("fields") or []}
    return templating.render(request, template, ctx, screen_id=screen_id, status_code=422)


# ── SHP-010 출하 지시 ───────────────────────────────────────────────────────

def _shippable_requests(keep_no: str = "") -> list[dict]:
    """출하 지시 등록 STEP 1 의 의뢰 목록 — 취소가 아니고 아직 출하할 수량이 남은 의뢰만.
    남은 수량 = 의뢰 수량 − (지시 할당 + 확정 출하) (`stats.request_shipments`). 할당 가능 = 그 제품의 가용 재고 합.
    할당할 재고가 있는 의뢰가 먼저, 그다음 납기 순. `keep_no` 는 남은 수량이 없어도 목록에 남긴다(불러온 의뢰가 사라지지 않게)."""
    reqs = conn.q("""select q.id, q.request_no, q.qty, q.due_date, c.customer_name, i.item_code, i.item_name
                       from production_request q join customer c on c.id = q.customer_id
                       join item i on i.id = q.item_id
                      where q.status <> '취소' order by q.due_date, q.id desc limit 500""")
    shipped = stats.request_shipments([r["id"] for r in reqs]) if reqs else {}
    free: dict[str, Decimal] = {}
    for s in _available_stock():
        free[s["item_code"]] = free.get(s["item_code"], Decimal(0)) + s["available"]
    out = []
    for r in reqs:
        sh = shipped.get(r["id"], {})
        r["remaining_qty"] = max(r["qty"] - (sh.get("ordered_qty") or 0) - (sh.get("shipped_qty") or 0), Decimal(0))
        r["available_qty"] = free.get(r["item_code"], Decimal(0))
        if r["remaining_qty"] > 0 or r["request_no"] == keep_no:
            out.append(r)
    out.sort(key=lambda r: (r["available_qty"] <= 0, r["due_date"]))
    return out[:200]


def _suggest_lines(stock: list[dict], remaining: Decimal) -> list[dict]:
    """의뢰를 불러왔을 때 남은 수량을 가용 LOT 에 LOT 번호 순으로 나눠 담은 **제안** — 저장은 사용자가 확인하고 누른다."""
    out, left = [], remaining
    for s in stock:
        if left <= 0 or len(out) >= LINE_SLOTS:
            break
        q = min(left, s["assignable"])
        if q > 0:
            out.append({"stock_id": s["id"], "qty": q})
            left -= q
    return out


@router.get(P_ORDERS, response_class=HTMLResponse)
def orders_screen(request: Request, customer: str | None = None, status: str | None = None,
                  due_from: str | None = None, due_to: str | None = None, request_no: str | None = None,
                  edit: str | None = None, lot: str | None = None, stock_id: str | None = None,
                  user: rbac.User = rbac.require_screen("SHP-010")) -> HTMLResponse:
    """F-SHP-013 출하 지시 조회 — 거래처 · 납기 · 상태로 검색. `?request_no=` 는 의뢰의 거래처 · 제품 · 수량 · 납기를 채운다.
    `?lot=<제품 LOT>`(판정 완료 알림 `judged` 의 link) 는 그 LOT 의 가용 재고를 1번 줄에 골라 두고,
    의뢰번호가 없으면 그 LOT 를 만든 생산지시의 의뢰를 함께 불러온다. 의뢰를 불러오면 남은 수량을 할당 제안으로 채운다."""
    form = {"customer": customer or "", "status": status or "", "due_from": due_from or "", "due_to": due_to or "",
            "request_no": (request_no or "").strip(), "lot": (lot or "").strip()}
    ctx: dict = {"form": form, "customers": _customers(), "rows": [], "lines": {}, "prefill": None, "edit": None,
                 "stock": [], "slots": LINE_SLOTS, "notice": None, "preselect": None, "suggest": [],
                 "requests": _shippable_requests(form["request_no"]),
                 "ship_tos": _ship_tos(), "methods": _methods()}
    filters = {k: v for k, v in form.items() if v}
    if form["lot"] and stock_id is not None:
        filters["stock_id"] = stock_id
    ctx["status_links"] = {s: P_ORDERS + "?" + urlencode({**filters, "status": s}) for s in ("", "지시", "확정", "취소")}
    if edit is not None:
        oid = _path_id(edit)
        o = conn.q1("""select o.*, c.customer_code, c.customer_name, q.request_no
                         from shipment_order o join customer c on c.id = o.customer_id
                         left join production_request q on q.id = o.request_id where o.id = %s""", (oid,))
        if o is None:
            raise http.not_found()
        o["lines"] = _order_lines([oid]).get(oid, [])
        ctx["edit"] = o
        ctx["slots"] = max(LINE_SLOTS, len(o["lines"]))
    try:
        cid = _opt_id(customer, "거래처")
        f = _date(due_from, "납기 시작", required=False)
        t = _date(due_to, "납기 끝", required=False)
        if status and status not in ("지시", "확정", "취소"):
            raise http.validation_error("상태 값이 올바르지 않습니다", fields=[{"name": "상태", "reason": status}])
        if form["lot"]:
            hit = conn.q1("""select s.id, q.request_no
                               from lot_stock s join product_lot p on s.lot_kind = '제품' and p.id = s.lot_id
                               left join work_order w on w.id = p.work_order_id
                               left join production_request q on q.id = w.request_id and q.status <> '취소'
                              where p.lot_no = %s order by (s.status = '가용') desc, s.qty - s.allocated_qty desc limit 1""",
                          (form["lot"],))
            if hit is None:
                raise http.validation_error("없는 제품 LOT 번호입니다", fields=[{"name": "LOT", "reason": form["lot"][:60]}])
            ctx["preselect"] = hit["id"] if stock_id is None else _opt_id(stock_id, "재고 위치")
            if not form["request_no"] and hit["request_no"] and edit is None:   # LOT 의 생산의뢰를 함께 불러온다(거래처 · 납기 · 남은 수량)
                form["request_no"] = hit["request_no"]
                ctx["requests"] = _shippable_requests(form["request_no"])
        if form["request_no"]:
            req = conn.q1("""select q.id, q.request_no, q.customer_id, q.item_id, q.qty, q.due_date, q.status,
                                    c.customer_name, i.item_code, i.item_name
                               from production_request q join customer c on c.id = q.customer_id
                               join item i on i.id = q.item_id where q.request_no = %s""", (form["request_no"],))
            if req is None:
                raise http.validation_error("없는 생산의뢰 번호입니다",
                                            fields=[{"name": "생산의뢰 번호", "reason": form["request_no"]}])
            sh = stats.request_shipments([req["id"]]).get(req["id"], {})
            done = (sh.get("ordered_qty") or 0) + (sh.get("shipped_qty") or 0)
            req["already_qty"] = done
            req["remaining_qty"] = max(req["qty"] - done, Decimal(0))
            ctx["prefill"] = req
    except HTTPException as exc:   # 조회 조건 오류(422)만 화면으로 되그린다 — 그 밖은 그대로 올린다
        if exc.status_code != 422:
            raise
        ctx["stock"] = _available_stock()
        return _bad_request_screen(request, "shp/orders.html", ctx, "SHP-010", exc)
    edit_ids = [ln["stock_id"] for ln in ctx["edit"]["lines"] if ln["stock_id"]] if ctx["edit"] else []
    ctx["stock"] = _available_stock(ctx["prefill"]["item_id"] if ctx["prefill"] else None, edit_ids)
    own_allocations = {ln["stock_id"]: ln["qty"] for ln in ctx["edit"]["lines"]} if ctx["edit"] else {}
    for stock in ctx["stock"]:
        stock["assignable"] = stock["available"] + own_allocations.get(stock["id"], Decimal(0))
    if form["lot"] and not ctx["edit"]:
        ctx["source"] = next((s for s in ctx["stock"]
                              if s["id"] == ctx["preselect"] and s["lot_no"] == form["lot"]), None)
        if not ctx["source"]:
            ctx["preselect"] = None
            ctx["source_unavailable"] = True
    if ctx["prefill"] and not ctx["edit"] and not ctx.get("source_unavailable"):
        first = sorted(ctx["stock"], key=lambda st: st["id"] != ctx["preselect"])
        ctx["suggest"] = _suggest_lines(first, ctx["prefill"]["remaining_qty"])
    rows = conn.q(
        """select o.id, o.shipment_no, o.status, o.due_date, o.confirmed_at, o.created_at, o.note,
                  c.customer_code, c.customer_name, q.request_no,
                  (select count(*) from shipment_line l where l.shipment_order_id = o.id) as line_count,
                  (select sum(l.qty) from shipment_line l where l.shipment_order_id = o.id) as total_qty
             from shipment_order o
             join customer c on c.id = o.customer_id
             left join production_request q on q.id = o.request_id
            where (%(c)s::bigint is null or o.customer_id = %(c)s::bigint)
              and (%(s)s::text is null or o.status = %(s)s::text)
              and (%(f)s::date is null or o.due_date >= %(f)s::date)
              and (%(t)s::date is null or o.due_date <= %(t)s::date)
            order by o.id desc limit 500""",
        {"c": cid, "s": status or None, "f": f, "t": t})
    ctx["rows"] = rows
    ctx["lines"] = _order_lines([r["id"] for r in rows])
    return templating.render(request, "shp/orders.html", ctx, screen_id="SHP-010")


@router.post(P_ORDERS)
def create_order(request: Request, request_no: str | None = Form(None), customer_id: str | None = Form(None),
                 due_date: str | None = Form(None), note: str | None = Form(None),
                 stock_id: list[str] = Form([]), qty: list[str] = Form([]),
                 ship_to_id: str | None = Form(None), delivery_method: str | None = Form(None),
                 delivery_ref: str | None = Form(None), delivery_fee: str | None = Form(None),
                 user: rbac.User = rbac.require_fn("F-SHP-011")):
    """F-SHP-011 출하 지시 등록 — 의뢰번호(선택)를 주면 거래처 · 납기를 의뢰에서 가져온다. LOT 할당은 행 잠금 안에서 가용 이하만."""
    lines = _lines(stock_id, qty)
    cid = _opt_id(customer_id, "거래처")
    due = _date(due_date, "납기", required=False)
    memo = _text(note, "비고")
    rno = _text(request_no, "생산의뢰 번호", 100)
    with conn.tx() as cur:
        req = _request(cur, rno)
        if req is not None:
            if cid is not None and cid != req["customer_id"]:
                raise http.validation_error("생산의뢰의 거래처와 다른 거래처입니다",
                                            fields=[{"name": "거래처", "reason": str(cid)}])
            cid = req["customer_id"]
            due = due or req["due_date"]
        _customer(cur, cid)
        if due is None:
            raise http.validation_error("납기를 입력해 주세요", fields=[{"name": "납기", "reason": "필수 항목입니다"}])
        dl = _delivery(cur, cid, ship_to_id, delivery_method, delivery_ref, delivery_fee)
        stock = _lock_stock(cur, [sid for sid, _ in lines])
        _check_allocation(stock, lines)
        shipment_no = numbering.next(numbering.SHP, cur)
        cur.execute(
            """insert into shipment_order (shipment_no, request_id, customer_id, due_date, note, created_by,
                                          ship_to_id, delivery_method, delivery_ref, delivery_fee)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (shipment_no, req["id"] if req else None, cid, due, memo, user.login_id,
             dl["ship_to_id"], dl["delivery_method"], dl["delivery_ref"], dl["delivery_fee"]))
        oid = cur.fetchone()["id"]
        for sid, q in lines:
            s = stock[sid]
            cur.execute(
                """insert into shipment_line (shipment_order_id, product_lot_id, location_id, qty, created_by)
                   values (%s, %s, %s, %s, %s)""", (oid, s["lot_id"], s["location_id"], q, user.login_id))
            cur.execute(
                """update lot_stock set allocated_qty = allocated_qty + %s, updated_at = now(), updated_by = %s
                    where id = %s""", (q, user.login_id, sid))
        notify.emit(cur, "shipment_ordered", link=_ordered_link(shipment_no),
                    dedupe_key=f"shipment_ordered:{shipment_no}",
                    text=f"출하 지시 {shipment_no} — 납기 {due.isoformat()} · LOT {len(lines)}줄")
        for sid, _ in lines:   # 판정 완료 알림(judged — 개발2 link `/shp/orders?lot=<LOT>`)을 이 LOT 를 할당한 부서에서 닫는다
            notify.handle_by_link(cur, f"{P_ORDERS}?lot={stock[sid]['lot_no']}", user)
    resp = http.saved(request, f"출하 지시 {shipment_no} 를 등록했습니다", data={"id": oid, "shipment_no": shipment_no})
    audit.log_change(request, user, "F-SHP-011", f"shipment_order:{shipment_no}",
                     f"출하 지시 등록 · LOT {len(lines)}줄 · 합 {sum(q for _, q in lines):,}")
    return resp


@router.post(P_ORDERS + "/{id}")
def update_order(request: Request, id: str, due_date: str | None = Form(None), note: str | None = Form(None),
                 stock_id: list[str] = Form([]), qty: list[str] = Form([]),
                 ship_to_id: str | None = Form(None), delivery_method: str | None = Form(None),
                 delivery_ref: str | None = Form(None), delivery_fee: str | None = Form(None),
                 delivery_sent: str | None = Form(None),
                 user: rbac.User = rbac.require_fn("F-SHP-012")):
    """F-SHP-012 출하 지시 수정 — 할당 줄을 통째로 바꾼다(이전 할당은 풀고 새 할당을 잡는다). 확정 · 취소된 출하는 422.
    LOT 줄을 전부 지우면 **지시 취소**(Ruling 21): 같은 트랜잭션에서 `status = '취소'` · `shipment_line` 제거 · 할당 전부 해제. 알림 없음."""
    order_id = _path_id(id)
    lines = _lines(stock_id, qty, allow_empty=True)
    due = _date(due_date, "납기", required=False)
    memo = _text(note, "비고")
    with conn.tx() as cur:
        o = _lock_order(cur, order_id)
        if o["status"] != "지시":
            hint = " — 확정 후 정정은 반품·정정 등록으로" if o["status"] == "확정" else ""
            raise http.validation_error(f"{o['status']}된 출하는 고칠 수 없습니다{hint}",
                                        fields=[{"name": "출하 번호", "reason": o["shipment_no"]}])
        cur.execute(
            """select l.id, l.qty, s.id as stock_id
                 from shipment_line l
                 left join lot_stock s on s.lot_kind = '제품' and s.lot_id = l.product_lot_id and s.location_id = l.location_id
                where l.shipment_order_id = %s""", (order_id,))
        old = cur.fetchall()
        if any(r["stock_id"] is None for r in old):
            raise http.validation_error("이 출하 지시의 할당 재고 행을 찾을 수 없습니다 — 재고 담당에게 확인해 주세요",
                                        fields=[{"name": "출하 번호", "reason": o["shipment_no"]}])
        stock = _lock_stock(cur, [r["stock_id"] for r in old] + [sid for sid, _ in lines])
        before = {sid: s["allocated_qty"] for sid, s in stock.items()}
        for r in old:                                   # 이전 할당을 푼다 (잠근 값 위에서)
            stock[r["stock_id"]]["allocated_qty"] -= r["qty"]
        _check_allocation(stock, lines)
        for sid, q in lines:
            stock[sid]["allocated_qty"] += q
        cur.execute("delete from shipment_line where shipment_order_id = %s", (order_id,))
        for sid, q in lines:
            s = stock[sid]
            cur.execute(
                """insert into shipment_line (shipment_order_id, product_lot_id, location_id, qty, created_by)
                   values (%s, %s, %s, %s, %s)""", (order_id, s["lot_id"], s["location_id"], q, user.login_id))
        for sid, s in stock.items():
            if s["allocated_qty"] != before[sid]:
                cur.execute("""update lot_stock set allocated_qty = %s, updated_at = now(), updated_by = %s
                                where id = %s""", (s["allocated_qty"], user.login_id, sid))
        cancelled = not lines
        if not cancelled and (delivery_sent or any(v is not None for v in (ship_to_id, delivery_method, delivery_ref, delivery_fee))):
            # 배송 칸이 있는 폼만 배송 정보를 맞춘다 — 빈 칸은 지움 (D-537)
            dl = _delivery(cur, o["customer_id"], ship_to_id, delivery_method, delivery_ref, delivery_fee)
            cur.execute("""update shipment_order set ship_to_id = %s, delivery_method = %s, delivery_ref = %s, delivery_fee = %s
                            where id = %s""", (dl["ship_to_id"], dl["delivery_method"], dl["delivery_ref"], dl["delivery_fee"], order_id))
        cur.execute(
            """update shipment_order set status = case when %(cancel)s then '취소' else status end,
                      due_date = coalesce(%(due)s, due_date), note = coalesce(%(note)s, note),
                      updated_at = now(), updated_by = %(by)s where id = %(id)s""",
            {"cancel": cancelled, "due": due, "note": memo, "by": user.login_id, "id": order_id})
    released = sum((r["qty"] for r in old), Decimal(0))
    if cancelled:
        resp = http.saved(request, f"출하 지시 {o['shipment_no']} 를 취소했습니다 — 할당 {len(old)}줄({released:,}) 해제",
                          data={"id": order_id, "status": "취소"})
        audit.log_change(request, user, "F-SHP-012", f"shipment_order:{o['shipment_no']}",
                         f"지시 취소(라인 전부 제거 · Ruling 21) · 할당 {len(old)}줄({released:,}) 해제")
        return resp
    resp = http.saved(request, f"출하 지시 {o['shipment_no']} 를 고쳤습니다", data={"id": order_id, "status": "지시"})
    audit.log_change(request, user, "F-SHP-012", f"shipment_order:{o['shipment_no']}",
                     f"할당 {len(old)}줄 → {len(lines)}줄")
    return resp


# ── SHP-020 출하 확정 ───────────────────────────────────────────────────────

def confirmation_reasons(line: dict, judgement: dict | None) -> list[str]:
    """최종 확정 시 서버가 재검사할 조건을 조회 화면에도 설명한다."""
    reasons = []
    if judgement is None:
        reasons.append("검사 미판정")
    elif judgement["result"] != "합격":
        reasons.append(_judge_label(judgement))
    if line["stock_id"] is None:
        reasons.append("재고 행 없음")
    else:
        if line["stock_status"] != "가용":
            reasons.append(f"재고 상태 {line['stock_status']}")
        if line["stock_qty"] < line["qty"]:
            reasons.append("현재고 부족")
        if line["stock_allocated_qty"] < line["qty"]:
            reasons.append("할당 수량 부족")
    return reasons


_RETURN_TOTALS = """select product_lot_id, -sum(qty) as returned from shipment_adjust
                    where shipment_order_id = %s and kind = '반품' group by product_lot_id"""


def _return_limits(lines, totals):
    """전체 반품은 특정 LOT에 임의 배분하지 않고 출하 전체 한도에서 차감한다."""
    returned = {row["product_lot_id"]: row["returned"] for row in totals}
    shipped = {}
    for line in lines:
        key = line["product_lot_id"]
        shipped[key] = shipped.get(key, Decimal(0)) + line["qty"]
    total = sum(returned.values(), Decimal(0))
    remaining = max(Decimal(0), sum(shipped.values(), Decimal(0)) - total)
    limits = {key: max(Decimal(0), min(remaining, qty - returned.get(key, 0)))
              for key, qty in shipped.items()}
    limits[None] = remaining
    return total, limits


@router.get(P_CONFIRM, response_class=HTMLResponse)
def confirm_screen(request: Request, no: str | None = None,
                   user: rbac.User = rbac.require_screen("SHP-020")) -> HTMLResponse:
    """F-SHP-022 출하 확정 대상 조회 — 지시 상태의 출하와 LOT 별 판정 · 재고 상태. 아래에 최근 확정(반품·정정 등록 대상)."""
    q = (no or "").strip() or None
    queue = request.query_params.get("queue") == "1"
    pending = conn.q(
        """select o.id, o.shipment_no, o.due_date, o.created_at, o.note, c.customer_code, c.customer_name, q.request_no,
                  t.ship_to_name, o.delivery_method
             from shipment_order o join customer c on c.id = o.customer_id
             left join production_request q on q.id = o.request_id
             left join customer_ship_to t on t.id = o.ship_to_id
            where o.status = '지시' and (%(no)s::text is null or o.shipment_no = %(no)s::text)
            order by o.due_date, o.id""", {"no": q})
    confirmed = [] if queue else conn.q(
        """select o.id, o.shipment_no, o.due_date, o.confirmed_at, o.confirmed_by, c.customer_name, q.request_no
             from shipment_order o join customer c on c.id = o.customer_id
             left join production_request q on q.id = o.request_id
            where o.status = '확정' and (%(no)s::text is null or o.shipment_no = %(no)s::text)
            order by o.confirmed_at desc limit 50""", {"no": q})
    lines = _order_lines([r["id"] for r in pending] + [r["id"] for r in confirmed])
    judge = _judgements([ln["product_lot_id"] for r in pending for ln in lines.get(r["id"], [])])
    today = date.today()
    for r in pending:
        r["d_day"] = (r["due_date"] - today).days if r["due_date"] else None
        blockers = []
        for ln in lines.get(r["id"], []):
            j = judge.get(ln["product_lot_id"])
            ln["judgement"] = _judge_label(j)
            ln["reasons"] = confirmation_reasons(ln, j)
            ln["ok"] = not ln["reasons"]
            if not ln["ok"]:
                blockers.append(ln["lot_no"])
        r["blockers"] = blockers
        r["ready"] = bool(lines.get(r["id"])) and not blockers
    readiness = request.query_params.get("readiness", "")
    if readiness not in ("", "ready", "blocked"):
        raise http.validation_error("출하 구분은 전체·확정 가능·확인 필요 중에서 선택해 주세요")
    counts = {"all": len(pending), "ready": sum(r["ready"] for r in pending),
              "blocked": sum(not r["ready"] for r in pending)}
    if readiness:
        pending = [r for r in pending if r["ready"] == (readiness == "ready")]
    review_id = request.query_params.get("review")
    review = None
    if review_id:
        review_key = _path_id(review_id)
        review = next((r for r in pending if r["id"] == review_key), None)
    elif q and len(pending) == 1 and request.query_params.get("overview") != "1":
        review = pending[0]
    adjust_id = None if queue else request.query_params.get("adjust")
    adjustment = next((r for r in confirmed if str(r["id"]) == adjust_id), None) if adjust_id else None
    if adjustment:
        totals = conn.q(_RETURN_TOTALS, (adjustment["id"],))
        adjustment["returned"], adjustment["limits"] = _return_limits(lines.get(adjustment["id"], []), totals)
    list_url = request.url.remove_query_params(["review", "adjust"]).include_query_params(overview="1").replace(fragment="confirm-targets")
    if queue:
        list_url = list_url.remove_query_params("no")
    return templating.render(request, "shp/confirm.html",
                             {"queue": queue, "pending": pending, "confirmed": confirmed, "lines": lines, "form": {"no": q or ""},
                              "adjust_kinds": ADJUST_KINDS, "readiness": readiness, "counts": counts,
                              "review": review, "review_missing": bool(review_id and not review),
                              "adjustment": adjustment, "adjustment_missing": bool(adjust_id and not adjustment), "list_url": list_url,
                              "can_edit_order": rbac.can(user, "SHP-010", "W")},
                             screen_id="SHP-020")


@router.post(P_CONFIRM + "/{id}/confirm")
def confirm_order(request: Request, id: str, queue: str = Form(""), user: rbac.User = rbac.require_fn("F-SHP-021")):
    """F-SHP-021 출하 확정 — 미판정 · 불합격 LOT 가 하나라도 있으면 422. 확정하면 LOT 라인마다 재고 qty · allocated_qty 를
    출하 수량만큼 함께 줄이고(가용은 그대로) `stock_move`(출하) 한 행씩. 알림 shipment_confirmed → 영업부 · 회계부."""
    order_id = _path_id(id)
    with conn.tx() as cur:
        o = _lock_order(cur, order_id)
        if o["status"] != "지시":
            raise http.validation_error(f"이미 {o['status']}된 출하입니다", fields=[{"name": "출하 번호", "reason": o["shipment_no"]}])
        cur.execute(
            """select l.id, l.product_lot_id, l.location_id, l.qty, p.lot_no, s.id as stock_id
                 from shipment_line l join product_lot p on p.id = l.product_lot_id
                 left join lot_stock s on s.lot_kind = '제품' and s.lot_id = l.product_lot_id and s.location_id = l.location_id
                where l.shipment_order_id = %s order by l.id""", (order_id,))
        lines = cur.fetchall()
        if not lines:
            raise http.validation_error("할당된 LOT 가 없는 출하입니다", fields=[{"name": "출하 번호", "reason": o["shipment_no"]}])
        stock = _lock_stock(cur, [ln["stock_id"] for ln in lines if ln["stock_id"]])
        judge = _judgements([ln["product_lot_id"] for ln in lines], cur)
        errors = []
        for ln in lines:
            j = judge.get(ln["product_lot_id"])
            s = stock.get(ln["stock_id"])
            if j is None:
                errors.append({"name": ln["lot_no"], "reason": "검사 미판정"})
            elif j["result"] != "합격":
                errors.append({"name": ln["lot_no"], "reason": _judge_label(j)})
            elif s is None:
                errors.append({"name": ln["lot_no"], "reason": "재고 행 없음"})
            elif s["status"] != "가용":
                errors.append({"name": ln["lot_no"], "reason": f"재고 상태 {s['status']}"})
            elif s["allocated_qty"] < ln["qty"] or s["qty"] < ln["qty"]:
                errors.append({"name": ln["lot_no"], "reason": f"할당 {s['allocated_qty']:,} · 현재고 {s['qty']:,} < 출하 {ln['qty']:,}"})
        if errors:
            raise http.validation_error("확정할 수 없는 LOT 가 있습니다 — 검사 미판정·불합격 LOT 는 출하 확정을 막습니다", fields=errors)
        for ln in lines:
            cur.execute(
                """update lot_stock set qty = qty - %s, allocated_qty = allocated_qty - %s, updated_at = now(), updated_by = %s
                    where id = %s""", (ln["qty"], ln["qty"], user.login_id, ln["stock_id"]))
            cur.execute(
                """insert into stock_move (move_kind, lot_kind, lot_id, from_location_id, to_location_id, qty,
                                           ref_table, ref_id, note, created_by)
                   values ('출하', '제품', %s, %s, null, %s, 'shipment_order', %s, %s, %s)""",
                (ln["product_lot_id"], ln["location_id"], ln["qty"], order_id, f"출하 확정 {o['shipment_no']}",
                 user.login_id))
        cur.execute(
            """update shipment_order set status = '확정', confirmed_at = now(), confirmed_by = %s,
                      updated_at = now(), updated_by = %s where id = %s""", (user.login_id, user.login_id, order_id))
        notify.handle_by_link(cur, _ordered_link(o["shipment_no"]), user)
        notify.emit(cur, "shipment_confirmed", link=f"{P_HISTORY}?no={o['shipment_no']}",
                    dedupe_key=f"shipment_confirmed:{o['shipment_no']}",
                    text=f"출하 확정 {o['shipment_no']} — LOT {len(lines)}줄 · 합 {sum(ln['qty'] for ln in lines):,}")
    resp = http.saved(request, f"출하 {o['shipment_no']} 를 확정했습니다",
                      back=f"{P_CONFIRM}?queue=1" if queue == "1" else f"{P_CONFIRM}?overview=1",
                      data={"id": order_id, "shipment_no": o["shipment_no"]})
    if http.wants_html(request) and hasattr(request, "session"):
        request.session[http.FLASH_KEY]["shipment"] = {
            "id": order_id, "no": o["shipment_no"], "count": len(lines), "qty": str(sum(ln["qty"] for ln in lines))
        }
    audit.log_change(request, user, "F-SHP-021", f"shipment_order:{o['shipment_no']}", f"출하 확정 · LOT {len(lines)}줄")
    return resp


@router.post(P_CONFIRM + "/{id}/adjust")
def adjust_order(request: Request, id: str, kind: str | None = Form(None), qty: str | None = Form(None),
                 reason: str | None = Form(None), lot_no: str | None = Form(None),
                 user: rbac.User = rbac.require_fn("F-SHP-023")):
    """F-SHP-023 반품·정정 등록 — 확정된 출하만. 구분(반품 · 정정) · 수량 · 사유 필수. 재고는 바꾸지 않는다(재고 반영 미확정 D-515).

    수량 규약(가설 D-515 · db-schema): 저장 값의 음수 = 반품(줄어든 수량), 양수 = 정정으로 늘어난 수량.
    반품은 양수로 입력해도 음수로 저장하고, 반품 누계는 그 출하(LOT 를 고르면 그 LOT)의 출하 수량을 넘을 수 없다.
    """
    order_id = _path_id(id)
    k = (kind or "").strip()
    if k not in ADJUST_KINDS:
        raise http.validation_error("구분을 골라 주세요 (반품 · 정정)", fields=[{"name": "구분", "reason": k or "필수 항목입니다"}])
    v = _qty(qty, "수량", allow_negative=True)
    why = _text(reason, "사유")
    if not why:
        raise http.validation_error("사유를 입력해 주세요", fields=[{"name": "사유", "reason": "필수 항목입니다"}])
    lot = _text(lot_no, "LOT 번호", 100)
    stored = -abs(v) if k == "반품" else v
    with conn.tx() as cur:
        o = _lock_order(cur, order_id)
        if o["status"] != "확정":
            raise http.validation_error("확정된 출하만 반품·정정을 등록할 수 있습니다",
                                        fields=[{"name": "출하 번호", "reason": f"{o['shipment_no']} ({o['status']})"}])
        cur.execute("""select l.product_lot_id, p.lot_no, l.qty from shipment_line l
                         join product_lot p on p.id = l.product_lot_id where l.shipment_order_id = %s""", (order_id,))
        shipped = cur.fetchall()
        lot_id = None
        if lot:
            hit = [r for r in shipped if r["lot_no"] == lot]
            if not hit:
                raise http.validation_error("이 출하에 없는 LOT 입니다", fields=[{"name": "LOT", "reason": lot}])
            lot_id = hit[0]["product_lot_id"]
        if k == "반품":
            cur.execute(_RETURN_TOTALS, (order_id,))
            returned, limits = _return_limits(shipped, cur.fetchall())
            if abs(v) > limits[lot_id]:
                raise http.validation_error("반품 수량이 출하 수량을 넘습니다",
                                            fields=[{"name": "수량", "reason": f"전체 누적 반품 {returned:,} · 선택 대상 반품 가능 {limits[lot_id]:,} · 이번 {abs(v):,}"}])
        cur.execute(
            """insert into shipment_adjust (shipment_order_id, kind, qty, reason, product_lot_id, created_by)
               values (%s, %s, %s, %s, %s, %s) returning id""", (order_id, k, stored, why, lot_id, user.login_id))
        aid = cur.fetchone()["id"]
    target = P_CONFIRM + "?" + urlencode({"no": o["shipment_no"], "adjust": order_id, "overview": 1})
    resp = http.saved(request, f"출하 {o['shipment_no']} · {lot or '출하 전체'} · {k} {stored:+,} 기록 완료 — 재고는 바뀌지 않습니다",
                      back=target + "#shipment-adjustment",
                      data={"id": aid, "qty": str(stored)})
    audit.log_change(request, user, "F-SHP-023", f"shipment_adjust:{o['shipment_no']}", f"{k} {stored:,} · {why}")
    return resp


# ── SHP-030 출하 이력 ───────────────────────────────────────────────────────

@router.get(P_HISTORY, response_class=HTMLResponse)
def history_screen(request: Request, date_from: str | None = None, date_to: str | None = None,
                   customer: str | None = None, item: str | None = None, no: str | None = None,
                   method: str | None = None, format: str | None = None,
                   user: rbac.User = rbac.require_screen("SHP-030")) -> HTMLResponse:
    """F-SHP-031 출하 이력 — 확정된 출하(기간 = 확정일 · 거래처 · 품목 · 배송 방법). 반품·정정 행을 원 출하 아래에 묶는다.
    `?format=xlsx` = 택배 · 퀵 등 물류 월마감 대조용 엑셀(납품처 · 배송 방법 · 송장 · 운임 · D-537)."""
    form = {"date_from": date_from or "", "date_to": date_to or "", "customer": customer or "", "item": item or "",
            "no": (no or "").strip(), "method": (method or "").strip()}
    ctx: dict = {"form": form, "customers": _customers(), "rows": [], "lines": {}, "adjusts": {}, "notice": None,
                 "selected": None, "selection_missing": False, "counts": {"확정 출하": 0, "반품 기록": 0, "정정 기록": 0},
                 "items": conn.q("select id, item_code, item_name from item where item_type = '제품' order by item_code"),
                 "trace_path": nav.path_of("LOT-020"), "methods": _methods()}
    try:
        if format not in (None, "", "xlsx"):
            raise http.validation_error("내려받기 형식은 xlsx 뿐입니다", fields=[{"name": "format", "reason": str(format)[:20]}])
        _text(method, "배송 방법", 50)
        f = _date(date_from, "확정일 시작", required=False)
        t = _date(date_to, "확정일 끝", required=False)
        if f and t and f > t:
            raise http.validation_error("확정일 끝은 시작일과 같거나 이후여야 합니다")
        cid = _opt_id(customer, "거래처")
        iid = _opt_id(item, "품목")
    except HTTPException as exc:   # 조회 조건 오류(422)만 화면으로 되그린다 — 그 밖은 그대로 올린다
        if exc.status_code != 422:
            raise
        return _bad_request_screen(request, "shp/history.html", ctx, "SHP-030", exc)
    rows = conn.q(
        """select o.id, o.shipment_no, o.due_date, o.confirmed_at, o.confirmed_by, o.customer_id, c.customer_code, c.customer_name,
                  q.request_no, (select sum(l.qty) from shipment_line l where l.shipment_order_id = o.id) as shipped_qty,
                  (select sum(a.qty) from shipment_adjust a where a.shipment_order_id = o.id) as adjust_qty,
                  o.delivery_method, o.delivery_ref, o.delivery_fee, t.ship_to_name, coalesce(t.address, c.address) as ship_address
             from shipment_order o join customer c on c.id = o.customer_id
             left join production_request q on q.id = o.request_id
             left join customer_ship_to t on t.id = o.ship_to_id
            where o.status = '확정'
              and (%(m)s::text is null or o.delivery_method = %(m)s::text)
              and (%(f)s::date is null or o.confirmed_at::date >= %(f)s::date)
              and (%(t)s::date is null or o.confirmed_at::date <= %(t)s::date)
              and (%(c)s::bigint is null or o.customer_id = %(c)s::bigint)
              and (%(no)s::text is null or o.shipment_no = %(no)s::text)
              and (%(i)s::bigint is null or exists (select 1 from shipment_line l join product_lot p on p.id = l.product_lot_id
                                                     where l.shipment_order_id = o.id and p.item_id = %(i)s::bigint))
            order by o.confirmed_at desc, o.id desc limit %(lim)s""",
        {"f": f, "t": t, "c": cid, "i": iid, "no": form["no"] or None, "m": form["method"] or None,
         "lim": 20001 if format == "xlsx" else 500})
    if format == "xlsx":
        if len(rows) > 20000:
            exc = http.validation_error("엑셀 조회 결과가 20,000건을 넘습니다. 확정일 또는 거래처 범위를 좁혀 주세요.")
            return _bad_request_screen(request, "shp/history.html", ctx, "SHP-030", exc)
        heads = ["확정 일시", "출하 번호", "거래처 코드", "거래처", "납품처", "배송지 주소", "배송 방법", "송장 번호", "운임 (원)",
                 "출하 수량", "반품·정정 수량", "생산의뢰"]
        body = [[r["confirmed_at"], r["shipment_no"], r["customer_code"], r["customer_name"], r["ship_to_name"], r["ship_address"],
                 r["delivery_method"], r["delivery_ref"], r["delivery_fee"], r["shipped_qty"], r["adjust_qty"], r["request_no"]]
                for r in reversed(rows)]
        total = sum((r["delivery_fee"] or 0) for r in rows)
        body.append(["합계", f"{len(rows)}건", None, None, None, None, form["method"] or "전체", None, total, None, None, None])
        span = f"{f.isoformat() if f else '처음'}_{t.isoformat() if t else '오늘'}"
        return xlsx.download(heads, body, f"출하이력-물류마감-{span}.xlsx", "출하 이력")
    ids = [r["id"] for r in rows]
    adjusts: dict[int, list[dict]] = {}
    if ids:
        for a in conn.q("""select a.shipment_order_id, a.kind, a.qty, a.reason, a.created_at, a.created_by, p.lot_no
                             from shipment_adjust a left join product_lot p on p.id = a.product_lot_id
                            where a.shipment_order_id = any(%s) order by a.id""", (ids,)):
            adjusts.setdefault(a["shipment_order_id"], []).append(a)
    filters = {k: v for k, v in form.items() if v}
    list_url = P_HISTORY + ("?" + urlencode(filters) if filters else "")
    detail = request.query_params.get("detail", "")
    selected = next((r for r in rows if str(r["id"]) == detail), None)
    for row in rows:
        row["detail_url"] = P_HISTORY + "?" + urlencode({**filters, "detail": row["id"]}) + "#shipment-history-detail"
        row["return_count"] = sum(a["kind"] == "반품" for a in adjusts.get(row["id"], []))
        row["correction_count"] = sum(a["kind"] == "정정" for a in adjusts.get(row["id"], []))
    lines = _order_lines(ids)
    if selected:
        moves = conn.q("""select lot_id, from_location_id, sum(qty) as deducted
                            from stock_move
                           where ref_table = 'shipment_order' and ref_id = %s
                             and move_kind = '출하' and lot_kind = '제품'
                           group by lot_id, from_location_id""", (selected["id"],))
        deducted = {(m["lot_id"], m["from_location_id"]): m["deducted"] for m in moves}
        for line in lines.get(selected["id"], []):
            line["deducted"] = deducted.get((line["product_lot_id"], line["location_id"]))
    ctx.update(rows=rows, lines=lines, adjusts=adjusts, selected=selected, can_adjust=rbac.can(user, "SHP-020", "W"),
               list_url=list_url, selection_missing=bool(detail and not selected),
               counts={"확정 출하": len(rows), "반품 기록": sum(r["return_count"] for r in rows),
                       "정정 기록": sum(r["correction_count"] for r in rows)})
    return templating.render(request, "shp/history.html", ctx, screen_id="SHP-030")
