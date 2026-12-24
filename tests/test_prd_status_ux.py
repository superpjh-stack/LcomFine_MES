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


@pytest.mark.fn("F-WO-032", "F-WO-041", "F-PRD-031", "F-PRD-013")
def test_sequence_status_daily_round_trip(world, pr):  # noqa: F811
    import html

    first = world.daily(pr, 30, day="2025-01-02")
    second = world.daily(pr, 12, eq="EQ02")
    world.daily(pr, 60, wo_id=world.wo2)
    seq = f"/wo/sequence?eq=EQ01#wo-{world.wo}"
    stage = f"/wo/status?wo={world.wo_no}"
    detail = f"{URL}?wo={world.wo_no}&period=all"
    assert stage in pr.get(seq, headers=HTML).text
    page = html.unescape(pr.get(stage, headers=HTML).text)
    assert seq in page and detail in page and world.wo2_no not in page
    assert "양품 목표 잔량 58" in page and "출하 잔량 100" in page
    page = html.unescape(pr.get(detail, headers=HTML).text)
    assert stage in page and ">42<" in page and world.wo2_no not in page
    assert f"/prd/daily?edit={first}#daily-form" in page
    assert f"wo={world.wo_no}&equipment=EQ02" in page
    filtered = pr.get(detail + "&equipment=EQ02", headers=HTML).text
    assert f"/prd/daily?edit={first}#daily-form" not in filtered
    link = f"/prd/daily?edit={second}#daily-form"
    assert link in filtered and ">12<" in filtered
    assert f'action="/prd/daily/{second}"' in pr.get(link, headers=HTML).text
    assert world.wo_no not in _get(pr, wo=world.p, period="all").text
