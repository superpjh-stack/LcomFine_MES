"""BAS-010 고객사 발주명(D-535) — 내부 품목명은 그대로, 거래처마다 발주서 · 거래명세서에 쓰는 이름을 따로 둔다."""
import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_customer, make_item, uniq


@pytest.fixture
def p():
    prefix = uniq("cin")
    yield prefix
    cleanup(prefix)


def _names(item_id):
    return {r["customer_code"]: r["customer_item_name"] for r in conn.q(
        """select c.customer_code, n.customer_item_name from customer_item_name n join customer c on c.id = n.customer_id
            where n.item_id = %s""", (item_id,))}


def _form(it, **kw):
    return {"item_name": "(예시) 내부 제품명", "item_type": "제품", "use_yn": "Y", **kw}


@pytest.mark.fn("F-BAS-011", "F-BAS-012", "F-BAS-014")
def test_customer_item_names_saved_listed_searched(p):
    a, b = make_customer(p + "a"), make_customer(p + "b")
    c = client("pr")
    code = p + "-item"
    r = c.post("/bas/items", data={"item_code": code, "item_name": "(예시) 내부 제품명", "item_type": "제품",
                                   "customer_names": f"{a['customer_code']}=(예시) 발주명 A\n{b['customer_code']}=(예시) 발주명 B"})
    assert r.status_code == 200
    it = conn.q1("select id, item_name from item where item_code = %s", (code,))
    assert _names(it["id"]) == {a["customer_code"]: "(예시) 발주명 A", b["customer_code"]: "(예시) 발주명 B"}
    assert it["item_name"] == "(예시) 내부 제품명"                     # 내부 이름은 그대로
    # 수정 = 적은 그대로 맞춘다 (빠진 거래처는 지운다)
    assert c.post(f"/bas/items/{it['id']}", data=_form(it, customer_names=f"{a['customer_code']}=(예시) 바뀐 발주명")).status_code == 200
    assert _names(it["id"]) == {a["customer_code"]: "(예시) 바뀐 발주명"}
    # 「다시 사용」 처럼 칸을 보내지 않으면 건드리지 않는다
    assert c.post(f"/bas/items/{it['id']}", data=_form(it)).status_code == 200
    assert _names(it["id"]) == {a["customer_code"]: "(예시) 바뀐 발주명"}
    page = c.get("/bas/items", params={"q": "바뀐 발주명"}).text      # 발주명으로도 찾는다
    edit_page = c.get("/bas/items", params={"edit": it["id"]}).text
    assert 'name="customer_names_sent"' in edit_page
    assert code in c.get("/bas/items", params={"customer": a["customer_code"]}).text
    assert code not in c.get("/bas/items", params={"customer": b["customer_code"]}).text
    assert code in page and "발주명 · (예시) 바뀐 발주명" in page
    assert f"{a['customer_code']}=(예시) 바뀐 발주명" in c.get("/bas/items", params={"edit": it["id"]}).text


@pytest.mark.fn("F-BAS-012")
def test_customer_item_names_reject_bad_lines(p):
    it, cu = make_item(p), make_customer(p)
    c = client("pr")
    for bad in ("없는코드=이름", cu["customer_code"], f"{cu['customer_code']}=", f"{cu['customer_code']}=" + "가" * 201):
        r = c.post(f"/bas/items/{it['id']}", data=_form(it, customer_names=bad))
        assert r.status_code == 422, bad
    assert _names(it["id"]) == {}
    assert client("sl").post(f"/bas/items/{it['id']}", data=_form(it, customer_names="")).status_code == 403


@pytest.mark.fn("F-BAS-013")
def test_names_alone_do_not_block_delete(p):
    it, cu = make_item(p), make_customer(p)
    c = client("pr")
    c.post(f"/bas/items/{it['id']}", data=_form(it, customer_names=f"{cu['customer_code']}=(예시) 발주명"))
    assert c.post(f"/bas/items/{it['id']}/delete").json()["result"] == "삭제"
    assert conn.q1("select count(*) as n from customer_item_name where item_id = %s", (it["id"],))["n"] == 0


@pytest.mark.fn("F-BAS-012")
def test_empty_field_clears_all_names(p):
    """빈 칸으로 저장하면 모두 지운다 — FastAPI 는 빈 글자를 None 으로 주므로 `customer_names_sent` 로 폼을 알아본다."""
    it, cu = make_item(p), make_customer(p)
    c = client("pr")
    c.post(f"/bas/items/{it['id']}", data=_form(it, customer_names=f"{cu['customer_code']}=(예시) 발주명"))
    assert _names(it["id"])
    assert c.post(f"/bas/items/{it['id']}", data=_form(it, customer_names="", customer_names_sent="1")).status_code == 200
    assert _names(it["id"]) == {}
