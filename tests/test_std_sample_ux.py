"""STD-050 표준견본서 사용성 — 작성할 제품 · 다시 작성 · 사용 중지/다시 사용 · 출력 · 권한."""
import re

import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_item, uniq

URL = "/std/sample-sheets"


@pytest.fixture
def p():
    prefix = uniq("ssux")
    yield prefix
    cleanup(prefix)


@pytest.mark.fn("F-STD-051", "F-STD-053", "F-STD-054")
def test_todo_then_write_then_print_and_rewrite(p):
    it, c = make_item(p), client("sl")
    assert f"edit=new%3A{it['id']}" in c.get(URL, params={"q": it["item_code"]}).text
    form = c.get(URL, params={"edit": f"new:{it['id']}"}).text
    assert f'name="item_id" value="{it["id"]}"' in form and "data-kv-editor" in form
    r = c.post(URL, data={"item_id": str(it["id"]), "title": "첫 견본", "content": "색상=4도"},
               headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith(f"?view=list&item={it['id']}")      # 바로 출력할 수 있는 목록으로
    page = c.get(r.headers["location"]).text
    assert "첫 견본" in page and "출력</a>" in page and "다시 작성</a>" in page
    assert "색상=4도" in c.get(URL, params={"edit": f"new:{it['id']}"}).text
    sid = conn.q1("select id from sample_sheet where item_id = %s", (it["id"],))["id"]
    sheet = client("pr").get(f"{URL}/{sid}/print").text
    assert "data-print" in sheet and "색상" in sheet and "견본 붙이는 곳" in sheet


@pytest.mark.fn("F-STD-051")
def test_spec_is_not_shown_to_dept_without_spec_screen(p):
    it = make_item(p)
    conn.x("insert into spec_sheet (item_id, title, content) values (%s, 'x', '{\"비공개항목\": \"1\"}')", (it["id"],))
    assert client("sl").get("/std/spec-sheets").status_code == 403
    assert "비공개항목" not in client("sl").get(URL, params={"edit": f"new:{it['id']}"}).text
    assert "비공개항목" in client("admin").get(URL, params={"edit": f"new:{it['id']}"}).text


@pytest.mark.fn("F-STD-052", "F-STD-053")
def test_stop_button_keeps_content_and_readers_have_no_write_buttons(p):
    it, c = make_item(p), client("sl")
    sid = conn.q1("""insert into sample_sheet (item_id, title, content, issued_on, note) values (%s, '견본', '{"a": "1", "b": "2"}',
                     '2026-10-21', '메모') returning id""", (it["id"],))["id"]
    state = lambda: conn.q1("select title, content, issued_on, note from sample_sheet where id = %s", (sid,))
    before = state()
    for label, use in (("사용 중지", "N"), ("다시 사용", "Y")):
        page = c.get(URL, params={"q": it["item_code"]}).text
        form = re.search(rf'<form method="post" action="/std/sample-sheets/{sid}" class="inline">(.*?)</form>', page, re.S).group(1)
        assert f">{label}</button>" in form
        assert c.post(f"{URL}/{sid}", data=dict(re.findall(r'name="(\w+)" value="([^"]*)"', form))).status_code == 200
        assert state() == before and conn.q1("select use_yn from sample_sheet where id = %s", (sid,))["use_yn"] == use
    ro = client("pr").get(URL, params={"q": it["item_code"]}).text
    assert "출력</a>" in ro and "수정</a>" not in ro and "다시 작성</a>" not in ro


@pytest.mark.fn("F-STD-053")
def test_bad_targets(p):
    c = client("sl")
    for bad in ("new:", "new:x", "new:99999999999", "x"):
        assert c.get(URL, params={"edit": bad}).status_code == 404, bad
    for k in ("view", "use"):
        assert c.get(URL, params={k: "x"}).status_code == 422
