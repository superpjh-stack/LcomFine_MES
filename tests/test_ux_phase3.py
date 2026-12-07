"""3차 UX의 인계 권한·경합, 시안 비교, 업로드 분류 검증."""
import base64

from lcomfine.app import rbac
from lcomfine.app.routers.col import exception_summary, _preview_items, PREVIEW_LIMIT
from lcomfine.db import conn
from test_dev_mgt_issues import issue  # noqa: F401
from test_dev1_std import p  # noqa: F401
from test_dev1_common import client, make_item


def test_handover_preserves_note_and_prevents_stale_or_foreign_write(issue):
    pr, st = client('pr'), client('st')
    aid = pr.post(f"/mgt/issues/{issue['id']}/actions", data={
        'owner_role':'PR','due_date':'2026-12-01','action_text':'미완료 작업 확인'}).json()['id']
    row = conn.q1('select * from management_action where id=%s',(aid,))
    recipient = rbac.load_user('sh')
    payload = {'operation':'handover','owner_role':'SH','owner_user_id':recipient.id,
               'expected_version':str(row['updated_at'] or row['created_at']), 'handover_note':'검사 확인 후 출하 수량 대조'}
    url=f'/mgt/issues/actions/{aid}'
    assert pr.post(url,data=payload).status_code == 403
    assert st.post(url,data={**payload,'handover_note':''}).status_code == 422
    assert st.post(url,data=payload).status_code == 200
    updated = conn.q1('select * from management_action where id=%s',(aid,))
    assert updated['owner_user_id']==recipient.id and updated['status']=='대기'
    assert '미완료 작업 확인' in updated['action_text'] and payload['handover_note'] in updated['action_text']
    assert st.post(url,data=payload).status_code == 422
    assert pr.post(url,data={'status':'완료'}).status_code == 403
    assert payload['handover_note'] in client('sh').get('/mgt/issues?scope=mine').text
    assert '미완료 작업 확인' in client('sh').get('/').text
    assert client('sl').post(f"/mgt/issues/{issue['id']}/actions",data={
        'owner_role':'SL','due_date':'2026-12-01','action_text':'범위 밖'}).status_code == 403


def test_artwork_comparison_requires_distinct_same_product(p):
    a,b = make_item(p),make_item(p+'B')
    png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4XkAAAAASUVORK5CYII=')
    ids=[]
    for item,ver in [(a,1),(a,2),(b,1)]:
        ids.append(conn.q1("insert into artwork(item_id,title,version,file_name,content_type,image) values (%s,'비교 시안',%s,'test.png','image/png',%s) returning id",(item['id'],ver,png))['id'])
    c=client('ds')
    response=c.get('/std/artworks',params={'item':a['id'],'compare':ids[:2]})
    assert response.status_code==200 and 'artwork-pair' in response.text
    assert '1차 · 비교 시안' in response.text and '2차 · 비교 시안' in response.text
    assert c.get('/std/artworks',params={'compare':[ids[0],ids[2]]}).status_code==422
    assert c.get('/std/artworks',params={'compare':[ids[0],ids[0]]}).status_code==422
    assert client('sl').get('/std/artworks',params={'compare':ids[:2]}).status_code==403


def test_upload_summary_uses_all_rows_and_filters_keep_original_errors():
    rows=[{'row_no':i+2,'error':None,'raw':{'code':'A'}} for i in range(PREVIEW_LIMIT+4)]
    rows[0]['error']='거래처 코드 미매핑: X · 날짜 오류'
    rows[1]['error']='숫자가 아닙니다'
    summary=exception_summary(rows)
    assert summary=={'normal':len(rows)-2,'unmapped':1,'invalid':1}
    preview=_preview_items(rows,{'customer_code':'code'})
    assert len(preview)==PREVIEW_LIMIT
    assert preview[0]['exception_kind']=='unmapped' and '날짜 오류' in preview[0]['error']
    assert preview[1]['exception_kind']=='invalid'
