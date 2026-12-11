"""INS-030 검사일보현황 사용성 — 기간 빠른 선택 · 불량유형별 합(누르면 그 유형만) · 일자별 막대 · 날짜 묶음 · 지시번호 찾기 · 잘못된 값 422."""
import pytest

from tests.test_dev2_world import pr, world  # noqa: F401

URL = "/ins/status"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-INS-031")
def test_ins_status_types_days_and_filter(world, pr):  # noqa: F811
    for day, codes, qtys in (("2026-10-20", ["DF01", "DF02"], ["3", "2"]), ("2026-10-21", ["DF02"], ["4"])):
        pr.post("/ins/daily", data={"work_order_id": str(world.wo), "work_date": day, "inspected_qty": "100",
                                    "defect_code": codes, "defect_code_qty": qtys})
    q = {"from": "2026-10-20", "to": "2026-10-21", "item": world.wo_no}
    page = _get(pr, **q).text
    assert page.count(f"지시 {world.wo_no}") == 2 and "불량유형별" in page and "defect=DF02" in page and "hist-day" in page
    assert "불량유형 2 (예시)" in page and ">6<" in page and ">9<" in page                  # DF02 3+… 합 6 · 불량 합 9
    one = _get(pr, **q, defect="DF01").text
    assert one.count(f"지시 {world.wo_no}") == 1 and "전체 일보 보기" in one
    assert "최근 3개월" in _get(pr).text
    for bad in ({"period": "1y"}, {"from": "2026-10-21", "to": "2026-10-20"}):
        assert _get(pr, **bad).status_code == 422, bad
