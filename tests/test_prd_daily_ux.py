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


@pytest.mark.fn("F-MAT-023", "F-PRD-013", "F-PRD-011", "F-HOME-011")
def test_issue_to_daily_and_first_entry_filter(world, pr):  # noqa: F811
    import html
    import re

    lot, = world.receive(pr, 10)
    world.pass_incoming(pr, lot)
    assert world.issue(pr, lot, 4).status_code == 200
    issues = f"/mat/issues?wo={world.wo_no}"
    page = pr.get(issues, headers=HTML).text
    assert f'href="{URL}?wo={world.wo_no}#daily-form"' in page
    page = _get(pr, wo=world.wo_no, date="2026-10-20").text
    assert f'href="{issues}"' in page and "이 지시의 불출 내역" in page
    assert 'name="equipment_code" value="EQ01"' in page
    link = re.search(r'href="([^"]+)" aria-label="다음 날"', page).group(1)
    tomorrow = pr.get(html.unescape(link), headers=HTML).text
    assert f'name="work_order_id" value="{world.wo}"' in tomorrow
    assert 'name="work_date" value="2026-10-21"' in tomorrow
    assert 'name="equipment_code" value="EQ01"' in tomorrow
    did = world.daily(pr, 47)
    saved = _get(pr, date="2026-10-20", done=did).text
    assert "생산 52 · 양품 47 · 로스 5" in saved and "저장한 일보 수정" in saved
    assert "저장한 일보 수정" not in _get(pr, date="2026-10-21", done=did).text
    assert "남은 양품 목표</dt><dd>53" in _get(pr, edit=did).text
    assert "/prd/daily?first=1" in pr.get("/", headers=HTML).text
    first = _get(pr, date="2026-10-21", first="1", pq=world.p).text
    assert f"work_order={world.wo}#daily-form" not in first
    assert f"work_order={world.wo2}#daily-form" in first
    assert f"work_order={world.wo}#daily-form" in _get(pr, date="2026-10-21", pq=world.p).text


def test_edit_excludes_previous_good_quantity(world, pr):  # noqa: F811
    world.daily(pr, 40)
    world.daily(pr, 10, eq="EQ02")
    page = _get(pr, date="2026-10-20", wo=world.wo_no, equipment="EQ01").text
    assert "기존 실적을 대체합니다" in page
    assert float(page.split('data-before="')[1].split('"')[0]) == 10
