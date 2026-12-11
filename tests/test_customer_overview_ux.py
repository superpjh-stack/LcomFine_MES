from test_dev1_trk import p, _flow  # noqa: F401
from test_dev1_common import client
from tests.test_history_ux import Links


def test_customer_overview_selection_scope_and_navigation(p):
    _, cu, rq, _ = _flow(p, due='current_date - 1')
    c = client('sl')
    initial = c.get('/trk/customers')
    assert '거래처를 선택하고 조회하면' in initial.text
    assert 'data-customer-query' in initial.text
    page = c.get('/trk/customers', params={'customer':cu['id']})
    assert '거래처 전용으로 확보된 물량을 뜻하지 않습니다' in page.text
    assert 'LOT·보관 위치별 행 수' in page.text
    assert '미수집은 잔액 0원을 뜻하지 않습니다' in page.text
    links = Links(page.text).links
    assert {a['href'] for a in links if a.get('href','').startswith('#customer-')} == {
        '#customer-orders','#customer-stock','#customer-shipments','#customer-collections'}
    order = next(a['href'] for a in links if '/trk/orders?request=' in a.get('href',''))
    assert rq['request_no'] in c.get(order).text


def test_customer_overview_zero_balance_is_not_missing(p, monkeypatch):
    from lcomfine.app.routers import trk
    _, cu, _, _ = _flow(p)
    state = trk.stats.customer_receivable(cu['id'])
    state.update(status='ok', sales_amount=0, collected_amount=0, receivable_amount=0)
    monkeypatch.setattr(trk.stats, 'customer_receivable', lambda cid: state)
    page = client('sl').get('/trk/customers',params={'customer':cu['id']})
    assert '0 원' in page.text and 'data-receivable="ok"' in page.text
    assert '미수집은 잔액 0원을 뜻하지 않습니다' not in page.text
