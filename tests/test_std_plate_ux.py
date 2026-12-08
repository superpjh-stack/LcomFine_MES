"""STD-030 판관리 사용성 — 등록할 제품 · 제품 코드 입력 · 사용 기록 · 사용 중지/다시 사용 · 권한."""
import re

import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_customer, make_item, make_order, make_request, uniq

URL = "/std/plates"


@pytest.fixture
def p():
    prefix = uniq("plux")
    yield prefix
    cleanup(prefix)


@pytest.mark.fn("F-STD-031", "F-STD-034")
def test_todo_product_then_plate_by_item_code(p):
    it, c = make_item(p), client("ds")
    assert f"edit=new%3A{it['id']}" in c.get(URL, params={"q": it["item_code"]}).text
    form = c.get(URL, params={"edit": f"new:{it['id']}"}).text
    assert f'name="item_code" value="{it["item_code"]}"' in form
    bad = c.post(URL, data={"plate_code": p + "P", "plate_name": "x", "item_code": p + "없음"})
    assert bad.status_code == 422 and "제품 코드" in bad.json()["message"]
    r = c.post(URL, data={"plate_code": p + "P", "plate_name": "판", "item_code": it["item_code"]})
    assert conn.q1("select item_id from plate where id = %s", (r.json()["id"],))["item_id"] == it["id"]
    page = c.get(URL, params={"q": it["item_code"]}).text                     # 제품 코드로 판을 찾는다
    assert p + "P" in page and "사용 기록</a>" in page
    assert p + "P" in c.get(URL, params={"q": p, "missing": "storage"}).text
    assert f"edit=new%3A{it['id']}" not in c.get(URL, params={"q": it["item_code"], "view": "todo"}).text


@pytest.mark.fn("F-STD-032", "F-STD-033")
def test_usage_form_keeps_plate_then_stop_and_reuse(p):
    it, cu, c = make_item(p), make_customer(p), client("pr")
    rq = make_request(p, customer_id=cu["id"], item_id=it["id"])
    wo = make_order(p, request_id=rq["id"], item_id=it["id"])
    pid = conn.q1("""insert into plate (plate_code, plate_name, item_id, made_on, storage, note)
                     values (%s, '판', %s, '2026-10-01', '선반 A', '메모') returning id""", (p + "P", it["id"]))["id"]
    state = lambda: conn.q1("select plate_name, item_id, made_on, storage, note, use_yn from plate where id = %s", (pid,))
    before, page = state(), lambda: c.get(URL, params={"q": p + "P"}).text
    assert ">삭제</button>" in page()
    html = c.get(URL, params={"edit": f"use:{pid}"}).text
    form = re.search(r'<form method="post" action="/std/plates/\d+" id="plate-form">(.*?)</form>', html, re.S).group(1)
    fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"', form))
    assert fields["work_order_no"] == wo["work_order_no"] and fields["used_on"]          # 지시가 하나면 채워진다
    assert c.post(f"{URL}/{pid}", data=fields).json()["message"] == "사용 이력을 남겼습니다"
    assert state() == before                                                             # 판 정보는 그대로
    assert conn.q1("select work_order_id from plate_usage where plate_id = %s", (pid,))["work_order_id"] == wo["id"]
    assert ">사용 중지</button>" in page() and ">삭제</button>" not in page()
    c.post(f"{URL}/{pid}/delete")
    form = re.search(rf'<form method="post" action="/std/plates/{pid}" class="inline">(.*?)</form>', page(), re.S).group(1)
    assert ">다시 사용</button>" in form
    assert c.post(f"{URL}/{pid}", data=dict(re.findall(r'name="(\w+)" value="([^"]*)"', form))).status_code == 200
    assert state() == before


@pytest.mark.fn("F-STD-034")
def test_bad_targets(p):
    c = client("pr")
    for bad in ("new:", "new:x", "new:99999999999", "use:", "use:x", "use:99999999999", "x"):
        assert c.get(URL, params={"edit": bad}).status_code == 404, bad
    for k in ("view", "use", "missing"):
        assert c.get(URL, params={k: "x"}).status_code == 422
