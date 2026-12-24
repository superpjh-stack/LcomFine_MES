from tests.test_dev2_world import world, pr, sh, sl  # noqa: F401
from tests.test_dev2_lot import _spine, H
from tests.test_history_ux import Links


def test_backward_origin_groups_and_permissions(world, pr, sh, sl):
    s = _spine(world, pr)
    page = sh.get('/lot/backward',params={'shipment_no':s['shp']},headers=H)
    assert page.status_code == 200 and 'data-scan' not in page.text
    assert '원 입고 LOT과 실제 불출 LOT' in page.text
    assert s['m1c'] in page.text and s['m1'] in page.text
    links = Links(page.text).links
    forwards = [a['href'] for a in links if '/lot/forward?lot_no=' in a.get('href','')]
    assert len(forwards) == 2
    assert all(sh.get(url, headers=H).status_code == 200 for url in forwards)
    restricted = sl.get('/lot/backward',params={'shipment_no':s['shp']},headers=H)
    assert '/lot/forward?lot_no=' not in restricted.text
    product = sh.get('/lot/backward',params={'product_lot_no':s['plot']},headers=H)
    assert '출하 연결 수량을 집계하지 않으므로' in product.text
    assert '분할 자식 LOT을 포함하며' in product.text


def test_backward_invalid_inputs_are_preserved_and_escaped(sh):
    both = sh.get('/lot/backward',params={'shipment_no':'<출하>','product_lot_no':'<LOT>'},headers=H)
    assert both.status_code == 422 and '하나만 입력하세요' in both.text
    assert 'value="&lt;출하&gt;"' in both.text and 'value="&lt;LOT&gt;"' in both.text
    initial = sh.get('/lot/backward',headers=H)
    assert initial.status_code == 200 and '번호 하나를 입력해 주세요' in initial.text


def test_shipping_trace_round_trip(world, pr, sh, monkeypatch):
    from lcomfine.app import trace
    s = _spine(world, pr)
    result = trace.backward(shipment_no=s['shp'])
    ship = result['shipments'][0]
    result['rejected_after_shipment'] = [dict(product_lot_no=s['pchild'], shipment_no=s['shp'],
                                               confirmed_at=None, seq=2, inspected_at=None)]
    monkeypatch.setattr(trace, 'backward', lambda **kw: result)
    page = sh.get('/lot/backward', params={'shipment_no': s['shp']}, headers=H)
    urls = [a.get('href', '') for a in Links(page.text).links]
    history = next(url for url in urls if url.endswith(f"detail={ship['id']}#shipment-history-detail"))
    assert '/lot/backward?product_lot_no=' + s['pchild'] in sh.get(history, headers=H).text
    adjust = next(url for url in urls if url.endswith('#shipment-adjustment'))
    assert 'id="shipment-adjustment"' in sh.get(adjust, headers=H).text
    assert not any(url.startswith(('/qc/history?lot=', '/wo/orders?q=')) for url in urls)
    quality = next(url for url in urls if url.startswith('/qc/product?lot=' + s['plot'] + '&edit='))
    assert 'id="inspection-editor"' in sh.get(quality, headers=H).text
    request_no = result['work_orders'][0]['request_no']
    progress = '/trk/orders?request=' + request_no
    assert progress in urls and request_no in sh.get(progress, headers=H).text
