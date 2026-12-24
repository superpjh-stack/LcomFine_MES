"""WO-040 공정상태 사용성 — 지금 단계 · 다음 할 일 · 납기 필터 · 권한에 따른 링크."""
import re

import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_customer, make_item, make_order, make_request, uniq

URL = "/wo/status"


@pytest.fixture
def s():
    p = uniq("stux")
    it, cu = make_item(p), make_customer(p)
    rq = make_request(p, customer_id=cu["id"], item_id=it["id"], due="current_date - 1")
    wo = make_order(p, request_id=rq["id"], item_id=it["id"], qty=10)
    yield wo
    conn.x("delete from production_daily where work_order_id = %s", (wo["id"],))
    cleanup(p)


def _stage(wo, who="pr", **kw):
    page = client(who).get(URL, params={"q": wo["work_order_no"], **kw}).text
    m = re.search(r'<td class="changed-cell"><span class="chip chip--\w+">([^<]+)</span>', page)
    return (m.group(1) if m else None), page


@pytest.mark.fn("F-WO-041")
def test_stage_follows_records(s):
    no = s["work_order_no"]
    stage, page = _stage(s)
    assert stage == "불출 대기" and f"?wo={no}" in page
    conn.x("update work_order set status = '진행' where id = %s", (s["id"],))
    stage, page = _stage(s)
    assert stage == "생산 중" and "일보 입력</a>" in page
    conn.x("insert into production_daily (work_order_id, work_date, equipment_code, produced_qty, good_qty) "
           "values (%s, current_date, 'X', 4, 4)", (s["id"],))
    stage, page = _stage(s)
    assert stage == "생산 중" and 'value="40" aria-label="생산"' in page
    conn.x("update production_daily set good_qty = 12 where work_order_id = %s", (s["id"],))
    stage, page = _stage(s)
    assert stage == "입고 대기" and 'value="100" aria-label="생산"' in page and "제품 입고</a>" in page
    assert "제품 입고</a>" not in _stage(s, "sl")[1] and "진행 보기</a>" in _stage(s, "sl")[1]   # 영업부는 입고 화면 권한이 없다
    sales = _stage(s, "sl")[1]
    assert "일보 현황</a>" not in sales and "설비 순서</a>" not in sales
    conn.x("update work_order set status = '취소' where id = %s", (s["id"],))
    assert _stage(s)[0] == "취소" and _stage(s, due="late")[0] is None


@pytest.mark.fn("F-WO-041")
def test_filters(s):
    assert _stage(s, stage="불출 대기")[0] == "불출 대기" and _stage(s, stage="생산 중")[0] is None
    assert _stage(s, due="late")[0] and _stage(s, due="week")[0] is None
    assert _stage(s, status="발행")[0] and _stage(s, status="완료")[0] is None
    assert _stage(s, equipment="없는설비")[0] is None
    for bad in ({"stage": "x"}, {"due": "x"}, {"status": "x"}):
        assert client("pr").get(URL, params=bad).status_code == 422
