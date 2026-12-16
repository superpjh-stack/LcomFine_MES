"""STD-030 판 현장 전달 · 회수 (D-536 · 2026-12-15 회의 C2)."""
import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_item, uniq


@pytest.fixture
def p():
    prefix = uniq("plho")
    yield prefix
    cleanup(prefix)


def _plate(c, p, it):
    r = c.post("/std/plates", data={"plate_code": p + "-PL", "plate_name": "(예시) 판", "item_code": it["item_code"],
                                    "used_on": "2026-12-01", "handed_to": "(예시) 현장 반장"})
    assert r.status_code == 200
    return r.json()["id"]


@pytest.mark.fn("F-STD-031", "F-STD-032", "F-STD-034")
def test_handover_then_return(p):
    it = make_item(p)
    c = client("pr")
    pid = _plate(c, p, it)
    u = conn.q1("select id, handed_to, returned_on from plate_usage where plate_id = %s", (pid,))
    uid = u["id"]
    assert u["handed_to"] == "(예시) 현장 반장" and u["returned_on"] is None
    page = c.get("/std/plates", params={"view": "list", "missing": "out"}).text
    assert f"edit=use%3A{pid}" in page and "현장에 나감 · 회수 전" in page        # 목록 줄 (판 행의 「사용 기록」 링크)
    detail = c.get("/std/plates", params={"plate": pid}).text
    assert f'name="return_usage_id" value="{u["id"]}"' in detail
    # 회수 — 전달일보다 앞이면 422, 맞으면 기록, 두 번은 422
    assert c.post(f"/std/plates/{pid}", data={"return_usage_id": u["id"], "returned_on": "2026-11-30"}).status_code == 422
    assert c.post(f"/std/plates/{pid}", data={"return_usage_id": u["id"], "returned_on": "2026-12-03", "return_note": "(예시) 이상 없음"}).status_code == 200
    u = conn.q1("select returned_on, returned_by, return_note from plate_usage where id = %s", (uid,))
    assert str(u["returned_on"]) == "2026-12-03" and u["returned_by"] and u["return_note"] == "(예시) 이상 없음"
    assert c.post(f"/std/plates/{pid}", data={"return_usage_id": uid, "returned_on": "2026-12-04"}).status_code == 422
    assert f"edit=use%3A{pid}" not in c.get("/std/plates", params={"view": "list", "missing": "out"}).text
    # 판 정보는 회수로 바뀌지 않는다
    assert conn.q1("select plate_name from plate where id = %s", (pid,))["plate_name"] == "(예시) 판"


@pytest.mark.fn("F-STD-032")
def test_return_rejects_other_plate_usage_and_read_only(p):
    it = make_item(p)
    c = client("pr")
    pid = _plate(c, p, it)
    uid = conn.q1("select id from plate_usage where plate_id = %s", (pid,))["id"]
    other = conn.q1("insert into plate (plate_code, plate_name, created_by) values (%s, '(예시) 다른 판', 'test') returning id", (p + "-PL2",))["id"]
    assert c.post(f"/std/plates/{other}", data={"return_usage_id": uid, "returned_on": "2026-12-03"}).status_code == 404
    assert c.post(f"/std/plates/{pid}", data={"return_usage_id": "x", "returned_on": "2026-12-03"}).status_code == 422
    assert c.post(f"/std/plates/{pid}", data={"return_usage_id": uid, "returned_on": ""}).status_code == 422
    assert client("sl").post(f"/std/plates/{pid}", data={"return_usage_id": uid, "returned_on": "2026-12-03"}).status_code == 403
