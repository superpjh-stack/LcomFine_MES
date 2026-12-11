from tests.test_dev2_world import world, pr, sh  # noqa: F401
from tests.test_dev2_lot import _spine, H
from tests.test_history_ux import Links


def test_forward_trace_scope_links_and_empty_stages(world, pr, sh):
    s = _spine(world, pr)
    page = sh.get('/lot/forward', params={'lot_no':s['m1']}, headers=H)
    assert page.status_code == 200
    assert '출하 연결 수량' in page.text and '미확정 출하지시도 포함' in page.text
    assert '원 LOT의 다른 분할 LOT까지 포함하지 않습니다' in page.text
    targets = {a['href'] for a in Links(page.text).links if a.get('href','').startswith('#step-')}
    assert targets == {'#step-material_lots','#step-issues','#step-work_orders','#step-product_lots','#step-shipments'}
    for target in targets:
        assert f'id="{target[1:]}"' in page.text
    empty = sh.get('/lot/forward', params={'lot_no':s['m3']}, headers=H)
    assert '이 LOT에서 연결된 출하 기록이 없습니다' in empty.text
    missing = sh.get('/lot/forward',params={'lot_no':'<없는번호>'},headers=H)
    assert missing.status_code == 422 and 'aria-invalid="true"' in missing.text
    assert '&lt;없는번호&gt;' in missing.text and '<없는번호>' not in missing.text


def test_forward_rejection_warning(world, pr, sh, monkeypatch):
    from lcomfine.app import trace
    s = _spine(world, pr)
    result = trace.forward(s['m1'])
    result['rejected_after_shipment'] = [{'product_lot_no':s['pchild'],'shipment_no':s['shp'], 'confirmed_at':None,'seq':2,'inspected_at':None}]
    monkeypatch.setattr(trace, 'forward', lambda lot:result)
    page = sh.get('/lot/forward',params={'lot_no':s['m1']},headers=H)
    assert 'data-flag="rejected-after-shipment"' in page.text
    assert '기존 출하 기록은 유지됩니다' in page.text
