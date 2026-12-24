import re
from urllib.parse import parse_qs, urlsplit

from lcomfine.db import conn
from tests.test_dev2_world import pr, sh, sl, world  # noqa: F401
from tests.test_history_ux import Links


def test_stock_summary_locations_and_filter_preservation(world, pr, sl):
    (lot,) = world.receive(pr, 50)
    world.pass_incoming(pr, lot)
    moved = pr.post('/inv/moves', data={'lot_kind': '원자재', 'lot_no': lot,
                    'from_location_id': world.loc1, 'to_location_id': world.loc2, 'qty': '20'})
    assert moved.status_code == 200
    params = {'lot': lot, 'item': world.p, 'warehouse': world.p + 'WH', 'kind': '원자재'}
    page = sl.get('/inv/stock', params=params)
    assert page.status_code == 200
    assert '<span>LOT</span><strong>1<small>개</small>' in page.text
    assert '<span>위치별 재고</span><strong>2<small>행</small>' in page.text
    links = Links(page.text).links
    pills = [a for a in links if 'status-pill' in a.get('class', '')]
    assert len(pills) == 5
    for link in pills:
        query = parse_qs(urlsplit(link['href']).query)
        for key, value in params.items():
            assert query[key] == [value]
    details = {a['href'] for a in links if 'detail=' in a.get('href', '')}
    assert len(details) == 2
    assert {quantities(sl.get(url).text)[0] for url in details} == {'20', '30'}
    url = next(iter(details))
    missing = sl.get(url.replace('lot=' + lot, 'lot=NO-MATCH'))
    assert '선택한 재고가 현재 조회 결과에 없습니다' in missing.text
    assert 'id="stock-detail"' not in missing.text


def test_stock_detail_allocation_and_blocked_quantity(world, pr, sl):
    out = world.product_receive(pr, 50)
    pr.post('/qc/product', data={'product_lot_id': out['product_lot_id'], 'result': '합격'})
    world.ship(out['lot_no'], 20, confirm=False)
    sid = conn.q1("select id from lot_stock where lot_kind='제품' and lot_id=%s", (out['product_lot_id'],))['id']
    params = {'lot': out['lot_no'], 'detail': sid}
    page = sl.get('/inv/stock', params=params)
    assert quantities(page.text) == ['50', '20', '30']
    assert '위치별 재고 상세' in page.text
    assert 'data-available>30<' in page.text
    pr.post('/qc/product/' + str(out['product_lot_id']), data={'result': '불합격'})
    blocked = sl.get('/inv/stock', params=params)
    assert quantities(blocked.text) == ['50', '20', '30']
    assert '<span>보류</span><strong>1<small>행</small>' in blocked.text
    assert '보류 상태입니다. 가용 수량이 있어도' in blocked.text
    (lot,) = world.receive(pr, 10)
    pending = sl.get('/inv/stock', params={'lot': lot})
    detail = next(a['href'] for a in Links(pending.text).links if 'detail=' in a.get('href', ''))
    assert '검사대기 상태입니다.' in sl.get(detail).text


def quantities(html):
    section = re.search(r'<dl class="stock-quantities".*?</dl>', html, re.S).group()
    return [v.strip() for v in re.findall(r'<dd>(.*?)</dd>', section, re.S)]


def test_receipt_inspection_stock_issue_by_location(world, pr, sl):
    lot, = world.receive(pr, 50)
    row = conn.q1("select id, receipt_id from material_lot where lot_no=%s", (lot,))
    receipt = f"/mat/receipts?receipt={row['receipt_id']}"
    inspect = f"/qc/incoming?lot={lot}&edit={row['id']}#inspection-editor"
    assert inspect in [a.get("href") for a in Links(pr.get(receipt).text).links]
    assert f'id="incoming-judge-{row["id"]}"' in pr.get(inspect).text
    pending = pr.get("/inv/stock", params={"lot": lot}).text
    assert inspect in [a.get("href") for a in Links(pending).links]
    assert "/mat/issues?source=" not in pending
    world.pass_incoming(pr, lot)
    judged = pr.get("/qc/incoming", params={"lot": lot}).text
    stock_url = next(a["href"] for a in Links(judged).links if a.get("href", "").startswith("/inv/stock?kind="))
    assert parse_qs(urlsplit(stock_url).query) == {"kind": ["원자재"], "lot": [lot], "exact": ["1"]}
    assert "입고검사 하러 가기" not in pr.get(receipt).text
    assert pr.post("/inv/moves", data={"lot_kind": "원자재", "lot_no": lot,
                   "from_location_id": world.loc1, "to_location_id": world.loc2, "qty": "20"}).status_code == 200
    sid = conn.q1("select id from lot_stock where lot_kind='원자재' and lot_id=%s and location_id=%s",
                  (row["id"], world.loc2))["id"]
    source = f"/mat/issues?source={sid}"
    assert source in pr.get(stock_url).text and source not in sl.get(stock_url).text
    picker = pr.get(source + "&pq=" + world.wo_no).text
    assert f'name="source" value="{sid}"' in picker
    link = f"/mat/issues?wo={world.wo_no}&source={sid}"
    assert link in [a.get("href") for a in Links(picker).links]
    form = pr.get(link).text
    assert form.count("data-lot=") == 1 and f'data-lot="{lot}"' in form
    assert f'name="location_id" value="{world.loc2}"' in form and 'data-avail="20"' in form
    assert world.issue(pr, lot, 21, loc=world.loc2).status_code == 422
    assert world.issue(pr, lot, 20, loc=world.loc2).status_code == 200
    empty = pr.get(link).text
    assert "선택한 위치에 원자재 재고가 없습니다" in empty and "data-issue-scan" not in empty
    assert 'data-available>30<' in pr.get(stock_url).text


def test_material_hold_has_no_issue_action(world, pr):
    lot, = world.receive(pr, 8)
    world.pass_incoming(pr, lot, result="불합격")
    page = pr.get("/inv/stock", params={"lot": lot}).text
    assert "사용 제한" in page and "/mat/issues?source=" not in page


def test_shipping_keeps_selected_location_and_stops_when_depleted(world, pr, sh):
    out = world.product_receive(pr, 50)
    lot = out['lot_no']
    pr.post('/qc/product', data={'product_lot_id': out['product_lot_id'], 'result': '합격'})
    moved = pr.post('/inv/moves', data={'lot_kind': '제품', 'lot_no': lot,
                    'from_location_id': world.loc1, 'to_location_id': world.loc2, 'qty': '20'})
    assert moved.status_code == 200
    sid = conn.q1("select id from lot_stock where lot_kind='제품' and lot_id=%s and location_id=%s",
                  (out['product_lot_id'], world.loc2))['id']
    page = sh.get('/inv/stock', params={'lot': lot})
    href = next(a['href'] for a in Links(page.text).links if f'stock_id={sid}#ship-form' in a.get('href', ''))
    form = sh.get(href).text
    assert re.search(fr'<option value="{sid}" [^>]* selected>', form)
    back = next(a['href'] for a in Links(form).links if f'detail={sid}#stock-detail' in a.get('href', ''))
    assert quantities(sh.get(back).text)[0] == '20'
    world.ship(lot, 20, confirm=False, loc=world.loc2)
    stale = sh.get(href).text
    assert '가용재고를 다시 선택' in stale
    assert not re.search(r'<option [^>]*data-available=[^>]* selected>', stale)
