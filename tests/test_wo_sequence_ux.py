"""WO-030 생산순서관리 사용성 — 설비별 보기 · 맨 앞 · n 번째 · 납기 순 · 찾기 · 저장 후 자리."""
import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_customer, make_item, make_order, make_request, uniq

URL = "/wo/sequence"


@pytest.fixture
def s():
    p = uniq("squx")
    eq = p + "EQ"
    conn.x("insert into sys_common_code (group_code, code, code_name) values ('설비', %s, '설비 (예시)')", (eq,))
    it, cu = make_item(p), make_customer(p)
    ids = []
    for n, due in enumerate((5, 3, 4, 9)):                          # 지시마다 납기가 다르다
        rq = make_request(f"{p}{n}", customer_id=cu["id"], item_id=it["id"], due=f"current_date + {due}")
        ids.append(make_order(f"{p}{n}", request_id=rq["id"], item_id=it["id"], equipment_code=eq)["id"])
    yield p, eq, ids
    cleanup(p)


@pytest.mark.fn("F-WO-031")
def test_moves(s):
    _, eq, (a, b, c_, d) = s
    c = client("pr")
    move = lambda i, **data: c.post(f"{URL}/{i}/move", data=data)
    assert move(d, direction="first").json()["order"] == [d, b, c_, a]          # 정하기 전 = 납기 순
    assert move(d, direction="first").status_code == 422
    assert move(d, direction="to", position="3").json()["order"] == [b, c_, d, a]
    assert move(b, direction="to", position="4").json()["order"] == [c_, d, a, b]
    for bad in ("", "0", "5", "x"):
        assert move(b, direction="to", position=bad).status_code == 422, bad
    conn.x("update work_order set status = '진행' where id = %s", (d,))
    assert move(a, direction="due").json()["order"] == [d, b, c_, a]            # 진행 중 먼저, 그다음 납기
    seq = conn.q("select work_order_id from work_sequence where equipment_code = %s order by seq_no", (eq,))
    assert [x["work_order_id"] for x in seq] == [d, b, c_, a]
    r = c.post(f"{URL}/{a}/move", data={"direction": "up"}, follow_redirects=False,
               headers={"accept": "text/html", "referer": f"http://testserver{URL}?eq={eq}"})
    assert r.status_code == 303 and r.headers["location"] == f"{URL}?eq={eq}#wo-{a}"


@pytest.mark.fn("F-WO-032")
def test_views(s):
    p, eq, ids = s
    c = client("pr")
    page = c.get(URL).text
    assert f"{URL}?eq={eq}" in page and "data-seq-list" not in page
    assert page.count(f"{URL}?eq={eq}#wo-") == 3                                # 설비마다 앞 3건
    page = c.get(URL, params={"eq": eq}).text
    assert all(f'id="wo-{i}"' in page for i in ids) and "data-seq-list" in page
    page = c.get(URL, params={"q": f"{p}3WO"}).text
    assert f"<strong>{eq}</strong> 4번째" in page
    assert c.get(URL, params={"eq": p + "없음"}).status_code == 404
    conn.x("update work_order set equipment_code = null where id = %s", (ids[0],))
    assert f"?edit={ids[0]}#order-form" in c.get(URL).text                      # 설비 정하기


def test_search_unassigned_order(s):
    _, _, ids = s
    conn.x("update work_order set equipment_code = null where id = %s", (ids[0],))
    number = conn.q1("select work_order_no from work_order where id = %s", (ids[0],))["work_order_no"]
    page = client("pr").get(URL, params={"q": number}).text
    assert "설비 미정" in page and f"?edit={ids[0]}#order-form" in page
    assert 'aria-label="작업지시 업무 순서"' in page
