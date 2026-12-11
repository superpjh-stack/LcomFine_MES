from urllib.parse import parse_qs, urlsplit
from test_dev1_sys import p  # noqa: F401
from test_dev1_common import client
from tests.test_history_ux import Links


def test_user_and_code_edit_preserve_filters(p):
    c=client('admin')
    uid=c.post('/sys/users',data={'login_id':p+'UX','user_name':'테스트 사용자','role_code':'SH','password':p}).json()['id']
    params={'q':p,'role':'SH','status':'정상'}
    page=c.get('/sys/users',params=params)
    link=next(a['href'] for a in Links(page.text).links if f'edit={uid}' in a.get('href',''))
    assert parse_qs(urlsplit(link).query)['q']==[p]
    edit=c.get(link)
    back=next(a['href'] for a in Links(edit.text).links if a.get('href','').endswith('#system-list'))
    assert 'edit=' not in back and parse_qs(urlsplit(back).query)['role']==['SH']
    cid=c.post('/sys/codes',data={'group_code':'수금수단','code':p+'C','code_name':'UX 코드'}).json()['id']
    codes=c.get('/sys/codes',params={'group':'수금수단','q':p,'use':'Y'})
    assert 'UX 코드' in codes.text
    link=next(a['href'] for a in Links(codes.text).links if f'edit={cid}' in a.get('href',''))
    assert parse_qs(urlsplit(link).query)['use']==['Y']
    assert 'UX 코드' not in c.get('/sys/codes',params={'q':p,'use':'N'}).text


def test_log_tabs_keep_common_filters():
    c=client('admin')
    params={'tab':'access','login':'NO-SUCH-USER','date_from':'2001-01-01','date_to':'2001-01-31','log_type':'조회'}
    page=c.get('/sys/logs',params=params)
    link=next(a['href'] for a in Links(page.text).links if parse_qs(urlsplit(a.get('href','')).query).get('tab')==['erp'])
    query=parse_qs(urlsplit(link).query)
    assert query['login']==[params['login']] and query['date_from']==[params['date_from']] and 'log_type' not in query
    assert c.get(link).status_code==200
