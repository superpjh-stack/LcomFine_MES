"""HOME-010 급한 순 할 일 목록 — 카드 건수와 같은 조건 · 정렬 · 중복 제거 · 권한."""
import pytest

from lcomfine.app import rbac
from lcomfine.app.routers import home
from lcomfine.db import conn
from test_dev1_common import client


def _user(login):
    u = conn.q1("select user_id, login_id, user_name, role_code from sys_user where login_id = %s", (login,))
    return rbac.User(u["user_id"], u["login_id"], u["user_name"], u["role_code"], u["role_code"], "정상")


@pytest.mark.fn("F-HOME-011")
@pytest.mark.parametrize("role", ["sl", "pr", "sh", "ds"])
def test_list_matches_card_count_and_is_sorted(role):
    user = _user(role)
    groups = home.cards_for(user)
    for c in groups[0]["cards"]:
        w = home.WORKS[c["key"]]
        if rbac.can(user, w.screen_id or c["screen"].screen_id):
            assert len(home.work_list(user, groups, c["key"])) == c["count"], c["key"]
    rows = home.work_list(user, groups)
    days = [r["d_day"] for r in rows if r["d_day"] is not None]
    assert days == sorted(days)
    assert all(r["d_day"] is None for r in rows[len(days):])           # 납기 없는 일은 맨 뒤
    refs = [r["ref"] for r in rows]
    assert len(refs) == len(set(refs))                                 # 한 건은 한 줄


@pytest.mark.fn("F-HOME-011")
@pytest.mark.parametrize("role", ["sl", "pr", "sh", "ds", "ac", "st", "ex", "admin"])
def test_every_kind_of_link_opens(role):
    c = client(role)
    assert c.get("/").status_code == 200
    user = _user(role)
    groups = home.cards_for(user)
    for card in (x for g in groups for x in g["cards"]):
        assert c.get("/", params={"task": card["key"]}).status_code == 200
        rows = home.work_list(user, groups, card["key"])
        if rows:
            assert c.get(rows[0]["href"]).status_code == 200, rows[0]["href"]


@pytest.mark.fn("F-HOME-011")
def test_other_department_task_is_rejected():
    assert client("sl").get("/", params={"task": "pr_wait_issue"}).status_code == 422


@pytest.mark.fn("F-HOME-011")
def test_work_page_search_and_due_boundaries():
    rows = [dict(what="인쇄 제품", who="거래처", ref=f"WO-{i}", request_no="REQ-A", title="불출", dept="생산", d_day=d)
            for i, d in enumerate([-1, 0, 1, 3, 4, None])]
    result = home.work_page(rows, "  req-a  인쇄 ", "soon", 1)
    assert result["counts"] == {"all": 6, "late": 1, "today": 1, "soon": 2, "later": 1, "none": 1}
    assert result["rows"] == rows[2:4]
    assert home.work_page(rows, "wo-5", "none", 1)["rows"] == rows[-1:]
    assert home.work_page(rows, "없음", "all", 1)["total"] == 0


@pytest.mark.fn("F-HOME-011")
def test_work_page_after_first_hundred():
    rows = [{"d_day": i} for i in range(105)]
    result = home.work_page(rows, "", "all", 999)
    assert result["rows"] == rows[100:]
    assert result["page"] == result["pages"] == 11
    assert result["start"] == 101
