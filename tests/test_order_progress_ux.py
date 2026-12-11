from urllib.parse import parse_qs, urlsplit
from test_dev1_trk import p, _flow  # noqa: F401
from test_dev1_common import client
from tests.test_history_ux import Links


def test_exact_request_close_keeps_search_and_reopens(p):
    _, cu, rq, _ = _flow(p, due='current_date - 1')
    c = client('sl')
    params = {'request':rq['request_no'], 'q':p, 'customer':str(cu['id'])}
    page = c.get('/trk/orders', params=params)
    assert '일부 수량 기록' in page.text and '선택됨' in page.text
    back = next(a['href'] for a in Links(page.text).links if a.get('href','').endswith('#order-list'))
    query = parse_qs(urlsplit(back).query, keep_blank_values=True)
    assert all(query[k] == [v] for k,v in params.items()) and query['detail'] == ['']
    closed = c.get(back)
    assert 'id="order-detail"' not in closed.text and rq['request_no'] in closed.text
    reopen = next(a['href'] for a in Links(closed.text).links if 'data-order-detail' in a)
    assert 'id="order-detail"' in c.get(reopen).text
    mismatch = c.get('/trk/orders',params={'q':'NO-MATCH-ORDER','detail':rq['request_no']})
    assert '현재 목록의 조회 조건에 포함되지 않습니다' in mismatch.text
    assert '조회 조건에 맞는 주문이 없습니다' in mismatch.text
