"""INS-040 검사 로스 사용성 — 기간 · 상태 건수 · 정렬 · 찾기 · 많은 불량유형 · 원 수량 막대 · 비율 없음(D-519) · 잘못된 값 422."""
import pytest

from tests.test_dev2_world import pr, world  # noqa: F401

URL = "/ins/loss-rate"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-INS-041")
def test_ins_loss_screen_filters_sorts_and_no_ratio(world, pr):  # noqa: F811
    world.daily(pr, 80)
    pr.post("/ins/daily", data={"work_order_id": str(world.wo), "work_date": "2026-10-20", "inspected_qty": "60",
                                "defect_code": ["DF01", "DF02"], "defect_code_qty": ["3", "5"]})
    page = _get(pr, q=world.wo_no, period="all").text
    row = page.split(f"지시 {world.wo_no} ·", 1)[1].split("</tr>")[0]
    assert "%" not in row and "lr-bar--loss" in row and "미확정 (D-519)" in page
    assert "불량유형 2 (예시) 5" in row and "검사 남음 20" in row and ">8<" in row
    assert "불량 많은 순" in page and "검사 덜 한 순" in page and "진행 중" in page
    assert f"지시 {world.wo_no} ·" in _get(pr, q=world.wo_no, period="all", sort="left", state="open").text
    assert f"지시 {world.wo_no} ·" not in _get(pr, q=world.wo_no, period="all", state="done").text
    for bad in ({"sort": "x"}, {"state": "x"}, {"period": "x"}, {"from": "2026-10-21", "to": "2026-10-20"}):
        assert _get(pr, **bad).status_code == 422, bad


@pytest.mark.fn("F-INS-011", "F-INS-031", "F-INS-041")
def test_defect_scope_and_lifetime_balance(world, pr):
    from tests.test_history_ux import Links

    world.daily(pr, 80)
    day = '2026-10-21'
    body = {'work_order_id': str(world.wo), 'work_date': day, 'inspected_qty': '20',
            'defect_code': ['DF01', 'DF01'], 'defect_code_qty': ['2', '3']}
    assert pr.post('/ins/daily', data=body).status_code == 422
    assert pr.post('/ins/daily', data={**body, 'work_date': '2026-10-20', 'inspected_qty': '30',
                   'defect_code': ['DF02'], 'defect_code_qty': ['1']}).status_code == 200
    done = pr.post('/ins/daily', data={**body, 'defect_code': ['DF01', 'DF02']},
                   headers=HTML, follow_redirects=True)
    daily = f'/ins/status?wo={world.wo_no}&from={day}&to={day}'
    assert daily in [a.get('href') for a in Links(done.text).links]
    status = pr.get(daily, headers=HTML)
    edit = next(a['href'] for a in Links(status.text).links if a.get('href', '').startswith('/ins/daily?edit='))
    assert 'value="20"' in pr.get(edit, headers=HTML).text
    listing = pr.get('/ins/status', params={'period': 'all', 'item': world.wo_no, 'defect': 'DF01'})
    loss = next(a['href'] for a in Links(listing.text).links if a.get('href', '').startswith('/ins/loss-rate?'))
    assert 'item=' + world.wo_no in loss and 'defect=DF01' in loss
    page = pr.get(loss, headers=HTML)
    assert page.status_code == 200
    row = page.text.split(f'지시 {world.wo_no} ·', 1)[1].split('</tr>', 1)[0]
    assert '일보 1일' in row and '전체 누계 50' in row and '검사 남음 30' in row
    assert '불량유형 1 (예시) 2' in row and '>5<' in row
    assert 'period=all&amp;defect=DF01' in row
    narrow = _get(pr, **{'from': day, 'to': day, 'wo': world.wo_no, 'sort': 'left'})
    assert '검사 남음 30' in narrow.text
