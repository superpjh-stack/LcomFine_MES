"""납기 임박 수주에서 확인 가능한 미처리 단계만 추천한다."""
import logging
import os
from urllib.parse import urlencode

from ..db import conn
from . import management, rbac
from .util import http
from .util.forms import bad, pk

ENABLED = os.getenv("LCOMFINE_INSIGHTS", "1") != "0"
STAGES = {
    "SHP-020": ("SH", "출하실", "no"),
    "QC-020": ("PR", "생산부", "lot"),
    "MAT-020": ("PR", "생산부", "wo"),
    "WO-010": ("SL", "영업부", "q"),
}
SAMPLE = r"^(D100-|SMP-|DEMO-|UT-|QA[0-9]*-|TEST-|T[0-9]{10}[a-f0-9]+-)"

# 출하 행과 반품·정정을 별도로 합산한다. 수주 없는 출하는 LOT의 작업지시를 따른다.
SAMPLE_SQL = """(r.request_no ~* %(re)s or c.customer_code ~* %(re)s or i.item_code ~* %(re)s
      or strpos(c.customer_name,'(예시)')>0 or strpos(i.item_name,'(예시)')>0)"""
MOVEMENTS = """
 select coalesce(o.request_id,w.request_id) rid,o.shipment_no,o.status,l.qty,o.confirmed_at as occurred
 from shipment_order o join shipment_line l on l.shipment_order_id=o.id
 join product_lot p on p.id=l.product_lot_id join work_order w on w.id=p.work_order_id
 where o.status in ('확정','지시')
 union all
 select coalesce(o.request_id,w.request_id,(
     select min(j.request_id) from shipment_line l join product_lot p2 on p2.id=l.product_lot_id
     join work_order j on j.id=p2.work_order_id where l.shipment_order_id=o.id
     having count(distinct j.request_id)=1
 )),o.shipment_no,o.status,a.qty,greatest(o.confirmed_at,a.created_at)
 from shipment_adjust a join shipment_order o on o.id=a.shipment_order_id
 left join product_lot p on p.id=a.product_lot_id left join work_order w on w.id=p.work_order_id
 where o.status='확정'
"""
SQL = f"""
with candidates as (
 select r.id,r.request_no,r.qty,r.due_date,r.status,r.due_date-current_date as days
 from production_request r join customer c on c.id=r.customer_id join item i on i.id=r.item_id
 where r.status <> '취소' and r.due_date<=current_date+3
 and (%(id)s::bigint is null or r.id=%(id)s)
 and {SAMPLE_SQL} = %(sample)s
), movements as (
{MOVEMENTS}
), shipping as (
 select rid,sum(m.qty) filter(where m.status='확정') shipped,
 min(shipment_no) filter(where m.status='지시') pending
 from movements m join candidates c on c.id=m.rid group by rid
), jobs as (
 select w.* from work_order w join candidates c on c.id=w.request_id where w.status<>'취소'
), steps as (
 select rid,'SHP-020' sid,pending ref,'출하 확정 대기' reason from shipping where pending is not null
 union all
 select j.request_id,'QC-020',p.lot_no,'제품 '||s.status from jobs j
 join product_lot p on p.work_order_id=j.id join lot_stock s on s.lot_kind='제품' and s.lot_id=p.id
 where s.qty>0 and s.status in ('검사대기','보류')
 union all
 select j.request_id,'MAT-020',j.work_order_no,'자재 불출 기록 없음' from jobs j
 where j.status='발행' and not exists(select from production_daily d where d.work_order_id=j.id)
 and not exists(select from material_issue_line l join material_issue h on h.id=l.issue_id
                where l.work_order_id=j.id and h.canceled_at is null)
 union all
 select c.id,'WO-010',c.request_no,case when c.status='확인대기' then '수주 확인 대기' else '작업지시 없음' end
 from candidates c where not exists(select from jobs j where j.request_id=c.id)
), ranked as (
 select c.*,greatest(c.due_date,current_date) action_due,c.qty-coalesce(sh.shipped,0) remaining,t.sid,t.ref,t.reason,
 row_number() over(partition by c.id order by array_position(%(screens)s::text[],t.sid),t.ref,t.reason) pos
 from candidates c join steps t on t.rid=c.id left join shipping sh on sh.rid=c.id
 where t.sid=any(%(screens)s) and c.qty>coalesce(sh.shipped,0)
)
select ranked.*,exists(select from management_issue m where
 m.issue_key=concat('due:',ranked.sid,':',ranked.id,':',ranked.due_date)) registered
from ranked where pos=1 order by due_date,id limit 3
"""


def suggestions(cur, user, screen, sample=False, rid=None):
    screens = [sid for sid in STAGES if screen in (sid, "RPT-070") and rbac.can(user, sid)]
    if not screens:
        return []
    cur.execute(SQL, dict(id=rid, screens=screens, sample=sample, re=SAMPLE))
    rows = cur.fetchall()
    for r in rows:
        role, department, field = STAGES[r["sid"]]
        r["proof"] = "|".join((urlencode({field: r["ref"]}), r["reason"], str(r["due_date"]), str(r["remaining"])))
        r.update(role=role, department=department, query=urlencode({field: r["ref"]}),
                 assign=not sample and user.role_code in (role, "ST", "ADM")
                 and rbac.can_do(user, "F-MGT-031"))
    return rows


def panel(request, user, screen):
    sample = request.query_params.get("insight_mode") == "sample"
    try:
        with conn.tx() as cur:
            cur.execute("set local statement_timeout='750ms'")
            return dict(rows=suggestions(cur, user, screen, sample), sample=sample)
    except Exception:
        logging.getLogger(__name__).warning("납기 추천 조회 실패 %s", screen)
        return dict(rows=[], sample=sample, unavailable=True)


def prepare(cur, user, key, expected):
    """일반 조치 배정과 같은 트랜잭션에서 근거를 재확인하고 중복 배정을 막는다."""
    _, sid, raw = key.split(":", 2)
    if not ENABLED or sid not in STAGES or not rbac.can(user, sid):
        raise http.forbidden("추천 근거를 조회할 수 없습니다.")
    if not raw.isascii() or len(raw) > 19:
        raise http.not_found()
    rid = pk(raw)
    cur.execute("select id from production_request where id=%s for update", (rid,))
    rows = suggestions(cur, user, sid, rid=rid)
    if not rows or not rows[0]["assign"] or expected != rows[0]["proof"]:
        raise bad("추천", "추천 근거가 변경되었습니다. 화면을 새로고침하세요.")
    r = rows[0]
    issue_key = f"due:{sid}:{rid}:{r['due_date']}"
    if r["registered"]:
        raise bad("추천", "같은 납기와 단계에 이미 등록한 조치입니다. 위험·조치에서 확인하세요.")
    title = f"{r['request_no']} · {r['reason']}"
    issue = management.upsert_issue(cur, dict(issue_key=issue_key, metric_key=None,
        severity="위험" if r["days"] < 0 else "주의", title=title, observed_value=r["remaining"],
        evidence={"due": str(r["due_date"]), "remaining": str(r["remaining"])},
        source_screen=sid, source_query=r["query"], owner_role=r["role"]), user.login_id)
    return issue, r["role"], r["action_due"], title + " 확인"
