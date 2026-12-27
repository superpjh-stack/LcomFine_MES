from datetime import date, timedelta
from itertools import permutations
from random import Random

from lcomfine.app import planning, rbac
from lcomfine.db import conn
from test_dev2_world import World, login


def test_forecast_holdout_and_suppression():
    rows = []
    for i in range(100):
        start = date(2025, 1, 1)+timedelta(days=i)
        lead = 10 if i%2 else 1
        rows.append(dict(request_date=start, due_date=start+timedelta(days=lead),
                         lead_days=lead, qty=50, late=lead==1, days=-1))
    assert planning.forecast(rows[:59])["reason"]
    one_class = planning.forecast([dict(r, late=True) for r in rows])
    assert one_class["reason"] and one_class["ontime"] == 0 and one_class["delayed"] == 100
    for lead in (10,1):
        rows.append(dict(id=lead, days=1, qty=50, lead_days=lead))
    result = planning.forecast(rows)
    assert result["loss"] < result["baseline"]
    assert result["train"] < 80
    high, low = result["scores"]
    assert high["id"] == 1 and high["probability"] > low["probability"]
    for r in rows[80:100]:
        r["late"] = not r["late"]
    assert not planning.forecast(rows)["scores"]


def test_schedule_minimum():
    rng = Random(69)
    for n in (0,1,5,7,13,50):
        jobs = [dict(id=i,duration=rng.randrange(1,80),deadline=rng.randrange(-10,200)) for i in range(n)]
        best = planning.optimize(jobs, 35)
        assert sorted(j["id"] for j in best) == list(range(n))
        assert planning.cost(best,35) <= planning.cost(jobs,35)
        if n <= 7:
            assert planning.cost(best,35) == min(planning.cost(p,35) for p in permutations(jobs))


def test_analysis_pages():
    admin = login("admin")
    sl = login("sl")
    assert sl.get("/rpt/summary?analysis=trend").status_code == 403
    assert sl.get("/wo/sequence?eq=EQ01&analysis=sequence").status_code == 403
    for path, title in (("/rpt/summary?analysis=trend","기한 준수율"),
                        ("/rpt/order-flow?analysis=risk","납기 지연 예측"),
                        ("/rpt/order-flow?analysis=risk&insight_mode=sample","샘플 전용")):
        page = admin.get(path)
        assert page.status_code == 200 and title in page.text
        assert "자료를 불러오지 못했습니다" not in page.text
    assert admin.get("/wo/sequence?eq=EQ01&analysis=sequence&capacity=0").status_code == 422


def test_sample_and_schedule_readonly():
    w = World()
    try:
        admin = login("admin")
        url = "/wo/sequence?eq=EQ01&analysis=sequence"
        def panel(url):
            page = admin.get(url)
            assert page.status_code == 200
            return page.text.split('<section class="decision">')[1].split('</section>')[0]
        assert w.wo_no not in panel(url)
        assert w.wo_no in panel(url+"&insight_mode=sample")
        assert not conn.q("select * from work_sequence where work_order_id=%s",(w.wo,))
        with conn.tx() as cur:
            cur.execute("update production_request set due_date=current_date where id=%s",(w.req,))
            cur.execute("""insert into production_daily(work_order_id,work_date,equipment_code,produced_qty,good_qty,run_minutes)
                           select %s,current_date-n,'EQ01',10,10,20 from generate_series(1,3) n""",(w.wo,))
            plan = planning.schedule(cur,dict(code="EQ01",rows=[dict(id=w.wo,work_order_no=w.wo_no,
                 pos=1,due_date=date.today())]),True,480,60)
            assert plan["rows"][0]["duration"] == 140
            cur.execute(planning.ORDERS,dict(re=planning.intelligence.SAMPLE,sample=True))
            assert w.req in {r["id"] for r in cur.fetchall()}
            cur.execute(planning.ORDERS,dict(re=planning.intelligence.SAMPLE,sample=False))
            assert w.req not in {r["id"] for r in cur.fetchall()}
            cur.connection.rollback()
    finally:
        w.cleanup()


def test_trend_aggregation():
    user = rbac.User(1,"test","test","ADM","관리자","정상")
    with conn.tx() as cur:
        before = planning.trends(cur,user,"PR")
        cur.execute("""insert into management_issue(issue_key,severity,title,evidence,source_screen,owner_role)
                       values ('plan'||txid_current(),'주의','test','{}','WO-030','PR') returning id""")
        issue = cur.fetchone()["id"]
        cur.execute("""insert into management_action(issue_id,owner_role,due_date,action_text,status,created_at,completed_at)
                       values (%s,'PR',current_date-2,'ok','완료',now()-interval '4 days',now()-interval '3 days'),
                              (%s,'PR',current_date-2,'late','진행',now()-interval '4 days',null),
                              (%s,'PR',current_date-2,'skip','취소',now()-interval '4 days',null)""",(issue,issue,issue))
        after = planning.trends(cur,user,"PR")
        for k,v in dict(total=2,done=1,timely=1,overdue=1,hours=24).items():
            assert after["departments"]["PR"][k] == before["departments"].get("PR",{}).get(k,0)+v
        assert len(after["monthly"]) == 12
        cur.connection.rollback()

def test_usage_admin_only():
    url = "/sys/logs?tab=profile&period=year&role=SL"
    assert login("sl").get(url).status_code == 403
    response = login("admin").get(url)
    assert response.status_code == 200 and "WO-010 ·" in response.text
    assert response.text.count('<th scope="row">') == 70


def test_late_label_uses_due_date():
    w = World()
    try:
        with conn.tx() as cur:
            cur.execute("""update production_request set request_date=current_date-9,
                           due_date=current_date-2 where id=%s""",(w.req,))
            cur.execute("""insert into product_lot(lot_no,item_id,work_order_id,qty)
                           values (%s,%s,%s,100) returning id""",(w.p+"LOT",w.fg,w.wo))
            lot = cur.fetchone()["id"]
            cur.execute("""insert into shipment_order(shipment_no,request_id,customer_id,due_date,status,confirmed_at)
                           values (%s,%s,%s,current_date-2,'확정',current_date-2) returning id""",
                        (w.p+"SH",w.req,w.cust))
            oid = cur.fetchone()["id"]
            cur.execute("""insert into shipment_line(shipment_order_id,product_lot_id,location_id,qty)
                           values (%s,%s,%s,100)""",(oid,lot,w.loc1))
            cur.execute("""insert into shipment_adjust(shipment_order_id,kind,qty,reason)
                           values (%s,'반품',-30,'test')""",(oid,))
            cur.execute(planning.ORDERS,dict(re=planning.intelligence.SAMPLE,sample=True))
            row = next(r for r in cur.fetchall() if r["id"]==w.req)
            assert not row["late"] and row["remaining"] == 30
            cur.connection.rollback()
    finally:
        w.cleanup()
