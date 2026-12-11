import re
from urllib.parse import parse_qs, urlsplit

from lcomfine.db import conn
from tests.test_dev2_world import pr, sl, world  # noqa: F401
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
