"""STD-020 표준관리 사용성 — 등록 · 복사 · 사용 중지/다시 사용 · 내용 검색 · 권한."""
import re

import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, uniq

URL = "/std/standards"


@pytest.fixture
def p():
    prefix = uniq("stux")
    yield prefix
    conn.x("delete from standard where standard_code like %s", (prefix + "%",))
    cleanup(prefix)


def _make(p):
    return conn.q1("insert into standard (standard_code, standard_name, content) values (%s, %s, %s::jsonb) returning id",
                   (p + "S", p + "이름", '{"' + p + '항목": "값1", "둘": "2"}'))["id"]


@pytest.mark.fn("F-STD-021", "F-STD-024")
def test_search_by_condition_and_copy(p):
    sid, c = _make(p), client("pr")
    assert p + "이름" in c.get(URL, params={"q": p + "항목"}).text
    form = c.get(URL, params={"edit": f"copy:{sid}"}).text
    assert 'action="/std/standards"' in form and f"{p}항목=값1" in form and f'value="{p}S"' not in form   # 코드는 새로 정한다
    for bad in ("copy:", "copy:x", "copy:99999999999", "x"):
        assert c.get(URL, params={"edit": bad}).status_code == 404
    assert c.get(URL, params={"use": "x"}).status_code == 422


@pytest.mark.fn("F-STD-022", "F-STD-023", "F-STD-024")
def test_stop_keeps_content_then_delete_is_offered(p):
    sid, c = _make(p), client("pr")
    page = lambda: c.get(URL, params={"q": p}).text
    assert ">사용 중지</button>" in page() and ">삭제</button>" not in page()
    form = re.search(rf'<form method="post" action="/std/standards/{sid}" class="inline">(.*?)</form>', page(), re.S).group(1)
    fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"', form))
    before = conn.q1("select standard_name, content, note from standard where id = %s", (sid,))
    assert c.post(f"{URL}/{sid}", data=fields).status_code == 200
    assert conn.q1("select standard_name, content, note from standard where id = %s", (sid,)) == before   # 단추가 조건을 지우지 않는다
    assert conn.q1("select use_yn from standard where id = %s", (sid,))["use_yn"] == "N"
    assert ">다시 사용</button>" in page() and ">삭제</button>" in page()
