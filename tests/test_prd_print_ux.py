"""PRD-020 생산일보출력 사용성 — 일자 이동 · 설비별 묶음 · 소계 · 설비 필터 · 설비마다 한 장 · 빈 날 가까운 날 안내."""
import pytest

from tests.test_dev2_world import pr, world  # noqa: F401

URL = "/prd/daily/print"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-PRD-021")
def test_print_groups_filters_split_and_near(world, pr):  # noqa: F811
    world.daily(pr, 40)
    world.daily(pr, 10, eq="EQ02")
    page = _get(pr, date="2026-10-20").text
    assert page.count('class="sheet print-sheet prd-sheet"') == 1 and "소계" in page and "data-print" in page
    assert "2026-10-19" in page and "2026-10-21" in page                                    # ◀ ▶
    one = _get(pr, date="2026-10-20", equipment="EQ02").text
    assert "소계" not in one and ">10<" in one
    split = _get(pr, date="2026-10-20", split="1").text
    assert split.count('class="sheet print-sheet prd-sheet"') >= 2 and "/ " in split
    empty = _get(pr, date="2026-10-22").text
    assert "미수집" in empty and "일보가 있는 가까운 날" in empty and "2026-10-20" in empty


def test_print_scope_and_missing_equipment(world, pr):  # noqa: F811
    world.daily(pr, 40)
    page = _get(pr, date="2026-10-20", equipment="EQ01").text
    assert "인쇄 대상 · 2026-10-20" in page and "생산일보 업무 선택" in page
    assert "/prd/status?from=2026-10-20&amp;to=2026-10-20" in page
    missing = _get(pr, date="2026-10-20", equipment="NO-DAILY").text
    assert "다른 설비 일보" in missing and "data-print disabled" in missing
    assert "에 입력한 생산일보가 없습니다" not in missing
