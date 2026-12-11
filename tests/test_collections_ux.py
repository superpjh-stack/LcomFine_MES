from urllib.parse import parse_qs, urlsplit
from test_dev3_col import c, w, column_map, row, P2  # noqa: F401
from tests.test_history_ux import Links


def test_collections_zero_and_export_filters(c, w):
    w.map_code(c['ac'])
    w.upload(c['ac'], *P2, [row(w.code, '1991-06-03', '100', '0', None, 'PM01')])
    params = {'date_from':'1991-06-01','date_to':'1991-06-30','customer':str(w.customer_id),'method':'PM01'}
    page = c['ac'].get('/col/collections', params=params)
    assert page.status_code == 200
    kpi = page.text.split('data-kpi="collected_amount"')[1].split('</strong>')[0]
    assert '0 <small>원</small>' in kpi and '미확정' not in kpi
    assert '연체 여부를 뜻하지 않습니다' in page.text
    link = next(a['href'] for a in Links(page.text).links if 'format=xlsx' in a.get('href',''))
    assert parse_qs(urlsplit(link).query) == {**{k:[v] for k,v in params.items()},'format':['xlsx']}
    assert c['ac'].get('/col/collections'+link).status_code == 200
    empty = c['ac'].get('/col/collections', params={**params,'method':'NO-METHOD'})
    assert '조회 조건에 맞는 수금 내역이 없습니다' in empty.text
    assert '0 <small>행</small>' in empty.text
    assert c['ac'].get('/col/collections?date_from=2026-12-11&date_to=2026-01-01').status_code == 422


def test_collections_missing_mapping_and_limit_explained(c, monkeypatch):
    from lcomfine.app.routers import col
    data = {'asof':None, 'fields':{'collected_amount':False,'sales_amount':True},
            'total':{'collected_amount':None,'sales_amount':None,'rows':0},'rows':[],'by_method':[]}
    monkeypatch.setattr(col.stats, 'collections', lambda *a: data)
    page = c['ac'].get('/col/collections')
    kpi = page.text.split('data-kpi="collected_amount"')[1].split('</strong>')[0]
    assert '미확정' in kpi and 'ERP 업로드에서 열 매핑 확인' in page.text
    class LimitedRows(list):
        def __len__(self): return 5000
    data['rows'] = LimitedRows()
    limited = c['ac'].get('/col/collections')
    assert '수금수단별 집계는 조회 조건에 해당하는 전체 행 기준' in limited.text
