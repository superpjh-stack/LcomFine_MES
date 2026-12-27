import re
from html import unescape

from lcomfine.app import live_map, rbac
from lcomfine.db import conn
from test_dev2_world import login, world, pr

URL = "/guide/ontology?view=live"


def test_live_page_and_permissions():
    admin = login("admin")
    page = admin.get(URL)
    assert page.status_code == 200 and "data-lm-body" in page.text
    assert "no-store" in page.headers["cache-control"]
    assert page.text.count("data-business=") == 13
    assert "불러오지 못했습니다" not in page.text
    sales = login("sl")
    assert sales.get(URL+"&kind=material&q=LOT").status_code == 403
    assert "원자재 LOT</option>" not in sales.get(URL).text
    assert login("ds").get(URL+"&cid=123").status_code == 403
    assert admin.get(URL+"&q="+"x"*151).status_code == 422


def test_live_navigation(world,pr):
    a = login("admin")
    m = world.receive(pr,60)[0]
    world.pass_incoming(pr,m)
    assert world.issue(pr,m,30).status_code == 200
    world.daily(pr,30)
    p = world.product_receive(pr,20)["lot_no"]
    assert pr.post("/qc/product",data={"lot_no":p,"result":"합격"}).status_code == 200
    ship = world.ship(p,9)
    marker = f'data-order="{world.req}"'
    for kind,q in [("customer",world.p+"C"),("request",world.p+"REQ"),("work",world.wo_no),
                   ("product",p),("material",m),("shipment",ship)]:
        page = a.get(URL,params={"view":"live","kind":kind,"q":q,"sample":"1"})
        assert page.status_code == 200 and marker in page.text, kind
        detail = page.text.split(marker)[1].split("</details>")[0]
        assert world.wo_no in detail and m in detail and p in detail and ship in detail
        assert "양품·입고 차이" in detail and "부분 출하" in detail
    assert marker not in a.get(URL+"&kind=request&q="+world.p).text
    assert marker not in a.get(URL+"&sample=1&filter=done&q="+world.p).text
    limited = login("sl").get(URL+"&sample=1&q="+world.p).text
    assert marker in limited and m not in limited
    links = re.findall(r'href="([^"]+)"', detail)
    for link in links:
        if link.startswith("?"):
            check = a.get("/guide/ontology"+unescape(link))
            assert check.status_code==200 and marker in check.text


def test_diagnostics_and_net(world):
    opts = dict(q=world.p, exact=False, cid=None, sample=True, past=False, kind="request",filter="all",page=1)
    access = dict(materials=True,products=True,shipments=True,quality=True,design=True,plate=True)
    with conn.tx() as cur:
        cur.execute("update production_request set due_date=current_date-3,request_date=current_date-5 where id=%s",(world.req,))
        first = live_map.snapshot(cur,opts,access)
        assert first["counts"]["dated"]==first["counts"]["nodaily"]==first["counts"]["order"]==1
        cur.execute("""insert into product_lot(lot_no,item_id,work_order_id,qty)
                       values (%s,%s,%s,100) returning id""",(world.p+"PL",world.fg,world.wo))
        lot = cur.fetchone()["id"]
        cur.execute("""insert into shipment_order(shipment_no,customer_id,due_date,status,confirmed_at)
                       values (%s,%s,current_date-3,'확정',current_date-4) returning id""",(world.p+"SH",world.cust))
        oid = cur.fetchone()["id"]
        for loc in (world.loc1,world.loc2):
            cur.execute("""insert into shipment_line(shipment_order_id,product_lot_id,location_id,qty)
                           values (%s,%s,%s,50)""",(oid,lot,loc))
        for qty in (-15,5):
            cur.execute("""insert into shipment_adjust(shipment_order_id,kind,qty,reason)
                           values (%s,'정정',%s,'test')""",(oid,qty))
        report = live_map.snapshot(cur,opts,access)
        r = report["rows"][0]
        assert r["net"]==90 and r["ontime"]==100 and r["late"] and not r["risk"]
        assert report["counts"]["all"] == sum(report["counts"][s] for s in live_map.STAGES) == 1
        cur.execute("update production_request set status='취소' where id=%s",(world.req,))
        assert not live_map.snapshot(cur,opts,access)["rows"]
        cur.connection.rollback()

def test_personal_deny_before_read(monkeypatch):
    from types import SimpleNamespace
    import pytest
    from fastapi import HTTPException

    user = rbac.User(1,"limited","limited","SL","영업부","정상",{"TRK-010":"-"})
    monkeypatch.setattr(live_map.planning, "analyze", lambda *args: pytest.fail("권한 검사 전에 조회함"))
    with pytest.raises(HTTPException) as denied:
        live_map.context(SimpleNamespace(query_params={}), user)
    assert denied.value.status_code == 403


def test_unavailable_and_period():
    a = login("admin")
    page = a.get(URL+"&period=past&sample=1")
    assert "기한 내 수량 충족" in page.text
    assert a.get(URL+"&kind=customer&cid=-1").status_code == 422
    assert a.get(URL+"&sample=1&q=%25%27%25").status_code == 200
    assert "지난 365일 수주 연결 진단" in a.get("/rpt/order-flow?analysis=risk").text


def test_map_refresh_does_not_extend_session(monkeypatch):
    from lcomfine.app import auth

    a = login("admin")
    touches = []
    monkeypatch.setattr(auth,"touch_session",lambda req: touches.append(req.url.path))
    assert a.get(URL,headers={"X-Requested-With":"map-refresh"}).status_code == 200
    assert not touches
    assert a.get(URL).status_code == 200
    assert touches == ["/guide/ontology"]
