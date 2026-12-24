"""MAT-020 불출 사용성 — 지시 고르기 · 그 지시의 LOT 표(가용 먼저 · 먼저 입고) · 저장 후 화면 · 찾기 · 지시서 바코드."""
import pytest

from lcomfine.db import conn
from test_dev2_world import pr, world  # noqa: F401

URL = "/mat/issues"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-MAT-021", "F-MAT-023")
def test_pick_order_scan_table_and_done(world, pr):  # noqa: F811
    old, new, waiting = world.receive(pr, 10, 20, 5)
    for lot in (old, new):
        world.pass_incoming(pr, lot)
    assert f"?wo={world.wo_no}" in _get(pr, pq=world.wo_no).text
    page = _get(pr, wo=world.wo_no).text
    assert "data-issue-scan" in page and f'name="work_order_id" value="{world.wo}"' in page
    usable, blocked = page.split("data-issue-blocked")
    assert f'data-lot="{old}"' in usable and f'data-lot="{waiting}"' in blocked                 # 검사대기는 아래 따로
    assert usable.index(f'data-lot="{old}"') < usable.index(f'data-lot="{new}"')
    assert usable.split(f'data-lot="{new}"')[0].count("먼저 입고") >= 1
    assert "먼저 입고" not in usable.split(f'data-lot="{new}"')[1].split("</tr>")[0]
    r = pr.post(URL, data={"work_order_id": str(world.wo), "lot_no": [old], "location_id": [str(world.loc1)], "qty": ["4"]},
                headers=HTML, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"{URL}?wo={world.wo_no}&done=")
    page = pr.get(r.headers["location"], headers=HTML).text
    assert "불출했습니다" in page and "이 지시의 불출" in page and f"<code>{old}</code>" in page
    assert f"<code>{old}</code>" in _get(pr, q=old).text and f"<code>{old}</code>" not in _get(pr, q=new).text
    conn.x("update work_order set status = '완료' where id = %s", (world.wo,))
    page = _get(pr, wo=world.wo_no).text
    assert "불출할 수 없습니다" in page and "data-issue-scan" not in page


@pytest.mark.fn("F-WO-024")
def test_order_print_has_barcode(world, pr):  # noqa: F811
    page = pr.get(f"/wo/orders/{world.wo}/print", headers=HTML).text
    assert f"바코드 {world.wo_no}" in page


@pytest.mark.fn("F-MAT-021", "F-MAT-023", "F-WO-023", "F-HOME-011")
def test_issue_round_trip_and_pending_after_cancel(world, pr):  # noqa: F811
    assert '/mat/issues?pending=1' in pr.get("/", headers=HTML).text
    orders = pr.get("/wo/orders", params={"q": world.wo_no}, headers=HTML).text
    assert f'/mat/issues?wo={world.wo_no}' in orders
    page = _get(pr, wo=world.wo_no).text
    assert f'/wo/orders?q={world.wo_no}' in page
    lot, = world.receive(pr, 10)
    world.pass_incoming(pr, lot)
    iid = world.issue(pr, lot, 4).json()["issue_id"]
    link = f'?wo={world.wo_no}"'
    pending = _get(pr, pending="1", pq=world.p).text
    assert link not in pending and f'?wo={world.wo2_no}"' in pending
    assert "추가 불출" in _get(pr, pq=world.wo_no).text
    assert "불출했습니다" not in _get(pr, wo=world.wo2_no, done=iid).text
    assert pr.post(f"{URL}/{iid}", data={"cancel": "1"}).status_code == 200
    assert link in _get(pr, pending="1", pq=world.p).text
    assert "불출했습니다" not in _get(pr, wo=world.wo_no, done=iid).text


@pytest.mark.fn("F-MAT-023")
def test_only_blocked_stock(world, pr, monkeypatch):  # noqa: F811
    from lcomfine.app.routers import mat
    lot, = world.receive(pr, 5)
    stock = [s for s in mat._issuable() if s["lot_no"] == lot]
    monkeypatch.setattr(mat, "_issuable", lambda: stock)
    page = _get(pr, wo=world.wo_no).text
    assert "입고검사 대기 보기" in page and "data-issue-blocked" in page
    assert "data-issue-scan" not in page and "불출 등록" not in page
