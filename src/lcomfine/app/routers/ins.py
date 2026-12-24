"""INS 검사일보 — INS-010 검사일보 · INS-020 검사일보출력 · INS-030 검사일보현황 · INS-040 검사 로스율 (개발2).

공정 검사 기록(지시 × 일자 한 행) — 입고검사 · 제품검사 판정(QC)과는 다른 기록이다. 불량은 공통코드 그룹 `불량유형` 별 수량(`defects`)과 합(`defect_qty`).
로스율 산식은 미확정 (D-519) — 원 수량(지시 · 검사 · 불량)을 함께 보인다.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from urllib.parse import urlencode

from ...db import conn
from .. import fine_mes, nav, rbac, templating
from ..util import audit, http
from ..util.forms import _bad, date_in, num_in, path_id, qs, text_in
from ..lookups import work_order_in
from .prd import LOSS_STATES, STATUS_PERIODS, _status_period

router = APIRouter()

DAILY_SELECT = """select d.id, d.work_date, w.id as work_order_id, w.work_order_no, w.qty as order_qty, i.item_code, i.item_name,
                         d.inspected_qty, d.defect_qty, d.defects, d.note, d.created_by
                    from inspection_daily d
                    join work_order w on w.id = d.work_order_id
                    join item i on i.id = w.item_id
                   where true"""


def defect_types() -> list[dict]:
    return conn.q("""select code, code_name, use_yn from sys_common_code where group_code = '불량유형'
                      order by sort_no, code""")


def _defects_in(codes: list[str], qtys: list[str]) -> dict:
    if len(codes) != len(qtys):
        raise http.validation_error("불량유형 칸 수가 맞지 않습니다", fields=[{"name": "불량유형", "reason": "칸 수 불일치"}])
    known = {r["code"]: r for r in defect_types()}
    out: dict[str, str] = {}
    for c, q in zip(codes, qtys):
        c = (c or "").strip()
        v = num_in(q, f"불량 {c} 수량", required=False, allow_zero=True)
        if not c and v:
            raise _bad("불량유형", "수량을 입력한 불량유형을 선택하세요")
        if not c or v is None:
            continue
        if c not in known:
            raise _bad("불량유형", f"공통코드(불량유형)에 없는 코드입니다: {c[:30]}")
        if v:
            if c in out:
                raise _bad("불량유형", f"같은 유형의 수량을 한 칸에 합쳐 주세요: {c}")
            out[c] = str(v)
    return out


def _rows(f: dict) -> list[dict]:
    sql, params = DAILY_SELECT, []
    d = date_in(f.get("date"), "일자")
    if d:
        sql += " and d.work_date = %s"
        params.append(d)
    d_from, d_to = date_in(f.get("from"), "시작일"), date_in(f.get("to"), "종료일")
    if d_from:
        sql += " and d.work_date >= %s"
        params.append(d_from)
    if d_to:
        sql += " and d.work_date <= %s"
        params.append(d_to)
    if f.get("item"):
        sql += " and (i.item_code ilike %s or i.item_name ilike %s or w.work_order_no ilike %s)"
        params += [f"%{f['item']}%"] * 3
    if f.get("wo"):
        sql += " and w.work_order_no = %s"
        params.append(f["wo"])
    return conn.q(sql + " order by d.work_date desc, w.work_order_no limit 2000", params)


def _sum(rows: list[dict], *keys: str) -> dict:
    return {k: sum((r[k] or 0 for r in rows), Decimal(0)) for k in keys}


# ── INS-010 검사일보 ──────────────────────────────────────────────────────
_INS_ORDERS = """select w.id, w.work_order_no, w.qty, w.status, w.equipment_code, i.item_code, i.item_name, i.unit,
                        c.customer_name, r.request_no, r.due_date, (r.due_date - current_date) as d_day,
                        coalesce(p.good, 0) as good_total, coalesce(p.days, 0) as prod_days, pd.good as day_good,
                        coalesce(s.insp, 0) as insp_total, coalesce(s.defect, 0) as defect_total,
                        dd.id as day_id
                   from work_order w join item i on i.id = w.item_id
                   join production_request r on r.id = w.request_id join customer c on c.id = r.customer_id
                   left join lateral (select sum(good_qty) as good, count(*) as days from production_daily d
                                       where d.work_order_id = w.id) p on true
                   left join lateral (select sum(good_qty) as good from production_daily d
                                       where d.work_order_id = w.id and d.work_date = %(day)s) pd on true
                   left join lateral (select sum(inspected_qty) as insp, sum(defect_qty) as defect from inspection_daily d
                                       where d.work_order_id = w.id) s on true
                   left join lateral (select d.id from inspection_daily d
                                       where d.work_order_id = w.id and d.work_date = %(day)s) dd on true"""
INS_PICK = 40


@router.get(nav.path_of("INS-010"), response_class=HTMLResponse)
def daily(request: Request, user: rbac.User = rbac.require_screen("INS-010")):
    """F-INS-013 — 하루 단위 검사일보. `date`(기본 오늘) · 지시 고르기(`work_order` id · `wo` 지시번호 — 정확히 맞으면 그 지시,
    아니면 찾기어) · 지시서 바코드 `pq` · `edit=<일보 id>` 수정 · `done=<일보 id>` 방금 저장."""
    path = nav.path_of("INS-010")
    f = {k: qs(request, k) for k in ("date", "wo", "work_order", "pq", "edit", "done")}
    if f["pq"] and conn.q1("select 1 from work_order where work_order_no = %s", (f["pq"].strip(),)):
        return RedirectResponse(f"{path}?{urlencode({'date': f['date'] or '', 'wo': f['pq'].strip()})}", status_code=303)
    day = date_in(f["date"], "일자") or date.today()
    wid = None
    if f["edit"]:
        row = conn.q1("select work_order_id, work_date from inspection_daily where id = %s", (path_id(f["edit"]),))
        if row is None:
            raise http.not_found()
        wid, day = row["work_order_id"], row["work_date"]
    elif f["work_order"]:
        wid = path_id(f["work_order"])
    elif f["wo"]:
        row = conn.q1("select id from work_order where work_order_no = %s", (f["wo"].strip(),))
        if row:
            wid = row["id"]
        else:
            f["pq"] = f["pq"] or f["wo"]
    f["date"] = day.isoformat()
    selected = existing = None
    history: list[dict] = []
    if wid is not None:
        selected = conn.q1(_INS_ORDERS + " where w.id = %(id)s", {"day": day, "id": wid})
        if selected is None:
            raise http.not_found()
        if selected["status"] not in ("발행", "진행") and not selected["day_id"]:
            raise _bad("작업지시", f"{selected['status']}된 지시입니다 — 검사일보를 쓸 수 없습니다. 목록에서 다시 고르세요.")
        if selected["day_id"]:
            existing = conn.q1("select * from inspection_daily where id = %s", (selected["day_id"],))
        history = conn.q(DAILY_SELECT + " and w.id = %s order by d.work_date desc limit 10", (wid,))
    found = []
    if selected is None:
        found = conn.q(_INS_ORDERS + """ where w.status in ('발행', '진행')
                          and (%(q)s::text is null or w.work_order_no ilike %(q)s or r.request_no ilike %(q)s
                               or i.item_code ilike %(q)s or i.item_name ilike %(q)s or c.customer_name ilike %(q)s)
                          and (%(q)s::text is not null or dd.id is null)
                        order by pd.good is null, coalesce(p.good, 0) <= coalesce(s.insp, 0), coalesce(p.days, 0) = 0, r.due_date, w.id
                        limit %(lim)s""", {"day": day, "q": f"%{f['pq'].strip()}%" if f["pq"] else None, "lim": INS_PICK})
    rows = _rows({"date": f["date"]})
    types = defect_types()
    names = {d["code"]: d["code_name"] for d in types}
    return templating.render(request, "ins/daily.html", {
        "rows": rows, "f": f, "day": day, "found": found, "pick_limit": INS_PICK, "selected": selected, "existing": existing,
        "history": history, "defect_types": [d for d in types if d["use_yn"] == "Y" or (existing and d["code"] in existing["defects"])],
        "defect_names": names, "sum": _sum(rows, "inspected_qty", "defect_qty"),
        "prev_day": (day - timedelta(days=1)).isoformat(), "next_day": (day + timedelta(days=1)).isoformat(),
        "today": date.today().isoformat(), "weekdays": "월화수목금토일",
        "done": conn.q1(DAILY_SELECT + " and d.id = %s", (path_id(f["done"]),)) if f["done"] else None,
        "can_w": rbac.can(user, "INS-010", "W"),
        "can_save": bool(selected) and rbac.can_do(user, "F-INS-012" if existing else "F-INS-011")}, screen_id="INS-010")


def _check(inspected, defect, defects: dict):
    total = sum((Decimal(v) for v in defects.values()), Decimal(0))
    if defect is None:
        defect = total
    elif defects and defect != total:
        raise _bad("불량 수량", f"불량유형 합 {total} 과 불량 수량 {defect} 이 다릅니다")
    if inspected is not None and defect > inspected:
        raise _bad("불량 수량", f"불량 수량 {defect} 이 검사 수량 {inspected} 을(를) 넘습니다")
    return defect


@router.post("/ins/daily")
def create_daily(request: Request, work_order_id: str = Form(""), work_order_no: str = Form(""),
                 work_date: str = Form(""), inspected_qty: str = Form(""), defect_qty: str = Form(""),
                 defect_code: list[str] = Form([]), defect_code_qty: list[str] = Form([]), note: str = Form(""),
                 user: rbac.User = rbac.require_fn("F-INS-011")):
    wo = work_order_in(work_order_id, work_order_no)
    d = date_in(work_date, "일자", required=True)
    insp = num_in(inspected_qty, "검사 수량", allow_zero=True)
    defects = _defects_in(defect_code, defect_code_qty)
    defect = _check(insp, num_in(defect_qty, "불량 수량", required=False, allow_zero=True), defects)
    memo = text_in(note, "비고")
    if conn.q1("select 1 from inspection_daily where work_order_id = %s and work_date = %s", (wo["id"], d)):
        raise _bad("검사일보", f"{wo['work_order_no']} · {d} 검사일보가 이미 있습니다 — 그 행을 고칩니다")
    with conn.tx() as cur:
        cur.execute("""insert into inspection_daily (work_order_id, work_date, inspected_qty, defect_qty, defects, note, created_by)
                       values (%s, %s, %s, %s, %s::jsonb, %s, %s) returning id""",
                    (wo["id"], d, insp, defect, json.dumps(defects), memo, user.login_id))
        did = cur.fetchone()["id"]
    resp = http.saved(request, f"검사일보를 등록했습니다 — {wo['work_order_no']} · {d}", data={"daily_id": did},
                      back=f"{nav.path_of('INS-010')}?{urlencode({'date': d.isoformat(), 'done': did})}")
    audit.log_change(request, user, "F-INS-011", f"inspection_daily:{wo['work_order_no']}/{d}", f"검사 {insp} 불량 {defect}")
    return resp


@router.post("/ins/daily/{id}")
def update_daily(request: Request, id: str, inspected_qty: str = Form(""), defect_qty: str = Form(""),
                 defect_code: list[str] = Form([]), defect_code_qty: list[str] = Form([]), note: str = Form(""),
                 user: rbac.User = rbac.require_fn("F-INS-012")):
    did = path_id(id)
    row = conn.q1("select * from inspection_daily where id = %s", (did,))
    if row is None:
        raise http.not_found()
    insp = num_in(inspected_qty, "검사 수량", required=False, allow_zero=True)
    defects = _defects_in(defect_code, defect_code_qty)
    defect_given = num_in(defect_qty, "불량 수량", required=False, allow_zero=True)
    memo = text_in(note, "비고")
    if insp is None and defect_given is None and not defects and memo is None:
        raise _bad("검사일보", "고칠 값이 없습니다", "고칠 수량 · 비고를 입력하세요")
    new_insp = insp if insp is not None else row["inspected_qty"]
    if defects or defect_given is not None:
        new_defect = _check(new_insp, defect_given, defects)
        new_defects = defects if defects else (row["defects"] if defect_given == row["defect_qty"] else {})
    else:
        new_defect, new_defects = _check(new_insp, row["defect_qty"], {}), row["defects"]
    with conn.tx() as cur:
        cur.execute("""update inspection_daily set inspected_qty = %s, defect_qty = %s, defects = %s::jsonb,
                              note = coalesce(%s, note), updated_at = now(), updated_by = %s where id = %s""",
                    (new_insp, new_defect, json.dumps(new_defects), memo, user.login_id, did))
    resp = http.saved(request, "검사일보를 고쳤습니다", data={"daily_id": did},
                      back=f"{nav.path_of('INS-010')}?{urlencode({'date': row['work_date'].isoformat(), 'done': did})}")
    audit.log_change(request, user, "F-INS-012", f"inspection_daily:{did}", f"검사 {new_insp} 불량 {new_defect}")
    return resp


# ── INS-020 검사일보출력 ──────────────────────────────────────────────────
@router.get(nav.path_of("INS-020"), response_class=HTMLResponse)
def daily_print(request: Request, user: rbac.User = rbac.require_screen("INS-020")):
    """F-INS-021 — 하루 검사일보를 A4 가로 양식으로(불량유형별 칸 · 합계). `date`(기본 오늘 · 오늘 일보가 없으면 가장 최근 일보 날).
    불량유형 칸은 사용 중인 유형 + 그날 쓰인 유형. 읽기만 한다."""
    day = date_in(qs(request, "date"), "일자")
    if day is None:                 # 날짜 없이 열면 오늘 — 오늘 일보가 없으면 가장 최근 일보 날
        last = conn.q1("select max(work_date) as d from inspection_daily where work_date <= current_date")["d"]
        day = date.today() if last is None or conn.q1(
            "select 1 from inspection_daily where work_date = current_date") else last
    f = {"date": day.isoformat()}
    rows = _rows(f)
    used = {k for r in rows for k in r["defects"]}
    types = [d for d in defect_types() if d["use_yn"] == "Y" or d["code"] in used]
    known = {d["code"] for d in types}
    types += [{"code": k, "code_name": k} for k in sorted(used - known)]
    by_type = {d["code"]: sum((Decimal(r["defects"].get(d["code"], 0)) for r in rows), Decimal(0)) for d in types}
    near = None
    if not rows:
        near = conn.q1("""select (select max(work_date) from inspection_daily where work_date < %s) as before,
                                 (select min(work_date) from inspection_daily where work_date > %s) as after""", (day, day))
    return templating.render(request, "ins/daily_print.html", {
        "rows": rows, "f": f, "day": day, "defect_types": types, "by_type": by_type, "near": near,
        "prev_day": (day - timedelta(days=1)).isoformat(), "next_day": (day + timedelta(days=1)).isoformat(),
        "today": date.today().isoformat(), "weekdays": "월화수목금토일", "printed_at": datetime.now(),
        "totals": _sum(rows, "order_qty", "inspected_qty", "defect_qty")}, screen_id="INS-020")


# ── INS-030 검사일보현황 ──────────────────────────────────────────────────
@router.get(nav.path_of("INS-030"), response_class=HTMLResponse)
def status(request: Request, user: rbac.User = rbac.require_screen("INS-030")):
    """F-INS-031 — 기간의 검사일보를 모아 본다: 합계 · 불량유형별 합(누르면 그 유형이 있는 일보만) · 일자별 검사/불량 막대
    · 일보 목록(날짜 묶음) · 기존 FINE MES 실적(접힘). `period`(기본 최근 3개월) 또는 `from`/`to` · `item`(제품 · 지시번호) · `defect`."""
    f = {k: qs(request, k) for k in ("from", "to", "item", "period", "defect", "wo")}
    d_from, d_to = date_in(f["from"], "시작일"), date_in(f["to"], "종료일")
    if d_from and d_to and d_from > d_to:
        raise _bad("기간", "시작일이 종료일보다 늦습니다")
    if not (d_from or d_to):
        f["period"] = f["period"] or "90d"
        d_from, d_to = _status_period(f["period"])
    else:
        f["period"] = ""
    all_rows = _rows({"from": d_from.isoformat() if d_from else "", "to": d_to.isoformat() if d_to else "", "item": f["item"], "wo": f["wo"]})
    names = {d["code"]: d["code_name"] for d in defect_types()}
    by_type: dict[str, dict] = {}
    for r in all_rows:
        for k, v in r["defects"].items():
            g = by_type.setdefault(k, {"code": k, "name": names.get(k, k), "qty": Decimal(0), "n": 0})
            g["qty"] += Decimal(v)
            g["n"] += 1
    types = sorted(by_type.values(), key=lambda g: -g["qty"])
    rows = [r for r in all_rows if not f["defect"] or f["defect"] in r["defects"]]
    by_day: dict = {}
    for r in rows:
        d = by_day.setdefault(r["work_date"], [Decimal(0), Decimal(0)])
        d[0] += r["inspected_qty"] or 0
        d[1] += r["defect_qty"] or 0
    days = sorted(by_day.items())
    if days and d_to and (d_to - (d_from or days[0][0])).days <= 120:      # 짧은 기간은 일보 없는 날도 0 칸으로
        start = d_from or days[0][0]
        days = [(start + timedelta(days=k), by_day.get(start + timedelta(days=k), [Decimal(0), Decimal(0)]))
                for k in range((d_to - start).days + 1)]
    legacy = None if f["wo"] else fine_mes.inspection(d_from, d_to, f["item"])
    return templating.render(request, "ins/status.html", {
        "legacy": legacy, "rows": rows, "f": f, "d_from": d_from, "d_to": d_to, "periods": STATUS_PERIODS,
        "selected_qty": by_type.get(f["defect"], {}).get("qty", 0),
        "types": types, "type_max": max((g["qty"] for g in types), default=0), "defect_names": names,
        "days": days, "day_max": max((v[0] for _, v in days), default=0), "weekdays": "월화수목금토일",
        "orders": len({r["work_order_id"] for r in rows}),
        "totals": _sum(rows, "inspected_qty", "defect_qty")}, screen_id="INS-030")


# ── INS-040 생산지시서 대비 검사 로스율 ──────────────────────────────────────
INS_LOSS_SORTS = (("defect", "불량 많은 순"), ("left", "검사 덜 한 순"), ("recent", "최근 일보 순"))


@router.get(nav.path_of("INS-040"), response_class=HTMLResponse)
def loss_rate(request: Request, user: rbac.User = rbac.require_screen("INS-040")):
    """F-INS-041 — 지시별 지시 · 생산 양품 · 검사 · 불량 원 수량과 많은 불량유형(검사 로스율 산식은 미확정 D-519 — 비율을 만들지 않는다).
    `period`(기본 최근 3개월) 또는 `from`/`to`(검사일보 일자) · `wo`/`q` 지시번호 · 제품 · 거래처 · `state` · `sort`."""
    f = {k: qs(request, k) for k in ("from", "to", "wo", "q", "period", "state", "sort", "item", "defect")}
    d_from, d_to = date_in(f["from"], "시작일"), date_in(f["to"], "종료일")
    if d_from and d_to and d_from > d_to:
        raise _bad("기간", "시작일이 종료일보다 늦습니다")
    if not (d_from or d_to):
        f["period"] = f["period"] or "90d"
        d_from, d_to = _status_period(f["period"])
    else:
        f["period"] = ""
    f["state"] = f["state"] or "all"
    f["sort"] = f["sort"] or "defect"
    if f["state"] not in dict(LOSS_STATES) or f["sort"] not in dict(INS_LOSS_SORTS):
        raise _bad("조건", "상태 · 정렬 값이 목록에 없습니다")
    order = {"defect": "defect_qty desc nulls last, last_day desc",
             "left": "coalesce(max(p.good), 0) - coalesce(max(a.inspected), 0) desc, last_day desc",
             "recent": "last_day desc, w.work_order_no desc"}[f["sort"]]
    p = {"from": d_from, "to": d_to, "wo": f["wo"] or None, "q": f"%{f['q']}%" if f["q"] else None}
    where = """(%(from)s::date is null or d.work_date >= %(from)s) and (%(to)s::date is null or d.work_date <= %(to)s)
                and (%(wo)s::text is null or w.work_order_no = %(wo)s)
                and (%(q)s::text is null or w.work_order_no ilike %(q)s or i.item_code ilike %(q)s or i.item_name ilike %(q)s
                     or c.customer_name ilike %(q)s)"""
    if f["item"]:
        p["item"] = f"%{f['item']}%"
        where += " and (w.work_order_no ilike %(item)s or i.item_code ilike %(item)s or i.item_name ilike %(item)s)"
    if f["defect"]:
        p["defect"] = f["defect"]
        where += " and d.defects ? %(defect)s"
    base = f"""from work_order w join item i on i.id = w.item_id
               join production_request r on r.id = w.request_id join customer c on c.id = r.customer_id
               join inspection_daily d on d.work_order_id = w.id"""
    counts = {r["k"]: r["n"] for r in conn.q(f"""select case when w.status in ('발행', '진행') then 'open' when w.status = '완료'
                                                       then 'done' else 'other' end as k, count(distinct w.id) as n {base} where {where} group by 1""", p)}
    state_sql = {"open": " and w.status in ('발행', '진행')", "done": " and w.status = '완료'", "all": ""}[f["state"]]
    # 잔량은 기간·불량유형과 무관한 지시 전체의 생산 양품과 검사 누계를 비교한다.
    joined = base + """
        left join lateral (select sum(good_qty) as good from production_daily x where x.work_order_id = w.id) p on true
        left join lateral (select sum(inspected_qty) as inspected from inspection_daily x where x.work_order_id = w.id) a on true"""
    rows = conn.q(f"""select w.id, w.work_order_no, w.qty as order_qty, w.status, w.equipment_code, i.item_code, i.item_name, i.unit,
                             c.customer_name, count(d.id) as days, sum(d.inspected_qty) as inspected_qty, sum(d.defect_qty) as defect_qty,
                             max(d.work_date) as last_day, coalesce(max(p.good), 0) as good_total,
                             coalesce(max(a.inspected), 0) as inspected_total
                        {joined} where {where}{state_sql}
                       group by w.id, i.id, c.id order by {order} limit 1000""", p)
    types: dict[int, list] = {}
    if rows:
        names = {d["code"]: d["code_name"] for d in defect_types()}
        for t in conn.q(f"""select d.work_order_id as id, e.key as code, sum(e.value::numeric) as qty
                              from inspection_daily d join work_order w on w.id = d.work_order_id join item i on i.id = w.item_id
                              join production_request r on r.id = w.request_id join customer c on c.id = r.customer_id
                              cross join lateral jsonb_each_text(d.defects) e
                             where {where} and d.work_order_id = any(%(ids)s)
                             group by 1, 2 order by 1, 3 desc, 2""", {**p, "ids": [r["id"] for r in rows]}):
            types.setdefault(t["id"], []).append({"code": t["code"], "name": names.get(t["code"], t["code"]), "qty": t["qty"]})
    for r in rows:
        r["scale"] = max(r["order_qty"] or 0, r["good_total"] or 0, r["inspected_qty"] or 0) or 1
        r["left"] = r["good_total"] - r["inspected_total"]
        r["types"] = types.get(r["id"], [])
        if f["defect"]:
            r["types"].sort(key=lambda t: t["code"] != f["defect"])
    return templating.render(request, "ins/loss_rate.html", {
        "rows": rows, "f": f, "decision": "D-519", "d_from": d_from, "d_to": d_to, "periods": STATUS_PERIODS,
        "sorts": INS_LOSS_SORTS, "states": LOSS_STATES,
        "counts": {"open": counts.get("open", 0), "done": counts.get("done", 0), "all": sum(counts.values())},
        "totals": _sum(rows, "order_qty", "good_total", "inspected_qty", "defect_qty")}, screen_id="INS-040")
