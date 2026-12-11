from lcomfine.db import conn
from tests.test_dev2_world import pr, sl, world  # noqa: F401
from tests.test_history_ux import Links


def test_adjustment_selection_zero_and_history_detail(world, pr, sl):
    (lot,) = world.receive(pr, 10)
    page = pr.get('/inv/adjustments', params={'source_q': lot, 'lot': lot})
    source = next(a['href'] for a in Links(page.text).links if 'source=' in a.get('href', ''))
    form = pr.get(source)
    assert f'name="lot_no" value="{lot}"' in form.text
    assert f'name="location_id" value="{world.loc1}"' in form.text
    assert 'data-confirm=' in form.text and 'data-adjustment-diff' in form.text
    base = {'lot_kind': '원자재', 'lot_no': lot, 'location_id': world.loc1, 'actual_qty': '0'}
    assert pr.post('/inv/adjustments', data={**base, 'reason': ' '}).status_code == 422
    response = pr.post('/inv/adjustments', data={**base, 'reason': '실물 없음\n확인 <기록>'})
    assert response.status_code == 200
    assert world.stock('원자재', lot)[0]['qty'] == 0
    page = pr.get('/inv/adjustments', params={'source_q': lot, 'lot': lot})
    assert any('source=' in a.get('href', '') for a in Links(page.text).links)
    detail = next(a['href'] for a in Links(page.text).links if 'detail=' in a.get('href', ''))
    history = pr.get(detail)
    assert '감소 -10' in history.text and '실물 없음\n확인 &lt;기록&gt;' in history.text
    assert '조정 이력 상세' in history.text
    missing = pr.get(detail.replace('lot='+lot, 'lot=NO-MATCH'))
    assert '선택한 재고 또는 이력이 조회 결과에 없습니다' in missing.text
    assert sl.get('/inv/adjustments').status_code == 403
    assert sl.post('/inv/adjustments', data={**base, 'reason': 'x'}).status_code == 403


def test_adjustment_allocation_guard_and_increase(world, pr):
    out = world.product_receive(pr, 50)
    pr.post('/qc/product', data={'lot_no': out['lot_no'], 'result': '합격'})
    world.ship(out['lot_no'], 20, confirm=False)
    sid = conn.q1("select id from lot_stock where lot_kind='제품' and lot_id=%s", (out['product_lot_id'],))['id']
    form = pr.get('/inv/adjustments', params={'source_q': out['lot_no'], 'source': sid})
    assert 'name="actual_qty" min="20' in form.text
    base = {'lot_kind': '제품', 'lot_no': out['lot_no'], 'location_id': world.loc1, 'reason': '실사 확인'}
    assert pr.post('/inv/adjustments', data={**base, 'actual_qty': '19'}).status_code == 422
    assert pr.post('/inv/adjustments', data={**base, 'actual_qty': '55.125'}).status_code == 200
    page = pr.get('/inv/adjustments', params={'lot': out['lot_no']})
    assert '증가 +5.125' in page.text
