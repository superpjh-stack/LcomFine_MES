"""PRD-010 생산일보 사용성 — 하루 단위 화면 · 일보 쓸 작업 고르기 · 지시서 바코드 · 입력 패널 · 저장 후 · 수정 링크."""
import pytest

from tests.test_dev2_world import pr, world  # noqa: F401

URL = "/prd/daily"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-PRD-011", "F-PRD-012", "F-PRD-013")
def test_day_pick_enter_done_and_edit(world, pr):  # noqa: F811
    day = "2026-10-20"
    page = _get(pr, date=day, pq=world.wo_no[:-1]).text
    assert f"work_order={world.wo}" in page and "일보 쓸 작업 고르기" in page and "화요일" in page
    r = pr.get(URL, params={"date": day, "pq": world.wo_no}, headers=HTML, follow_redirects=False)       # 지시서 바코드
    assert r.status_code == 303 and r.headers["location"].endswith(f"wo={world.wo_no}")
    page = _get(pr, date=day, wo=world.wo_no, equipment="EQ01").text
    assert "생산 실적 입력" in page and 'id="focus-daily-form"' in page and "양품 누계" in page
    r = pr.post(URL, data={"work_order_id": str(world.wo), "work_date": day, "equipment_code": "EQ01",
                           "produced_qty": "50", "good_qty": "47", "loss_qty": "3"}, headers=HTML, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"{URL}?date={day}&done=")
    did = r.headers["location"].rsplit("=", 1)[1]
    page = pr.get(r.headers["location"], headers=HTML).text
    assert "저장했습니다" in page and f"?edit={did}" in page and world.wo_no in page
    page = _get(pr, edit=did).text
    assert "등록된 일보 수정" in page and f'action="{URL}/{did}"' in page and 'value="47"' in page
    r = pr.post(f"{URL}/{did}", data={"good_qty": "48"}, headers=HTML, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"{URL}?date={day}&done={did}"
    assert _get(pr, edit="999999999").status_code == 404
