"""읽기 전용 업무 분석. 학습과 모의 배치는 요청 범위 안에서만 실행한다."""
import logging
from collections import defaultdict
from math import ceil, exp, log1p, sqrt

from ..db import conn
from . import intelligence, rbac

# 기한 월에 귀속한다. 완료가 늦은 행도 분모에 남긴다.
TREND = """
select to_char(date_trunc('month',a.due_date),'YYYY-MM') as month,
 a.owner_role, i.source_screen, left(i.issue_key,4)='due:' as linked,
 count(*) total, count(*) filter(where a.status='완료') done,
 count(*) filter(where a.status='완료' and a.completed_at::date<=a.due_date) timely,
 sum(extract(epoch from a.completed_at-a.created_at)/3600)
    filter(where a.status='완료' and a.completed_at>=a.created_at) hours,
 count(*) filter(where a.status='완료' and a.completed_at>=a.created_at) timed
from management_action a join management_issue i on i.id=a.issue_id
where a.status<>'취소' and a.due_date>=date_trunc('month',current_date)-interval '11 months'
 and a.due_date<current_date and i.issue_key !~* %(re)s
group by 1,2,3,4
"""


def trends(cur, user, role):
    cur.execute("select to_char(date_trunc('month',current_date)-n*interval '1 month','YYYY-MM') m "
                "from generate_series(0,11) n order by n")
    months = [row["m"] for row in cur.fetchall()]
    cur.execute(TREND, {"re": intelligence.SAMPLE})
    data = cur.fetchall()
    names = {r.code: r.name for r in rbac.roles()}
    global_view = user.role_code in ("ADM", "ST", "EX")
    if not global_view:
        role = user.role_code
    elif role not in names:
        role = ""

    def empty():
        return dict(total=0, done=0, timely=0, timed=0, hours=0)

    monthly = {m: empty() for m in months}
    departments = defaultdict(empty)
    for row in data:
        code = row["owner_role"]
        if not global_view and code != role:
            continue
        if row["linked"] and not rbac.can(user, row["source_screen"]):
            continue
        for key in departments[code]:
            departments[code][key] += row[key] or 0
            if not role or code == role:
                monthly[row["month"]][key] += row[key] or 0
    for row in [*monthly.values(), *departments.values()]:
        row["rate"] = round(100*row["timely"]/row["total"], 1) if row["total"] else None
        row["average"] = round(row["hours"]/row["timed"], 1) if row["timed"] else None
        row["overdue"] = row["total"] - row["done"]
    return dict(monthly=monthly, departments=dict(sorted(departments.items())), role=role,
                names=names, global_view=global_view)


# 납기 당일 종료 시점의 순출하량으로 정답을 만든다. 이후 반품은 과거 판정에 섞지 않는다.
ORDERS = f"""
with movements as ({intelligence.MOVEMENTS}),
orders as (
 select r.id,r.request_no,r.request_date,r.due_date,r.qty,r.due_date-r.request_date lead_days,
 r.due_date-current_date days,
 r.qty-coalesce(sum(m.qty) filter(where m.occurred<=now()),0) remaining,
 r.qty>coalesce(sum(m.qty) filter(where m.occurred<r.due_date+1),0) late
 from production_request r join customer c on c.id=r.customer_id join item i on i.id=r.item_id
 left join movements m on m.rid=r.id and m.status='확정'
 where r.status<>'취소' and r.request_date<=current_date and r.due_date>=r.request_date
 and r.due_date between current_date-365 and current_date+30
 and {intelligence.SAMPLE_SQL}=%(sample)s group by r.id
)
(select * from orders where days<0 order by due_date desc,id desc limit 3000)
union all
(select * from orders where days>=0 and remaining>0 order by due_date,id limit 300)
"""


def fit(rows):
    """L2 정규화 로지스틱 회귀. 표준화 통계는 학습 집합에서만 구한다."""
    def inputs(r):
        return log1p(r["lead_days"]), log1p(float(r["qty"]))

    n = len(rows)
    columns = list(zip(*(inputs(r) for r in rows)))
    means = [sum(c)/n for c in columns]
    scales = [sqrt(sum((v-m)**2 for v in c)/n) or 1 for c, m in zip(columns, means)]

    def features(r):
        return tuple(max(-4, min(4, (v-m)/s)) for v, m, s in zip(inputs(r), means, scales))

    data = [(*features(r), int(r["late"])) for r in rows]
    bias = a = b = 0.0
    for _ in range(80):
        db = da = dc = 0.0
        for x, y, label in data:
            diff = 1/(1+exp(-bias-a*x-b*y)) - label
            db += diff
            da += diff*x
            dc += diff*y
        bias -= .6*db/n
        a -= .6*(da/n+.03*a)
        b -= .6*(dc/n+.03*b)

    def predict(row):
        x, y = features(row)
        return 1/(1+exp(-bias-a*x-b*y))
    return predict


def forecast(rows):
    history = sorted((r for r in rows if r["days"] < 0), key=lambda r: r["request_date"])
    pending = [r for r in rows if r["days"] >= 0]
    delayed = sum(r["late"] for r in history)
    info = dict(history=len(history), pending=len(pending), scores=[], reason="",
                delayed=delayed, ontime=len(history)-delayed)
    if len(history) < 60:
        return dict(info, reason="납기가 지난 수주가 60건 이상 필요합니다.")
    if delayed in (0, len(history)):
        return dict(info, reason="기한 내 전량 출하와 지연 중 한 유형만 있습니다. 출하 연결과 확정 일시를 확인하세요.")
    cutoff = history[int(len(history)*.8)]["request_date"]
    train = [r for r in history if r["due_date"] < cutoff]
    check = [r for r in history if r["request_date"] >= cutoff]
    positives = sum(r["late"] for r in train)
    info.update(train=len(train), check=len(check))
    if len(check) < 12 or len(train) < 40 or min(positives, len(train)-positives) < 8 or len({r["late"] for r in check}) < 2:
        return dict(info, reason="시간순 학습·검증에 쓸 정상 및 지연 사례가 부족합니다.")
    predict = fit(train)
    base = positives/len(train)
    loss = sum((predict(r)-r["late"])**2 for r in check)/len(check)
    naive = sum((base-r["late"])**2 for r in check)/len(check)
    info.update(loss=round(loss, 4), baseline=round(naive, 4))
    if loss >= naive:
        return dict(info, reason="검증 오차가 단순 지연율 기준보다 작지 않아 확률 표시를 보류합니다.")
    predict = fit(history)
    scores = [dict(r, probability=round(predict(r)*100, 1)) for r in pending]
    scores.sort(key=lambda r: (-r["probability"], r["days"], r["id"]))
    return dict(info, scores=scores[:20])


def risk(cur, sample):
    cur.execute(ORDERS, dict(re=intelligence.SAMPLE, sample=sample))
    return forecast(cur.fetchall())

# 최근 180일의 같은 설비·품목 실적에서 양품 1개당 가동분을 계산한다.
DURATIONS = f"""
with jobs as (
 select w.id,w.item_id,w.qty,w.status,w.planned_on,r.due_date
 from work_order w join production_request r on r.id=w.request_id
 join item i on i.id=r.item_id join customer c on c.id=r.customer_id
 where w.equipment_code=%(eq)s and w.status in ('발행','진행') and r.status<>'취소'
 and {intelligence.SAMPLE_SQL}=%(sample)s
), rates as (
 select w.item_id,percentile_cont(.5) within group(order by d.run_minutes/d.good_qty) as minutes
 from production_daily d join work_order w on w.id=d.work_order_id
 join production_request r on r.id=w.request_id join customer c on c.id=r.customer_id
 join item i on i.id=r.item_id
 where d.equipment_code=%(eq)s and d.work_date between current_date-180 and current_date-1
 and d.run_minutes>0 and d.good_qty>0 and w.status<>'취소' and r.status<>'취소'
 and {intelligence.SAMPLE_SQL}=%(sample)s
 group by w.item_id having count(*)>=3
)
select j.id,j.status,j.due_date-current_date as days,j.planned_on>current_date as future,
 j.qty-coalesce(sum(d.good_qty),0) units,rates.minutes
from jobs j left join production_daily d on d.work_order_id=j.id
left join rates on rates.item_id=j.item_id
group by j.id,j.qty,j.status,j.due_date,j.planned_on,rates.minutes
"""


def cost(jobs, start=0):
    total = 0
    for job in jobs:
        start += job["duration"]
        total += max(0, start-job["deadline"])
    return total


def optimize(jobs, start=0):
    """단일 설비, 중단 없는 작업. 동일한 작업 집합의 완료 시각은 순서와 무관하다."""
    if len(jobs) > 12:
        choices = [jobs, sorted(jobs, key=lambda j: j["deadline"]),
                   sorted(jobs, key=lambda j: j["duration"]),
                   sorted(jobs, key=lambda j: j["deadline"]-j["duration"])]
        return min(choices, key=lambda seq: cost(seq, start))
    best = {0: (0, ())}
    for mask in range(1, 1 << len(jobs)):
        ids = [i for i in range(len(jobs)) if mask & (1 << i)]
        end = start + sum(jobs[i]["duration"] for i in ids)
        options = []
        for i in ids:
            prior, order = best[mask ^ (1 << i)]
            options.append((prior+max(0, end-jobs[i]["deadline"]), order+(i,)))
        best[mask] = min(options)
    return [jobs[i] for i in best[(1 << len(jobs))-1][1]]


def schedule(cur, picked, sample, capacity, fallback):
    cur.execute(DURATIONS, dict(eq=picked["code"], sample=sample, re=intelligence.SAMPLE))
    records = {r["id"]: r for r in cur.fetchall()}
    from . import presses
    live = presses.snapshot(cur,picked["code"]) if picked["code"] in presses.PRESSES else None
    active, waiting = [], []
    deferred = 0
    for row in picked["rows"]:
        rec = records.get(row["id"])
        if not rec or rec["units"] <= 0:
            continue
        measured = bool(live and live["job"]["id"]==row["id"] and live["minutes"])
        running = measured or rec["status"] == "진행"
        if rec["future"] and not running:
            deferred += 1
            continue
        duration = max(1, ceil(float(rec["units"])*rec["minutes"])) if rec["minutes"] else fallback
        if measured:
            duration = live["minutes"]
        job = dict(measured=measured,no=row["work_order_no"], pos=row["pos"], duration=duration, running=running,
                   due=row["due_date"], estimated=not measured and not rec["minutes"], deadline=(rec["days"]+1)*capacity)
        (active if running else waiting).append(job)
    before = active+waiting
    after = active+optimize(waiting, sum(j["duration"] for j in active))
    elapsed = 0
    for j in after:
        elapsed += j["duration"]
        j["late"] = max(0, elapsed-j["deadline"])
        j["finish"] = (elapsed-1)//capacity
    return dict(rows=after, load=round(100*elapsed/capacity,1), before=cost(before), after=cost(after), exact=len(waiting)<=12,
                assumed=sum(j["estimated"] for j in after), deferred=deferred)


def analyze(fn, *args):
    try:
        with conn.tx() as cur:
            cur.execute("set transaction read only")
            cur.execute("set local statement_timeout='2500ms'")
            return fn(cur, *args)
    except Exception:
        logging.getLogger(__name__).warning("업무 분석 조회 실패 %s", fn.__name__)
        return None


def usage(cur, role):
    """기존 감사 로그를 월·화면 단위로만 읽는다."""
    from .profiling import SCREENS
    roles = {r.code: r.name for r in rbac.roles()}
    if role not in roles:
        role = ""
    cur.execute("""
        with months as (
          select date_trunc('month',current_date)-n*interval '1 month' as start
          from generate_series(0,11) n
        ), views as (
          select date_trunc('month',logged_at) as start,screen_id,count(*) hits
          from sys_access_log
          where logged_at>=(select min(start) from months) and logged_at<=now()
            and screen_id=any(%(screens)s) and log_type='조회' and result='성공'
            and (%(role)s='' or role_code=%(role)s)
          group by 1,2
        )
        select to_char(m.start,'YYYY-MM') as month,v.screen_id,v.hits
        from months m left join views v using(start) order by m.start,v.screen_id
    """, dict(role=role, screens=list(SCREENS)))
    rows = cur.fetchall()
    months = list(dict.fromkeys(r["month"] for r in rows))
    counts = defaultdict(dict)
    for row in rows:
        if row["screen_id"]:
            counts[row["screen_id"]][row["month"]] = row["hits"]
    screens = [dict(name=sc.name, sid=sid, total=sum(counts[sid].values()),
                    values=[counts[sid].get(m, 0) for m in months]) for sid, sc in SCREENS.items()]
    return dict(roles=roles, role=role, months=months, screens=sorted(screens,key=lambda r:-r["total"]))
