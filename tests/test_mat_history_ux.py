"""MAT-040 입고·불출 내역 사용성 — 기간 빠른 선택(기본 최근 30일) · 구분 건수 · 한 칸 찾기 · 날짜 묶음 · 추적 링크 · 잘못된 값 422."""
import pytest

from lcomfine.db import conn
from test_dev2_world import pr, world  # noqa: F401

URL = "/mat/history"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-MAT-041")
def test_history_periods_kinds_search_and_links(world, pr):  # noqa: F811
    a, b = world.receive(pr, 7, 8)
    world.pass_incoming(pr, a)
    world.issue(pr, a, 3)
    page = _get(pr, q=a).text
    assert "최근 30일" in page and 'status-pill is-active' in page and "hist-day" in page
    assert page.count(f"<code>{a}</code>") == 2 and f"<code>{b}</code>" not in page           # 입고 + 불출
    assert "−3" in page and "+7" in page and f"lot_no={a}" in page
    page = _get(pr, q=a, kind="불출").text
    assert page.count(f"<code>{a}</code>") == 1 and "지시 " + world.wo_no in page
    conn.x("update material_receipt set received_on = current_date - 40 where id = (select receipt_id from material_lot where lot_no = %s)", (b,))
    assert f"<code>{b}</code>" not in _get(pr, q=b).text                                           # 기본 30일 밖
    assert f"<code>{b}</code>" in _get(pr, q=b, period="90d").text
    assert f"<code>{b}</code>" in _get(pr, q=b, period="all").text
    for bad in ({"period": "1y"}, {"kind": "출하"}, {"from": "2026-12-10", "to": "2026-12-01"}):
        assert _get(pr, **bad).status_code == 422, bad


def test_history_record_filter_and_csv(world, pr):  # noqa: F811
    lot, = world.receive(pr, 10)
    world.pass_incoming(pr, lot)
    iid = world.issue(pr, lot, 4).json()["issue_id"]
    assert pr.post(f"/mat/issues/{iid}", data={"cancel": "1"}).status_code == 200
    canceled = _get(pr, q=lot, record="canceled").text
    active = _get(pr, q=lot, record="active").text
    assert "−4" in canceled and "+10" not in canceled
    assert "+10" in active and "−4" not in active
    csv = _get(pr, q=lot, record="canceled", format="csv").text
    assert lot in csv and "취소" in csv and len(csv.splitlines()) == 2
    assert _get(pr, record="unknown").status_code == 422
