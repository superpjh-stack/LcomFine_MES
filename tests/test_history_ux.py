from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from lcomfine.db import conn
from tests.test_dev2_world import pr, sl, world  # noqa: F401


class Links(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.links = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.append(dict(attrs))


def test_history_filters_detail_and_latest_outside_filter(world, pr, sl):
    (lot,) = world.receive(pr, 10)
    world.pass_incoming(pr, lot, '불합격')
    lid = conn.q1('select id from material_lot where lot_no=%s', (lot,))['id']
    pr.post(f'/qc/incoming/{lid}', data={'result': '합격', 'item_name': '외관 <검사>',
            'item_value': '양호 & 확인', 'note': '첫 줄\n둘째 줄 <script>bad</script>'})
    page = sl.get('/qc/history', params={'lot': lot, 'kind': '입고검사', 'item': world.p,
                                       'from': '2020-01-01', 'to': '2099-12-31'})
    assert page.status_code == 200
    links = Links(page.text).links
    pills = [a for a in links if 'status-pill' in a.get('class', '')]
    assert len(pills) == 3
    for a in pills:
        query = parse_qs(urlsplit(a['href']).query)
        assert query['lot'] == [lot] and query['kind'] == ['입고검사']
        assert query['item'] == [world.p] and query['from'] == ['2020-01-01']
        assert query['to'] == ['2099-12-31']
    detail = next(a['href'] for a in links if 'detail=' in a.get('href', ''))
    detail_page = sl.get(detail)
    assert detail_page.status_code == 200
    assert '검사 이력 상세 · 2차' in detail_page.text
    assert '외관 &lt;검사&gt;' in detail_page.text and '양호 &amp; 확인' in detail_page.text
    assert '<script>bad</script>' not in detail_page.text
    assert '첫 줄\n둘째 줄' in detail_page.text
    assert '재판정 · 결과 변경' in detail_page.text
    old = sl.get('/qc/history', params={'lot': lot, 'result': '불합격'})
    old_detail = next(a['href'] for a in Links(old.text).links if 'detail=' in a.get('href', ''))
    assert '이전 이력' in sl.get(old_detail).text
    missing = sl.get(detail.replace('lot='+lot, 'lot=NO-MATCH'))
    assert '선택한 이력이 현재 조회 결과에 없습니다' in missing.text


def test_history_product_detail_and_invalid_filters(world, pr, sl):
    out = world.product_receive(pr, 20)
    pr.post('/qc/product', data={'product_lot_id': out['product_lot_id'], 'result': '합격'})
    page = sl.get('/qc/history', params={'lot': out['lot_no'], 'kind': '제품검사'})
    detail = next(a['href'] for a in Links(page.text).links if 'detail=' in a.get('href', ''))
    r = sl.get(detail)
    assert r.status_code == 200 and '검사 이력 상세 · 1차' in r.text
    assert '기록된 검사 항목이 없습니다' in r.text
    assert '기록된 비고가 없습니다' in r.text
    assert sl.get('/qc/history?from=2026-12-10&to=2026-12-01').status_code == 422
    assert sl.get('/qc/history?kind=unknown').status_code == 422
