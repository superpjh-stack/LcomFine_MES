"""PRD-040 생산 로스 사용성 — 기간 · 상태 건수 · 정렬 · 찾기 · 원 수량 막대 · 비율 없음(D-519) · 잘못된 값 422."""
import pytest

from tests.test_dev2_world import pr, world  # noqa: F401

URL = "/prd/loss-rate"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-PRD-041")
def test_loss_screen_filters_sorts_and_no_ratio(world, pr):  # noqa: F811
    world.daily(pr, 33)
    page = _get(pr, q=world.wo_no, period="all").text
    row = page.split(f"지시 {world.wo_no} ·", 1)[1].split("</tr>")[0]
    assert "%" not in row and "lr-bar--loss" in row and "미확정 (D-519)" in page and ">38<" in page
    assert "진행 중" in page and "로스 많은 순" in page and "지시보다 덜 만든 순" in page
    assert world.wo_no in _get(pr, q=world.wo_no, period="all", sort="short", state="open").text
    assert f"지시 {world.wo_no} ·" not in _get(pr, q=world.wo_no, period="all", state="done").text
    for bad in ({"sort": "x"}, {"state": "x"}, {"period": "x"}, {"from": "2026-10-21", "to": "2026-10-20"}):
        assert _get(pr, **bad).status_code == 422, bad
