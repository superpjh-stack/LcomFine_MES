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


@pytest.mark.fn("F-STD-034", "F-STD-032", "F-WO-023", "F-PRD-013")
def test_order_job_reference_and_plate_context(p):
    from test_dev1_common import make_customer, make_request, make_order
    from test_std_artwork_ux import _art
    from tests.test_history_ux import Links

    it, cu, c = make_item(p), make_customer(p), client("pr")
    iid = it["id"]
    req = make_request(p, customer_id=cu["id"], item_id=iid)
    wo = make_order(p, item_id=iid, request_id=req["id"])
    other = make_order(p + "B", item_id=iid, request_id=req["id"])
    no = wo["work_order_no"]
    art = _art(iid, 1, "지정 그림")
    _art(iid, 2, "새 그림")
    conn.x("update artwork set use_yn='N' where id=%s", (art,))
    spec = conn.q1("insert into spec_sheet (item_id,title,use_yn) values (%s,'지정 규격','N') returning id", (iid,))
    conn.x("update work_order set spec_sheet_id=%s, artwork_id=%s where id=%s", (spec["id"], art, wo["id"]))
    pid = _plate(c, p, it)
    editor = c.get("/wo/orders", params={"edit": wo["id"]}).text
    assert f'/std/spec-sheets?item={iid}' in editor and f'/std/artworks?item={iid}' in editor
    job = f"/prd/daily?wo={no}#job-reference"
    assert job in c.get("/wo/orders", params={"q": no}).text
    page = c.get(job).text
    assert "지정 규격 / 개정 1" in page and "지정 그림 / 1차" in page and "새 그림" not in page
    assert page.count("사용 중지 · 작업 전 확인") == 2 and "data-artwork-zoom" in page
    assert "이 지시의 판 사용 기록 없음" in page
    plate_url = next(a["href"] for a in Links(page).links if a.get("href", "").startswith("/std/plates?item="))
    use = next(a["href"] for a in Links(c.get(plate_url).text).links if f"edit=use%3A{pid}" in a.get("href", ""))
    assert f'name="work_order_no" value="{no}"' in c.get(use).text
    assert c.post(f"/std/plates/{pid}", data={"plate_name": "현장판", "item_code": it["item_code"],
                  "used_on": "2026-12-02", "work_order_no": no, "handed_to": "생산 반장"}).status_code == 200
    page = c.get(job).text
    assert "현장 전달 · 생산 반장 · 회수 전" in page and f"?plate={pid}#plate-usage" in page
    assert "생산 반장" not in c.get("/prd/daily", params={"wo": other["work_order_no"]}).text
    assert f"/wo/orders?q={no}" in c.get("/std/plates", params={"plate": pid}).text
