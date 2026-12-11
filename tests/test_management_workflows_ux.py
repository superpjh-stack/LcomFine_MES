from tests.test_dev_mgt_issues import issue  # noqa: F401
from test_dev1_common import client, XLSX
from test_dev_mgt_financial import book
from lcomfine.db import conn


def test_financial_html_validation_shows_excluded_rows():
    c=client('ac')
    customer=conn.q1('select customer_code from customer order by id limit 1')['customer_code']
    item=conn.q1('select item_code from item order by id limit 1')['item_code']
    response=c.post('/mgt/financial-imports',data={'period_from':'2089-01-01','period_to':'2089-01-31'},files={'file':('ux.xlsx',book(['기간','거래처 코드','품목 코드','수주매출'],[['2089-01',customer,item,100],['2089-01','<없는거래처>',item,5]]),XLSX)},headers={'Accept':'text/html'})
    assert response.status_code==200
    assert 'data-error-row="3"' in response.text and 'MES 매핑 없음' in response.text
    assert '아직 금액 지표에는 반영되지 않았습니다' in response.text
    assert '정상 1행을 반영할까요?' in response.text
    bid=conn.q1("select id from financial_import_batch where source_name='ux.xlsx' order by id desc limit 1")['id']
    assert conn.q1('select status from financial_import_batch where id=%s',(bid,))['status']=='검증'


def test_issue_due_status_and_required_action(issue):
    c=client('pr')
    made=c.post(f"/mgt/issues/{issue['id']}/actions",data={'owner_role':'PR','due_date':'2000-01-01','action_text':'기한 확인'})
    assert made.status_code==200
    page=c.get('/mgt/issues')
    assert '기한 지남' in page.text and 'data-filter-row' in page.text
    assert 'name="action_text" rows="3" required' in page.text


def test_threshold_readable_conditions():
    page=client('st').get('/mgt/thresholds')
    assert page.status_code==200 and 'data-filter-level' in page.text
    assert '하한 미만 또는 상한 초과' in page.text
