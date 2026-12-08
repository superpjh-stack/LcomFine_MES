"""STD-040 시안등록 사용성 — 등록할 제품 · 새 차수 · 이전과 비교 · 사용 중지/다시 사용 · 쪽 나눔 · 권한."""
import base64
import re

import pytest

from lcomfine.app.routers import std
from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_item, uniq

URL = "/std/artworks"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4XkAAAAASUVORK5CYII=")


@pytest.fixture
def p():
    prefix = uniq("arux")
    yield prefix
    cleanup(prefix)


def _art(item_id, ver=1, title="시안"):
    return conn.q1("""insert into artwork (item_id, title, version, file_name, content_type, image)
                      values (%s, %s, %s, 'a.png', 'image/png', %s) returning id""", (item_id, title, ver, PNG))["id"]


@pytest.mark.fn("F-STD-041", "F-STD-043")
def test_todo_then_register_then_new_version_and_compare(p):
    it, c = make_item(p), client("ds")
    assert f"edit=new%3A{it['id']}" in c.get(URL, params={"q": it["item_code"]}).text
    assert f'name="item_id" value="{it["id"]}"' in c.get(URL, params={"edit": f"new:{it['id']}"}).text
    r = c.post(URL, data={"item_id": str(it["id"]), "title": "첫 시안"}, files={"image": ("a.png", PNG, "image/png")})
    assert r.status_code == 200
    page = c.get(URL, params={"q": it["item_code"]}).text
    assert "첫 시안" in page and "새 차수</a>" in page and "이전과 비교</a>" not in page
    second = _art(it["id"], 2)
    assert f"compare={r.json()['id']}&amp;compare={second}" in c.get(URL, params={"q": it["item_code"]}).text
    assert f"edit=new%3A{it['id']}" not in c.get(URL, params={"q": it["item_code"], "view": "todo"}).text
    ro = client("pr").get(URL, params={"q": it["item_code"]}).text                # 생산부는 조회만
    assert "새 차수</a>" not in ro and "이전과 비교</a>" in ro


@pytest.mark.fn("F-STD-042")
def test_stop_button_keeps_image_and_comes_back(p):
    it, c = make_item(p), client("ds")
    aid = _art(it["id"])
    for label, use in (("사용 중지", "N"), ("다시 사용", "Y")):
        page = c.get(URL, params={"q": it["item_code"]}).text
        form = re.search(rf'<form method="post" action="/std/artworks/{aid}" class="inline">(.*?)</form>', page, re.S).group(1)
        assert f">{label}</button>" in form
        assert c.post(f"{URL}/{aid}", data=dict(re.findall(r'name="(\w+)" value="([^"]*)"', form))).status_code == 200
        row = conn.q1("select title, use_yn, image from artwork where id = %s", (aid,))
        assert row["title"] == "시안" and row["use_yn"] == use and bytes(row["image"]) == PNG


@pytest.mark.fn("F-STD-043")
def test_paging_and_bad_targets(p):
    it, c = make_item(p), client("ds")
    for v in range(1, std.ART_PAGE + 2):
        _art(it["id"], v)
    first, second = (c.get(URL, params={"q": it["item_code"], "page": n}).text for n in ("1", "2"))
    assert first.count('<article class="artwork-card') == std.ART_PAGE and second.count('<article class="artwork-card') == 1
    assert c.get(URL, params={"q": it["item_code"], "page": "99"}).status_code == 200
    for bad in ("new:", "new:x", "new:99999999999", "x"):
        assert c.get(URL, params={"edit": bad}).status_code == 404, bad
    for k in ("view", "use", "page"):
        assert c.get(URL, params={k: "x"}).status_code == 422
