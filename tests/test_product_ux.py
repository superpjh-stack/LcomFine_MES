from lcomfine.db import conn
from tests.test_dev2_world import pr, sh, world  # noqa: F401
from tests.test_incoming_ux import Inputs


def test_product_selection_save_rejudge_and_readonly(world, pr, sh):
    out = world.product_receive(pr, 40)
    lot, lid = out['lot_no'], out['product_lot_id']
    url = f'/qc/product?lot={lot}&wo={world.wo_no}&edit={lid}'
    assert not Inputs(pr.get('/qc/product', params={'lot': lot}).text).radios
    selected = pr.get(url)
    assert selected.status_code == 200
    radios = Inputs(selected.text).radios
    assert {r['value'] for r in radios} == {'합격', '불합격'}
    assert all('required' in r and 'checked' not in r for r in radios)
    readonly = sh.get(url)
    assert readonly.status_code == 200 and '조회 전용 계정' in readonly.text
    assert not Inputs(readonly.text).radios
    assert sh.post('/qc/product', data={'product_lot_id': lid, 'result': '합격'}).status_code == 403
    assert pr.post('/qc/product', data={'product_lot_id': lid}).status_code == 422
    saved = pr.post('/qc/product', data={'product_lot_id': lid, 'result': '합격'},
                    headers={'accept': 'text/html', 'referer': 'http://testserver' + url},
                    follow_redirects=False)
    assert saved.status_code == 303
    target = saved.headers['location']
    assert 'edit=' not in target and f'lot={lot}' in target and f'wo={world.wo_no}' in target
    world.ship(lot, 10)
    rejudge = pr.get(url)
    assert f'action="/qc/product/{lid}"' in rejudge.text
    assert '2차 판정으로 저장' in rejudge.text
    assert '이미 확정된 출하가 1건' in rejudge.text
    assert all('checked' not in r for r in Inputs(rejudge.text).radios)
    assert pr.post(f'/qc/product/{lid}', data={'result': '불합격'}).status_code == 200
    assert '출하 후 불합격' in pr.get(url).text
    missing = pr.get('/qc/product', params={'lot': 'NO-MATCH', 'edit': lid})
    assert '선택한 LOT가 현재 조회 결과에 없습니다' in missing.text
    assert not Inputs(missing.text).radios


def test_split_lot_has_details_without_new_judgement(world, pr):
    out = world.product_receive(pr, 40)
    pr.post('/qc/product', data={'lot_no': out['lot_no'], 'result': '합격'})
    split = pr.post('/inv/moves', data={'lot_kind': '제품', 'lot_no': out['lot_no'],
                    'from_location_id': world.loc1, 'to_location_id': world.loc2,
                    'qty': '10', 'split': '1'})
    assert split.status_code == 200
    lot = split.json()['lot_no']
    lid = conn.q1('select id from product_lot where lot_no = %s', (lot,))['id']
    page = pr.get('/qc/product', params={'lot': lot, 'edit': lid})
    assert page.status_code == 200
    assert '원 LOT 판정 적용 · 분할 LOT' in page.text
    assert '원 LOT 판정을 따르며' in page.text
    assert not Inputs(page.text).radios
