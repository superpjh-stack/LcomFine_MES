"""STD-010 제조사양기준서 사용성 — 등록할 제품 · 등록 폼 · 새 개정 · 삭제/사용 중지 구분 · 권한."""
import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_customer, make_item, make_order, make_request, uniq

URL = "/std/spec-sheets"


@pytest.fixture
def p():
    prefix = uniq("spux")
    yield prefix
    cleanup(prefix)


@pytest.mark.fn("F-STD-011", "F-STD-014")
def test_todo_product_then_registered_then_new_revision(p):
    it, c = make_item(p), client("pr")
    page = c.get(URL, params={"q": it["item_code"]}).text
    assert f"edit=new%3A{it['id']}" in page and "사양 등록</a>" in page                # 사양이 없는 제품 → 등록 단추
    form = c.get(URL, params={"edit": f"new:{it['id']}"}).text
    assert f'name="item_id" value="{it["id"]}"' in form and "data-kv-editor" in form
    assert c.post(URL, data={"item_id": str(it["id"]), "title": "첫 사양", "content": "색상=4도"}).status_code == 200
    page = c.get(URL, params={"q": it["item_code"]}).text
    assert "첫 사양" in page and "새 개정</a>" in page
    form = c.get(URL, params={"edit": f"new:{it['id']}"}).text
    assert "색상=4도" in form and "개정 2" in form                                   # 이전 개정 내용이 채워진다
    assert f"edit=new%3A{it['id']}" not in c.get(URL, params={"q": it["item_code"], "view": "todo"}).text


@pytest.mark.fn("F-STD-014")
def test_bad_new_target_and_view(p):
    c = client("pr")
    for bad in ("new:", "new:x", "new:99999999999"):
        assert c.get(URL, params={"edit": bad}).status_code == 404
    assert c.get(URL, params={"edit": f"new:{make_item(p, use_yn='N')['id']}"}).status_code == 404
    assert c.get(URL, params={"view": "x"}).status_code == 422


@pytest.mark.fn("F-STD-012", "F-STD-013")
def test_used_spec_stops_and_comes_back(p):
    it, cu, c = make_item(p), make_customer(p), client("pr")
    sid = conn.q1("insert into spec_sheet (item_id, title, content) values (%s, 'x', '{\"a\": \"1\"}') returning id", (it["id"],))["id"]
    page = lambda: c.get(URL, params={"q": it["item_code"]}).text
    assert ">삭제</button>" in page()
    rq = make_request(p, customer_id=cu["id"], item_id=it["id"])
    wo = make_order(p, request_id=rq["id"], item_id=it["id"])
    conn.x("update work_order set spec_sheet_id = %s where id = %s", (sid, wo["id"]))
    assert ">사용 중지</button>" in page() and ">삭제</button>" not in page()
    c.post(f"{URL}/{sid}/delete")
    assert ">다시 사용</button>" in page() and "a=1" in page()


@pytest.mark.fn("F-STD-014")
def test_read_only_dept_sees_no_write_buttons(p):
    it = make_item(p)
    page = client("ds").get(URL, params={"q": it["item_code"]}).text
    assert it["item_code"] in page and "edit=new" not in page
    assert 'id="spec-form"' not in client("ds").get(URL, params={"edit": f"new:{it['id']}"}).text
