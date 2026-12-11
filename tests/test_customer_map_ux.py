from urllib.parse import parse_qs, urlsplit
from test_dev3_col import c, w, column_map  # noqa: F401
from tests.test_history_ux import Links


def test_mapping_navigation_and_save_preserve_filters(c, w):
    mid = w.map_code(c['ac']).json()['id']
    params = {'q': w.tag, 'use': 'Y'}
    page = c['ac'].get('/col/customer-map', params=params)
    link = next(a['href'] for a in Links(page.text).links if f'edit={mid}' in a.get('href', ''))
    assert parse_qs(urlsplit(link).query)['q'] == [w.tag]
    edit = c['ac'].get('/col/customer-map' + link)
    assert edit.status_code == 200 and 'data-customer-query' in edit.text
    back = next(a['href'] for a in Links(edit.text).links if a.get('href', '').endswith('#map-list'))
    assert parse_qs(urlsplit(back).query) == {'q': [w.tag], 'use': ['Y']}
    saved = c['ac'].post(f'/col/customer-map/{mid}', params=params, data={'erp_name': '<이름>', 'customer_id': w.customer_id, 'use_yn': 'Y'}, headers={'Accept': 'text/html'}, follow_redirects=False)
    assert saved.status_code == 303
    assert parse_qs(urlsplit(saved.headers['location']).query) == {'q': [w.tag], 'use': ['Y']}
    assert '&lt;이름&gt;' in c['ac'].get(saved.headers['location']).text


def test_existing_code_opens_edit_and_readonly_has_no_editor(c, w):
    mid = w.map_code(c['ac']).json()['id']
    c['ac'].post(f'/col/customer-map/{mid}', data={'customer_id': w.customer_id, 'use_yn': 'N'})
    page = c['ac'].get('/col/customer-map', params={'code': w.code})
    assert '연결 변경 저장' in page.text and 'name="erp_code"' not in page.text
    assert 'id="map-form"' not in c['sl'].get('/col/customer-map').text
    blank = c['ac'].get('/col/customer-map', params={'q': 'DOES-NOT-EXIST-CUSTOMER'})
    assert '조회 조건에 맞는 연결이 없습니다' in blank.text
