"""납품처(BAS-020) · 출하 배송 정보(SHP-010) · 물류 월마감 엑셀(SHP-030) — D-537 · 2026-12-15 회의 G2."""
import io
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook

from lcomfine.db import conn
from test_dev3_world import World, login


@pytest.fixture(scope="module")
def c():
    return {lid: login(lid) for lid in ("sl", "sh", "admin", "ds")}


@pytest.fixture
def w():
    world = World()
    yield world
    world.close()


def _ship_tos(cid):
    return {r["ship_to_name"]: (r["address"], r["use_yn"]) for r in conn.q(
        "select ship_to_name, address, use_yn from customer_ship_to where customer_id = %s", (cid,))}


def _cust_form(w, **kw):
    cu = conn.q1("select customer_code, customer_name from customer where id = %s", (w.customer_id,))
    return {"customer_code": cu["customer_code"], "customer_name": cu["customer_name"], "use_yn": "Y", **kw}


@pytest.mark.fn("F-BAS-022", "F-BAS-024")
def test_customer_ship_to_lines(c, w):
    r = c["admin"].post(f"/bas/customers/{w.customer_id}", data=_cust_form(w, ship_to="(예시) 1공장=경기 (예시) 1로 · 010-0000-0000\n(예시) 2공장"))
    assert r.status_code == 200
    assert _ship_tos(w.customer_id) == {"(예시) 1공장": ("경기 (예시) 1로 · 010-0000-0000", "Y"), "(예시) 2공장": (None, "Y")}
    assert "납품처 · (예시) 1공장" in c["admin"].get("/bas/customers").text
    for bad in ("=주소만", "(예시) A\n(예시) A"):
        assert c["admin"].post(f"/bas/customers/{w.customer_id}", data=_cust_form(w, ship_to=bad)).status_code == 422
    assert c["admin"].post(f"/bas/customers/{w.customer_id}", data=_cust_form(w, ship_to="(예시) 1공장")).status_code == 200
    assert _ship_tos(w.customer_id) == {"(예시) 1공장": (None, "Y")}       # 빠진 2공장은 쓰인 적이 없어 지운다


@pytest.mark.fn("F-SHP-011", "F-SHP-012", "F-SHP-031")
def test_order_delivery_and_month_end_xlsx(c, w):
    conn.x("insert into customer_ship_to (customer_id, ship_to_name, address, created_by) values (%s, '(예시) 1공장', '(예시) 주소', 'test')",
           (w.customer_id,))
    tid = conn.q1("select id from customer_ship_to where customer_id = %s", (w.customer_id,))["id"]
    lot = w.lot("10")
    due = (date.today() + timedelta(days=5)).isoformat()
    base = {"customer_id": str(w.customer_id), "due_date": due, "stock_id": [str(lot["stock_id"])], "qty": ["4"]}
    assert c["sl"].post("/shp/orders", data={**base, "delivery_fee": "-1"}).status_code == 422
    assert c["sl"].post("/shp/orders", data={**base, "delivery_fee": "abc"}).status_code == 422
    other = conn.q1("select id from customer_ship_to where customer_id <> %s limit 1", (w.customer_id,))
    if other:
        assert c["sl"].post("/shp/orders", data={**base, "ship_to_id": str(other["id"])}).status_code == 422
    r = c["sl"].post("/shp/orders", data={**base, "ship_to_id": str(tid), "delivery_method": "(예시) 택배",
                                          "delivery_ref": "(예시) 123-456", "delivery_fee": "4500"})
    assert r.status_code == 200
    oid, no = r.json()["id"], r.json()["shipment_no"]
    o = conn.q1("select ship_to_id, delivery_method, delivery_ref, delivery_fee from shipment_order where id = %s", (oid,))
    assert (o["ship_to_id"], o["delivery_method"], o["delivery_ref"], int(o["delivery_fee"])) == (tid, "(예시) 택배", "(예시) 123-456", 4500)
    # 수정 — 배송 칸을 보내면 맞추고, 안 보내면 그대로
    upd = {"due_date": due, "stock_id": [str(lot["stock_id"])], "qty": ["4"]}
    assert c["sl"].post(f"/shp/orders/{oid}", data={**upd, "ship_to_id": str(tid), "delivery_method": "(예시) 퀵서비스", "delivery_fee": "12000"}).status_code == 200
    assert c["sl"].post(f"/shp/orders/{oid}", data=upd).status_code == 200
    o = conn.q1("select delivery_method, delivery_fee from shipment_order where id = %s", (oid,))
    assert o["delivery_method"] == "(예시) 퀵서비스" and int(o["delivery_fee"]) == 12000
    assert c["sh"].post(f"/shp/confirm/{oid}/confirm").status_code == 200
    today = date.today().isoformat()
    page = c["admin"].get("/shp/history", params={"no": no, "detail": oid}).text
    assert "(예시) 1공장" in page and "(예시) 퀵서비스" in page and "12,000" in page
    from tests.test_history_ux import Links
    href = next(a["href"] for a in Links(page).links if a.get("data-download") == "shipment-history")
    assert "no=" + no in href
    single = c["sh"].get(href)
    sheet = load_workbook(io.BytesIO(single.content)).active
    assert [r[1] for r in list(sheet.values)[1:-1]] == [no]
    x = c["admin"].get("/shp/history", params={"date_from": today, "date_to": today, "method": "(예시) 퀵서비스", "format": "xlsx"})
    assert x.status_code == 200 and x.headers["content-type"].startswith("application/vnd.openxmlformats")
    ws = load_workbook(io.BytesIO(x.content)).active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][:9] == ("확정 일시", "출하 번호", "거래처 코드", "거래처", "납품처", "배송지 주소", "배송 방법", "송장 번호", "운임 (원)")
    hit = [r for r in rows if r[1] == no]
    assert hit and hit[0][4] == "(예시) 1공장" and hit[0][6] == "(예시) 퀵서비스" and hit[0][8] == 12000
    assert rows[-1][0] == "합계"
    assert c["admin"].get("/shp/history", params={"format": "pdf"}).status_code == 422
    # 출하에 쓰인 납품처는 거래처 폼에서 빼도 지우지 않고 사용 중지
    assert c["admin"].post(f"/bas/customers/{w.customer_id}", data=_cust_form(w, ship_to="", ship_to_sent="1")).status_code == 200
    assert _ship_tos(w.customer_id) == {"(예시) 1공장": ("(예시) 주소", "N")}


def test_month_end_does_not_export_partial_total(c, monkeypatch):
    query = conn.q

    def oversized(sql, params=None):
        if isinstance(params, dict) and params.get('lim') == 20001:
            return [{}] * 20001
        return query(sql, params)

    monkeypatch.setattr(conn, 'q', oversized)
    response = c['sh'].get('/shp/history?format=xlsx')
    assert response.status_code == 422 and '20,000건을 넘습니다' in response.text
