from test_dev3_shp import c, w, _order  # noqa: F401
from tests.test_history_ux import Links


def test_review_returns_to_filtered_list_and_reopens(c, w):
    lot = w.lot('10')
    out = _order(c['sl'], w, [(lot['stock_id'], '5')]).json()
    page = c['sh'].get('/shp/confirm', params={'no': out['shipment_no'], 'readiness': 'ready'})
    assert page.status_code == 200
    assert page.text.count('type="checkbox" required') == 3
    back = next(a['href'] for a in Links(page.text).links if 'overview=1' in a.get('href', ''))
    assert 'no='+out['shipment_no'] in back and 'readiness=ready' in back
    listing = c['sh'].get(back)
    assert 'data-shipment-review=' not in listing.text
    reopen = next(a['href'] for a in Links(listing.text).links if 'review=' in a.get('href', ''))
    assert 'data-shipment-review=' in c['sh'].get(reopen).text
    w.judge(lot['id'], '불합격', '보류')
    blocked = c['sh'].get('/shp/confirm', params={'no': out['shipment_no']})
    assert '현재 확정할 수 없습니다' in blocked.text
    assert 'class="shipment-final-form"' not in blocked.text


def test_adjustment_panel_scope_permissions_and_stock_unchanged(c, w):
    lot = w.lot('10')
    out = _order(c['sl'], w, [(lot['stock_id'], '5')]).json()
    oid = out['id']
    assert c['sh'].post(f'/shp/confirm/{oid}/confirm').status_code == 200
    base = {'no': out['shipment_no'], 'adjust': oid}
    panel = c['sh'].get('/shp/confirm', params=base)
    assert panel.status_code == 200
    assert f'action="/shp/confirm/{oid}/adjust"' in panel.text
    assert '현재고와 할당 수량을 변경하지 않습니다' in panel.text
    assert '<option value="">구분을 선택하세요</option>' in panel.text
    readonly = c['sl'].get('/shp/confirm', params=base)
    assert 'data-shipment-adjustment' not in readonly.text
    before = w.stock(lot['stock_id'])
    r = c['sh'].post(f'/shp/confirm/{oid}/adjust', data={'kind':'정정','qty':'-1','lot_no':lot['lot_no'],'reason':'확인 기록'})
    assert r.status_code == 200 and w.stock(lot['stock_id']) == before
    missing = c['sh'].get('/shp/confirm', params={'no':'NO-MATCH','adjust':oid})
    assert '선택한 출하가 최근 확정 조회 결과에 없습니다' in missing.text


def test_return_limits_across_whole_shipment_and_lots(c, w):
    sh = c['sh']
    a, b = w.lot('10'), w.lot('10')
    out = _order(c['sl'], w, [(a['stock_id'], '6'), (b['stock_id'], '4')]).json()
    oid, no = out['id'], out['shipment_no']
    assert sh.post(f'/shp/confirm/{oid}/confirm').status_code == 200
    before = [w.stock(x['stock_id']) for x in (a, b)]
    url = f'/shp/confirm/{oid}/adjust'
    body = {'kind': '반품', 'qty': '5', 'reason': '전체 반품'}
    panel = sh.post(url, data=body, headers={'accept': 'text/html'}, follow_redirects=True)
    assert panel.status_code == 200 and '누적 반품' in panel.text
    assert f'value="{a["lot_no"]}" data-limit="5.000"' in panel.text
    assert f'value="{b["lot_no"]}" data-limit="4.000"' in panel.text
    history = f'/shp/history?no={no}&detail={oid}#shipment-history-detail'
    assert history in [link.get('href') for link in Links(panel.text).links]
    assert '전체 반품' in sh.get(history).text
    for lot, qty in [(a, '5.001'), (b, '4.001')]:
        assert sh.post(url, data={**body, 'lot_no': lot['lot_no'], 'qty': qty}).status_code == 422
    assert sh.post(url, data={**body, 'lot_no': a['lot_no']}).status_code == 200
    assert sh.post(url, data={**body, 'lot_no': b['lot_no'], 'qty': '1'}).status_code == 422
    assert sh.post(url, data={**body, 'kind': '정정', 'qty': '-1'}).status_code == 200
    assert before == [w.stock(x['stock_id']) for x in (a, b)]
