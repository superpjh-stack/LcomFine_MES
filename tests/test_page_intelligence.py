import re
from time import monotonic
from uuid import uuid4

from lcomfine.app import profiling
from lcomfine.db import conn
from test_dev1_common import make_customer, make_request, make_item, cleanup
from test_dev2_world import login as client


def test_profile_access_and_refresh(monkeypatch):
    m = profiling.Monitor()
    monkeypatch.setattr(profiling, "monitor", m)
    admin = client("admin")
    assert client("sl").get("/sys/logs?tab=profile").status_code == 403
    for sid in profiling.PILOT:
        url = profiling.SCREENS[sid].path
        page = admin.get(url)
        assert page.status_code == 200, sid
        assert "납기 우선 확인" in page.text and "추천 조회 지연" not in page.text
        token = re.search('data-page-ticket="([^"]+)"', page.text)[1]
        for _ in range(2):
            assert admin.post("/internal/page-ready", headers={"X-Ready-Ms":"420","X-Page-Ticket":token}).status_code == 204
        assert "data-page-ticket" not in admin.get(url, headers={"X-Requested-With":"progress-refresh"}).text
    assert all((r["views"], r["auto"], r["gets"], r["p75"]) == (1,1,1,420)
               for r in m.report(1, True)["rows"])
    res = admin.post("/wo/requests", headers={"Accept":"text/html"}, follow_redirects=False)
    assert res.status_code == 303
    assert m.report(1, True)["rows"][0]["failed"] == 1
    assert "420 ms" in admin.get("/sys/logs?tab=profile").text


def test_alert_windows():
    m = profiling.Monitor()
    for age in (1200, 300):
        assert not m.report(1,True)["rows"][0]["alarms"]
        for i in range(30):
            m.events.append(profiling.Event(monotonic()-age,"WO-010","get",2100))
            m.events.append(profiling.Event(monotonic()-age,"WO-010","save",25,"입력·업무" if i<2 else ""))
    assert m.report(1,True)["rows"][0]["alarms"] == ["응답 지연","저장 실패"]


def test_manual_action():
    prefix = "INT" + uuid4().hex[:10]
    admin = client("admin")
    try:
        customer = make_customer(prefix)["id"]
        item = make_item(prefix)["id"]
        req = make_request(prefix, customer_id=customer, item_id=item, due="current_date-9999")
        url = f"/mgt/issues/due:WO-010:{req['id']}/actions"
        data = {"action_text":"q="+req["request_no"]+"|수주 확인 대기"}
        assert admin.post(url,data=data).status_code == 422
        conn.x("update customer set customer_name=%s where id=%s",(prefix,customer))
        conn.x("update item set item_name=%s where id=%s",(prefix,item))
        page = admin.get("/wo/requests")
        assert url in page.text
        data["action_text"] = re.search('name="action_text" value="(q='+req["request_no"]+'[^"]+)"', page.text)[1]
        assert client("sh").post(url,data=data).status_code == 403
        assert admin.post(url,data={"action_text":"stale"}).status_code == 422
        assert admin.post(url,data=data).status_code == 200
        assert admin.post(url,data=data).status_code == 422
        assert conn.q1("select count(*) n from management_action where action_text like %s",(prefix+"%",))["n"] == 1
    finally:
        conn.x("delete from management_action where action_text like %s",(prefix+"%",))
        conn.x("delete from management_issue where title like %s",(prefix+"%",))
        cleanup(prefix)


def test_split_jobs_and_shipment_adjustments():
    from lcomfine.app import intelligence, rbac
    from test_dev2_world import World

    user = rbac.User(1, "tester", "tester", "ADM", "관리자", "정상")
    w = World()
    try:
        with conn.tx() as cur:
            def results(sid="RPT-070"):
                return intelligence.suggestions(cur, user, sid, sample=True, rid=w.req)

            assert not results()
            cur.execute("update production_request set due_date=current_date+3 where id=%s", (w.req,))
            assert results()[0]["sid"] == "MAT-020"
            assert not intelligence.suggestions(cur, user, "RPT-070", rid=w.req)
            cur.execute("""insert into product_lot(lot_no,item_id,work_order_id,qty)
                           values (%s,%s,%s,100) returning id""", (w.p+"LOT",w.fg,w.wo))
            lot = cur.fetchone()["id"]
            cur.execute("""insert into lot_stock(lot_kind,lot_id,location_id,qty,status)
                           values ('제품',%s,%s,100,'검사대기')""", (lot,w.loc1))
            assert results()[0]["sid"] == "QC-020"
            restricted = rbac.User(2, "limited", "limited", "PR", "생산부", "정상", {"QC-020": "-"})
            assert not intelligence.suggestions(cur, restricted, "QC-020", sample=True, rid=w.req)
            for n,status in enumerate(("지시","확정")):
                cur.execute("""insert into shipment_order(shipment_no,customer_id,due_date,status,confirmed_at,confirmed_by)
                               values (%s,%s,current_date,%s,%s,%s) returning id""",
                            (w.p+str(n),w.cust,status,"now" if n else None,"sh" if n else None))
                oid = cur.fetchone()["id"]
                for loc in (w.loc1,w.loc2):
                    cur.execute("""insert into shipment_line(shipment_order_id,product_lot_id,location_id,qty)
                                   values (%s,%s,%s,50)""",(oid,lot,loc))
                if not n:
                    assert results()[0]["sid"] == "SHP-020"
            assert not results()
            for qty in (-12,2):
                cur.execute("""insert into shipment_adjust(shipment_order_id,kind,qty,reason)
                               values (%s,'정정',%s,'test')""",(oid,qty))
            assert results()[0]["remaining"] == 10
            assert not results()[0]["assign"]
            cur.connection.rollback()
    finally:
        w.cleanup()
