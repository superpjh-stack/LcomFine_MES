from html.parser import HTMLParser

from lcomfine.db import conn
from tests.test_dev2_world import pr, sh, world  # noqa: F401


class Inputs(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.radios = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'input' and attrs.get('name') == 'result':
            self.radios.append(attrs)


def test_selection_explicit_result_and_save_return(world, pr):
    (lot,) = world.receive(pr, 7)
    lid = conn.q1('select id from material_lot where lot_no = %s', (lot,))['id']
    url = f'/qc/incoming?lot={lot}&edit={lid}'
    listing = pr.get('/qc/incoming', params={'lot': lot}).text
    assert not Inputs(listing).radios
    page = pr.get(url)
    assert page.status_code == 200
    radios = Inputs(page.text).radios
    assert {r['value'] for r in radios} == {'합격', '불합격'}
    assert all('required' in r and 'checked' not in r for r in radios)
    assert pr.post('/qc/incoming', data={'material_lot_id': lid}).status_code == 422
    saved = pr.post('/qc/incoming', data={'material_lot_id': lid, 'result': '합격'},
                    headers={'accept': 'text/html', 'referer': 'http://testserver' + url},
                    follow_redirects=False)
    assert saved.status_code == 303
    assert 'edit=' not in saved.headers['location'] and f'lot={lot}' in saved.headers['location']
    again = pr.get(url)
    assert f'action="/qc/incoming/{lid}"' in again.text
    assert '2차 판정으로 저장' in again.text
    assert all('checked' not in r for r in Inputs(again.text).radios)


def test_selection_respects_filter_and_access(world, pr, sh):
    a, b = world.receive(pr, 3, 4)
    lid = conn.q1('select id from material_lot where lot_no = %s', (a,))['id']
    missing = pr.get('/qc/incoming', params={'lot': b, 'edit': lid})
    assert '선택한 LOT가 현재 조회 결과에 없습니다' in missing.text
    assert not Inputs(missing.text).radios
    readonly = sh.get('/qc/incoming', params={'lot': a, 'edit': lid})
    assert readonly.status_code == 403
    assert not Inputs(readonly.text).radios
