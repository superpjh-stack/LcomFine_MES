"""STD-060 예외제품관리 사용성 — 검색해서 지정 · 지정 해제/다시 지정 · 사유 검색."""
import re

import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_item, uniq

URL = "/std/exception-items"


@pytest.fixture
def p():
    prefix = uniq("exux")
    yield prefix
    cleanup(prefix)


@pytest.mark.fn("F-STD-061", "F-STD-064")
def test_search_product_then_designate(p):
    it, c = make_item(p), client("admin")
    assert it["item_code"] not in c.get(URL).text                                    # 전 제품을 싣지 않는다
    assert f"edit=new%3A{it['id']}" in c.get(URL, params={"q": it["item_code"]}).text
    assert f'name="item_id" value="{it["id"]}"' in c.get(URL, params={"edit": f"new:{it['id']}"}).text
    assert c.post(URL, data={"item_id": str(it["id"]), "reason": p + "사유"}).status_code == 200
    page = c.get(URL, params={"q": p + "사유"}).text                                 # 사유로도 찾는다
    assert it["item_code"] in page and f"edit=new%3A{it['id']}" not in page
    assert c.get(URL, params={"edit": f"new:{it['id']}"}).status_code == 404         # 이미 지정한 제품


@pytest.mark.fn("F-STD-062", "F-STD-063")
def test_release_keeps_reason_then_delete_is_offered(p):
    it, c = make_item(p), client("admin")
    eid = conn.q1("insert into exception_item (item_id, reason, note) values (%s, '사유', '메모') returning id", (it["id"],))["id"]
    for label, use, deletable in (("지정 해제", "N", False), ("다시 지정", "Y", True)):
        page = c.get(URL, params={"q": it["item_code"]}).text
        assert (">삭제</button>" in page) is deletable
        form = re.search(rf'<form method="post" action="/std/exception-items/{eid}" class="inline">(.*?)</form>', page, re.S).group(1)
        assert f">{label}</button>" in form
        assert c.post(f"{URL}/{eid}", data=dict(re.findall(r'name="(\w+)" value="([^"]*)"', form))).status_code == 200
        assert conn.q1("select reason, note, use_yn from exception_item where id = %s", (eid,)) == \
            {"reason": "사유", "note": "메모", "use_yn": use}


@pytest.mark.fn("F-STD-064")
def test_bad_targets(p):
    c = client("admin")
    for bad in ("new:", "new:x", "new:99999999999", "x"):
        assert c.get(URL, params={"edit": bad}).status_code == 404, bad
    assert c.get(URL, params={"use": "x"}).status_code == 422
    assert client("pr").get(URL).status_code == 403
