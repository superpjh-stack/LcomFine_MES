# tests/test_shipping_flow_ux.py — 출하실 흐름 사용성(D-539 · 출하실 점검 2026-12-20):
# 출하 확정에서 막힌 LOT 를 들고 판정 · 재고 · 할당 수정으로, 확정한 출하를 들고 이력 · 역추적 · 반품·정정 · 거래처 · 출하 대비 수금으로.
# 권한 없는 화면은 가리키지 않는다. 준비물은 test_dev3_shp 의 것을 그대로 쓴다.
from datetime import date

import pytest

from test_dev3_shp import _order, c, w  # noqa: F401


def _review(text: str) -> str:
    return text.split('id="shipment-review"', 1)[1].split("</section>", 1)[0]


@pytest.mark.fn("F-SHP-022")
def test_blocked_lot_leads_to_judgement_stock_and_allocation(c, w):
    unjudged = w.lot("10", judge=None, status="가용")
    r = _order(c["sl"], w, [(unjudged["stock_id"], "2")])
    oid, no = r.json()["id"], r.json()["shipment_no"]
    page = c["sh"].get("/shp/confirm", params={"no": no})
    assert page.status_code == 200
    box = _review(page.text)
    assert f"/qc/product?lot={unjudged['lot_no']}" in box                       # 이 LOT 의 판정
    assert f"/inv/stock?lot={unjudged['lot_no']}&amp;exact=1" in box            # 이 LOT 의 재고
    assert f"/shp/orders?edit={oid}" in box and "할당 수정" in box               # 다른 LOT 로 바꾸기
    # 영업부는 SHP-020 조회 · QC-020 칸 없음 → 판정 링크는 없다(재고 · 할당 수정은 있다)
    sl = _review(c["sl"].get("/shp/confirm", params={"no": no}).text)
    assert "/qc/product" not in sl and f"/inv/stock?lot={unjudged['lot_no']}" in sl and f"/shp/orders?edit={oid}" in sl


@pytest.mark.fn("F-SHP-022")
def test_ready_order_has_no_fix_links(c, w):
    lot = w.lot("10")
    no = _order(c["sl"], w, [(lot["stock_id"], "2")]).json()["shipment_no"]
    box = _review(c["sh"].get("/shp/confirm", params={"no": no}).text)
    assert "/qc/product?lot=" not in box and "할당 수정" not in box and "확인한 출하 확정" in box


@pytest.mark.fn("F-SHP-022")
def test_confirm_lists_link_request_history_and_trace(c, w):
    lot = w.lot("10")
    r = _order(c["sl"], w, [(lot["stock_id"], "2")], request_no=w.request_no)
    oid, no = r.json()["id"], r.json()["shipment_no"]
    pending = c["sh"].get("/shp/confirm", params={"no": no, "overview": "1"}).text
    assert f"/trk/orders?request={w.request_no}" in pending.split('id="confirm-targets"', 1)[1]
    assert c["sh"].post(f"/shp/confirm/{oid}/confirm").status_code == 200
    done = c["sh"].get("/shp/confirm", params={"no": no}).text.split('id="confirmed-shipments"', 1)[1]
    assert f"/shp/history?no={no}&amp;detail={oid}#shipment-history-detail" in done
    assert f"/lot/backward?shipment_no={no}" in done


@pytest.mark.fn("F-SHP-031")
def test_history_detail_leads_to_adjust_customer_and_collection(c, w):
    lot = w.lot("10")
    r = _order(c["sl"], w, [(lot["stock_id"], "5")], request_no=w.request_no)
    oid, no = r.json()["id"], r.json()["shipment_no"]
    assert c["sh"].post(f"/shp/confirm/{oid}/confirm").status_code == 200
    ym = date.today().strftime("%Y-%m")
    page = c["sh"].get("/shp/history", params={"no": no, "detail": oid})
    assert page.status_code == 200
    box = page.text.split('id="shipment-history-detail"', 1)[1].split("</section>", 1)[0]
    assert f"/shp/confirm?no={no}&amp;adjust={oid}&amp;overview=1#shipment-adjustment" in box and "반품·정정 등록" in box
    assert f"/trk/customers?customer={w.customer_id}" in box
    assert f"/col/shipment-vs-collection?ym_from={ym}&amp;ym_to={ym}&amp;customer={w.customer_id}" in box
    assert f"/trk/orders?request={w.request_no}" in box
    # 그 링크가 실제로 반품·정정 기록 칸을 연다
    adj = c["sh"].get("/shp/confirm", params={"no": no, "adjust": oid, "overview": "1"})
    assert adj.status_code == 200 and 'id="shipment-adjustment"' in adj.text
    # 경영진은 SHP-030 조회 · SHP-020 칸 없음 → 반품·정정 링크 없음 · 조회만 부서는 「반품·정정 기록 보기」
    ex = c["ex"].get("/shp/history", params={"no": no, "detail": oid}).text
    assert "/shp/confirm?no=" not in ex
    assert "반품·정정 기록 보기" in c["ac"].get("/shp/history", params={"no": no, "detail": oid}).text


@pytest.mark.fn("F-SHP-013")
def test_order_list_links_request_and_confirmed_history(c, w):
    lot = w.lot("10")
    r = _order(c["sl"], w, [(lot["stock_id"], "5")], request_no=w.request_no)
    oid, no = r.json()["id"], r.json()["shipment_no"]
    params = {"customer": str(w.customer_id)}
    rows = c["sh"].get("/shp/orders", params=params).text.split('id="shipment-orders"', 1)[1]
    assert f"/trk/orders?request={w.request_no}" in rows and f"/shp/history?no={no}" not in rows
    assert c["sh"].post(f"/shp/confirm/{oid}/confirm").status_code == 200
    rows = c["sh"].get("/shp/orders", params=params).text.split('id="shipment-orders"', 1)[1]
    assert f"/shp/history?no={no}&amp;detail={oid}#shipment-history-detail" in rows


@pytest.mark.fn("F-HOME-011", "F-SHP-022", "F-SHP-021")
def test_shipping_home_queue_review_and_return(c, w):
    import json
    from html import unescape
    from lcomfine.db import conn
    from tests.test_history_ux import Links

    sh = c["sh"]
    lot = w.lot("10")
    ship_to = conn.q1("""insert into customer_ship_to (customer_id, ship_to_name, address, created_by)
                         values (%s, '현장납품처', '주소', 'test') returning id""", (w.customer_id,))
    out = _order(c["sl"], w, [(lot["stock_id"], "4")], due_date=date.today().isoformat(),
                 ship_to_id=str(ship_to["id"]), delivery_method="직배송").json()
    no, oid = out["shipment_no"], out["id"]
    queue = "/shp/confirm?queue=1"
    home = unescape(sh.get("/", params={"task": "sh_wait_confirm", "q": f"{no} 현장납품처 직배송"}).text)
    direct = f"{queue}&no={no}#shipment-review"
    assert f'href="{queue}"' in home and direct in home
    listing = sh.get(queue).text
    assert no in listing and "오늘 납기" in listing and 'id="confirmed-shipments"' not in listing
    review = sh.get(direct).text
    assert "현장납품처" in _review(review) and "직배송" in _review(review)
    assert 'name="queue" value="1"' in _review(review)
    back = next(a["href"] for a in Links(review).links if "overview=1" in a.get("href", ""))
    assert "queue=1" in back and "no=" not in back
    mismatch = sh.get(queue, params={"queue": 1, "review": oid, "no": no, "readiness": "blocked"}).text
    assert 'id="shipment-review"' not in mismatch and "선택한 준비 상태" in mismatch
    saved = sh.post(f"/shp/confirm/{oid}/confirm", data={"queue": "1"},
                    headers={"accept": "text/html"}, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers["location"] == queue
    returned = sh.get(saved.headers["location"]).text
    flash = json.loads(unescape(returned.split('data-flash="', 1)[1].split('"', 1)[0]))
    assert flash["kind"] == "ok" and no in flash["message"] and "확정했습니다" in flash["message"]
    assert no not in returned.split('id="confirm-targets"', 1)[1].split("</section>", 1)[0]
    assert no in sh.get("/shp/confirm", params={"no": no}).text
    assert direct not in unescape(sh.get("/", params={"task": "sh_wait_confirm", "q": no}).text)


@pytest.mark.fn("F-SHP-022")
def test_picking_per_location_links_and_permissions(c, w):
    lots = [w.lot("10"), w.lot("12")]
    no = _order(c["sl"], w, [(lot["stock_id"], "2") for lot in reversed(lots)]).json()["shipment_no"]
    box = _review(c["sh"].get("/shp/confirm", params={"no": no}).text)
    assert box.count('required form="shipment-final" data-pick-line') == 2
    assert 'id="shipment-final"' in box and '0 / 2행 확인' in box
    first, second = sorted(lot["lot_no"] for lot in lots)
    assert box.index(first) < box.index(second)
    for lot in lots:
        assert f'detail={lot["stock_id"]}#stock-detail' in box
    readonly = _review(c["sl"].get("/shp/confirm", params={"no": no}).text)
    assert 'data-pick-line' not in readonly and 'id="shipment-final"' not in readonly


@pytest.mark.fn("F-SHP-021", "F-SHP-022")
def test_confirmation_receipt_history_and_stock(c, w, monkeypatch):
    from tests.test_history_ux import Links

    sh = c["sh"]
    lots = [w.lot("10"), w.lot("7")]
    out = _order(c["sl"], w, [(lots[0]["stock_id"], "4"), (lots[1]["stock_id"], "7")]).json()
    oid, no = out["id"], out["shipment_no"]
    receipt = sh.post(f"/shp/confirm/{oid}/confirm", headers={"accept": "text/html"},
                      follow_redirects=True).text
    assert "출하 확정 완료" in receipt and "LOT 2행 · 합계 11.000만큼" in receipt
    assert "선택한 출하는 현재 조회 조건" not in receipt
    href = f"/shp/history?no={no}&detail={oid}#shipment-history-detail"
    assert href in [a.get("href") for a in Links(receipt).links]
    detail = sh.get(href).text.split('id="shipment-history-detail"', 1)[1].split("</section>", 1)[0]
    assert detail.count('>일치</span>') == 2
    for lot, remaining in zip(lots, (6, 0)):
        sid = lot["stock_id"]
        stock = w.stock(sid)
        assert stock["qty"] == remaining and stock["allocated_qty"] == 0
        link = next(a["href"] for a in Links(detail).links if f"detail={sid}#stock-detail" in a.get("href", ""))
        assert 'id="stock-detail"' in sh.get(link).text
    assert "출하 확정 완료" not in sh.get("/shp/confirm").text

    # 실제 원장은 건드리지 않고 조회 결과만 바꿔 예외 표시를 확인한다.
    from lcomfine.db import conn
    query = conn.q

    def incomplete_moves(sql, *args, **kwargs):
        rows = query(sql, *args, **kwargs)
        if "sum(qty) as deducted" in sql:
            return [dict(rows[0], deducted=1)]
        return rows

    monkeypatch.setattr(conn, "q", incomplete_moves)
    warnings = sh.get(href).text
    assert "수량 불일치" in warnings and "차감 기록 없음" in warnings
