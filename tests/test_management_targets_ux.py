from urllib.parse import parse_qs, urlsplit
from test_dev_mgt_targets import scope, target_data  # noqa: F401
from test_dev1_common import client
from tests.test_history_ux import Links


def test_target_search_version_editor_and_readonly(scope):
    c=client('st')
    made=c.post('/mgt/targets',data=target_data(scope,change_reason='<계획>'))
    tid=made.json()['id']
    try:
        page=c.get('/mgt/targets',params={'q':scope,'status':'사용'})
        assert page.status_code==200 and '&lt;계획&gt;' in page.text
        assert f'data-target="{tid}"' in page.text and '정상 범위 미설정' in page.text
        link=next(a['href'] for a in Links(page.text).links if f'edit={tid}' in a.get('href',''))
        assert parse_qs(urlsplit(link).query)['q']==[scope]
        editor=c.get(link)
        assert 'id="target-editor"' in editor.text and '새 버전 저장' in editor.text
        back=next(a['href'] for a in Links(editor.text).links if a.get('href','').endswith('#target-list'))
        assert 'edit=' not in back and parse_qs(urlsplit(back).query)['status']==['사용']
        readonly=client('ac').get('/mgt/targets',params={'edit':tid})
        assert 'data-target-form' not in readonly.text
        assert c.get('/mgt/targets?edit=999999999').status_code==404
        assert c.get('/mgt/targets?status=invalid').status_code==422
        assert '조회 조건에 맞는 목표가 없습니다' in c.get('/mgt/targets',params={'q':scope,'status':'중지'}).text
    finally:
        c.post(f'/mgt/targets/{tid}/delete')
