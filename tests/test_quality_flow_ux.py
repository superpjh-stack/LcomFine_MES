"""검사 화면에서 판정 기준 LOT, 재판정 영향과 이전 차수를 확인한다."""
from urllib.parse import parse_qs, urlsplit

from lcomfine.db import conn
from tests.test_dev2_world import pr, sh, world  # noqa: F401
from tests.test_history_ux import Links
from tests.test_qc_final_qty import _code


def _href(page, prefix):
    assert page.status_code == 200
    return next(a['href'] for a in Links(page.text).links if a.get('href', '').startswith(prefix))


def test_incoming_history_return_and_usage(world, pr):
    (lot,) = world.receive(pr, 20)
    world.pass_incoming(pr, lot)
    lid = conn.q1('select id from material_lot where lot_no=%s', (lot,))['id']
    page = pr.get('/qc/incoming', params={'lot': lot, 'edit': lid})
    usage = _href(page, '/lot/forward?lot_no=')
    assert lot in usage and pr.get(usage).status_code == 200
    history = _href(page, '/qc/history?lot=')
    assert parse_qs(urlsplit(history).query) == {'lot': [lot], 'exact': ['1'], 'kind': ['입고검사']}
    listing = pr.get(history)
    detail = next(a['href'] for a in Links(listing.text).links if 'detail=' in a.get('href', ''))
    back = _href(pr.get(detail), '/qc/incoming?lot=')
    assert f'edit={lid}#inspection-editor' in back
    assert f'id="incoming-judge-{lid}"' in pr.get(back).text


def test_split_source_and_rejudgement_scope(world, pr, sh):
    out = world.product_receive(pr, 40)
    lot, lid = out['lot_no'], out['product_lot_id']
    code = _code()
    assert pr.post('/qc/product', data={'lot_no': lot, 'result': '합격', 'inspected_qty': '40',
                   'defect_code': [code], 'defect_code_qty': ['3']}).status_code == 200
    child = pr.post('/inv/moves', data={'lot_kind': '제품', 'lot_no': lot, 'qty': '15', 'split': '1',
                    'from_location_id': world.loc1, 'to_location_id': world.loc2}).json()['lot_no']
    cid = conn.q1('select id from product_lot where lot_no=%s', (child,))['id']
    world.ship(child, 5, loc=world.loc2)
    world.ship(child, 4, confirm=False, loc=world.loc2)
    page = pr.get('/qc/product', params={'lot': child, 'edit': cid})
    assert '판정 기준 LOT' in page.text
    source = _href(page, '/qc/product?lot=' + lot + '&edit=')
    assert source.endswith(f'edit={lid}#inspection-editor')
    editor = pr.get(source)
    assert '분할 LOT 1개' in editor.text and '출하 할당 4' in editor.text
    assert '이미 확정된 출하가 1건' in editor.text
    assert _href(editor, '/lot/backward?product_lot_no=') == '/lot/backward?product_lot_no=' + lot
    assert '/qc/history?lot=' not in sh.get(source).text
    history = _href(page, '/qc/history?lot=')
    assert parse_qs(urlsplit(history).query)['lot'] == [lot]
    assert pr.post(f'/qc/product/{lid}', data={'result': '불합격'}).status_code == 200
    links = list(dict.fromkeys(a['href'] for a in Links(pr.get(history).text).links
                              if 'detail=' in a.get('href', '')))
    assert len(links) == 2
    current, old = [pr.get(url).text.split('id="history-detail"', 1)[1].split('</section>', 1)[0] for url in links]
    assert '2차 검사 수량' in current and '미입력' in current
    assert '1차 검사 수량' in old and '40.000' in old and '3.000' in old
    assert '2차 불합격' in pr.get('/qc/product', params={'lot': child, 'edit': cid}).text


def test_missing_defect_qty_is_not_zero(world, pr):
    out = world.product_receive(pr, 10)
    lid = out['product_lot_id']
    params = {'lot': out['lot_no'], 'edit': lid}
    data = {'product_lot_id': lid, 'result': '합격', 'inspected_qty': '10'}
    assert pr.post('/qc/product', data=data).status_code == 200
    page = pr.get('/qc/product', params=params).text
    assert '불량 수량 미입력' in page and '양품 10.000' not in page
    assert pr.post(f'/qc/product/{lid}', data={**data, 'defect_qty': '0'}).status_code == 200
    assert '양품 10.000 · 불량 0.000' in pr.get('/qc/product', params=params).text


def test_held_split_material_returns_to_original_stock(world, pr, sh):
    (lot,) = world.receive(pr, 25)
    world.pass_incoming(pr, lot)
    child = pr.post('/inv/moves', data={'lot_kind': '원자재', 'lot_no': lot, 'qty': '5', 'split': '1',
                    'from_location_id': world.loc1, 'to_location_id': world.loc2}).json()['lot_no']
    lid = conn.q1('select id from material_lot where lot_no=%s', (lot,))['id']
    assert pr.post(f'/qc/incoming/{lid}', data={'result': '불합격', 'note': '표면 손상'}).status_code == 200
    stock = '/inv/stock?status=보류&lot=' + child
    href = _href(pr.get(stock), '/qc/incoming?lot=')
    assert '/qc/incoming?lot=' not in sh.get(stock).text
    params = parse_qs(urlsplit(href).query)
    sid = params['stock'][0]
    assert params['lot'] == [lot] and params['edit'] == [str(lid)]
    editor = pr.get(href).text
    assert '표면 손상' in editor and f'action="/qc/incoming/{lid}?stock={sid}"' in editor
    split_page = pr.get('/qc/incoming', params={'lot': child}).text
    assert child not in split_page.split('검사 대기 LOT', 1)[1].split('</section>', 1)[0]
    assert '상위 LOT 판정 적용' in split_page
    saved = pr.post(f'/qc/incoming/{lid}?stock={sid}', data={'result': '합격'},
                    headers={'accept': 'text/html'}, follow_redirects=True)
    assert '판정 적용 2개 LOT' in saved.text
    back = _href(saved, '/inv/stock?kind=')
    assert child in back and f'detail={sid}#stock-detail' in back
    detail = pr.get(back).text.split('id="stock-detail"', 1)[1].split('</section>', 1)[0]
    assert '가용' in detail and f'/mat/issues?source={sid}' in detail
    assert '선택한 위치 재고 확인' not in pr.get('/qc/incoming').text


def test_product_hold_rejudge_and_reject_unrelated_stock(world, pr, sh):
    out = world.product_receive(pr, 10)
    lot, lid = out['lot_no'], out['product_lot_id']
    pr.post('/qc/product', data={'lot_no': lot, 'result': '불합격', 'note': '규격 이탈'})
    page = sh.get('/inv/stock', params={'status': '보류', 'lot': lot})
    href = _href(page, '/qc/product?lot=')
    assert '/shp/orders?lot=' not in page.text
    view = sh.get(href).text
    assert '조회 전용 계정' in view and '재판정 저장' not in view
    assert '규격 이탈' in pr.get(href).text
    unrelated, = world.receive(pr, 5)
    sid = conn.q1("""select s.id from lot_stock s join material_lot m on m.id=s.lot_id
                     where s.lot_kind='원자재' and m.lot_no=%s""", (unrelated,))['id']
    saved = pr.post(f'/qc/product/{lid}?stock={sid}', data={'result': '합격'},
                    headers={'accept': 'text/html'}, follow_redirects=True)
    back = _href(saved, '/inv/stock?kind=')
    assert 'detail=' not in back and lot in back and unrelated not in back
    assert f'/shp/orders?lot={lot}' in sh.get(back).text
