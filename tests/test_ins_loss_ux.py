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
