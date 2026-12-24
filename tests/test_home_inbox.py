"""HOME-020 알림함 — 같은 건 묶기 · 묶음 처리 · 다른 부서와 다른 건은 그대로."""
import pytest

from lcomfine.app import notify
from lcomfine.db import conn
from test_dev1_common import cleanup, client, uniq


@pytest.fixture
def p():
    prefix = uniq("inbox")
    yield prefix
    cleanup(prefix)
    conn.x("delete from notification where dedupe_key like %s", (prefix + "%",))


def _emit(p, n, link):
    with conn.tx() as cur:
        notify.emit(cur, "due_d3_unshipped", link=link, dedupe_key=f"{p}:{n}", text=f"{p} 알림{n} (예시)")
    return {r["to_role"]: r["id"] for r in conn.q("select id, to_role from notification where dedupe_key = %s", (f"{p}:{n}",))}


def _open(i):
    return conn.q1("select handled_at from notification where id = %s", (i,))["handled_at"] is None


@pytest.mark.fn("F-HOME-021", "F-HOME-022")
def test_same_case_is_one_row_and_closes_together(p):
    link = f"/trk/due?request={p}"
    a, b = _emit(p, 1, link), _emit(p, 2, link)
    other = _emit(p, 3, link + "x")
    c = client("sl")
    html = c.get("/home/notifications").text
    unread = html.split("<h2>처리됨")[0]
    assert f"{p} 알림2" in unread and f"{p} 알림1" not in unread and "같은 알림 2번" in unread   # 최근 것 한 줄
    newer = _emit(p, 4, link)                                    # 화면을 연 뒤에 온 알림
    assert c.post(f"/home/notifications/{b['SL']}/handle", data={"upto": "same"}).json()["handled"] == 2
    assert not _open(a["SL"]) and not _open(b["SL"])
    assert _open(newer["SL"]) and _open(other["SL"])            # 못 본 것 · 다른 건은 남는다
    assert _open(a["PR"]) and _open(b["PR"])                    # 다른 부서는 그대로


@pytest.mark.fn("F-HOME-022")
def test_single_handle_keeps_contract(p):
    a, b = _emit(p, 1, "/trk/due?request=z"), _emit(p, 2, "/trk/due?request=z")
    assert client("sl").post(f"/home/notifications/{b['SL']}/handle").status_code == 200
    assert _open(a["SL"]) and not _open(b["SL"])


@pytest.mark.fn("F-HOME-021")
@pytest.mark.parametrize("role", ["sl", "pr", "sh", "ds", "ac", "st", "ex", "admin"])
def test_inbox_opens_for_every_department(role):
    assert client(role).get("/home/notifications").status_code == 200


@pytest.mark.fn("F-HOME-021")
def test_grouped_alerts_keep_distinct_events_and_unlinked_rows():
    rows = [{"id": i, "link": link, "event_key": event}
            for i, (link, event) in enumerate([("/a", "due"), ("/a", "due"), ("/a", "new"), (None, "new"), (None, "new")], 1)]
    assert [(r["id"], r["times"]) for r in notify.grouped(rows)] == [(1, 2), (3, 1), (4, 1), (5, 1)]
