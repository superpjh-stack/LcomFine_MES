"""PRD-030 생산일보현황 사용성 — 기간 빠른 선택 · 설비별 합(누르면 그 설비) · 일자별 막대 · 날짜 묶음 · 지시번호로 찾기 · 잘못된 값 422."""
import pytest

from tests.test_dev2_world import pr, world  # noqa: F401

URL = "/prd/status"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-PRD-031")
def test_status_periods_equipment_and_search(world, pr):  # noqa: F811
    world.daily(pr, 30)
    world.daily(pr, 12, eq="EQ02")
    page = _get(pr, **{"from": "2026-10-20", "to": "2026-10-20", "item": world.wo_no}).text
    assert page.count(world.wo_no) >= 2 and "설비별 양품" in page and "ps-cols__col" in page and "hist-day" in page
    assert "equipment=EQ02" in page and "양품 합" in page and ">42<" in page
    one = _get(pr, **{"from": "2026-10-20", "to": "2026-10-20", "item": world.wo_no, "equipment": "EQ02"}).text
    assert "전체 설비 보기" in one and ">12<" in one
    assert "최근 3개월" in _get(pr).text
    for bad in ({"period": "1y"}, {"from": "2026-10-21", "to": "2026-10-20"}):
        assert _get(pr, **bad).status_code == 422, bad
