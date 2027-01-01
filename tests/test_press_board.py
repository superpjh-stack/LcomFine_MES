from datetime import datetime,timedelta,date
import pytest
from test_dev1_common import client,cleanup,uniq,make_customer,make_request,make_order,make_item
from lcomfine.app import presses as m,planning
from lcomfine.db import conn

URL="/prd/presses"


@pytest.fixture
def job():
    p="TEST-"+uniq("press")
    item=make_item(p)
    rq=make_request(p,customer_id=make_customer(p)["id"],item_id=item["id"])
    eq="닐피터4"
    wo=make_order(p,request_id=rq["id"],item_id=item["id"],equipment_code=eq,status="진행")
    try:
        yield eq,wo,p
    finally:
        conn.x("delete from press_event where event_key like %s",(p+"%",))
        cleanup(p)


def test_hybrid_and_schedule(job):
    eq,w,p=job
    now=datetime.now(m.KST)-timedelta(seconds=1)
    def frame(key,at,**values):
        return dict(equipment=eq,work_order_no=w["work_order_no"],observed_at=at.isoformat(),event_key=p+key,readings=values)
    with conn.tx() as cur:
        def put(source,key,at,**v):
            return m.ingest(cur,frame(key,at,**v),source,"test")
        assert put("maker","1",now-timedelta(seconds=40),state="정지")
        assert put("maker","2",now-timedelta(seconds=20),state="가동",speed=100,good=150)
        assert put("encoder","3",now,speed=200,unwind=2400,used=600)
        assert not put("encoder","3",now,speed=200,unwind=2400,used=600)
        assert put("qc","4",now,good=500,loss=100)
        assert put("manual","5",now,target=2400,stations=[dict(station="1",color="K",pressure=12,unit="N")])
        assert put("sensor","6",now,tensions=[dict(zone="A",actual=20,set=21,unit="N")])
        x=m.snapshot(cur,eq)
        assert x["minutes"]==19 and x["data"]["speed"]==100 and x["data"]["good"]==500
        assert x["data"]["unwind"]==2400 and x["data"]["tensions"][0]["actual"]==20
        assert m.snapshot(cur,eq,now=now+timedelta(minutes=3))["minutes"] is None
        stats=m.durations(cur,eq,w["id"])
        assert stats["정지"]["seconds"]==20 and stats["정지"]["entries"]==1
        row=planning.schedule(cur,dict(code=eq,rows=[dict(id=w["id"],work_order_no=w["work_order_no"],
                 pos=1,due_date=date.today())]),True,480,60)["rows"][0]
        assert row["duration"]==19 and row["measured"]
    c=client("pr")
    page=c.get(URL,params=dict(eq=eq))
    assert page.status_code==200 and "인압 설정" in page.text and w["work_order_no"] in page.text
    assert "Gallus EMS 430" in page.text and "Nilpeter FA 17" in page.text
    assert 'href="/prd/presses" aria-current="page">설비운영관리</a>' in page.text
    assert 'class="side__press"' in c.get("/").text
    assert 'class="side__press"' not in client("sl").get("/").text
    assert client("sl").get(URL).status_code==403
    assert client("sl").post(URL,data={}).status_code==403
    a=dict(equipment=eq,work_order_no=w["work_order_no"],observed=now.replace(tzinfo=None).isoformat(),
           event_key=p+"manual",job="테스트",stations_station="1",stations_color="Y",stations_pressure="12",stations_unit="N")
    assert c.post(URL,data=a).json()["inserted"]
    assert not c.post(URL,data=a).json()["inserted"]
    assert c.post(URL,data=dict(a,equipment="갈루스1")).status_code==422
    assert not conn.q("select id from production_daily where work_order_id=%s",(w["id"],))


@pytest.mark.parametrize("key",["good","loss","state","tensions","stations","colors"])
def test_encoder_limit(key):
    with pytest.raises(ValueError):
        m.clean({key:1},"encoder",datetime.now(m.KST))


def test_machine_without_work(job):
    eq,w,p=job
    assert len(m.PRESSES)==8
    with conn.tx() as cur:
        for code in m.PRESSES:
            a=dict(equipment=code,event_key=p+code,observed_at=datetime.now(m.KST).isoformat(),readings=dict(state="에러"))
            m.ingest(cur,a,"sensor","test")
            s=m.snapshot(cur,code)
            assert s["state"]=="에러" and s["minutes"] is None
            with pytest.raises(ValueError):
                m.ingest(cur,dict(a,readings={"good":5}),"qc","test")
