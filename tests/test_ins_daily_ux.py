"""INS-010 검사일보 사용성 — 하루 단위 · 작업 고르기 · 지시 패널(누계 · 지난 검사일보) · 수정 불러오기 · 저장 후 돌아오기."""
import pytest

from tests.test_dev2_world import pr, world  # noqa: F401

URL = "/ins/daily"
HTML = {"accept": "text/html"}


@pytest.mark.fn("F-INS-013")
def test_ins_daily_day_pick_and_edit(world, pr):  # noqa: F811
    world.daily(pr, 30)
    day = "2026-10-20"
    pick = pr.get(URL, params={"date": day, "pq": world.wo_no[1:]}, headers=HTML).text
    assert "검사일보 쓸 작업 고르기" in pick and f"work_order={world.wo}" in pick
    form = pr.get(URL, params={"date": day, "work_order": world.wo}, headers=HTML).text
    assert "검사 결과 입력" in form and "생산 양품 누계" in form and 'name="defect_code_qty"' in form
    r = pr.post(URL, data={"work_order_id": str(world.wo), "work_date": day, "inspected_qty": "50",
                           "defect_code": ["DF01"], "defect_code_qty": ["4"]}, headers=HTML, follow_redirects=False)
    assert r.status_code in (200, 303)
    did = pr.post(URL, data={"work_order_id": str(world.wo), "work_date": "2026-10-21", "inspected_qty": "10"}).json()["daily_id"]
    page = pr.get(URL, params={"date": day}, headers=HTML).text
    assert "DF01 4" in page and "다음 날" in page and "1</b>" in page
    edit = pr.get(URL, params={"edit": did}, headers=HTML).text
    assert "등록된 검사일보 수정" in edit and 'value="10"' in edit and "2026-10-21" in edit
    assert pr.get(URL, params={"edit": "999999999"}, headers=HTML).status_code == 404
