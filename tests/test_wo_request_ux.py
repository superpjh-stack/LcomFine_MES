"""WO-010 생산의뢰서 사용성 — 제품 찾아 등록 · 거래처 글자 · 다시 의뢰 · 바로 확정/취소 · 납기 빠른 필터 · 권한."""
import re

import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_customer, make_item, make_order, make_request, uniq

URL = "/wo/requests"


@pytest.fixture
def p():
    prefix = uniq("rqux")
    yield prefix
    for r in conn.q("select r.request_no from production_request r join item i on i.id = r.item_id where i.item_code like %s", (prefix + "%",)):
        conn.x("delete from notification where dedupe_key = %s", (f"request_created:{r['request_no']}",))
    conn.x("delete from production_request r using item i where i.id = r.item_id and i.item_code like %s and r.created_by <> 'test'", (prefix + "%",))
    cleanup(prefix)


@pytest.mark.fn("F-WO-011")
def test_pick_product_and_customer_by_name(p):
    it, cu, c = make_item(p), make_customer(p), client("sl")
    assert it["item_code"] not in c.get(URL).text                                 # 전 품목을 싣지 않는다
    assert f"edit=new%3A{it['id']}" in c.get(URL, params={"edit": "new", "pq": it["item_code"]}).text
    form = c.get(URL, params={"edit": f"new:{it['id']}"}).text
    assert f'name="item_id" value="{it["id"]}"' in form
    label = f"{p} 거래처 (예시) ({cu['customer_code']})"
    assert f'<option value="{label}">' in form
    base = {"item_id": str(it["id"]), "qty": "5", "due_date": "2026-12-31"}
    bad = c.post(URL, data={**base, "customer_text": p + "없음"})
    assert bad.status_code == 422 and bad.json()["fields"][0]["name"] == "거래처"
    for text in (label, cu["customer_code"], f"{p} 거래처 (예시)"):
        r = c.post(URL, data={**base, "customer_text": text})
        assert r.status_code == 200, r.text
        row = conn.q1("select customer_id, item_id from production_request where id = %s", (r.json()["id"],))
        assert row == {"customer_id": cu["id"], "item_id": it["id"]}
    assert f'value="{label}"' in c.get(URL, params={"edit": f"new:{it['id']}"}).text.split("<datalist")[0]   # 지난 거래처가 채워진다
    copy = c.get(URL, params={"edit": f"copy:{r.json()['id']}"}).text
    assert 'name="qty" value="5"' in copy and 'name="due_date" value=""' in copy   # 납기는 새로 정한다


@pytest.mark.fn("F-WO-012", "F-WO-013")
def test_confirm_and_cancel_buttons_keep_values(p):
    it, cu, c = make_item(p), make_customer(p), client("sl")
    rq = make_request(p, customer_id=cu["id"], item_id=it["id"], qty="12.5")
    conn.x("update production_request set note = '메모' where id = %s", (rq["id"],))
    state = lambda: conn.q1("select customer_id, item_id, qty, due_date, note from production_request where id = %s", (rq["id"],))
    before = state()
    for label, status in (("확정", "확정"), ("의뢰 취소", "취소")):
        page = c.get(URL, params={"q": rq["request_no"]}).text
        forms = re.findall(rf'<form method="post" action="/wo/requests/{rq["id"]}" class="inline">(.*?)</form>', page, re.S)
        form = next(f for f in forms if f">{label}</button>" in f)
        assert c.post(f"{URL}/{rq['id']}", data=dict(re.findall(r'name="(\w+)" value="([^"]*)"', form))).json()["status"] == status
        assert state() == before
    page = client("ds").get(URL, params={"q": rq["request_no"]}).text               # 조회만 하는 부서
    assert rq["request_no"] in page and "수정</a>" not in page and "다시 의뢰</a>" not in page
    assert "의뢰할 제품 고르기" not in client("ds").get(URL, params={"edit": "new"}).text


@pytest.mark.fn("F-WO-012")
def test_edit_locked_when_ordered(p):
    it, other, cu, c = make_item(p), make_item(p + "B"), make_customer(p), client("sl")
    rq = make_request(p, customer_id=cu["id"], item_id=it["id"])
    data = {"customer_id": str(cu["id"]), "qty": "1", "due_date": "2026-12-31"}
    assert c.post(f"{URL}/{rq['id']}", data={**data, "item_code": other["item_code"], "status": "확정"}).status_code == 200
    assert conn.q1("select item_id from production_request where id = %s", (rq["id"],))["item_id"] == other["id"]
    assert c.post(f"{URL}/{rq['id']}", data={**data, "item_code": p + "없음", "status": "확정"}).status_code == 422
    make_order(p, request_id=rq["id"], item_id=other["id"])
    conn.x("update production_request set status = '지시완료' where id = %s", (rq["id"],))
    form = c.get(URL, params={"edit": str(rq["id"])}).text
    assert "바꿀 수 없습니다</span>" in form and ">확인대기</option>" not in form
    page = c.get(URL, params={"q": rq["request_no"]}).text
    assert "의뢰 취소</button>" not in page and ">확정</button>" not in page


@pytest.mark.fn("F-WO-013")
def test_due_filter_and_bad_targets(p):
    it, cu, c = make_item(p), make_customer(p), client("sl")
    late = make_request(p + "L", customer_id=cu["id"], item_id=it["id"], due="current_date - 1")["request_no"]
    week = make_request(p + "W", customer_id=cu["id"], item_id=it["id"], due="current_date + 7")["request_no"]
    get = lambda **kw: c.get(URL, params={"q": p, **kw}).text
    assert f"의뢰 {late} " in get(due="late") and f"의뢰 {week} " not in get(due="late")
    assert f"의뢰 {week} " in get(due="week") and f"의뢰 {late} " not in get(due="week")
    conn.x("update production_request set status = '취소' where request_no = %s", (late,))
    assert f"의뢰 {late} " not in get(due="late")
    assert c.get(URL, params={"due": "x"}).status_code == 422
    for bad in ("new:", "new:x", "new:99999999999", "copy:", "copy:99999999999", "x"):
        assert c.get(URL, params={"edit": bad}).status_code == 404, bad
