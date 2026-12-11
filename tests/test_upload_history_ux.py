from urllib.parse import parse_qs, urlsplit

from test_dev3_col import c, w, column_map, row, P2  # noqa: F401
from tests.test_history_ux import Links


def test_history_detail_preserves_status_and_escapes_filename(c, w):
    w.map_code(c['ac'])
    first = w.upload(c['ac'], *P2, [row(w.code, '1991-06-03', '100', '0')], name='<수금>.xlsx').json()
    second = w.upload(c['ac'], *P2, [row(w.unmapped, '1991-06-04', '10', '0')]).json()
    page = c['ac'].get('/col/upload-history', params={'status': '교체'})
    link = next(a['href'] for a in Links(page.text).links if f'batch={first["id"]}#' in a.get('href', ''))
    assert parse_qs(urlsplit(link).query)['status'] == ['교체']
    assert urlsplit(link).fragment == 'upload-history-detail'
    detail = c['ac'].get(link)
    assert '&lt;수금&gt;.xlsx' in detail.text and '<수금>' not in detail.text
    assert second['batch_no'] in detail.text
    assert '오류 행이 없습니다.' in detail.text
    back = next(a['href'] for a in Links(detail.text).links if a.get('href', '').endswith('#upload-history-list'))
    assert parse_qs(urlsplit(back).query) == {'status': ['교체']}
    assert 'id="upload-history-detail"' not in c['ac'].get(back).text
    active = c['ac'].get('/col/upload-history', params={'status': '반영', 'batch': second['id']})
    assert '거래처 미연결 1행' in active.text and 'data-row="2"' in active.text
    mismatch = c['ac'].get('/col/upload-history', params={'status': '반영', 'batch': first['id']})
    assert '현재 목록의 상태 조건과 다릅니다' in mismatch.text


def test_history_empty_results(c, monkeypatch):
    from lcomfine.app.routers import col
    monkeypatch.setattr(col, '_batches', lambda *args, **kwargs: [])
    page = c['ac'].get('/col/upload-history?status=교체')
    assert page.status_code == 200
    assert '조회 조건에 맞는 업로드 이력이 없습니다' in page.text
    assert '조회된 회차' in page.text and 'id="upload-history-detail"' not in page.text
