"""INS-020 검사일보출력 사용성 — 일자 이동 · 불량유형별 칸 · 유형 합계 · 빈 날 가까운 날 안내 · 인쇄 단추."""
import pytest

from tests.test_dev2_world import pr, world  # noqa: F401

URL = "/ins/daily/print"
HTML = {"accept": "text/html"}


@pytest.mark.fn("F-INS-021")
def test_ins_print_types_totals_and_near(world, pr):  # noqa: F811
    pr.post("/ins/daily", data={"work_order_id": str(world.wo), "work_date": "2026-10-20", "inspected_qty": "100",
                                "defect_code": ["DF01", "DF02"], "defect_code_qty": ["3", "2"]})
    page = pr.get(URL, params={"date": "2026-10-20"}, headers=HTML).text
    assert page.count('class="sheet print-sheet prd-sheet ins-sheet"') == 1 and "data-print" in page
    assert "불량유형별" in page and "불량유형 1 (예시)" in page and ">3<" in page and ">5<" in page
    assert "/ins/status?from=2026-10-20&amp;to=2026-10-20" in page
    assert "2026-10-19" in page and "2026-10-21" in page
    empty = pr.get(URL, params={"date": "2026-10-23"}, headers=HTML).text
    assert "미수집" in empty and "가까운 날" in empty and "2026-10-20" in empty
