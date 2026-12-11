from urllib.parse import parse_qs, urlsplit
from test_dev3_shp import c, w, _order  # noqa: F401
from tests.test_history_ux import Links


def test_history_details_counts_filters_and_escaped_reasons(c, w):
    lot = w.lot('20')
    out = _order(c['sl'], w, [(lot['stock_id'], '10')]).json()
    oid = out['id']
    c['sh'].post(f'/shp/confirm/{oid}/confirm')
    for kind, qty in [('반품','2'),('정정','1')]:
        assert c['sh'].post(f'/shp/confirm/{oid}/adjust', data={'kind':kind,'qty':qty,'reason':'확인\n<기록>','lot_no':lot['lot_no']}).status_code == 200
    params = {'no':out['shipment_no'],'customer':w.customer_id,'item':w.item_id,'date_from':'2020-01-01','date_to':'2099-12-31'}
    page = c['ac'].get('/shp/history', params=params)
    assert page.status_code == 200
    assert '<span>반품 기록</span><strong>1' in page.text
    assert '<span>정정 기록</span><strong>1' in page.text
    assert '해당 출하의 모든 품목' in page.text
    link = next(a['href'] for a in Links(page.text).links if 'detail=' in a.get('href',''))
    query = parse_qs(urlsplit(link).query)
    assert all(query[k] == [str(v)] for k,v in params.items())
    detail = c['ac'].get(link)
    assert '출하 이력 상세' in detail.text and lot['lot_no'] in detail.text
    assert '확인\n&lt;기록&gt;' in detail.text
    assert '감소 -2' in detail.text and '증가 +1' in detail.text
    back = next(a['href'] for a in Links(detail.text).links if a.get('class') == 'btn btn-ghost' and 'date_from=' in a.get('href',''))
    assert 'detail=' not in back
    assert '출하 이력 상세' not in c['ac'].get(back).text
    missing = c['ac'].get('/shp/history',params={'no':'NO-MATCH','detail':oid})
    assert '선택한 출하가 현재 조회 결과에 없습니다' in missing.text
    assert c['ac'].get('/shp/history?date_from=2026-12-11&date_to=2026-01-01').status_code == 422
