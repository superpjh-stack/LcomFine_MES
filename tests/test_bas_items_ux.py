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
