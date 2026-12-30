"""WO 작업지시 — 생산의뢰서(WO-010) · 생산지시서(WO-020) · 생산순서관리(WO-030) · 공정상태(WO-040). 담당 개발1.

의뢰가 IA 전체의 「수주」이고 의뢰번호가 지시 → 일보 → 제품 입고 → 출하의 연결 키다.
번호는 `numbering.next` 만(형식 D-509), 알림은 같은 트랜잭션에서 `notify.emit`(D-511). 상태값 · 대기 조건 공표는 progress-dev1 §1.
"""

from __future__ import annotations

from itertools import chain
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from ...db import conn
from .. import readiness, nav, notify, numbering, rbac, templating
from ..util import audit, barcode, http, screen
from ..util.forms import bad, choice, day, integer, like, pk, qty, ref_id, s
from ..lookups import edit_row, exists_or_404, item_choice, item_ref
from .std import data_uri

router = APIRouter()

REQUEST_STATUSES = ("확인대기", "확정", "지시완료", "취소")
REQUEST_EDITABLE = ("확인대기", "확정", "취소")          # 지시완료는 지시서 작성이 바꾼다
ORDER_STATUSES = ("발행", "진행", "완료", "취소")
ORDER_ACTIVE = ("발행", "진행")
REQUEST_ORDERABLE = ("확인대기", "확정", "지시완료")


def request_link(request_no: str) -> str:
    """`request_created` 알림의 link — 수신 PR · DS 가 둘 다 볼 수 있는 의뢰 화면(WO-010) (progress-dev1 §1.3)."""
    return f"{nav.path_of('WO-010')}?q={request_no}"


def order_link(work_order_no: str) -> str:
    """`order_issued` 알림의 link — 불출(MAT-020)."""
    return f"{nav.path_of('MAT-020')}?wo={work_order_no}"


def number_preview(kind: str) -> str:
    """등록 화면의 다음 번호 미리보기. 형식 행이 없으면 `미확정 (D-509)`."""
    if numbering.rule(kind) is None:
        return screen.undecided("D-509")
    return f"{numbering.peek(kind)} (형식 예시 · D-509)"


def equipment_codes() -> list[dict]:
    return conn.q("select code, code_name from sys_common_code where group_code = '설비' and use_yn = 'Y' "
                  "order by sort_no, code")


def _customer(cur, cid: int, *, allow_inactive_id: int | None = None) -> dict:
    cur.execute("select id, customer_code, use_yn from customer where id = %s", (cid,))
    row = cur.fetchone()
    if row is None:
        raise bad("거래처", "없는 거래처입니다")
    if row["use_yn"] != "Y" and row["id"] != allow_inactive_id:
        raise bad("거래처", f"사용 중지 거래처는 고를 수 없습니다 ({row['customer_code']})")
    return row


def _equipment(cur, code: str | None, *, allow: str | None = None) -> str | None:
    if code is None:
        return None
    cur.execute("select use_yn from sys_common_code where group_code = '설비' and code = %s", (code,))
    row = cur.fetchone()
    if row is None:
        raise bad("설비", f"공통코드(설비)에 없는 코드입니다 ({code})")
    if row["use_yn"] != "Y" and code != allow:
        raise bad("설비", f"사용 중지 설비입니다 ({code})")
    return code


# ── WO-010 생산의뢰서 ───────────────────────────────────────────────────
#: 거래처 칸에 보이는 글자 — 이름 (코드). 코드가 곧 이름이면 이름만
_CUSTOMER_LABEL = "case when c.customer_code = c.customer_name then c.customer_name else c.customer_name || ' (' || c.customer_code || ')' end"
#: 의뢰 목록의 모집단 — 조회 조건(상태 · 납기 빠른 필터 제외)까지
_REQUEST_BASE = """with base as (
    select r.id, r.request_no, r.request_date, r.customer_id, c.customer_code, c.customer_name, r.item_id, i.item_code, i.item_name,
           i.use_yn as item_use, r.qty, r.due_date, r.status, r.note, (r.due_date - current_date) as d_day,
           o.order_count, o.ordered_qty,
           coalesce((select sum(v.shipped_qty) from v_work_order_status v where v.request_id = r.id), 0) as shipped_qty
      from production_request r
      cross join lateral (
          select count(*) as order_count, coalesce(sum(w.qty), 0) as ordered_qty
            from work_order w where w.request_id = r.id and w.status <> '취소'
      ) o
      join customer c on c.id = r.customer_id
      join item i on i.id = r.item_id
     where (%(q)s::text is null or r.request_no ilike %(q)s or c.customer_name ilike %(q)s or c.customer_code ilike %(q)s
            or i.item_code ilike %(q)s or i.item_name ilike %(q)s or r.note ilike %(q)s)
       and (%(cu)s::bigint is null or r.customer_id = %(cu)s)
       and (%(df)s::date is null or r.due_date >= %(df)s)
       and (%(dt)s::date is null or r.due_date <= %(dt)s)
), marked as (
    select b.*, (b.status <> '취소' and b.shipped_qty < b.qty and b.d_day < 0) as is_late,
           (b.status <> '취소' and b.shipped_qty < b.qty and b.d_day between 0 and 7) as is_week
      from base b)"""
#: 등록할 제품 찾기 — 한 번에 보이는 수
REQUEST_PICK = 30


def _customer_in(cur, customer_id: str | None, customer_text: str | None) -> int:
    """폼의 거래처 — 고른 id 또는 화면에서 고른 글자(이름 · 코드 · 「이름 (코드)」). 하나로 정해지지 않으면 422."""
    text = s(customer_text, "거래처")
    if ref_id(customer_id, "거래처", required=False) is not None or text is None:
        return ref_id(customer_id, "거래처")
    cur.execute(f"select c.id from customer c where {_CUSTOMER_LABEL} = %(t)s or c.customer_code = %(t)s", {"t": text})
    hits = cur.fetchall()
    if not hits:
        cur.execute("select id from customer where customer_name = %s and use_yn = 'Y'", (text,))
        hits = cur.fetchall()
    if len(hits) != 1:
        raise bad("거래처", "같은 이름이 여럿입니다 — 목록에서 골라 주세요" if hits else "없는 거래처입니다 — 목록에서 골라 주세요")
    return hits[0]["id"]


def _request_form(edit: str | None, pq: str | None) -> dict:
    """의뢰 폼의 상태 — `edit=new` 제품 찾기 · `new:<제품 id>` 등록 · `copy:<의뢰 id>` 같은 내용으로 등록 · `<의뢰 id>` 수정."""
    out: dict = {"edit": None, "new": None, "picking": False, "found": [], "found_total": 0}
    head = f"""select r.*, i.item_code, i.item_name, i.use_yn as item_use, {_CUSTOMER_LABEL} as customer_text, c.use_yn as customer_use
                 from production_request r join item i on i.id = r.item_id join customer c on c.id = r.customer_id"""
    if edit == "new":
        out["picking"] = True
        pick = "from item i where i.item_type = '제품' and i.use_yn = 'Y'"
        last = "(select max(r.request_date) from production_request r where r.item_id = i.id) as last_on"
        if like(pq):
            pick += " and (i.item_code ilike %(q)s or i.item_name ilike %(q)s)"
            out["found_total"] = conn.q1(f"select count(*) as n {pick}", {"q": like(pq)})["n"]
        else:                             # 아직 찾지 않았으면 최근에 의뢰한 제품
            pick += " and exists (select 1 from production_request r where r.item_id = i.id)"
        out["found"] = conn.q(f"select i.id, i.item_code, i.item_name, i.spec, {last} {pick} order by last_on desc nulls last, i.item_code "
                              f"limit {REQUEST_PICK}", {"q": like(pq)})
    elif edit and edit.startswith(("new:", "copy:")):
        kind, _, key = edit.partition(":")
        src = conn.q1(head + " where r.id = %s", (pk(key),)) if kind == "copy" else None
        if kind == "copy" and src is None:
            raise http.not_found()
        item_id = src["item_id"] if src else pk(key)
        it = conn.q1("select id, item_code, item_name from item where id = %s and item_type = '제품' and use_yn = 'Y'", (item_id,))
        if it is None:
            raise http.not_found()
        last = src or conn.q1(head + " where r.item_id = %s and r.status <> '취소' order by r.request_date desc, r.id desc limit 1", (item_id,))
        out["new"] = {**it, "last": last, "qty": src["qty"] if src else None, "note": src["note"] if src and src["created_by"] != "fine_mes" else None,
                      "customer_text": last["customer_text"] if last and last["customer_use"] == "Y" else ""}
    elif edit:
        out["edit"] = conn.q1(head + " where r.id = %s", (pk(edit),))
        if out["edit"] is None:
            raise http.not_found()
        out["edit"]["order_count"] = conn.q1("select count(*) as n from work_order where request_id = %s and status <> '취소'",
                                             (out["edit"]["id"],))["n"]
    return out


@router.get(nav.path_of("WO-010"), response_class=HTMLResponse)
def requests(request: Request, q: str | None = None, customer: str | None = None, status: str | None = None,
             due_from: str | None = None, due_to: str | None = None, due: str | None = None, edit: str | None = None,
             pq: str | None = None, user: rbac.User = rbac.require_screen("WO-010")):
    """F-WO-013 — 의뢰 목록 · 의뢰번호·거래처·납기로 검색. `due=late` 납기 지남 · `due=week` 7일 안. 확인할 의뢰가 먼저, 그다음 납기 순."""
    params = {"q": like(q), "cu": ref_id(customer, "거래처", required=False),
              "st": choice(status, "상태", REQUEST_STATUSES, required=False),
              "df": day(due_from, "납기 시작", required=False), "dt": day(due_to, "납기 끝", required=False),
              "due": choice(due, "납기", ("late", "week"), required=False)}
    rows = conn.q(f"""{_REQUEST_BASE} select * from marked
                       where (%(st)s::text is null or status = %(st)s)
                         and (%(due)s::text is null or case %(due)s when 'late' then is_late else is_week end)
                       order by array_position(array['확인대기', '확정', '지시완료', '취소'], status), due_date, id desc limit 1000""", params)
    counts = conn.q1(f"""{_REQUEST_BASE} select count(*) as total, count(*) filter (where is_late) as late,
                                count(*) filter (where is_week) as week,
                                count(*) filter (where status = '확인대기') as "확인대기", count(*) filter (where status = '확정') as "확정",
                                count(*) filter (where status = '지시완료') as "지시완료", count(*) filter (where status = '취소') as "취소"
                           from marked""", params)
    form_ctx = _request_form(edit, pq)
    customers = conn.q(f"select {_CUSTOMER_LABEL} as label from customer c where c.use_yn = 'Y' order by c.customer_name") \
        if form_ctx["edit"] or form_ctx["new"] else []
    return templating.render(request, "wo/requests.html",
                             {"rows": rows, "counts": counts, "customers": customers, **form_ctx,
                              "picked_customer": conn.q1("select customer_name from customer where id = %s", (params["cu"],)) if params["cu"] else None,
                              "statuses": REQUEST_STATUSES, "editable_statuses": REQUEST_EDITABLE,
                              "next_no": number_preview(numbering.REQ), "can_order": rbac.can(user, "WO-020", "W"),
                              "can_track": rbac.can(user, "TRK-010"), "can_ship": rbac.can(user, "SHP-010", "W"),
                              "can_design": rbac.can(user, "STD-040", "W"), "pq": pq or "",
                              "form": {"q": q or "", "customer": customer or "", "status": status or "", "due": due or "",
                                       "due_from": due_from or "", "due_to": due_to or ""}},
                             screen_id="WO-010")


@router.post("/wo/requests")
def request_create(request: Request, customer_id: str | None = Form(None), customer_text: str | None = Form(None), item_id: str | None = Form(None), item_code: str | None = Form(None),
                   qty_: str | None = Form(None, alias="qty"), due_date: str | None = Form(None),
                   request_date: str | None = Form(None), note: str | None = Form(None),
                   user: rbac.User = rbac.require_fn("F-WO-011")):
    if s(customer_text, "거래처") is None:
        ref_id(customer_id, "거래처")
    if s(item_code, "제품 코드") is None:
        ref_id(item_id, "제품")
    q_ = qty(qty_, "수량")
    due = day(due_date, "납기")
    rdate = day(request_date, "의뢰일", required=False)
    with conn.tx() as cur:
        cid, iid = _customer_in(cur, customer_id, customer_text), item_ref(cur, item_id, item_code)
        cu = _customer(cur, cid)
        it = item_choice(cur, iid, "제품")
        no = numbering.next(numbering.REQ, cur)
        cur.execute("""insert into production_request (request_no, request_date, customer_id, item_id, qty, due_date, note,
                                                       created_by)
                       values (%s, coalesce(%s, current_date), %s, %s, %s, %s, %s, %s) returning id""",
                    (no, rdate, cid, iid, q_, due, s(note, "비고"), user.login_id))
        new_id = cur.fetchone()["id"]
        notify.emit(cur, "request_created", link=request_link(no), dedupe_key=f"request_created:{no}",
                    text=f"생산의뢰 등록 {no} · {cu['customer_code']} · {it['item_code']} · 납기 {due}")
    resp = http.saved(request, f"생산의뢰를 등록했습니다 ({no})", back=nav.path_of("WO-010"),
                      data={"id": new_id, "request_no": no})
    audit.log_change(request, user, "F-WO-011", f"production_request:{no}", "생산의뢰 등록")
    return resp


@router.post("/wo/requests/{id}")
def request_update(request: Request, id: str, request_no: str | None = Form(None), customer_id: str | None = Form(None), customer_text: str | None = Form(None),
                   item_id: str | None = Form(None), item_code: str | None = Form(None), qty_: str | None = Form(None, alias="qty"),
                   due_date: str | None = Form(None), note: str | None = Form(None), status: str | None = Form(None),
                   user: rbac.User = rbac.require_fn("F-WO-012")):
    rid = pk(id)
    if s(customer_text, "거래처") is None:
        ref_id(customer_id, "거래처")
    if s(item_code, "제품 코드") is None:
        ref_id(item_id, "제품")
    q_ = qty(qty_, "수량")
    due = day(due_date, "납기")
    st = choice(status, "상태", REQUEST_STATUSES)
    with conn.tx() as cur:
        row = exists_or_404(cur, "production_request", rid, "id, request_no, customer_id, item_id, status")
        if s(request_no, "의뢰번호") is not None and s(request_no, "의뢰번호") != row["request_no"]:
            raise bad("의뢰번호", "의뢰번호는 바꾸지 않습니다", "의뢰번호는 바꿀 수 없습니다")
        cid, iid = _customer_in(cur, customer_id, customer_text), item_ref(cur, item_id, item_code)
        cur.execute("select count(*) as n from work_order where request_id = %s and status <> '취소'", (rid,))
        active = cur.fetchone()["n"]
        if st == "지시완료" and row["status"] != "지시완료":
            raise bad("상태", "지시완료는 생산지시서를 작성하면 바뀝니다")
        if active and st != "지시완료":
            raise bad("상태", f"취소되지 않은 지시 {active}건이 있는 의뢰는 {st}(으)로 바꿀 수 없습니다")
        if active and (cid != row["customer_id"] or iid != row["item_id"]):
            raise bad("제품", "지시가 있는 의뢰의 거래처·제품은 바꿀 수 없습니다")
        _customer(cur, cid, allow_inactive_id=row["customer_id"])
        item_choice(cur, iid, "제품", allow_inactive_id=row["item_id"])
        cur.execute("""update production_request set customer_id = %s, item_id = %s, qty = %s, due_date = %s, note = %s,
                              status = %s, updated_at = now(), updated_by = %s where id = %s""",
                    (cid, iid, q_, due, s(note, "비고"), st, user.login_id, rid))
    resp = http.saved(request, f"생산의뢰를 수정했습니다 ({row['request_no']})", back=nav.path_of("WO-010"),
                      data={"id": rid, "status": st})
    audit.log_change(request, user, "F-WO-012", f"production_request:{row['request_no']}",
                     f"생산의뢰 수정 · 상태 {row['status']} → {st}")
    return resp


# ── WO-020 생산지시서 ───────────────────────────────────────────────────
def _load_for_item(item_id: int | None, keep_spec: int | None = None, keep_art: int | None = None) -> tuple[list[dict], list[dict]]:
    """그 제품의 사용 중 사양(STD-010) · 시안(STD-040). 사용 중지는 그 지시서에 이미 붙은 것(keep)만 — 수정 저장 때 빠지지 않게."""
    if item_id is None:
        return [], []
    specs = conn.q("""select id, revision, title, use_yn from spec_sheet where item_id = %s and (use_yn = 'Y' or id = %s)
                       order by revision desc""", (item_id, keep_spec))
    arts = conn.q("""select id, version, title, use_yn from artwork where item_id = %s and (use_yn = 'Y' or id = %s)
                      order by version desc""", (item_id, keep_art))
    return specs, arts


#: 지시 목록의 모집단 — 조회 조건(상태 · 빠른 필터 제외)까지
_ORDER_BASE = """with base as (
    select w.id, w.work_order_no, r.request_no, c.customer_name, i.item_code, i.item_name, w.qty, w.equipment_code, w.spec_sheet_id,
           w.artwork_id, w.planned_on, w.status, w.note, r.due_date, (r.due_date - current_date) as d_day,
           sp.revision as spec_revision, a.version as artwork_version, v.daily_good_qty, v.receipt_qty,
           (exists (select 1 from production_daily d where d.work_order_id = w.id)
            or exists (select 1 from product_receipt pr where pr.work_order_id = w.id and pr.canceled_at is null)
            or exists (select 1 from material_issue_line l join material_issue m on m.id = l.issue_id
                        where l.work_order_id = w.id and m.canceled_at is null)) as has_work
      from work_order w
      join production_request r on r.id = w.request_id
      join customer c on c.id = r.customer_id
      join item i on i.id = w.item_id
      join v_work_order_status v on v.work_order_id = w.id
      left join spec_sheet sp on sp.id = w.spec_sheet_id
      left join artwork a on a.id = w.artwork_id
     where (%(q)s::text is null or w.work_order_no ilike %(q)s or r.request_no ilike %(q)s or c.customer_name ilike %(q)s
            or i.item_code ilike %(q)s or i.item_name ilike %(q)s or w.note ilike %(q)s)
       and (%(eq)s::text is null or w.equipment_code = %(eq)s)
), marked as (
    select b.*, (b.status in ('발행', '진행') and b.d_day < 0) as is_late,
           (b.status in ('발행', '진행') and b.d_day between 0 and 7) as is_week,
           (b.status in ('발행', '진행') and b.planned_on is null) as is_noplan
      from base b)"""
#: 지시할 의뢰 — 이미 낸 지시(취소 제외)의 수 · 수량까지
_ORDER_REQUEST = """select r.id, r.request_no, r.qty, r.due_date, (r.due_date - current_date) as d_day, r.status, r.note, r.item_id,
           i.item_code, i.item_name, c.customer_name, coalesce(o.n, 0) as order_count, coalesce(o.qty, 0) as ordered_qty
      from production_request r join item i on i.id = r.item_id join customer c on c.id = r.customer_id
      left join (select request_id, count(*) as n, sum(qty) as qty from work_order where status <> '취소' group by request_id) o
             on o.request_id = r.id"""
ORDER_PICK = 50


@router.get(nav.path_of("WO-020"), response_class=HTMLResponse)
def orders(request: Request, request_no: str | None = None, q: str | None = None, status: str | None = None,
           equipment: str | None = None, due: str | None = None, edit: str | None = None, pq: str | None = None, confirmed: bool = False,
           user: rbac.User = rbac.require_screen("WO-020")):
    """F-WO-023 — 지시 목록. `?request_no=` 로 그 의뢰의 지시서 작성 폼을 연다(사양·시안 불러오기).
    `edit=new` 지시할 의뢰 고르기 · `edit=<id>` 수정 · `due=late|week|noplan` 납기 지남 · 7일 안 · 예정일 없음."""
    params = {"q": like(q), "eq": s(equipment, "설비"), "st": choice(status, "상태", ORDER_STATUSES, required=False),
              "due": choice(due, "납기", ("late", "week", "noplan"), required=False)}
    rows = conn.q(f"""{_ORDER_BASE} select * from marked
                       where (%(st)s::text is null or status = %(st)s)
                         and (%(due)s::text is null or case %(due)s when 'late' then is_late when 'week' then is_week else is_noplan end)
                       order by array_position(array['진행', '발행', '완료', '취소'], status), due_date, id desc limit 1000""", params)
    counts = conn.q1(f"""{_ORDER_BASE} select count(*) as total, count(*) filter (where is_late) as late,
                                count(*) filter (where is_week) as week, count(*) filter (where is_noplan) as noplan,
                                count(*) filter (where status = '발행') as "발행", count(*) filter (where status = '진행') as "진행",
                                count(*) filter (where status = '완료') as "완료", count(*) filter (where status = '취소') as "취소"
                           from marked""", params)
    waiting = conn.q1("select count(*) as n from production_request where status in ('확인대기', '확정')")["n"]
    picked, found = None, []
    picking = edit == "new"
    ed = None if picking else edit_row("work_order", edit)
    if s(request_no, "의뢰번호") and ed is None:
        picked = conn.q1(_ORDER_REQUEST + " where r.request_no = %s", (s(request_no, "의뢰번호"),))
        if picked is None:
            raise bad("의뢰번호", s(request_no, "의뢰번호"), "없는 의뢰번호입니다")
        picked["orderable"] = picked["status"] in REQUEST_ORDERABLE
        picked["left_qty"] = max(picked["qty"] - picked["ordered_qty"], 0)
        last = conn.q1("""select w.equipment_code from work_order w join sys_common_code e on e.group_code = '설비'
                             and e.code = w.equipment_code and e.use_yn = 'Y'
                           where w.item_id = %s and w.status <> '취소' order by w.id desc limit 1""", (picked["item_id"],))
        picked["last_equipment"] = last["equipment_code"] if last else ""
        picking = False
    elif picking:            # 찾지 않았으면 지시를 기다리는 의뢰만, 찾으면 이미 지시한 의뢰(추가 지시)까지
        found = conn.q(_ORDER_REQUEST + """ where r.status = any(%(sts)s)
                           and (%(q)s::text is null or r.request_no ilike %(q)s or c.customer_name ilike %(q)s
                                or i.item_code ilike %(q)s or i.item_name ilike %(q)s)
                         order by array_position(array['확정', '확인대기', '지시완료'], r.status), r.due_date, r.id limit %(lim)s""",
                       {"q": like(pq), "sts": ["확정"] if confirmed else (list(REQUEST_ORDERABLE) if like(pq) else ["확정", "확인대기"]), "lim": ORDER_PICK})
    info = conn.q1("""select r.request_no, r.due_date, r.qty as request_qty, i.item_code, i.item_name, c.customer_name
                        from production_request r join customer c on c.id = r.customer_id, item i
                       where r.id = %s and i.id = %s""", (ed["request_id"], ed["item_id"])) if ed else None
    specs, arts = _load_for_item(ed["item_id"], ed["spec_sheet_id"], ed["artwork_id"]) if ed \
        else _load_for_item(picked["item_id"] if picked else None)
    return templating.render(request, "wo/orders.html",
                             {"rows": rows, "counts": counts, "waiting": waiting, "edit": ed, "info": info, "picked": picked,
                              "confirmed": confirmed, "picking": picking, "found": found, "pick_limit": ORDER_PICK, "pq": pq or "",
                              "specs": specs, "artworks": arts, "equipment": equipment_codes(),
                              "statuses": ORDER_STATUSES, "next_no": number_preview(numbering.WO),
                              "form": {"q": q or "", "status": status or "", "equipment": equipment or "", "due": due or ""}},
                             screen_id="WO-020")


def _spec_art(cur, item_id: int, spec_id: int | None, art_id: int | None, *, keep_spec=None, keep_art=None) -> None:
    if spec_id is not None:
        cur.execute("select item_id, use_yn from spec_sheet where id = %s", (spec_id,))
        r = cur.fetchone()
        if r is None or r["item_id"] != item_id:
            raise bad("제조사양기준서", "그 제품의 사양이 아닙니다")
        if r["use_yn"] != "Y" and spec_id != keep_spec:
            raise bad("제조사양기준서", "사용 중지 사양은 불러오지 않습니다")
    if art_id is not None:
        cur.execute("select item_id, use_yn from artwork where id = %s", (art_id,))
        r = cur.fetchone()
        if r is None or r["item_id"] != item_id:
            raise bad("시안", "그 제품의 시안이 아닙니다")
        if r["use_yn"] != "Y" and art_id != keep_art:
            raise bad("시안", "사용 중지 시안은 불러오지 않습니다")


@router.post("/wo/orders")
def order_create(request: Request, request_id: str | None = Form(None), request_no: str | None = Form(None),
                 spec_sheet_id: str | None = Form(None), artwork_id: str | None = Form(None),
                 qty_: str | None = Form(None, alias="qty"), equipment_code: str | None = Form(None),
                 planned_on: str | None = Form(None), note: str | None = Form(None),
                 user: rbac.User = rbac.require_fn("F-WO-021")):
    if s(request_id, "생산의뢰") is None and s(request_no, "의뢰번호") is None:
        raise bad("생산의뢰", "필수 항목입니다", "필수 항목을 입력해 주세요 — 생산의뢰")
    spec = ref_id(spec_sheet_id, "제조사양기준서", required=False)
    art = ref_id(artwork_id, "시안", required=False)
    q_ = qty(qty_, "지시 수량")
    planned = day(planned_on, "생산 예정일", required=False)
    with conn.tx() as cur:
        if s(request_id, "생산의뢰") is not None:
            cur.execute("select id, request_no, item_id, status from production_request where id = %s for update",
                        (ref_id(request_id, "생산의뢰"),))
        else:
            cur.execute("select id, request_no, item_id, status from production_request where request_no = %s for update",
                        (s(request_no, "의뢰번호"),))
        rq = cur.fetchone()
        if rq is None:
            raise http.not_found("없는 생산의뢰입니다")
        if rq["status"] not in REQUEST_ORDERABLE:
            raise bad("생산의뢰", f"{rq['status']} 의뢰로는 지시서를 만들 수 없습니다 ({rq['request_no']})")
        _spec_art(cur, rq["item_id"], spec, art)
        eq = _equipment(cur, s(equipment_code, "설비"))
        raise bad("제품기획", "영업팀이 제품기획 06 단계에서만 생산지시를 등록할 수 있습니다.")


def issue_planned(cur, user, rq, spec, art, q_, eq, planned, note):
    no = numbering.next(numbering.WO, cur)
    cur.execute("""insert into work_order (work_order_no, request_id, item_id, spec_sheet_id, artwork_id, qty,
                                           equipment_code, planned_on, note, created_by)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                (no, rq["id"], rq["item_id"], spec, art, q_, eq, planned, s(note, "비고"), user.login_id))
    new_id = cur.fetchone()["id"]
    cur.execute("""update production_request set status = '지시완료', updated_at = now(), updated_by = %s
                    where id = %s and status in ('확인대기', '확정')""", (user.login_id, rq["id"]))
    readiness.alert(cur, new_id, no, "새 작업 · 판·칼·원단·공정검수·PPM 확인")
    notify.emit(cur, "order_issued", link=order_link(no), dedupe_key=f"order_issued:{no}",
                text=f"생산지시 발행 {no} · 의뢰 {rq['request_no']} — 불출 준비")
    notify.resolve_by_link(cur, request_link(rq["request_no"]), user)
    return new_id, no


@router.post("/wo/orders/{id}")
def order_update(request: Request, id: str, work_order_no: str | None = Form(None), request_no: str | None = Form(None),
                 spec_sheet_id: str | None = Form(None), artwork_id: str | None = Form(None),
                 qty_: str | None = Form(None, alias="qty"), equipment_code: str | None = Form(None),
                 planned_on: str | None = Form(None), note: str | None = Form(None), status: str | None = Form(None),
                 user: rbac.User = rbac.require_fn("F-WO-022")):
    wid = pk(id)
    spec = ref_id(spec_sheet_id, "제조사양기준서", required=False)
    art = ref_id(artwork_id, "시안", required=False)
    q_ = qty(qty_, "지시 수량")
    planned = day(planned_on, "생산 예정일", required=False)
    st = choice(status, "상태", ORDER_STATUSES)
    with conn.tx() as cur:
        row = exists_or_404(cur, "work_order", wid, "id, work_order_no, request_id, item_id, spec_sheet_id, artwork_id, "
                                                    "equipment_code, status, planned_on, qty")
        if s(work_order_no, "지시번호") is not None and s(work_order_no, "지시번호") != row["work_order_no"]:
            raise bad("지시번호", "지시번호는 바꾸지 않습니다", "지시번호는 바꿀 수 없습니다")
        if s(request_no, "의뢰번호") is not None:
            cur.execute("select request_no from production_request where id = %s", (row["request_id"],))
            if cur.fetchone()["request_no"] != s(request_no, "의뢰번호"):
                raise bad("의뢰번호", "의뢰번호는 바꾸지 않습니다", "지시의 의뢰번호는 바꿀 수 없습니다")
        _spec_art(cur, row["item_id"], spec, art, keep_spec=row["spec_sheet_id"], keep_art=row["artwork_id"])
        eq = _equipment(cur, s(equipment_code, "설비"), allow=row["equipment_code"])
        cur.execute("select * from product_plan where work_order_id=%s for update",(wid,))
        linked = cur.fetchone()
        if linked:
            if (art,spec,q_) != (row["artwork_id"],row["spec_sheet_id"],row["qty"]):
                raise bad("발행 지시","시안·사양·수량 변경은 기획을 다시 진행하세요.")
            if linked["stage"]=="closed" and st in ORDER_ACTIVE:
                raise bad("지시","종료된 기획은 다시 발행하세요.")
            if st in ("진행","완료") and st != row["status"] and (linked["stage"]!="ready" or eq!=row["equipment_code"]):
                raise bad("판 인계","기획 승인과 해당 기계 판 인계를 완료하세요.")
            if st not in ORDER_ACTIVE and linked["stage"]!="closed":
                product_plan.record(cur,linked,"closed",st,{},user)
        cur.execute("""update work_order set spec_sheet_id = %s, artwork_id = %s, qty = %s, equipment_code = %s,
                              planned_on = %s, note = %s, status = %s, updated_at = now(), updated_by = %s
                        where id = %s""", (spec, art, q_, eq, planned, s(note, "비고"), st, user.login_id, wid))
        if st in ORDER_ACTIVE:
            if (spec, art, eq) != (row["spec_sheet_id"], row["artwork_id"], row["equipment_code"]):
                reason = "설비 변경" if eq != row["equipment_code"] else "사양·시안 변경"
                readiness.invalidate(cur, wid, row["work_order_no"], reason, user)
            elif planned != row["planned_on"]:
                readiness.alert(cur, wid, row["work_order_no"], "생산 예정일 변경")
        else:
            notify.resolve_by_link(cur, f"/wo/preflight?job={wid}", user)
    resp = http.saved(request, f"생산지시서를 수정했습니다 ({row['work_order_no']})", back=nav.path_of("WO-020"),
                      data={"id": wid, "status": st})
    audit.log_change(request, user, "F-WO-022", f"work_order:{row['work_order_no']}",
                     f"생산지시 수정 · 상태 {row['status']} → {st}")
    return resp


@router.get("/wo/orders/{id}/print", response_class=HTMLResponse)
def order_print(request: Request, id: str, user: rbac.User = rbac.require_fn("F-WO-024")):
    """F-WO-024 — 지시서 한 건을 출력 양식으로 연다(사양 항목 · 시안 이미지 포함)."""
    row = conn.q1(
        """select w.*, r.request_no, r.request_date, r.qty as request_qty, r.due_date, c.customer_code, c.customer_name,
                  i.item_code, i.item_name, i.spec as item_spec, i.unit,
                  s.revision as spec_revision, s.title as spec_title, s.content as spec_content,
                  a.version as artwork_version, a.title as artwork_title, a.content_type, a.image
             from work_order w
             join production_request r on r.id = w.request_id
             join customer c on c.id = r.customer_id
             join item i on i.id = w.item_id
             left join spec_sheet s on s.id = w.spec_sheet_id
             left join artwork a on a.id = w.artwork_id
            where w.id = %s""", (pk(id),))
    if row is None:
        raise http.not_found()
    row["artwork_src"] = data_uri(row["content_type"], row.pop("image")) if row["content_type"] else None
    row["barcode"] = barcode.svg(row["work_order_no"], height_mm=10)
    return templating.render(request, "wo/order_print.html", {"row": row, "page_title": "생산지시서 출력"},
                             screen_id="WO-020")


# ── WO-030 생산순서관리 ─────────────────────────────────────────────────
#: 설비별 순서 — 정한 순서, 그다음 정하지 않은 지시(진행 중 · 예정일 · 납기 · 등록 순)
_SEQ_ORDER = "ws.seq_no nulls last, (w.status = '진행') desc, w.planned_on nulls last, r.due_date, w.id"
_SEQ_FROM = """
  from work_order w
  join item i on i.id = w.item_id
  join production_request r on r.id = w.request_id
  join customer c on c.id = r.customer_id
  left join work_sequence ws on ws.work_order_id = w.id and ws.equipment_code = w.equipment_code
 where w.status in ('발행', '진행')"""
_SEQ_COLS = """w.id, w.work_order_no, w.status, w.qty, w.planned_on, w.equipment_code, i.item_code, i.item_name, c.customer_name,
       r.request_no, r.due_date, (r.due_date - current_date) as d_day, ws.seq_no"""
_SEQ_SQL = f"select {_SEQ_COLS} {_SEQ_FROM} and w.equipment_code = %s order by {_SEQ_ORDER}"
SEQ_MOVES = ("up", "down", "first", "to", "due")


@router.get(nav.path_of("WO-030"), response_class=HTMLResponse)
def sequence(request: Request, eq: str | None = None, q: str | None = None, user: rbac.User = rbac.require_screen("WO-030")):
    """F-WO-032 — 설비별 작업 순서 (진행 중인 지시 = 발행 · 진행). 설비는 SYS-030 공통코드. `eq` 그 설비의 순서표 · `q` 지시가 어느 설비 몇 번째인지."""
    groups: dict[str, dict] = {c["code"]: {"code": c["code"], "name": c["code_name"], "use_yn": c["use_yn"], "rows": []}
                               for c in conn.q("select code, code_name, use_yn from sys_common_code where group_code = '설비' order by sort_no, code")}
    for r in conn.q(f"select {_SEQ_COLS} {_SEQ_FROM} and w.equipment_code is not null order by w.equipment_code, {_SEQ_ORDER}"):
        g = groups.setdefault(r["equipment_code"], {"code": r["equipment_code"], "name": r["equipment_code"], "use_yn": "N", "rows": []})
        g["rows"].append({**r, "pos": len(g["rows"]) + 1})
    for g in groups.values():
        g["late"] = sum(r["d_day"] < 0 for r in g["rows"])
    picked = None
    if s(eq, "설비"):
        picked = groups.get(s(eq, "설비"))
        if picked is None:
            raise http.not_found("없는 설비입니다")
    word = (s(q, "검색") or "").lower()
    unassigned = conn.q(f"select {_SEQ_COLS} {_SEQ_FROM} and w.equipment_code is null order by r.due_date, w.id")
    candidates = chain(chain.from_iterable(g["rows"] for g in groups.values()), unassigned)
    found = [r for r in candidates
             if any(word in r[k].lower() for k in ("work_order_no", "request_no", "item_code", "item_name", "customer_name"))] if word else []
    from .. import intelligence, planning
    simulation = None
    if intelligence.ENABLED and picked and request.query_params.get("analysis") == "sequence":
        if not rbac.can(user, "PRD-010"):
            raise http.forbidden("생산일보 조회 권한이 필요합니다.")
        def minutes(key, default, limit):
            value = request.query_params.get(key, str(default))
            if not (value.isascii() and value.isdigit() and len(value)<=5 and 1<=int(value)<=limit):
                raise bad("시간", f"1~{limit}분 사이 정수를 입력하세요.")
            return int(value)
        capacity = minutes("capacity", 480, 1440)
        fallback = minutes("fallback", 60, 10080)
        sample = request.query_params.get("insight_mode") == "sample"
        simulation = dict(capacity=capacity, fallback=fallback, sample=sample,
                          result=planning.analyze(planning.schedule, picked, sample, capacity, fallback))
    return templating.render(request, "wo/sequence.html",
                             {"readiness": readiness.checks(), "simulation": simulation, "groups": [g for g in groups.values() if g["rows"] or g["use_yn"] == "Y"], "picked": picked,
                              "q": s(q, "검색") or "", "found": found, "unassigned": unassigned,
                              "can_order": rbac.can(user, "WO-020", "W")},
                             screen_id="WO-030")


@router.post("/wo/sequence/{id}/move")
def sequence_move(request: Request, id: str, direction: str | None = Form(None), position: str | None = Form(None),
                  user: rbac.User = rbac.require_fn("F-WO-031")):
    """같은 설비 안에서 지시의 순서를 옮긴다 — direction = up | down 한 칸 · first 맨 앞 · to `position` 번째 ·
    due 그 설비 전체를 납기 순으로(진행 중인 지시가 먼저)."""
    wid = pk(id)
    dirn = choice(direction, "방향", SEQ_MOVES)
    to = integer(position, "순서", required=True, minimum=1) if dirn == "to" else None
    with conn.tx() as cur:
        row = exists_or_404(cur, "work_order", wid, "id, work_order_no, equipment_code, status")
        eq = row["equipment_code"]
        if eq is None:
            raise bad("설비", "설비가 없는 지시는 순서를 정할 수 없습니다 — 지시서에서 설비를 먼저 고른다")
        if row["status"] not in ORDER_ACTIVE:
            raise bad("상태", f"{row['status']} 지시는 순서를 옮길 수 없습니다")
        cur.execute("select pg_advisory_xact_lock(hashtext(%s))", (f"work_sequence:{eq}",))
        cur.execute(_SEQ_SQL, (eq,))
        rows = cur.fetchall()
        ids = [r["id"] for r in rows]
        i = ids.index(wid)
        if dirn == "due":
            ids = [r["id"] for r in sorted(rows, key=lambda r: (r["status"] != "진행", r["due_date"], r["id"]))]
            j = ids.index(wid)
        else:
            j = {"up": i - 1, "down": i + 1, "first": 0, "to": (to or 0) - 1}[dirn]
            if j < 0 or (dirn == "first" and i == 0):
                raise bad("방향", "이미 맨 앞입니다")
            if j >= len(ids):
                raise bad("방향" if dirn == "down" else "순서", "이미 맨 뒤입니다" if dirn == "down" else f"1 ~ {len(ids)} 사이여야 합니다")
            ids.insert(j, ids.pop(i))
        cur.execute("delete from work_sequence where equipment_code = %s or work_order_id = any(%s)", (eq, ids))
        for n, oid in enumerate(ids, 1):
            cur.execute("insert into work_sequence (work_order_id, equipment_code, seq_no, created_by) "
                        "values (%s, %s, %s, %s)", (oid, eq, n, user.login_id))
        for old_pos, work in enumerate(rows, 1):
            if ids[old_pos-1] != work["id"]:
                readiness.alert(cur, work["id"], work["work_order_no"], f"{eq} 작업 순서 변경 · 기존 {old_pos}번")
    msg = f"{eq}의 작업 순서를 납기 빠른 순으로 바꿨습니다" if dirn == "due" else f"작업 순서를 옮겼습니다 ({row['work_order_no']} → {j + 1}번째)"
    resp = http.saved(request, msg, back=nav.path_of("WO-030") + ("" if dirn == "due" else f"#wo-{wid}"),
                      data={"id": wid, "seq_no": j + 1, "order": ids})
    audit.log_change(request, user, "F-WO-031", f"work_sequence:{eq}/{row['work_order_no']}",
                     "설비 전체 납기 순 정렬" if dirn == "due" else f"순서 {i + 1} → {j + 1}")
    return resp


# ── WO-040 공정상태 ─────────────────────────────────────────────────────
#: 지시가 지금 있는 단계 — 화면에서 부르는 이름. 기록(불출 · 일보 · 입고 · 출하)과 지시 상태에서 그때그때 읽는다(저장하지 않는다)
STAGES = ("불출 대기", "생산 대기", "생산 중", "입고 대기", "출하 대기", "출하 완료", "취소")
_STATUS_BASE = """with base as (
    select v.*, w.equipment_code, i.item_code, i.item_name, c.customer_name, r.due_date, (r.due_date - current_date) as d_day,
           (select max(d.work_date) from production_daily d where d.work_order_id = w.id) as last_daily,
           exists (select 1 from material_issue_line l join material_issue m on m.id = l.issue_id and m.canceled_at is null
                    where l.work_order_id = w.id) as issued
      from v_work_order_status v
      join work_order w on w.id = v.work_order_id
      join item i on i.id = v.item_id
      join production_request r on r.id = v.request_id
      join customer c on c.id = r.customer_id
     where (%(wo)s::text is null or v.work_order_no = %(wo)s)
       and (%(q)s::text is null or v.work_order_no ilike %(q)s or v.request_no ilike %(q)s or i.item_code ilike %(q)s
            or i.item_name ilike %(q)s or c.customer_name ilike %(q)s)
       and (%(eq)s::text is null or w.equipment_code = %(eq)s)
       and (%(st)s::text is null or v.status = %(st)s)
), staged as (
    select b.*, case
             when status = '취소' then '취소'
             when shipped_qty >= order_qty or (status = '완료' and receipt_qty > 0 and shipped_qty >= receipt_qty) then '출하 완료'
             when receipt_qty >= order_qty or (status = '완료' and receipt_qty > 0) then '출하 대기'
             when daily_good_qty >= order_qty or status = '완료' then '입고 대기'
             when last_daily is not null or receipt_qty > 0 or status = '진행' then '생산 중'
             when issued then '생산 대기'
             else '불출 대기' end as stage
      from base b
), marked as (
    select s.*, (stage not in ('출하 완료', '취소') and d_day < 0) as is_late,
           (stage not in ('출하 완료', '취소') and d_day between 0 and 7) as is_week
      from staged s)"""


@router.get(nav.path_of("WO-040"), response_class=HTMLResponse)
def status(request: Request, q: str | None = None, equipment: str | None = None, stage: str | None = None,
           due: str | None = None, wo: str | None = None, user: rbac.User = rbac.require_screen("WO-040")):
    """F-WO-041 — 지시별 공정 진행 상태. 뷰 `v_work_order_status` 를 읽기만 한다. `stage` 지금 단계 · `due=late|week` 납기 지남 · 7일 안."""
    st = request.query_params.get("status")
    params = {"q": like(q), "eq": s(equipment, "설비"), "st": choice(st, "상태", ORDER_STATUSES, required=False),
              "stage": choice(stage, "단계", STAGES, required=False), "due": choice(due, "납기", ("late", "week"), required=False),
              "stages": list(STAGES), "wo": s(wo, "지시번호")}
    rows = conn.q(f"""{_STATUS_BASE} select * from marked
                       where (%(stage)s::text is null or stage = %(stage)s)
                         and (%(due)s::text is null or case %(due)s when 'late' then is_late else is_week end)
                       order by greatest(array_position(%(stages)s::text[], stage), 5), due_date, work_order_id limit 1000""", params)
    counts = {r["stage"]: r for r in conn.q(f"""{_STATUS_BASE} select stage, count(*) as n, count(*) filter (where is_late) as late,
                                                   count(*) filter (where is_week) as week from marked group by stage""", params)}
    return templating.render(request, "wo/status.html",
                             {"rows": rows, "stages": STAGES, "counts": {k: counts[k]["n"] if k in counts else 0 for k in STAGES},
                              "total": sum(c["n"] for c in counts.values()), "late": sum(c["late"] for c in counts.values()),
                              "week": sum(c["week"] for c in counts.values()), "equipment": equipment_codes(),
                              "form": {"wo": params["wo"], "q": q or "", "status": st or "", "equipment": equipment or "", "stage": stage or "",
                                       "due": due or ""}},
                             screen_id="WO-040")

from . import preflight, product_plan
router.include_router(preflight.router)
router.include_router(product_plan.router)
