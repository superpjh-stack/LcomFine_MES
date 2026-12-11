from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
from test_dev3_shp import c, w, _order  # noqa: F401
from tests.test_history_ux import Links


class Options(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.options = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag == 'option':
            self.options.append(dict(attrs))


def test_edit_available_includes_own_allocation_and_filter_links(c, w):
    lot = w.lot('10')
    order = _order(c['sl'], w, [(lot['stock_id'], '4')]).json()
    _order(c['sl'], w, [(lot['stock_id'], '2')])
    page = c['sl'].get('/shp/orders', params={'edit': order['id'], 'customer': w.customer_id,
                          'due_from': '2020-01-01', 'due_to': '2099-12-31'})
    assert page.status_code == 200
    option = next(o for o in Options(page.text).options if o.get('value') == str(lot['stock_id']) and 'data-available' in o)
    assert float(option['data-available']) == 8
    assert 'selected' in option
    assert '모든 LOT와 수량을 비우고 저장하면 출하 지시가 취소' in page.text
    pills = [a for a in Links(page.text).links if 'status-pill' in a.get('class', '')]
    assert len(pills) == 4
    for a in pills:
        query = parse_qs(urlsplit(a['href']).query)
        assert query['customer'] == [str(w.customer_id)]
        assert query['due_from'] == ['2020-01-01'] and query['due_to'] == ['2099-12-31']
        assert 'edit' not in query
    readonly = c['pr'].get('/shp/orders')
    assert 'data-shipment-allocation' not in readonly.text


def test_new_lot_preselection_and_validation_screen(c, w):
    lot = w.lot('10')
    page = c['sl'].get('/shp/orders', params={'lot': lot['lot_no'], 'request_no': w.request_no})
    assert page.status_code == 200
    option = next(o for o in Options(page.text).options if o.get('value') == str(lot['stock_id']) and 'data-available' in o)
    assert 'selected' in option
    assert 'data-allocation-total' in page.text and '남은' in page.text
    assert c['sl'].get('/shp/orders?status=unknown').status_code == 422
