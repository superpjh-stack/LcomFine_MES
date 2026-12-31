"""설비별 현황 및 작업자 보완 기록."""
from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool

from ...db import conn
from .. import presses as m, rbac, templating
from ..util import http
from ..util.forms import bad

router = APIRouter()
URL="/prd/presses"


@router.get(URL)
def board(request: Request, eq: str="", history: int=0, user=rbac.require_screen("PRD-010")):
    if eq and eq not in m.PRESSES:
        raise http.not_found()
    now=datetime.now(m.KST)
    selected=stats=setup=rate=None
    orders,events,conditions=[],[],[]
    with conn.tx() as cur:
        cards={code:m.snapshot(cur,code,now=now) for code in m.PRESSES}
        if eq:
            selected=m.snapshot(cur,eq,history,now) if history else cards[eq]
            if history and not selected:
                raise http.not_found()
            cur.execute("""select w.work_order_no,i.item_name from work_order w join item i on i.id=w.item_id
                           where w.equipment_code=%s and w.status in ('진행','발행') order by w.planned_on,w.id""",(eq,))
            orders=cur.fetchall()
            cur.execute("""select e.*,w.work_order_no from press_event e left join work_order w on w.id=e.work_order_id
                           where e.equipment_code=%s order by e.observed_at desc,e.id desc limit 30""",(eq,))
            events=cur.fetchall()
            if selected and selected["job"]["id"]:
                job=selected["job"]
                stats=m.durations(cur,eq,job["id"])
                data=selected["data"]
                if "change" in data and "printing" in data:
                    setup=round((m.timestamp(data["printing"])-m.timestamp(data["change"])).total_seconds()/60,1)
                if "good" in data and data.get("used"):
                    rate=round(100*data["good"]/data["used"],1)
                cur.execute("""select e.*,w.work_order_no from press_event e join work_order w on w.id=e.work_order_id
                    where w.item_id=%s and readings ?| array['stations','tensions','colors','job']
                    order by observed_at desc,e.id desc limit 20""",(job["item_id"],))
                conditions=cur.fetchall()
    return templating.render(request,"prd/presses.html",dict(
        machines=m.PRESSES,cards=cards,eq=eq,selected=selected,stats=stats,orders=orders,events=events,
        conditions=conditions,setup=setup,rate=rate,history=history,sources=m.SOURCES,
        labels=m.LABELS,states=m.STATES,numbers=m.NUMBERS,times=m.TIMES,token=uuid4().hex,
        observed=now.strftime("%Y-%m-%dT%H:%M:%S"),age=m.MAX_AGE,kst=m.KST),screen_id="PRD-010")


def store(frame,actor):
    with conn.tx() as cur:
        return m.ingest(cur,frame,"manual",actor)


@router.post(URL)
async def manual(request: Request,user=rbac.require_fn("F-PRD-011")):
    form=await request.form()
    try:
        data={}
        for key in m.LABELS:
            if key in ("stations","tensions"):
                keys=("station","color","pressure","unit") if key=="stations" else ("zone","actual","set","unit")
                cols=[form.getlist(key+"_"+k) for k in keys]
                rows=[dict(zip(keys,row)) for row in zip(*cols,strict=True) if any(row)]
                if rows:
                    data[key]=rows
                continue
            value=str(form.get(key,"")).strip()
            if not value:
                continue
            if key in m.TIMES:
                value=datetime.fromisoformat(value).replace(tzinfo=m.KST).isoformat()
            data[key]=value
        at=datetime.fromisoformat(str(form.get("observed",""))).replace(tzinfo=m.KST)
        frame=dict(equipment=form.get("equipment"),work_order_no=form.get("work_order_no") or None,
                   event_key=form.get("event_key"),observed_at=at.isoformat(),readings=data)
        ok=await run_in_threadpool(store,frame,user.login_id)
    except (ValueError,OverflowError,RecursionError) as ex:
        raise bad("설비 운영",str(ex)) from None
    from urllib.parse import quote
    return http.saved(request,"관측값을 기록했습니다." if ok else "이미 저장된 기록입니다.",
                      back=URL+"?eq="+quote(frame["equipment"]),data={"inserted":ok})
