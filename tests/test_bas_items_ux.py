"""BAS-010 품목 관리 사용성 — 빠른 필터 · 조건 유지 · 삭제/사용 중지 구분 · 권한."""
import pytest

from lcomfine.app.routers import bas
from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_customer, make_item, make_request, uniq


@pytest.fixture
def p():
    prefix = uniq("itux")
    yield prefix
    cleanup(prefix)


@pytest.mark.fn("F-BAS-012", "F-BAS-013", "F-BAS-014")
def test_used_item_offers_stop_then_reuse(p):
    it, cu = make_item(p), make_customer(p)
    c = client("pr")
    page = lambda **kw: c.get("/bas/items", params={"q": it["item_code"], **kw}).text
    assert ">삭제</button>" in page()                                    # 아무 데도 안 쓰인 품목
    make_request(p, customer_id=cu["id"], item_id=it["id"], due="current_date + 1")
    with conn.tx() as cur:
        assert bool(bas.referencing(cur, "item", it["id"])) and it["id"] in bas.referenced_ids("item", [it["id"]])
    assert ">사용 중지</button>" in page() and ">삭제</button>" not in page()
    assert c.post(f"/bas/items/{it['id']}/delete").json()["result"] == "사용 중지"
    assert ">다시 사용</button>" in page(use="N") and ">사용 중지</button>" not in page(use="N")


@pytest.mark.fn("F-BAS-014")
def test_filters_are_kept_and_missing_unit(p):
    it = make_item(p)
    conn.x("update item set unit = null where id = %s", (it["id"],))
    c = client("pr")
    r = c.get("/bas/items", params={"q": it["item_code"], "missing": "unit"})
    assert r.status_code == 200 and f"edit={it['id']}#item-form" in r.text and "missing=unit" in r.text
    conn.x("update item set unit = 'EA' where id = %s", (it["id"],))
    assert f"edit={it['id']}" not in c.get("/bas/items", params={"q": it["item_code"], "missing": "unit"}).text
    assert c.get("/bas/items", params={"missing": "x"}).status_code == 422
    assert "다시 사용" not in client("sl").get("/bas/items").text and "수정</a>" not in client("sl").get("/bas/items").text


def test_receipt_policy_and_location_batch(p):
    c = client("pr")
    data = {"item_code": p + "S", "item_name": "포장재", "item_type": "부자재", "inspection": "skip"}
    assert c.post("/bas/items", data=data).status_code == 200
    item = conn.q1("select inspection_required from item where item_code=%s", (p + "S",))
    assert item["inspection_required"] is False
    assert "검사 생략" in c.get("/bas/items", params={"q": p}).text
    wh = {"warehouse_code": p + "W", "warehouse_name": "보관", "initial_locations": "A=첫째\nA=둘째"}
    assert c.post("/bas/warehouses", data=wh).status_code == 422
    wh["initial_locations"] = "A=첫째\nB\t둘째"
    result = c.post("/bas/warehouses", data=wh)
    assert result.status_code == 200, result.text
    assert conn.q1("select count(*) n from location where warehouse_id=%s", (result.json()["id"],))["n"] == 2


def test_item_page_boundaries(p):
    with conn.tx() as cur:
        cur.execute("""insert into item(item_code,item_name,item_type)
                       select %s || lpad(n::text,3,'0'), '소모품', '소모품' from generate_series(1,51) n""", (p,))
    c = client("pr")
    first = c.get("/bas/items", params={"q": p, "item_type": "소모품"}).text
    last = c.get("/bas/items", params={"q": p, "item_type": "소모품", "page": 2}).text
    assert p + "001" in first and p + "051" not in first
    assert p + "001" not in last and p + "051" in last
