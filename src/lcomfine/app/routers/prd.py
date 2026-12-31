"""PRD 생산일보 — PRD-010 생산일보 · PRD-020 생산일보출력 · PRD-030 생산일보현황 · PRD-040 생산 로스율 (개발2).

일보 한 행 = 지시 × 일자 × 설비(스펙 §4.1 · 유일). 설비는 공통코드 그룹 `설비`(SYS-030).
일보의 완료(양품) 수량 합이 제품 입고(MAT-030)의 기본값이 된다.
로스율 산식은 미확정 (D-519) — 비율을 지어내지 않고 원 수량(지시 · 생산 · 양품 · 로스)을 함께 보인다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from urllib.parse import urlencode
from decimal import Decimal

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ...db import conn
from .. import fine_mes, nav, rbac, templating
from ..util import audit, http
from ..util.forms import _bad, date_in, int_in, num_in, path_id, qs, text_in
from ..lookups import equipments, work_order_in
from .std import data_uri

router = APIRouter()

DAILY_SELECT = """select d.id, d.work_date, d.equipment_code, c.code_name as equipment_name, w.id as work_order_id,
                         w.work_order_no, w.qty as order_qty, i.item_code, i.item_name,
                         d.produced_qty, d.good_qty, d.loss_qty, d.run_minutes, d.stop_minutes, d.note, d.created_by
                    from production_daily d
                    join work_order w on w.id = d.work_order_id
                    join item i on i.id = w.item_id
                    left join sys_common_code c on c.group_code = '설비' and c.code = d.equipment_code
                   where true"""


def _equipment_in(value: str | None) -> str:
    code = text_in(value, "설비", required=True)
    row = conn.q1("select use_yn from sys_common_code where group_code = '설비' and code = %s", (code,))
    if row is None:
        raise _bad("설비", f"공통코드(설비)에 없는 설비입니다: {code}")
    if row["use_yn"] != "Y":
        raise _bad("설비", f"사용 중지된 설비입니다: {code}")
    return code


def _qtys(produced_qty: str, good_qty: str, loss_qty: str, *, required: bool) -> dict:
    out = {"produced_qty": num_in(produced_qty, "생산 수량", required=required, allow_zero=True),
           "good_qty": num_in(good_qty, "완료(양품) 수량", required=required, allow_zero=True),
           "loss_qty": num_in(loss_qty, "로스 수량", required=False, allow_zero=True)}
    if required and out["loss_qty"] is None:
        out["loss_qty"] = Decimal(0)
    return out


def _daily_rows(f: dict) -> list[dict]:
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
    if f.get("equipment"):
        sql += " and d.equipment_code = %s"
        params.append(f["equipment"])
    if f.get("item"):
        sql += " and (i.item_code ilike %s or i.item_name ilike %s or w.work_order_no ilike %s)"
        params += [f"%{f['item']}%"] * 3
    if f.get("exact_wo"):
        sql += " and w.work_order_no = %s"
        params.append(f["exact_wo"])
    if f.get("wo"):
        sql += " and w.work_order_no ilike %s"
        params.append(f"%{f['wo']}%")
    return conn.q(sql + " order by d.work_date desc, d.equipment_code, w.work_order_no limit 2000", params)


def _sum(rows: list[dict], *keys: str) -> dict:
    return {k: sum((r[k] or 0 for r in rows), Decimal(0)) for k in keys}


# ── PRD-010 생산일보 ──────────────────────────────────────────────────────
#: 일보를 쓸 지시 — 지시 · 누적 생산/양품 · 불출 여부 · 그날 일보
_PRD_ORDERS = """select w.id, w.item_id, w.work_order_no, w.qty, w.status, w.equipment_code, w.note, i.item_code, i.item_name, i.unit,
                        c.customer_name, r.request_no, r.due_date, (r.due_date - current_date) as d_day, ws.seq_no,
                        coalesce(t.produced, 0) as produced_total, coalesce(t.good, 0) as good_total, t.days,
                        exists (select 1 from material_issue_line l join material_issue h on h.id = l.issue_id
                                 where l.work_order_id = w.id and h.canceled_at is null) as issued,
                        dd.id as day_id, dd.equipment_code as day_equipment, dd.good_qty as day_good
                   from work_order w join item i on i.id = w.item_id
                   join production_request r on r.id = w.request_id join customer c on c.id = r.customer_id
                   left join work_sequence ws on ws.work_order_id = w.id and ws.equipment_code = w.equipment_code
                   left join lateral (select sum(produced_qty) as produced, sum(good_qty) as good, count(*) as days
                                        from production_daily d where d.work_order_id = w.id) t on true
                   left join lateral (select d.id, d.equipment_code, d.good_qty from production_daily d
                                       where d.work_order_id = w.id and d.work_date = %(day)s order by d.id limit 1) dd on true"""
PRD_PICK = 40


def _picked_daily(user, f: dict, day: date, eqs: list[dict]) -> dict:
    """입력 패널 — 고른 지시(`work_order` id · `wo` 번호 · `edit` 일보 id) · 설비 · 그날 기존 일보."""
    out = {"selected": None, "equipment": None, "existing": None, "spec": None, "artwork": None, "plate_log": []}
    wid = None
    if f["edit"]:
        row = conn.q1("select work_order_id, work_date, equipment_code from production_daily where id = %s", (path_id(f["edit"]),))
        if row is None:
            raise http.not_found()
        wid, day, f["equipment"] = row["work_order_id"], row["work_date"], row["equipment_code"]
        f["date"] = day.isoformat()
    elif f["work_order"]:
        wid = path_id(f["work_order"])
    elif f["wo"]:
        row = conn.q1("select id from work_order where work_order_no = %s", (f["wo"].strip(),))
        wid = row["id"] if row else None
    if wid is None:
        return out
    sel = conn.q1(_PRD_ORDERS + " where w.id = %(id)s", {"day": day, "id": wid})
    if sel is None:
        raise http.not_found()
    if sel["status"] not in ("발행", "진행") and not f["edit"]:
        raise _bad("작업지시", f"{sel['status']}된 지시입니다 — 일보를 쓸 수 없습니다. 목록에서 다시 고르세요.")
    out["selected"] = sel
    if not f["equipment"]:
        f["equipment"] = sel["day_equipment"] or sel["equipment_code"] or ""
    out["equipment"] = next((e for e in eqs if e["code"] == f["equipment"]), None)
    if out["equipment"]:
        out["existing"] = conn.q1("""select * from production_daily where work_order_id = %s and work_date = %s
                                       and equipment_code = %s""", (wid, day, out["equipment"]["code"]))
    if rbac.can(user, "STD-010"):
        out["spec"] = conn.q1("""select s.title, s.revision, s.content, s.use_yn from work_order w
                                  join spec_sheet s on s.id = w.spec_sheet_id where w.id = %s""", (wid,))
    if rbac.can(user, "STD-040"):
        art = conn.q1("""select a.title, a.version, a.use_yn, a.image, a.content_type from work_order w
                          join artwork a on a.id = w.artwork_id where w.id = %s""", (wid,))
        if art:
            art["src"] = data_uri(art["content_type"], art.pop("image"))
            out["artwork"] = art
    if rbac.can(user, "STD-030"):
        out["plate_log"] = conn.q("""select p.id, p.plate_code, p.plate_name, p.use_yn, u.used_on, u.handed_to, u.returned_on
                                       from plate_usage u join plate p on p.id = u.plate_id
                                      where u.work_order_id = %s order by u.used_on desc, u.id desc limit 5""", (wid,))
    return out


@router.get(nav.path_of("PRD-010"), response_class=HTMLResponse)
def daily(request: Request, user: rbac.User = rbac.require_screen("PRD-010")):
    """F-PRD-013 — 하루 단위 생산일보. `date`(기본 오늘) · 지시 고르기(`work_order` id · `wo` 번호 · 지시서 바코드 `pq`)
    · `equipment` · `edit=<일보 id>` 수정 · `done=<일보 id>` 방금 저장 · `view=focus`(옛 현장 집중 화면 링크 — 같은 화면)."""
    path = nav.path_of("PRD-010")
    f = {k: qs(request, k) for k in ("date", "equipment", "wo", "work_order", "pq", "edit", "done", "first")}
    if f["first"] != "1" and f["pq"] and conn.q1("select 1 from work_order where work_order_no = %s", (f["pq"].strip(),)):
        return RedirectResponse(f"{path}?{urlencode({'date': f['date'] or '', 'wo': f['pq'].strip()})}", status_code=303)
    day = date_in(f["date"], "일자") or date.today()
    f["date"] = day.isoformat()
    eqs = equipments()
    pick = _picked_daily(user, f, day, eqs)
    day = date.fromisoformat(f["date"])
    rows = _daily_rows({"date": f["date"]})
    found = []
    if not pick["selected"]:
        found = conn.q(_PRD_ORDERS + """ where w.status in ('발행', '진행')
                          and (%(q)s::text is null or w.work_order_no ilike %(q)s or r.request_no ilike %(q)s
                               or i.item_code ilike %(q)s or i.item_name ilike %(q)s or c.customer_name ilike %(q)s)
                          and (not %(first)s or t.days = 0)
                          and (%(q)s::text is not null or dd.id is null)
                        order by not (coalesce(t.days, 0) > 0 or exists (select 1 from material_issue_line l join material_issue h
                                  on h.id = l.issue_id where l.work_order_id = w.id and h.canceled_at is null)),
                                 coalesce(t.good, 0) >= w.qty, w.equipment_code nulls last, ws.seq_no nulls last, r.due_date, w.id
                        limit %(lim)s""", {"day": day, "first": f["first"] == "1", "q": f"%{f['pq']}%" if f["pq"] else None, "lim": PRD_PICK})
    from .. import readiness
    sel, ex = pick["selected"], pick["existing"]
    return templating.render(request, "prd/daily.html", {
        "precheck": readiness.checks([sel["id"]], f["equipment"]).get(sel["id"]) if sel else None,
        "can_prepare": readiness.visible(user),
        "rows": rows, "f": f, "day": day, "equipments": eqs, "found": found, "pick_limit": PRD_PICK, **pick,
        "sum": _sum(rows, "produced_qty", "good_qty", "loss_qty"),
        "prev_day": (day - timedelta(days=1)).isoformat(), "next_day": (day + timedelta(days=1)).isoformat(),
        "today": date.today().isoformat(), "weekdays": "월화수목금토일",
        "done": conn.q1(DAILY_SELECT + " and d.id = %s and d.work_date = %s", (path_id(f["done"]), day)) if f["done"] and not sel else None,
        "can_w": rbac.can(user, "PRD-010", "W"),
        "can_save": bool(sel) and rbac.can_do(user, "F-PRD-012" if ex else "F-PRD-011"),
        "can_print_order": rbac.can_do(user, "F-WO-024")}, screen_id="PRD-010")


@router.post("/prd/daily")
def create_daily(request: Request, work_order_id: str = Form(""), work_order_no: str = Form(""),
                 work_date: str = Form(""), equipment_code: str = Form(""),
                 produced_qty: str = Form(""), good_qty: str = Form(""), loss_qty: str = Form(""),
                 run_minutes: str = Form(""), stop_minutes: str = Form(""), note: str = Form(""),
                 user: rbac.User = rbac.require_fn("F-PRD-011")):
    wo = work_order_in(work_order_id, work_order_no)
    d = date_in(work_date, "일자", required=True)
    eq = _equipment_in(equipment_code)
    q = _qtys(produced_qty, good_qty, loss_qty, required=True)
    run, stop = int_in(run_minutes, "가동 시간(분)"), int_in(stop_minutes, "정지 시간(분)")
    memo = text_in(note, "비고")
    if conn.q1("select 1 from production_daily where work_order_id = %s and work_date = %s and equipment_code = %s",
               (wo["id"], d, eq)):
        raise _bad("일보", f"{wo['work_order_no']} · {d} · {eq} 일보가 이미 있습니다 — 그 행을 고칩니다")
    with conn.tx() as cur:
        from .. import readiness
        cur.execute("select id from work_order where id=%s for update", (wo["id"],))
        issues = readiness.checks([wo["id"]], eq, cur)[wo["id"]]["issues"]
        cur.execute("""insert into production_daily (work_order_id, work_date, equipment_code, produced_qty, good_qty, loss_qty,
                                                     run_minutes, stop_minutes, note, created_by)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                    (wo["id"], d, eq, q["produced_qty"], q["good_qty"], q["loss_qty"], run, stop, memo, user.login_id))
        did = cur.fetchone()["id"]
        if issues:
            readiness.alert(cur, wo["id"], wo["work_order_no"], "준비 확인 전 실적 등록 · " + ", ".join(issues))
    caution = " · 착수 조건 확인: " + ", ".join(issues) if issues else ""
    resp = http.saved(request, f"생산일보를 등록했습니다 — {wo['work_order_no']} · {d} · {eq}{caution}", data={"daily_id": did, "warnings": issues},
                      back=f"{nav.path_of('PRD-010')}?{urlencode({'date': d.isoformat(), 'done': did})}")
    audit.log_change(request, user, "F-PRD-011", f"production_daily:{wo['work_order_no']}/{d}/{eq}",
                     f"생산 {q['produced_qty']} 양품 {q['good_qty']} 로스 {q['loss_qty']}")
    return resp


@router.post("/prd/daily/{id}")
def update_daily(request: Request, id: str, produced_qty: str = Form(""), good_qty: str = Form(""),
                 loss_qty: str = Form(""), run_minutes: str = Form(""), stop_minutes: str = Form(""), note: str = Form(""),
                 user: rbac.User = rbac.require_fn("F-PRD-012")):
    did = path_id(id)
    row = conn.q1("select * from production_daily where id = %s", (did,))
    if row is None:
        raise http.not_found()
    q = _qtys(produced_qty, good_qty, loss_qty, required=False)
    run, stop = int_in(run_minutes, "가동 시간(분)"), int_in(stop_minutes, "정지 시간(분)")
    memo = text_in(note, "비고")
    if all(v is None for v in (*q.values(), run, stop, memo)):
        raise _bad("일보", "고칠 값이 없습니다", "고칠 수량 · 시간 · 비고를 입력하세요")
    with conn.tx() as cur:
        cur.execute("""update production_daily set produced_qty = coalesce(%s, produced_qty), good_qty = coalesce(%s, good_qty),
                              loss_qty = coalesce(%s, loss_qty), run_minutes = coalesce(%s, run_minutes),
                              stop_minutes = coalesce(%s, stop_minutes), note = coalesce(%s, note),
                              updated_at = now(), updated_by = %s where id = %s""",
                    (q["produced_qty"], q["good_qty"], q["loss_qty"], run, stop, memo, user.login_id, did))
    resp = http.saved(request, "생산일보를 고쳤습니다", data={"daily_id": did},
                      back=f"{nav.path_of('PRD-010')}?{urlencode({'date': row['work_date'].isoformat(), 'done': did})}")
    audit.log_change(request, user, "F-PRD-012", f"production_daily:{did}", "생산일보 수정")
    return resp


# ── PRD-020 생산일보출력 ──────────────────────────────────────────────────
@router.get(nav.path_of("PRD-020"), response_class=HTMLResponse)
def daily_print(request: Request, user: rbac.User = rbac.require_screen("PRD-020")):
    """F-PRD-021 — 하루 생산일보를 A4 가로 양식으로(설비별 묶음 · 설비 소계 · 합계). `date`(기본 오늘 · 오늘 일보가 없으면 가장 최근 일보 날) · `equipment` 한 설비만
    · `split=1` 설비마다 한 장. 읽기만 한다."""
    day = date_in(qs(request, "date"), "일자")
    if day is None:                 # 날짜 없이 열면 오늘 — 오늘 일보가 없으면 가장 최근 일보 날
        last = conn.q1("select max(work_date) as d from production_daily where work_date <= current_date")["d"]
        day = date.today() if last is None or conn.q1(
            "select 1 from production_daily where work_date = current_date") else last
    f = {"date": day.isoformat(), "equipment": qs(request, "equipment"), "split": qs(request, "split") == "1"}
    all_rows = _daily_rows({"date": f["date"]})
    counts: dict[str, int] = {}
    for r in all_rows:
        counts[r["equipment_code"]] = counts.get(r["equipment_code"], 0) + 1
    rows = [r for r in all_rows if not f["equipment"] or r["equipment_code"] == f["equipment"]]
    groups: list[dict] = []
    for r in rows:
        if not groups or groups[-1]["code"] != r["equipment_code"]:
            groups.append({"code": r["equipment_code"], "name": r["equipment_name"] or r["equipment_code"], "rows": []})
        groups[-1]["rows"].append(r)
    for g in groups:
        g["sum"] = _sum(g["rows"], "produced_qty", "good_qty", "loss_qty", "run_minutes", "stop_minutes")
    near = None
    if not all_rows:
        near = conn.q1("""select (select max(work_date) from production_daily where work_date < %s) as before,
                                 (select min(work_date) from production_daily where work_date > %s) as after""", (day, day))
    return templating.render(request, "prd/daily_print.html", {
        "rows": rows, "groups": groups, "pages": [[g] for g in groups] if f["split"] else [groups], "f": f, "day": day, "counts": counts, "near": near,
        "eq_names": {e["code"]: e["code_name"] for e in equipments()},
        "prev_day": (day - timedelta(days=1)).isoformat(), "next_day": (day + timedelta(days=1)).isoformat(),
        "today": date.today().isoformat(), "weekdays": "월화수목금토일", "printed_at": datetime.now(),
        "totals": _sum(rows, "produced_qty", "good_qty", "loss_qty", "run_minutes", "stop_minutes")}, screen_id="PRD-020")


# ── PRD-030 생산일보현황 ──────────────────────────────────────────────────
#: 기간 빠른 선택 — 시작일 · 종료일을 비우면 「최근 3개월」
STATUS_PERIODS = (("7d", "최근 7일"), ("week", "이번 주"), ("month", "이번 달"), ("last_month", "지난 달"), ("90d", "최근 3개월"),
                  ("all", "전체 기간"))


def _status_period(period: str) -> tuple:
    today = date.today()
    if period not in dict(STATUS_PERIODS):
        raise _bad("기간", f"{' · '.join(k for k, _ in STATUS_PERIODS)} 중 하나여야 합니다")
    first = today.replace(day=1)
    return {"7d": (today - timedelta(days=6), today), "week": (today - timedelta(days=today.weekday()), today),
            "month": (first, today), "last_month": ((first - timedelta(days=1)).replace(day=1), first - timedelta(days=1)),
            "90d": (today - timedelta(days=89), today), "all": (None, None)}[period]


@router.get(nav.path_of("PRD-030"), response_class=HTMLResponse)
def status(request: Request, user: rbac.User = rbac.require_screen("PRD-030")):
    """F-PRD-031 — 기간의 일보를 모아 본다: 합계 · 일자별 양품 막대 · 설비별 합 · 일보 목록(날짜 묶음) · 기존 FINE MES 실적(접힘).
    `period`(기본 최근 3개월) 또는 `from`/`to` · `equipment` · `item`(제품 · 지시번호) · `wo`(지시번호 일치)."""
    f = {k: qs(request, k) for k in ("from", "to", "equipment", "item", "period", "wo")}
    d_from, d_to = date_in(f["from"], "시작일"), date_in(f["to"], "종료일")
    if d_from and d_to and d_from > d_to:
        raise _bad("기간", "시작일이 종료일보다 늦습니다")
    if not (d_from or d_to):
        f["period"] = f["period"] or "90d"
        d_from, d_to = _status_period(f["period"])
    else:
        f["period"] = ""
    q = {"from": d_from.isoformat() if d_from else "", "to": d_to.isoformat() if d_to else "", "item": f["item"], "exact_wo": f["wo"]}
    all_rows = _daily_rows(q)
    rows = [r for r in all_rows if not f["equipment"] or r["equipment_code"] == f["equipment"]]
    by_eq: dict[str, dict] = {}
    for r in all_rows:
        g = by_eq.setdefault(r["equipment_code"], {"code": r["equipment_code"], "name": r["equipment_name"] or r["equipment_code"],
                                                   "n": 0, "produced_qty": Decimal(0), "good_qty": Decimal(0),
                                                   "loss_qty": Decimal(0), "run_minutes": 0})
        g["n"] += 1
        for k in ("produced_qty", "good_qty", "loss_qty", "run_minutes"):
            g[k] += r[k] or 0
    eqs = sorted(by_eq.values(), key=lambda g: -g["good_qty"])
    by_day: dict = {}
    for r in rows:
        by_day[r["work_date"]] = by_day.get(r["work_date"], Decimal(0)) + (r["good_qty"] or 0)
    days = sorted(by_day.items())
    if days and d_to and (d_to - (d_from or days[0][0])).days <= 120:      # 짧은 기간은 일보 없는 날도 0 칸으로 — 막대 간격 = 날짜 간격
        start = d_from or days[0][0]
        days = [(start + timedelta(days=k), by_day.get(start + timedelta(days=k), Decimal(0)))
                for k in range((d_to - start).days + 1)]
    legacy = None if f["wo"] else fine_mes.production(d_from, d_to, f["item"], f["equipment"])
    return templating.render(request, "prd/status.html", {
        "legacy": legacy, "rows": rows, "f": f, "d_from": d_from, "d_to": d_to, "periods": STATUS_PERIODS,
        "eqs": eqs, "eq_max": max((g["good_qty"] for g in eqs), default=0), "days": days,
        "day_max": max((v for _, v in days), default=0), "weekdays": "월화수목금토일",
        "totals": _sum(rows, "produced_qty", "good_qty", "loss_qty", "run_minutes", "stop_minutes")}, screen_id="PRD-030")


# ── PRD-040 생산지시서 대비 생산 로스율 ──────────────────────────────────────
LOSS_SORTS = (("loss", "로스 많은 순"), ("short", "지시보다 덜 만든 순"), ("recent", "최근 일보 순"))
LOSS_STATES = (("open", "진행 중"), ("done", "완료"), ("all", "전체"))


@router.get(nav.path_of("PRD-040"), response_class=HTMLResponse)
def loss_rate(request: Request, user: rbac.User = rbac.require_screen("PRD-040")):
    """F-PRD-041 — 지시별 지시 · 생산 · 양품 · 로스 원 수량(로스율 산식은 미확정 D-519 — 비율을 만들지 않는다).
    `period`(기본 최근 3개월) 또는 `from`/`to`(일보 일자) · `wo`/`q` 지시번호 · 제품 · 거래처 · `state` · `sort`."""
    f = {k: qs(request, k) for k in ("from", "to", "wo", "q", "period", "state", "sort")}
    d_from, d_to = date_in(f["from"], "시작일"), date_in(f["to"], "종료일")
    if d_from and d_to and d_from > d_to:
        raise _bad("기간", "시작일이 종료일보다 늦습니다")
    if not (d_from or d_to):
        f["period"] = f["period"] or "90d"
        d_from, d_to = _status_period(f["period"])
    else:
        f["period"] = ""
    f["state"] = f["state"] or "all"
    f["sort"] = f["sort"] or "loss"
    if f["state"] not in dict(LOSS_STATES) or f["sort"] not in dict(LOSS_SORTS):
        raise _bad("조건", "상태 · 정렬 값이 목록에 없습니다")
    order = {"loss": "loss_qty desc nulls last, last_day desc", "short": "w.qty - sum(d.produced_qty) desc, last_day desc",
             "recent": "last_day desc, w.work_order_no desc"}[f["sort"]]
    p = {"from": d_from, "to": d_to, "wo": f["wo"] or None, "q": f"%{f['q']}%" if f["q"] else None}
    base = """from work_order w join item i on i.id = w.item_id
               join production_request r on r.id = w.request_id join customer c on c.id = r.customer_id
               join production_daily d on d.work_order_id = w.id
              where (%(from)s::date is null or d.work_date >= %(from)s) and (%(to)s::date is null or d.work_date <= %(to)s)
                and (%(wo)s::text is null or w.work_order_no = %(wo)s)
                and (%(q)s::text is null or w.work_order_no ilike %(q)s or i.item_code ilike %(q)s or i.item_name ilike %(q)s
                     or c.customer_name ilike %(q)s)"""
    counts = {r["k"]: r["n"] for r in conn.q(f"""select case when w.status in ('발행', '진행') then 'open' when w.status = '완료'
                                                       then 'done' else 'other' end as k, count(distinct w.id) as n {base} group by 1""", p)}
    state_sql = {"open": " and w.status in ('발행', '진행')", "done": " and w.status = '완료'", "all": ""}[f["state"]]
    rows = conn.q(f"""select w.id, w.work_order_no, w.qty as order_qty, w.status, w.equipment_code, i.item_code, i.item_name, i.unit,
                             c.customer_name, count(distinct d.work_date) as days, sum(d.produced_qty) as produced_qty, sum(d.good_qty) as good_qty,
                             sum(d.loss_qty) as loss_qty, max(d.work_date) as last_day
                        {base}{state_sql}
                       group by w.id, i.id, c.id order by {order} limit 1000""", p)
    for r in rows:
        r["scale"] = max(r["order_qty"] or 0, r["produced_qty"] or 0) or 1
        r["diff"] = (r["produced_qty"] or 0) - (r["order_qty"] or 0)
    from .rpt import PERIOD_MAX_DAYS
    return templating.render(request, "prd/loss_rate.html", {
        "report_range": d_from and d_to and (d_to - d_from).days <= PERIOD_MAX_DAYS,
        "rows": rows, "f": f, "decision": "D-519", "d_from": d_from, "d_to": d_to, "periods": STATUS_PERIODS,
        "sorts": LOSS_SORTS, "states": LOSS_STATES,
        "counts": {"open": counts.get("open", 0), "done": counts.get("done", 0), "all": sum(counts.values())},
        "totals": _sum(rows, "order_qty", "produced_qty", "good_qty", "loss_qty")}, screen_id="PRD-040")

from . import press_board
router.include_router(press_board.router)
