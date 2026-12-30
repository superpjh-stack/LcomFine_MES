"""Shared readiness rules for the board, sequence, daily entry and home."""
from psycopg.types.json import Jsonb
from ..db import conn
from . import notify, rbac

AREAS = {"design": "디자인 담당·감리", "plate": "판·제품 사양", "start": "착수 조건", "ppm": "PPM"}
SPEC = ("size", "pi", "silk_spec", "folder")


def visible(user):
    return rbac.can(user, "WO-030") or (rbac.can(user, "WO-010") and rbac.can(user, "STD-030"))


def evaluate(data, equipment, actual=None, stage=None):
    plate, start, ppm = (data.get(k, {}) for k in ("plate", "start", "ppm"))
    decision = ppm.get("decision", "미검토")
    if ppm.get("review"):
        decision = ppm["review"] + " · 재검토"
    elif ppm and ppm.get("equipment") != equipment:
        decision = "설비 변경 · 재검토"
    issues = []
    if stage and stage != "ready":
        issues.append("판 인계 미완료")
    if not equipment:
        issues.append("설비 미배정")
    elif actual and actual != equipment:
        issues.append("배정 설비 불일치 · PPM 재확인")
    for source, key, label in ((plate,"flex","후렉소판"), (plate,"silk","실크판"),
                               (start,"knife_ready","칼"), (start,"material","원단"), (start,"inspection","공정검수")):
        state = source.get(key, "미확인")
        if state not in ("완료", "해당 없음"):
            issues.append(f"{label} {state}")
    if plate.get("wait"):
        issues.append("대기 사유 등록")
    warning = decision not in ("승인", "면제")
    if warning:
        issues.append("PPM " + decision)
    return dict(decision=decision, warning=warning, issues=issues,
                level="준비 완료" if not issues else "보류" if decision == "반려" or "재검토" in decision or
                "배정 설비 불일치 · PPM 재확인" in issues or plate.get("wait") else "확인 필요")


def checks(ids=None, actual=None, cur=None):
    sql = """select w.id,w.equipment_code,w.work_order_no,h.data,p.stage
             from work_order w left join product_plan p on p.work_order_id=w.id left join lateral (
               select jsonb_object_agg(area,payload) data from (
                 select distinct on (area) area,payload from work_preflight
                  where work_order_id=w.id order by area,revision desc
               ) latest
             ) h on true where """
    sql += "w.id=any(%s)" if ids is not None else "w.status in ('발행','진행')"
    params = (ids,) if ids is not None else ()
    if cur is None:
        rows = conn.q(sql, params)
    else:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return {w["id"]: evaluate(w["data"] or {}, w["equipment_code"], actual, w["stage"]) for w in rows}


def alert(cur, wid, number, message):
    cur.execute("select txid_current() as tx")
    tx = cur.fetchone()["tx"]
    notify.emit(cur, "work_preparation", link=f"/wo/preflight?job={wid}",
                dedupe_key=f"prep:{wid}:{tx}", text=f"{number} · {message}")


def invalidate(cur, wid, number, reason, user):
    # Caller holds the work_order row lock. A revision also invalidates open forms.
    cur.execute("""select payload from work_preflight where work_order_id=%s and area='ppm'
                   order by revision desc limit 1""", (wid,))
    old = cur.fetchone()
    if not old and reason == "제품 사양 변경":
        alert(cur, wid, number, reason + " · 판 준비 확인")
        return
    from .routers.product_plan import return_for_review
    return_for_review(cur,wid,reason,user)
    data = dict(old["payload"] if old else {}, decision="미검토", review=reason, reason="")
    cur.execute("""insert into work_preflight(work_order_id,revision,area,payload,author)
                   select %s,coalesce(max(revision),0)+1,'ppm',%s,%s from work_preflight
                   where work_order_id=%s""", (wid, Jsonb(data), user.login_id, wid))
    alert(cur, wid, number, reason + " · PPM 재검토 필요")


def source_changed(cur, column, source_id, user):
    reason = {"spec_sheet_id":"제조사양 변경", "artwork_id":"시안 변경"}[column]
    from .routers.product_plan import record
    field = "artwork_id" if column=="artwork_id" else "(details->>'sheet')::bigint"
    cur.execute(f"""select * from product_plan where {field}=%s and work_order_id is null
                    and stage in ('meeting','review','issue') order by id for update""",(source_id,))
    for plan in cur.fetchall():
        record(cur,plan,"design",reason,{"decision":"재검토","force_review":True},user)
    cur.execute(f"""select id,work_order_no from work_order where {column}=%s
                    and status in ('발행','진행') order by id for update""", (source_id,))
    for row in cur.fetchall():
        invalidate(cur, row["id"], row["work_order_no"], reason, user)
