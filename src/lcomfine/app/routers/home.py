"""HOME 내 업무 — 내 할 일(HOME-010 · 메인 `/`) · 알림함(HOME-020) · 알림 설정(HOME-030). 담당 개발1.

내 할 일의 카드는 **저장하지 않고 질의로 센다**(스펙 §4.1). 카드 조건은 progress-dev1 §1.2 에 공표했다.
부서 = `user.role_code`. 카드 목록은 정본 HOME-010 logic 의 부서별 문장 그대로이고, 전산 관리자는 전 부서 카드를 본다(D-601).
카드의 링크는 그 화면을 볼 수 있는 사람에게만 걸린다(rbac.can) — 칸 없는 화면으로 보내지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable
from urllib.parse import parse_qs, quote, urlsplit

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from ...db import conn
from .. import readiness, nav, notify, rbac, stats, templating
from . import trk, product_plan
from ..util import audit, http, screen
from ..util.forms import bad, pk

router = APIRouter()


@dataclass(frozen=True)
class Card:
    key: str
    title: str
    screen_id: str           # 누르면 여는 처리 화면
    query: str = ""          # 조건 (그 화면의 조회 인자)
    sql: str | None = None   # count 한 칸을 내는 SELECT. None = 아직 셀 수 없음(note 로 이유) 또는 fn 이 센다
    note: str = ""
    fn: Callable[[], tuple[int | str | None, str]] | None = None   # 집계가 stats 에 있는 카드 — (건수 | 미확정 글자 | None=미수집, note)


def _over90() -> tuple[int | str | None, str]:
    """회계부 「90일 초과 미수」 — 집계 SQL 은 stats 뿐: len(stats.aging(asof)["over90"]). 기준일 = ERP 업로드 기준일(없으면 오늘).
    반영 회차가 없으면 None(미수집) · 매출액 열이 매핑되지 않았으면 `미확정 (D-516)` 글자 그대로."""
    asof = stats.erp_asof()
    if asof is None:
        return None, "반영된 ERP 업로드 회차가 없다 — 미수집"
    a = stats.aging(asof)
    if a["undecided"]:
        return screen.undecided(a["undecided"]), f"ERP 업로드 기준일 {screen.dt(asof)} · 매출액 열 미매핑"
    return len(a["over90"]), f"ERP 업로드 기준일 {screen.dt(asof)} · 90일 초과 순액 > 0 인 거래처 수"


def _upload_errors() -> tuple[int | str | None, str]:
    """회계부 「업로드 오류 행」 — 반영 회차의 오류 · 미매핑 행 수. 같은 사실을 알리는 `erp_upload_error` 알림의 미처리 건수를 note 에 함께
    적는다(카드를 따로 두면 오류 행 · 미매핑 거래처 카드와 겹친다)."""
    n = conn.q1("""select count(*) as n from erp_upload_row r join erp_upload_batch b on b.id = r.batch_id
                    where b.status = '반영' and r.error is not null""")["n"]
    alerts = conn.q1("""select count(*) as n from notification
                         where event_key = 'erp_upload_error' and to_role = 'AC' and handled_at is null""")["n"]
    return n, f"미처리 알림 {alerts}건 (ERP 업로드 오류·미매핑)"


# 출하 수량 = v_work_order_status.shipped_qty 를 의뢰로 합한 값 (확정 출하만 — 뷰 정의)
_SHIPPED = "coalesce((select sum(v.shipped_qty) from v_work_order_status v where v.request_id = r.id), 0)"
_DUE_D3 = f"""select count(*) as n from production_request r
               where r.status <> '취소' and r.due_date <= current_date + 3 and {_SHIPPED} < r.qty"""
_ACTIVE_NO_ISSUE = """select count(*) as n from work_order w where w.status in ('발행', '진행')
                       and not exists (select 1 from material_issue_line l join material_issue i on i.id = l.issue_id
                                        and i.canceled_at is null where l.work_order_id = w.id)"""
_AVAILABLE_PRODUCT = """select count(distinct lot_id) as n from lot_stock
                         where lot_kind = '제품' and status = '가용' and qty - allocated_qty > 0"""

#: 부서 코드 → 카드 (정본 HOME-010 logic 의 부서별 대기 건)
CARDS: dict[str, tuple[Card, ...]] = {
    "SL": (
        Card("sl_confirm", "단가·납기 확인이 필요한 의뢰", "WO-010", "status=확인대기",
             "select count(*) as n from production_request where status = '확인대기'"),
        Card("sl_due_d3", "납기 D-3 미출하", "TRK-020", "", _DUE_D3),
        Card("sl_ship_ready", "판정 끝난 출하 대기", "SHP-010", "", _AVAILABLE_PRODUCT, "가용 제품 LOT"),
    ),
    "PR": (
        Card("pr_wait_order", "지시 대기 의뢰", "WO-020", "edit=new&confirmed=1#order-form",
             "select count(*) as n from production_request where status = '확정'"),
        Card("pr_wait_issue", "불출 대기 지시", "MAT-020", "pending=1", _ACTIVE_NO_ISSUE),
        Card("pr_incoming", "입고검사 대기 LOT", "QC-010", "status=검사대기",
             "select count(distinct lot_id) as n from lot_stock where lot_kind = '원자재' and status = '검사대기' and qty > 0"),
        Card("pr_product", "제품검사 대기 LOT", "QC-020", "status=검사대기",
             "select count(distinct lot_id) as n from lot_stock where lot_kind = '제품' and status = '검사대기' and qty > 0"),
        Card("pr_no_daily", "일보 미입력 지시", "PRD-010", "first=1",
             """select count(*) as n from work_order w where w.status in ('발행', '진행')
                 and not exists (select 1 from production_daily d where d.work_order_id = w.id)"""),
    ),
    "SH": (
        Card("sh_wait_confirm", "출하 지시 대기", "SHP-020", "queue=1",
             "select count(*) as n from shipment_order where status = '지시'"),
        Card("sh_judged", "판정 완료 LOT", "SHP-010", "", _AVAILABLE_PRODUCT, "가용 제품 LOT"),
    ),
    "DS": (
        Card("ds_no_artwork", "시안 미등록 의뢰", "STD-040", "",
             """select count(*) as n from production_request r where r.status <> '취소'
                 and not exists (select 1 from artwork a where a.item_id = r.item_id and a.use_yn = 'Y')"""),
        Card("ds_plate", "판 준비 필요 지시", "STD-030", "",
             """select count(*) as n from work_order w where w.status in ('발행', '진행')
                 and not exists (select 1 from plate p where p.item_id = w.item_id and p.use_yn = 'Y')"""),
    ),
    "AC": (
        Card("ac_unmapped", "미매핑 ERP 거래처", "COL-030", "",
             """select count(distinct r.parsed->>'customer_code') as n
                  from erp_upload_row r join erp_upload_batch b on b.id = r.batch_id and b.status = '반영'
                 where r.parsed->>'customer_code' is not null
                   and not exists (select 1 from erp_customer_map m
                                    where m.erp_code = r.parsed->>'customer_code' and m.use_yn = 'Y')"""),
        Card("ac_errors", "업로드 오류 행", "COL-020", "", fn=_upload_errors),
        Card("ac_over90", "90일 초과 미수", "COL-060", "", fn=_over90),
    ),
    "ST": (
        Card("st_report", "확정 대기 리포트", "RPT-080", "", None, "리포트 초안·검토 화면 없음 (D-505)"),
        Card("st_anomaly", "이상 요약", "RPT-080", "", None, "대시보드(W3)에서 본다 — 미수집"),
    ),
}
CARDS["EX"] = CARDS["ST"]   # 정본 「전략부·경영진」 한 줄


def cards_for(user: rbac.User) -> list[dict]:
    """그 사람 부서의 카드 — 전산 관리자는 전 부서(D-601). 건수는 지금 질의로 센다."""
    if user.role_code in CARDS:
        groups = [(user.role_name, CARDS[user.role_code])]
    else:
        seen, groups = set(), []
        for r in rbac.roles():
            cards = CARDS.get(r.code)
            if cards and id(cards) not in seen:
                seen.add(id(cards))
                name = "전략부·경영진" if r.code in ("ST", "EX") else r.name
                groups.append((name, cards))
    out = []
    for name, cards in groups:
        items = []
        for cd in cards:
            note = cd.note
            if cd.fn:
                n, note = cd.fn()
            else:
                n = conn.q1(cd.sql)["n"] if cd.sql else None
            allowed = rbac.can(user, cd.screen_id)
            sc = nav.by_id(cd.screen_id)
            items.append({"key": cd.key, "title": cd.title, "count": n, "note": note, "screen": sc,
                          "href": (sc.path + (f"?{cd.query}" if cd.query else "")) if allowed else None})
        out.append({"dept": name, "cards": items})
    return out


@dataclass(frozen=True)
class Work:
    """카드 한 장의 「건별 할 일」 — 조건은 같은 카드의 건수 질의와 같다(tests/test_home_worklist.py 가 대조한다)."""
    verb: str                # 쓰기 권한이 있을 때의 단추 글자
    query: str               # 그 건을 여는 조회 인자 — {ref} 는 번호, {item_id} 는 제품
    sql: str                 # ref · request_id · item_id · what · who · due_date 를 내는 SELECT
    screen_id: str = ""      # 비우면 카드의 처리 화면


def _req_sql(cond: str) -> str:
    return f"""select r.request_no as ref, r.id as request_id, r.item_id, null as what, null as who, null::date as due_date
                 from production_request r where {cond}"""


def _wo_sql(cond: str) -> str:
    return f"""select w.work_order_no as ref, w.request_id, w.item_id, i.item_name as what, null as who, null::date as due_date
                 from work_order w join item i on i.id = w.item_id where w.status in ('발행', '진행') and {cond}"""


def _product_lot_sql(cond: str) -> str:
    return f"""select p.lot_no as ref, w.request_id, p.item_id, i.item_name as what, null as who, null::date as due_date
                 from product_lot p join work_order w on w.id = p.work_order_id join item i on i.id = p.item_id
                where exists (select 1 from lot_stock s where s.lot_kind = '제품' and s.lot_id = p.id and {cond})"""


_SHIP_READY = Work("출하 지시", "lot={ref}", _product_lot_sql("s.status = '가용' and s.qty - s.allocated_qty > 0"))

#: 카드 key → 건별 할 일. 여기 없는 카드(회계부)는 건수 한 줄로 목록에 선다.
WORKS: dict[str, Work] = {
    "sl_confirm": Work("의뢰 확인", "q={ref}&status=확인대기", _req_sql("r.status = '확인대기'")),
    "sl_due_d3": Work("진행 확인", "request={ref}", _req_sql(
        f"r.status <> '취소' and r.due_date <= current_date + 3 and {_SHIPPED} < r.qty"), "TRK-010"),
    "sl_ship_ready": _SHIP_READY,
    "pr_wait_order": Work("지시서 작성", "request_no={ref}", _req_sql("r.status = '확정'")),
    "pr_wait_issue": Work("자재 불출", "wo={ref}", _wo_sql(
        """not exists (select 1 from material_issue_line l join material_issue h on h.id = l.issue_id
                        and h.canceled_at is null where l.work_order_id = w.id)""")),
    "pr_incoming": Work("입고검사", "lot={ref}&status=검사대기",
        """select m.lot_no as ref, null::bigint as request_id, m.item_id, i.item_name as what, rc.supplier_name as who,
                  null::date as due_date
             from material_lot m join item i on i.id = m.item_id join material_receipt rc on rc.id = m.receipt_id
            where exists (select 1 from lot_stock s where s.lot_kind = '원자재' and s.lot_id = m.id
                             and s.status = '검사대기' and s.qty > 0)"""),
    "pr_product": Work("제품검사", "lot={ref}&status=검사대기", _product_lot_sql("s.status = '검사대기' and s.qty > 0")),
    "pr_no_daily": Work("일보 입력", "view=focus&wo={ref}", _wo_sql(
        "not exists (select 1 from production_daily d where d.work_order_id = w.id)")),
    "sh_wait_confirm": Work("출하 전 확인", "queue=1&no={ref}#shipment-review",
        """select o.shipment_no as ref, o.request_id, null::bigint as item_id,
                  (select string_agg(distinct i.item_name, ', ' order by i.item_name)
                     from shipment_line l join product_lot p on p.id = l.product_lot_id join item i on i.id = p.item_id
                    where l.shipment_order_id = o.id) as what,
                  concat_ws(' · ', c.customer_name, t.ship_to_name, o.delivery_method) as who, o.due_date
             from shipment_order o join customer c on c.id = o.customer_id
             left join customer_ship_to t on t.id = o.ship_to_id where o.status = '지시'"""),
    "sh_judged": _SHIP_READY,
    "ds_no_artwork": Work("시안 등록", "item={item_id}", _req_sql(
        """r.status <> '취소' and not exists (select 1 from artwork a where a.item_id = r.item_id and a.use_yn = 'Y')""")),
    "ds_plate": Work("판 준비", "", _wo_sql(
        "not exists (select 1 from plate p where p.item_id = w.item_id and p.use_yn = 'Y')")),
}


def work_list(user: rbac.User, groups: list[dict], task: str = "") -> list[dict]:
    """건별 할 일 — 급한 순(지연 → 납기 빠른 순 → 납기 없음). task = 카드 key 면 그 업무만 전부.

    전체 보기에서는 한 건이 한 줄이다: 같은 번호(지시 · LOT · 의뢰)는 앞 단계 업무만, 「납기 D-3」은 같은 의뢰의
    다른 할 일이 없을 때만 남긴다. 열 수 없는 화면의 일은 넣지 않는다."""
    reqs = {r["id"]: r for r in conn.q(
        f"""select r.id, r.request_no, c.customer_name, i.item_name, r.due_date, {_SHIPPED} < r.qty as unshipped
              from production_request r join customer c on c.id = r.customer_id join item i on i.id = r.item_id""")}
    today, rows, seen = date.today(), [], set()
    for g in groups:
        for c in g["cards"]:
            if task and c["key"] != task:
                continue
            w = WORKS.get(c["key"])
            base = {"key": c["key"], "title": c["title"], "dept": g["dept"], "request_no": None, "due_date": None, "d_day": None}
            if w is None:                                   # 건별로 펼칠 수 없는 카드 — 건수 한 줄
                if isinstance(c["count"], int) and c["count"] > 0 and c["href"]:
                    rows.append({**base, "ref": f"{c['count']:,}건", "what": c["screen"].name, "who": None,
                                 "href": c["href"], "verb": "확인"})
                continue
            sid = w.screen_id or c["screen"].screen_id
            if not rbac.can(user, sid):
                continue
            verb = w.verb if rbac.can(user, sid, "W") or sid.startswith("TRK") else "보기"
            for r in conn.q(w.sql):
                if not task and r["ref"] in seen and c["key"] != "sl_due_d3":
                    continue
                seen.add(r["ref"])
                rq = reqs.get(r["request_id"]) or {}
                # 이미 다 출하한 의뢰의 납기는 급하지 않다 — 출하 지시는 자기 납기를 쓴다
                due = r["due_date"] or (rq.get("due_date") if rq.get("unshipped") else None)
                query = w.query.format(ref=quote(str(r["ref"]), safe=""), item_id=r["item_id"])
                rows.append({**base, "ref": r["ref"], "request_no": rq.get("request_no"),
                             "what": r["what"] or rq.get("item_name"), "who": r["who"] or rq.get("customer_name"),
                             "due_date": due, "d_day": (due - today).days if due else None, "verb": verb,
                             "href": nav.path_of(sid) + (f"?{query}" if query else "")})
    if not task:
        busy = {r["request_no"] for r in rows if r["key"] != "sl_due_d3"}
        rows = [r for r in rows if r["key"] != "sl_due_d3" or r["request_no"] not in busy]
    return sorted(rows, key=lambda r: (r["d_day"] is None, r["d_day"] or 0))


def pending_tasks(user: rbac.User) -> list[dict]:
    """부서 미처리 알림 중 현재 권한으로 열 수 있는 업무만 보여 준다."""
    screens = {sc.path: sc for sc in nav.SCREENS}
    tasks = []
    for row in notify.grouped(notify.unread(user)):
        link = urlsplit(row["link"] or "")
        if link.path == "/wo/preflight" and not link.scheme and not link.netloc and readiness.visible(user):
            tasks.append({**row, "screen_name":"작업 준비", "urgent":False})
            continue
        if link.path == product_plan.URL and not link.scheme and not link.netloc and product_plan.visible(user):
            tasks.append({**row, "screen_name":"제품기획", "urgent":True})
            continue
        sc = screens.get(link.path)
        if link.scheme or link.netloc or not sc or not rbac.can(user, sc.screen_id):
            continue
        tasks.append({**row, "screen_name": sc.name,
                      "urgent": row["event_key"] == "due_d3_unshipped"})
    # 납기 알림 우선, 나머지는 기존 최신순. 알림은 작업 완료를 단정하지 않는다.
    return sorted(tasks, key=lambda row: not row["urgent"])


def due_soon() -> list[dict]:
    """납기 임박(D-7 이내)·지연 — 취소 아닌 의뢰 중 출하 수량이 의뢰 수량에 못 미친 것."""
    return conn.q(f"""select r.request_no, c.customer_name, i.item_code, i.item_name, r.qty, r.due_date, r.status,
                             (r.due_date - current_date) as d_day, {_SHIPPED} as shipped_qty
                        from production_request r join customer c on c.id = r.customer_id join item i on i.id = r.item_id
                       where r.status <> '취소' and r.due_date <= current_date + 7 and {_SHIPPED} < r.qty
                       order by r.due_date, r.id limit 50""")


def _progress_status(row: dict) -> str:
    """홈 진행보드 상태 — 납기와 현재 단계만으로 판단한다(쓰기·추정 없음)."""
    if row.get("remaining", 0) <= 0:
        return "완료"
    if row.get("d_day") is not None and row["d_day"] < 0:
        return "지연"
    if row.get("d_day") is not None and row["d_day"] <= 7:
        return "주의"
    if not row.get("current"):
        return "대기"
    return "정상"


def _material_progress(rows: list[dict]) -> dict[int, dict]:
    """수주별 원자재 불출 상태. 발주 데이터가 없으므로 불출된 경우만 완료로 인정한다."""
    ids = [r["id"] for r in rows]
    if not ids:
        return {}
    issued = conn.q("""select w.request_id, sum(l.qty) as qty, max(h.issued_on) as issued_on
                         from material_issue_line l
                         join material_issue h on h.id = l.issue_id and h.canceled_at is null
                         join work_order w on w.id = l.work_order_id
                        where w.request_id = any(%s)
                        group by w.request_id""", (ids,))
    return {r["request_id"]: {"qty": r["qty"], "on": r["issued_on"]} for r in issued}


#: 진행보드 상태 — 화면의 필터 · 도넛 · 정렬이 이 순서를 쓴다
PROGRESS_STATUSES = ("지연", "주의", "정상", "대기", "완료")


def home_progress(limit: int = 10, *, customer_id: int | None = None, status: str | None = None) -> dict:
    """대시보드 수주 진행보드. 업무 테이블에는 쓰지 않고 현재 상태만 집계한다.
    customer_id 는 모집단을 줄이고, status 는 요약 · 흐름은 그대로 둔 채 수주 목록만 거른다(D-532)."""
    where, params = "r.status <> '취소'", {}
    if customer_id is not None:
        where, params = where + " and r.customer_id = %(cu)s", {"cu": customer_id}
    rows = trk.progress(where, params, order="r.request_date desc, r.id desc", limit=500)
    material = _material_progress(rows)
    for row in rows:
        mat = material.get(row["id"])
        mat_done = bool(mat and mat["qty"] and mat["qty"] > 0)
        row["material_qty"] = mat["qty"] if mat else None
        row["material_on"] = mat["on"] if mat else None
        row["material_state"] = "done" if mat_done else "pending"
        row["board_status"] = _progress_status(row)
        stages = [{"key": "request", "label": "수주", "state": "done", "qty": row["request_qty"], "on": row["request_on"]}]
        stages.append({"key": "material", "label": "자재", "state": row["material_state"], "qty": row["material_qty"], "on": row["material_on"]})
        for stage in row["stages"][1:]:
            state = "done" if stage["reached"] else "pending"
            stages.append({"key": stage["key"], "label": stage["label"], "state": state,
                           "qty": stage["qty"], "on": stage["on"]})
        if row.get("current") and row["remaining"] > 0:
            for stage in stages:
                if stage["label"] == row["current"]:
                    stage["state"] = "active"
        row["board_stages"] = stages

    priority = {"지연": 0, "주의": 1, "정상": 2, "대기": 3, "완료": 4}
    rows.sort(key=lambda r: (priority.get(r["board_status"], 9),
                             -(r["request_date"].toordinal() if r.get("request_date") else 0),
                             r["d_day"] if r["d_day"] is not None else 999999))
    counts = {key: sum(1 for r in rows if r["board_status"] == key) for key in ("정상", "주의", "지연")}
    counts["완료"] = sum(1 for r in rows if r["board_status"] == "완료")
    counts["대기"] = sum(1 for r in rows if r["board_status"] == "대기")
    counts["진행"] = len(rows) - counts["완료"]
    flow = []
    stage_defs = (("request", "수주", "RPT-010"), ("material", "자재 발주/입고", "MAT-010"),
                  ("production", "생산", "RPT-020"), ("inspection", "검사", "RPT-030"),
                  ("receipt", "제품 입고", "RPT-040"), ("shipment", "출하", "RPT-050"))
    for key, label, screen_id in stage_defs:
        if key == "material":
            n = sum(1 for r in rows if r["material_state"] == "done")
        else:
            n = sum(1 for r in rows if any(s["key"] == key and s["reached"] for s in r["stages"]))
        flow.append({"key": key, "label": label, "count": n,
                     "status": "정상" if n else "미수집",
                     "href": nav.path_of(screen_id) if nav.by_id(screen_id) else nav.path_of("TRK-010")})

    matched = [r for r in rows if r["board_status"] == status] if status else rows
    visible = matched[:max(1, limit)]
    for row in visible:
        row["href"] = f"{nav.path_of('TRK-010')}?request={row['request_no']}"
    # 실제 0 건은 0 으로 둔다(미수집이 아니다) — 도넛은 0 을 그리지 않고 범례에만 남긴다 · 합계 = 전체 수주
    series = [{"label": k, "value": counts[k]} for k in PROGRESS_STATUSES]
    return {"summary": {"total": len(rows), **counts, "asof": date.today(),
                         "data_status": "MES 실시간 조회", "sources": "수주·생산·검사·재고·출하"},
            "status_series": series, "status": status or "", "matched": len(matched),
            "flow": flow, "orders": visible, "truncated": len(matched) > len(visible)}


WORK_PAGE_SIZE = 10


def work_page(rows: list[dict], q: str, due: str, page: int) -> dict:
    """권한 및 업무별 중복 처리를 마친 목록에서 검색 → 납기 분류 → 페이지 순으로 좁힌다."""
    buckets = {"all": "전체", "late": "지연", "today": "오늘 납기", "soon": "1~3일 후",
               "later": "4일 이후", "none": "납기 없음"}
    if due not in buckets:
        raise bad("납기", "목록에서 납기 구간을 선택해 주세요.")
    q = q.strip()
    terms = q.casefold().split()
    counts = dict.fromkeys(buckets, 0)
    matches = []
    for row in rows:
        if terms:
            text = " ".join(str(row[k] or "") for k in ("what", "who", "ref", "request_no", "title", "dept")).casefold()
            if not all(term in text for term in terms):
                continue
        days = row["d_day"]
        key = ("none" if days is None else "late" if days < 0 else "today" if days == 0
               else "soon" if days <= 3 else "later")
        counts["all"] += 1
        counts[key] += 1
        if due in ("all", key):
            matches.append(row)
    pages = max(1, (len(matches) + WORK_PAGE_SIZE - 1) // WORK_PAGE_SIZE)
    page = min(max(page, 1), pages)
    start = (page - 1) * WORK_PAGE_SIZE
    return {"rows": matches[start:start + WORK_PAGE_SIZE], "total": len(matches), "counts": counts,
            "buckets": buckets, "page": page, "pages": pages, "q": q, "due": due, "start": start + 1}


@router.get(nav.path_of("HOME-010"), response_class=HTMLResponse)
def my_work(request: Request, task: str | None = None, q: str = "", due: str = "all", page: int = 1,
            user: rbac.User = rbac.require_screen("HOME-010")):
    """F-HOME-011 내 할 일 — 급한 순 할 일 목록(`?task=` 카드 key 로 한 업무만) · 부서별 대기 카드 · 납기 임박·지연 · 오늘 처리한 건(자기 로그인의 변경 로그)."""
    today = conn.q("""select changed_at, function_id, screen_id, target, detail from sys_change_log
                       where login_id = %s and changed_at >= current_date order by id desc limit 100""",
                   (user.login_id,))
    for t in today:
        t["screen_name"] = nav.by_id(t["screen_id"]).name if t["screen_id"] else "-"
    tasks = pending_tasks(user)
    groups = cards_for(user)
    picked = next((c for g in groups for c in g["cards"] if c["key"] == task), None) if task else None
    if task and picked is None:
        raise bad("업무", "내 부서의 업무가 아닙니다")
    work = work_list(user, groups, task or "")
    listing = work_page(work, q, due, page)
    assigned = conn.q("""select a.id,a.issue_id,a.action_text,a.due_date,a.status from management_action a
                         join management_issue i on i.id=a.issue_id
                         where a.owner_user_id=%s and a.owner_role=%s and a.status in ('대기','진행')
                           and i.status <> '해결' order by a.due_date,a.id limit 5""", (user.id,user.role_code)) if rbac.can(user,"MGT-030") else []
    stage_keys = [k for k in product_plan.STAGES if product_plan.allowed(user,k) and k!="ready"]
    plan_count = conn.q1("select count(*) n from product_plan where stage=any(%s)",(stage_keys,))["n"] if product_plan.visible(user) else None
    pending = sum(bool(c["issues"]) for c in readiness.checks().values()) if readiness.visible(user) else 0
    return templating.render(request, "home/index.html",
                             {"plan_count":plan_count,"preparation_count": pending, "groups": groups, "listing": listing, "picked": picked, "due": due_soon(), "today": today,
                              "tasks": tasks[:3], "task_count": len(tasks), "assigned": assigned,
                              "can_due": rbac.can(user, "TRK-020"), "can_trk": rbac.can(user, "TRK-010")},
                             screen_id="HOME-010")


# ── HOME-020 알림함 ─────────────────────────────────────────────────────
#: 알림함의 묶음 — 이 순서로 보인다(급한 것 먼저). (이벤트 키, 제목, 무엇을 하면 되는지)
INBOX_KINDS: tuple[tuple[str, str, str], ...] = (
    ("due_d3_unshipped", "납기 임박·지연", "어느 단계에서 멈췄는지 확인하세요"),
    ("erp_upload_error", "ERP 업로드 오류", "오류 행과 미매핑 거래처를 확인하세요"),
    ("shipment_ordered", "출하 지시", "출하를 확정하세요"),
    ("work_preparation", "작업 준비·PPM 변경", "준비 상태와 재검토 사유를 확인하세요"),
    ("request_created", "새 생산의뢰", "의뢰 내용을 확인하고 준비하세요"),
    ("order_issued", "새 생산지시", "자재 불출을 준비하세요"),
    ("material_received", "원자재 입고", "입고검사를 하세요"),
    ("product_received", "제품 입고", "제품검사를 하세요"),
    ("judged", "판정 완료", "판정 결과를 확인하세요"),
    ("shipment_confirmed", "출하 완료", "출하 내역을 확인하세요"),
)


def _ago(at: datetime) -> str:
    """알림이 온 때 — 오늘이면 시각, 일주일 안이면 며칠 전, 그 밖은 날짜."""
    at = at.astimezone()
    days = (date.today() - at.date()).days
    if days <= 0:
        return f"오늘 {at:%H:%M}"
    return "어제" if days == 1 else f"{days}일 전" if days <= 7 else f"{at:%Y-%m-%d}"


def inbox(user: rbac.User, rows: list[dict]) -> list[dict]:
    """미처리 알림(최신순)을 종류별로 나누고, 같은 건(link)은 가장 최근 한 줄로 묶는다 — 납기 알림은 날마다 다시 온다.
    열 수 없는 화면의 알림도 남긴다(처리는 할 수 있다) — 바로가기만 뺀다."""
    screens = {sc.path: sc for sc in nav.SCREENS}
    merged = notify.grouped(rows)
    for r in merged:
        link = urlsplit(r["link"] or "")
        sc = None if link.scheme or link.netloc else screens.get(link.path)
        if link.path == "/wo/preflight" and not link.scheme and not link.netloc and readiness.visible(user):
            r.update(ago=_ago(r["created_at"]), href=r["link"], screen_name="작업 준비")
            continue
        if link.path == product_plan.URL and not link.scheme and not link.netloc and product_plan.visible(user):
            r.update(ago=_ago(r["created_at"]),href=r["link"],screen_name="제품기획")
            continue
        ok = sc is not None and rbac.can(user, sc.screen_id)
        r.update(ago=_ago(r["created_at"]), href=r["link"] if ok else None, screen_name=sc.name if ok else None)
    known = {k for k, _, _ in INBOX_KINDS}
    kinds = INBOX_KINDS + tuple((k, EVENT_NAMES.get(k, k), "") for k in dict.fromkeys(m["event_key"] for m in merged)
                                if k not in known)
    out = [{"key": k, "title": title, "hint": hint, "rows": [m for m in merged if m["event_key"] == k]}
           for k, title, hint in kinds]
    for g in out:
        if g["key"] == "due_d3_unshipped" and g["rows"]:          # 늦은 것부터 — 납기는 문장이 아니라 의뢰에서 읽는다
            no = {m["id"]: parse_qs(urlsplit(m["link"] or "").query).get("request", [""])[0] for m in g["rows"]}
            due = {r["request_no"]: r["due_date"] for r in conn.q(
                "select request_no, due_date from production_request where request_no = any(%s)", (list(no.values()),))}
            g["rows"].sort(key=lambda m: due.get(no[m["id"]], date.max))
    return [g for g in out if g["rows"]]


@router.get(nav.path_of("HOME-020"), response_class=HTMLResponse)
def notifications(request: Request, user: rbac.User = rbac.require_screen("HOME-020")):
    """F-HOME-021 — 내 부서의 알림(안 읽음 = notify.unread 를 종류별 · 건별로 묶음 · 처리됨 = 최근 50)."""
    unread = notify.unread(user)
    kinds = inbox(user, unread)
    done = conn.q("""select id, event_key, link, message, created_at, handled_at, handled_by from notification
                      where to_role = %s and handled_at is not null order by handled_at desc, id desc limit 50""",
                  (user.role_code,))
    return templating.render(request, "home/notifications.html",
                             {"kinds": kinds, "total": sum(len(g["rows"]) for g in kinds), "raw_total": len(unread), "done": done,
                              "receives": any(user.role_code in roles for roles in notify.EVENTS.values())},
                             screen_id="HOME-020")


@router.post("/home/notifications/{id}/handle")
def notification_handle(request: Request, id: str, upto: str = Form(""),
                        user: rbac.User = rbac.require_fn("F-HOME-022")):
    """F-HOME-022 — 자기 부서 알림 1행을 처리한다(notify.handle). 다른 부서 · 없는 ID 404 · 이미 처리 200.
    `upto=same` 이면 같은 건(종류 · link)의 **그보다 앞서 온** 알림도 함께 닫는다 — 화면에서 한 줄로 묶인 것 · 뒤에 온 것은 남긴다."""
    nid = pk(id)
    with conn.tx() as cur:
        try:
            notify.handle(cur, nid, user)
        except LookupError:
            raise http.not_found("이 부서의 알림이 아닙니다") from None
        n = 1 + (notify.handle_earlier(cur, nid, user) if upto == "same" else 0)
    msg = "알림을 처리했습니다" + (f" — 같은 알림 {n}개" if n > 1 else "")
    resp = http.saved(request, msg, back=nav.path_of("HOME-020"), data={"id": nid, "handled": n})
    audit.log_change(request, user, "F-HOME-022", f"notification:{nid}", "알림 처리" + (f" (같은 건 {n}개)" if n > 1 else ""))
    return resp


# ── HOME-030 알림 설정 ──────────────────────────────────────────────────
#: 이벤트 키 → 화면에 보일 이름 (D-511 표의 정본 문장)
EVENT_NAMES: dict[str, str] = {
    "plan_sales":"제품기획 · 영업팀", "plan_design":"제품기획 · 디자인·개발실", "plan_production":"제품기획 · 생산팀",
    "work_preparation": "작업 준비·PPM 변경 → 생산부·디자인개발실",
    "request_created": "의뢰 등록 → 생산부·디자인실",
    "order_issued": "지시 발행 → 생산부(불출 준비)",
    "material_received": "원자재 입고 → 생산부(입고검사)",
    "product_received": "제품 입고 → 생산부(제품검사)",
    "judged": "판정 완료 → 출하실·영업부",
    "shipment_ordered": "출하 지시 → 출하실",
    "shipment_confirmed": "출하 확정 → 영업부·회계부",
    "erp_upload_error": "ERP 업로드 오류·미매핑 → 회계부",
    "due_d3_unshipped": "납기 D-3 미출하 → 영업부·생산부",
}


def _settings(user: rbac.User) -> list[dict]:
    """자기 부서가 수신하는 이벤트만 — 다른 부서 이벤트 구독은 범위 밖(D-511 · Ruling 24). 부서 기본 알림은 끌 수 없다."""
    return [{"key": key, "name": EVENT_NAMES.get(key, key)} for key, roles in notify.EVENTS.items()
            if user.role_code in roles]


def _mine(user: rbac.User) -> set[str]:
    return {key for key, roles in notify.EVENTS.items() if user.role_code in roles}


@router.get(nav.path_of("HOME-030"), response_class=HTMLResponse)
def notification_settings(request: Request, user: rbac.User = rbac.require_screen("HOME-030")):
    """F-HOME-032 — 부서 기본 알림과 개인 추가 알림을 나눠 보인다 · 메일·메신저 칸은 미확정 (D-518)."""
    return templating.render(request, "home/notification_settings.html",
                             {"events": _settings(user), "mail_undecided": screen.undecided("D-518")},
                             screen_id="HOME-030")


@router.post("/home/notification-settings")
def notification_settings_save(request: Request, events: list[str] = Form([]), enabled: list[str] = Form([]),
                               mail: str | None = Form(None), messenger: str | None = Form(None),
                               user: rbac.User = rbac.require_fn("F-HOME-031")):
    """F-HOME-031 — 자기 부서가 수신하는 이벤트만 다룬다(Ruling 24 · D-511). 부서 기본 알림을 끄려 하면 422 ·
    다른 부서 이벤트는 저장하지 않고 422 · 메일·메신저는 저장하지 않는다(501 D-518).

    폼: `events` = 화면에 보인 이벤트 키 전부(hidden) · `enabled` = 켜진 이벤트 키."""
    if mail or messenger:
        raise http.undecided("D-518", "알림 메일·메신저 연동")
    if not events:
        raise bad("받을 알림 종류", "필수 항목입니다", "필수 항목을 입력해 주세요 — 받을 알림 종류")
    keys = set(events) | set(enabled)
    unknown = sorted(keys - set(notify.EVENTS))
    if unknown:
        raise bad("받을 알림 종류", f"없는 알림 종류입니다: {', '.join(unknown)}")
    mine = _mine(user)
    foreign = sorted(keys - mine)
    if foreign:
        raise bad("받을 알림 종류",
                  f"다른 부서로 가는 알림은 구독할 수 없습니다 — 범위 밖 (D-511): {', '.join(EVENT_NAMES[k] for k in foreign)}",
                  "다른 부서로 가는 알림은 구독할 수 없습니다 — 범위 밖 (D-511)")
    on = set(enabled)
    defaults_off = [k for k in dict.fromkeys(events) if k not in on]
    if defaults_off:
        raise bad("받을 알림 종류", f"부서 기본 알림은 끌 수 없습니다: {', '.join(EVENT_NAMES[k] for k in defaults_off)}",
                  "부서 기본 알림은 끌 수 없습니다")
    with conn.tx() as cur:
        # 범위 밖이 된 행(다른 부서 이벤트 구독)이 남아 있으면 지운다 — 이 화면이 보이는 것만 저장 상태로 둔다
        cur.execute("delete from notification_setting where user_id = %s and not (event_key = any(%s))",
                    (user.id, sorted(mine)))
        removed = cur.rowcount
    resp = http.saved(request, "알림 설정을 저장했습니다 — 부서 기본 알림은 전부 켜져 있습니다", back=nav.path_of("HOME-030"),
                      data={"department_on": sorted(k for k in events if k in mine), "removed_out_of_scope": removed})
    audit.log_change(request, user, "F-HOME-031", f"notification_setting:{user.login_id}",
                     f"부서 기본 알림 {len(set(events))}종 확인 · 범위 밖 행 {removed} 삭제")
    return resp
