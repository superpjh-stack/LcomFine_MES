from lcomfine.db import conn
from tests.test_dev2_world import pr, sh, world  # noqa: F401
from tests.test_history_ux import Links


def test_source_selection_and_move_edit(world, pr):
    (lot,) = world.receive(pr, 40)
    page = pr.get('/inv/moves', params={'source_q': lot, 'lot': lot})
    assert page.status_code == 200
    source = next(a['href'] for a in Links(page.text).links if 'source=' in a.get('href', ''))
    form = pr.get(source)
    assert 'name="lot_no" value="'+lot+'"' in form.text
    assert f'name="from_location_id" value="{world.loc1}"' in form.text
    assert '도착 위치를 선택하세요' in form.text
    assert 'max="40' in form.text
    assert 'data-move-create' in form.text
    response = pr.post('/inv/moves', data={'lot_kind': '원자재', 'lot_no': lot,
                       'from_location_id': world.loc1, 'to_location_id': world.loc2, 'qty': '10', 'split': '0'})
    assert response.status_code == 200
    mid = response.json()['move_id']
    listing = pr.get('/inv/moves', params={'lot': lot})
    assert f'action="/inv/moves/{mid}"' not in listing.text
    url = f'/inv/moves?lot={lot}&edit={mid}'
    edit = pr.get(url)
    assert f'action="/inv/moves/{mid}"' in edit.text
    saved = pr.post(f'/inv/moves/{mid}', data={'qty': '15', 'to_location_id': world.loc2},
                    headers={'accept': 'text/html', 'referer': 'http://testserver'+url}, follow_redirects=False)
    assert saved.status_code == 303
    assert 'edit=' not in saved.headers['location'] and 'lot='+lot in saved.headers['location']
    assert sorted(int(r['qty']) for r in world.stock('원자재', lot)) == [15,25]


def test_allocation_excluded_and_same_location_split(world, pr, sh):
    out = world.product_receive(pr, 50)
    pr.post('/qc/product', data={'lot_no': out['lot_no'], 'result': '합격'})
    world.ship(out['lot_no'], 20, confirm=False)
    sid = conn.q1("select id from lot_stock where lot_kind='제품' and lot_id=%s", (out['product_lot_id'],))['id']
    page = pr.get('/inv/moves', params={'source_q': out['lot_no'], 'source': sid})
    assert '최대 30' in page.text
    base = {'lot_kind': '제품', 'lot_no': out['lot_no'], 'from_location_id': world.loc1, 'to_location_id': world.loc1}
    assert pr.post('/inv/moves', data={**base, 'qty': '31', 'split': '1'}).status_code == 422
    assert pr.post('/inv/moves', data={**base, 'qty': '5', 'split': '0'}).status_code == 422
    split = pr.post('/inv/moves', data={**base, 'qty': '5', 'split': '1'})
    assert split.status_code == 200 and split.json()['lot_no'] != out['lot_no']
    edited = pr.get('/inv/moves', params={'edit': split.json()['move_id']})
    assert 'id="move-edit"' not in edited.text
    readonly = sh.get('/inv/moves', params={'source': sid})
    assert 'data-move-create' not in readonly.text
    assert sh.post('/inv/moves', data={**base, 'qty': '5', 'split': '1'}).status_code == 403


def test_stock_split_count_and_history(world, pr, sh):
    from urllib.parse import parse_qs, urlsplit

    def links(page):
        return [a['href'] for a in Links(page.text).links if 'href' in a]

    lot, = world.receive(pr, 40)
    world.pass_incoming(pr, lot)
    stock = pr.get('/inv/stock', params={'lot': lot})
    detail = next(url for url in links(stock) if '#stock-detail' in url)
    assert '이동·분할' not in sh.get(detail).text
    actions = links(pr.get(detail))
    assert '/lot/forward?lot_no=' + lot in actions
    move = next(url for url in actions if url.endswith('#move-form'))
    assert f'name="from_location_id" value="{world.loc1}"' in pr.get(move).text
    html = {'accept': 'text/html'}
    saved = pr.post('/inv/moves', data={'lot_kind': '원자재', 'lot_no': lot, 'from_location_id': world.loc1,
                    'to_location_id': world.loc2, 'qty': '10', 'split': '1'}, headers=html, follow_redirects=False)
    assert saved.status_code == 303
    target = saved.headers['location']
    child = parse_qs(urlsplit(target).query)['lot'][0]
    assert child != lot
    moved = pr.get(target)
    assert f'id="{urlsplit(target).fragment}"' in moved.text and f'원 LOT {lot}' in moved.text
    dest = next(url for url in links(moved) if url.endswith('#stock-detail'))
    assert 'data-available>10<' in pr.get(dest).text
    count = next(url for url in links(moved) if url.endswith('#adj-form'))
    form = pr.get(count).text
    assert f'name="location_id" value="{world.loc2}"' in form and f'name="lot_no" value="{child}"' in form
    saved = pr.post('/inv/adjustments', data={'lot_kind': '원자재', 'lot_no': child, 'location_id': world.loc2,
                    'actual_qty': '9', 'reason': '실물 수량 확인'}, headers=html, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers['location'].endswith('#adjustment-detail')
    history = pr.get(saved.headers['location'])
    assert '감소 -1' in history.text and '실물 수량 확인' in history.text
    back = next(url for url in links(history) if url.endswith('#move-history'))
    assert f'원 LOT {lot}' in pr.get(back).text
    assert 'data-available>9<' in pr.get(dest).text
    assert world.stock('원자재', lot)[0]['qty'] == 30
