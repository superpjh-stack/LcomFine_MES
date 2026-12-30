"""Shared production preparation register. Separate revisions per work order."""
from pathlib import Path
from fastapi import APIRouter, Depends, Request
from psycopg.types.json import Jsonb

from ...db import conn
from .. import readiness, rbac, templating
from ..util import http
from ..util.forms import bad, choice, day, integer, need, pk, s

router = APIRouter()
RIGHTS = {"start": "WO-030", "design": "STD-040", "plate": "STD-030", "ppm": "WO-030"}
FIELDS = {
    "start": {"knife_ready":"칼 준비", "material":"원단 준비", "inspection":"공정검수", "note":"미완료 사유·입고 예정"},
    "design": {"designer": "디자인 담당자", "sales": "영업 담당자", "visit": "감리 일정"},
    "plate": {"folder": "판집번호", "die": "칼 위치", "standard": "표준 위치",
              "size": "제품 크기", "pi": "파이수", "silk_spec": "실크 도수·종류",
              "flex": "후렉소판", "silk": "실크판", "wait": "대기 사유"},
    "ppm": {"change": "변경 유형", "decision": "검토 상태", "reason": "판정 사유",
            "spec": "작업 규격", "cylinder": "실린더", "colors": "도수", "plates": "판수",
            "knife": "칼 구분", "target": "색상 타겟"},
}
OPTIONS = {
    "knife_ready": ("미확인", "대기", "완료", "해당 없음"),
    "material": ("미확인", "입고 대기", "완료"),
    "inspection": ("미확인", "검수 대기", "완료"),
    "flex": ("대기", "완료", "해당 없음"),
    "silk": ("대기", "완료", "해당 없음"),
    "change": ("기타", "사이즈 변경", "데이터 전체 수정", "도수 추가", "문구만 변경"),
    "decision": ("미검토", "검토중", "반려", "승인", "면제"),
    "knife": ("미확인", "신규", "동일", "해당 없음"),
}


def access(user):
    if not readiness.visible(user):
        raise http.forbidden()
    return {area for area, screen in RIGHTS.items() if rbac.can(user, screen, "W")}


def validate(area, form, equipment):
    values = {}
    for key, label in FIELDS[area].items():
        value = s(form.get(key), label) or ""
        if len(value) > 160 or (key in OPTIONS and value not in OPTIONS[key]):
            raise bad(label, "선택값 또는 입력 길이를 확인하세요.")
        values[key] = value
    if area == "design" and not values["designer"]:
        raise bad("디자인 담당자", "담당자를 입력하세요.")
    if area == "ppm":
        values["equipment"] = equipment
        if not values["reason"]:
            raise bad("판정 사유", "사유를 입력하세요.")
        for key in ("colors", "plates"):
            integer(values[key], FIELDS[area][key], minimum=1, required=values["decision"] == "승인")
        if values["decision"] == "승인" and not all((equipment, values["spec"], values["cylinder"])):
            raise bad("승인", "배정 설비·규격·실린더·도수·판수가 필요합니다.")
    return values


@router.post("/wo/preflight/{wid}/{area}")
async def save(request: Request, wid: str, area: str, user=Depends(rbac.require_login)):
    if area not in access(user):
        raise http.forbidden()
    order_id = pk(wid)
    form = await request.form()
    revision = integer(form.get("revision"), "버전", required=True, minimum=0)
    with conn.tx() as cur:
        cur.execute("select status,equipment_code,work_order_no from work_order where id=%s for update", (order_id,))
        row = cur.fetchone()
        if not row or row["status"] not in ("발행", "진행"):
            raise http.not_found("진행 가능한 작업이 없습니다.")
        cur.execute("select id from product_plan where work_order_id=%s",(order_id,))
        linked = cur.fetchone()
        if linked and area=="ppm":
            raise bad("PPM","연결된 제품기획에서 검토하세요.")
        cur.execute("select coalesce(max(revision),0) as rev from work_preflight where work_order_id=%s", (order_id,))
        if revision != cur.fetchone()["rev"] or (row["equipment_code"] or "") != form.get("equipment", ""):
            raise bad("변경 충돌", "설비 또는 준비 정보가 바뀌었습니다. 새로고침 후 확인하세요.")
        data = validate(area, form, row["equipment_code"])
        cur.execute("""select payload from work_preflight where work_order_id=%s and area=%s
                       order by revision desc limit 1""", (order_id, area))
        previous = cur.fetchone()
        before = previous["payload"] if previous else {}
        changed = [label for key,label in FIELDS[area].items() if before.get(key,"") != data[key]]
        cur.execute("insert into work_preflight(work_order_id,revision,area,payload,author) values (%s,%s,%s,%s,%s)",
                    (order_id, revision + 1, area, Jsonb(data), user.login_id))
        if area == "plate" and any(before.get(k,"") != data[k] and (not linked or before.get(k)) for k in readiness.SPEC):
            readiness.invalidate(cur, order_id, row["work_order_no"], "제품 사양 변경", user)
        elif changed or before.get("review"):
            detail = data["decision"] if area == "ppm" else ", ".join(changed)
            readiness.alert(cur, order_id, row["work_order_no"], readiness.AREAS[area] + " 변경 · " + detail)
    return http.saved(request, "준비 정보를 기록했습니다.", back=f"/wo/preflight?job={order_id}")


@router.get("/wo/preflight")
def board(request: Request, job: int = 0, designer: str = "", q: str = "", eq: str = "",
          warning: bool = False, pending: bool = False, user=Depends(rbac.require_login)):
    from .wo import _SEQ_ORDER
    writable = access(user)
    rows = conn.q(f"""
        with queue as (
          select w.id, w.work_order_no, w.equipment_code, w.status, w.qty, r.due_date,
                 i.item_code,i.item_name, r.request_no, v.daily_good_qty,
                 row_number() over(partition by w.equipment_code order by {_SEQ_ORDER}) as pos
          from work_order w join item i on i.id=w.item_id
          join production_request r on r.id=w.request_id
          join v_work_order_status v on v.work_order_id=w.id
          left join work_sequence ws on ws.work_order_id=w.id and ws.equipment_code=w.equipment_code
          where w.status in ('발행','진행')
        )
        select queue.*, p.id plan_id,p.stage,h.rev,h.data from queue left join product_plan p on p.work_order_id=queue.id left join lateral (
          select max(revision) rev, jsonb_object_agg(area,payload) data from (
            select distinct on (area) area, payload, revision from work_preflight
            where work_order_id=queue.id order by area,revision desc
          ) latest
        ) h on true order by equipment_code,pos""")
    owners, machines, shown = set(), set(), []
    selected = None
    for row in rows:
        data = row["data"] or {}
        row["values_by_area"] = data
        owner = data.get("design", {}).get("designer", "")
        machine = row["equipment_code"] or ""
        owners.add(owner)
        machines.add(machine)
        row.update(readiness.evaluate(data, row["equipment_code"],stage=row["stage"]))
        row["remaining"] = max(0, row["qty"] - row["daily_good_qty"])
        if job == row["id"]:
            selected = row
        if pending and not row["issues"]:
            continue
        if designer and designer != owner or eq and eq != machine or warning and not row["warning"]:
            continue
        if any(q.strip().lower() in row[k].lower() for k in ("item_code","item_name","request_no","work_order_no")):
            shown.append(row)
    if job and not selected:
        raise http.not_found()
    if selected and selected["plan_id"]:
        writable.discard("ppm")
    if selected:
        selected["issued"] = bool(conn.q1("""select 1 from material_issue_line l join material_issue m on m.id=l.issue_id
                                              where l.work_order_id=%s and m.canceled_at is null limit 1""", (job,)))
    history = conn.q("select * from work_preflight where work_order_id=%s order by revision desc", (job,)) if job else []
    return templating.render(request, "wo/preflight.html", dict(
        has_docs=all((docs_dir()/name).is_file() for name in DOCUMENTS.values()),
        rows=shown, selected=selected, history=history, fields=FIELDS, options=OPTIONS, writable=writable,
        owners=sorted(owners-{""}), machines=sorted(machines-{""}), designer=designer, eq=eq, q=q, warning=warning, pending=pending,
    ), screen_id="WO-030" if rbac.can(user,"WO-030") else "WO-010")


CATEGORIES = ("목형", "동판", "필름", "책자", "기타")
OUT = "/std/outsource"


@router.get(OUT)
def purchases(request: Request, month: str = "", q: str = "", pending: bool = False,
              user=rbac.require_screen("STD-040")):
    start = day(month + "-01", "발주월") if month else None
    orders = conn.q("""
        select o.*,i.item_name,i.item_code,w.work_order_no from outsource_order o join item i on i.id=o.item_id left join work_order w on w.id=o.work_order_id
        where (%s::date is null or (ordered_on >= %s and ordered_on < %s::date + interval '1 month'))
          and (not %s or received_on is null)
          and strpos(lower(concat_ws(' ',vendor,vendor_code,item_name,item_code,category)),lower(%s))>0
        order by ordered_on desc,o.id desc""", (start,start,start,pending,q.strip()))
    return templating.render(request, "wo/outsource.html",
                             dict(orders=orders, month=month, pending=pending, q=q, categories=CATEGORIES),
                             screen_id="STD-040")


@router.post(OUT)
async def purchase(request: Request, user=rbac.require_fn("F-STD-041")):
    form = await request.form()
    def field(key):
        value = need(form.get(key), key)
        if len(value)>160:
            raise bad(key, "160자 이내로 입력하세요.")
        return value
    with conn.tx() as cur:
        cur.execute("select id from item where item_code=%s and item_type='제품' and use_yn='Y'",
                    (field("제품코드"),))
        product = cur.fetchone()
        if not product:
            raise bad("제품코드", "사용 중인 제품코드를 확인하세요.")
        cur.execute("""select w.id,p.stage from work_order w left join product_plan p on p.work_order_id=w.id
                       where w.work_order_no=%s and w.item_id=%s and w.status in ('발행','진행') for update of w""",
                    (field("지시번호"),product["id"]))
        order=cur.fetchone()
        if not order or order["stage"] not in (None,"final","plate","handover","ready"):
            raise bad("지시번호","기획 승인 후 발행된 해당 제품의 지시번호를 확인하세요.")
        cur.execute("""insert into outsource_order
            (item_id,ordered_on,vendor,category,vendor_code,memo,ordered_by,work_order_id)
            values (%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
            (product["id"],day(form.get("발주일"),"발주일"),field("업체"),
             choice(form.get("유형"),"유형",CATEGORIES),field("발주코드"),s(form.get("비고"),"비고"),user.login_id,order["id"]))
        oid = cur.fetchone()["id"]
    return http.saved(request, "외주 발주를 기록했습니다.", back=OUT, data={"id": oid})


@router.post(OUT + "/{oid}/receive")
async def receive(request: Request, oid: str, user=rbac.require_fn("F-STD-041")):
    received = day((await request.form()).get("received"), "입고일")
    if not conn.x("""update outsource_order set received_on=%s,received_by=%s
                     where id=%s and received_on is null and ordered_on<=%s""",
                  (received,user.login_id,pk(oid),received)):
        raise bad("입고일", "이미 입고했거나 발주번호 또는 입고일이 잘못되었습니다.")
    return http.saved(request, "입고를 기록했습니다.", back=OUT)


@router.get("/wo/preflight/documents/{key}")
def document(key: str, user=Depends(rbac.require_login)):
    from fastapi.responses import FileResponse
    access(user)
    names = DOCUMENTS
    if key not in names:
        raise http.not_found()
    file = docs_dir() / names[key]
    if not file.is_file():
        raise http.not_found()
    return FileResponse(file, filename=file.name, media_type="application/octet-stream",
                        headers={"Cache-Control": "private, no-store"})


def docs_dir():
    return Path(__file__).resolve().parents[4] / "docs"


DOCUMENTS = {"simulation": "MES-production-simulation-plan.html",
             "map": "MES-department-map.html", "requirements": "new-MES-20261228.html"}
