"""WO-020 생산지시서 사용성 — 의뢰 고르기 · 남은 수량/지난 설비 채움 · 저장 후 이동 · 바로 상태 변경 · 사용 중지 사양 유지 · 필터."""
import html
import re

import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_customer, make_item, make_order, make_request, uniq

URL = "/wo/orders"


@pytest.fixture
def p():
    prefix = uniq("woux")
    yield prefix
    mine = "select w.id from work_order w join item i on i.id = w.item_id where i.item_code like %s"
    for r in conn.q(f"select work_order_no from work_order where id in ({mine})", (prefix + "%",)):
        conn.x("delete from notification where dedupe_key = %s", (f"order_issued:{r['work_order_no']}",))
    conn.x(f"delete from work_order where id in ({mine})", (prefix + "%",))
    cleanup(prefix)


def _field(page, name):
    return html.unescape(re.search(rf'<input[^>]*name="{name}"[^>]* value="([^"]*)"', page).group(1))


@pytest.mark.fn("F-WO-021", "F-WO-023")
def test_pick_request_and_prefill(p):
    it, cu, c = make_item(p), make_customer(p), client("pr")
    eq = conn.q1("select code from sys_common_code where group_code = '설비' and use_yn = 'Y' order by code limit 1")["code"]
    rq = make_request(p, customer_id=cu["id"], item_id=it["id"], qty=10, status="확정")
    link = f"?request_no={rq['request_no']}#order-form"
    assert link in c.get(URL, params={"edit": "new", "pq": rq["request_no"]}).text
    page = c.get(URL, params={"request_no": rq["request_no"]}).text
    assert _field(page, "qty") == "10"
    make_order(p, request_id=rq["id"], item_id=it["id"], qty=4, equipment_code=eq)
    conn.x("update production_request set status = '지시완료' where id = %s", (rq["id"],))
    page = c.get(URL, params={"request_no": rq["request_no"]}).text                   # 추가 지시
    assert _field(page, "qty") == "6" and "남은 수량 6" in page and f'<option value="{eq}" selected>' in page
    assert link in c.get(URL, params={"edit": "new", "pq": rq["request_no"]}).text
    assert link not in c.get(URL, params={"edit": "new"}).text                        # 기다리는 의뢰가 아니다
    r = c.post(URL, data={"request_id": str(rq["id"]), "qty": "6"}, follow_redirects=False,
               headers={"accept": "text/html", "referer": f"http://testserver{URL}?request_no={rq['request_no']}"})
    no = conn.q1("select work_order_no from work_order where request_id = %s order by id desc limit 1", (rq["id"],))["work_order_no"]
    assert r.status_code == 303 and r.headers["location"] == f"{URL}?q={no}"          # 작성 폼이 다시 열리지 않는다
    page = c.get(URL, params={"request_no": rq["request_no"]}).text
    assert _field(page, "qty") == "" and "의뢰 수량을 모두 지시했습니다" in page
    conn.x("update production_request set status = '취소' where id = %s", (rq["id"],))
    page = c.get(URL, params={"request_no": rq["request_no"]}).text
    assert "지시서를 만들 수 없습니다" in page and 'name="request_id"' not in page


@pytest.mark.fn("F-WO-022")
def test_status_buttons_keep_values(p):
    it, cu, c = make_item(p), make_customer(p), client("pr")
    rq = make_request(p, customer_id=cu["id"], item_id=it["id"])
    wo = make_order(p, request_id=rq["id"], item_id=it["id"], qty="12.5")
    spec = conn.q1("insert into spec_sheet (item_id, title, use_yn) values (%s, 'x', 'N') returning id", (it["id"],))["id"]
    conn.x("update work_order set note = '메모 \"가\"', planned_on = '2026-12-20', spec_sheet_id = %s where id = %s", (spec, wo["id"]))
    state = lambda: conn.q1("select qty, equipment_code, planned_on, note, spec_sheet_id, artwork_id from work_order where id = %s", (wo["id"],))
    before = state()

    def press(label):
        page = c.get(URL, params={"q": wo["work_order_no"]}).text
        forms = re.findall(rf'<form method="post" action="/wo/orders/{wo["id"]}" class="inline">(.*?)</form>', page, re.S)
        form = next(x for x in forms if f">{label}</button>" in x)
        data = {k: html.unescape(v) for k, v in re.findall(r'name="(\w+)" value="([^"]*)"', form)}
        return c.post(f"{URL}/{wo['id']}", data=data).json()["status"]

    assert press("지시 취소") == "취소"
    conn.x("update work_order set status = '발행' where id = %s", (wo["id"],))
    assert press("생산 시작") == "진행" and press("생산 완료") == "완료"
    assert state() == before
    page = c.get(URL, params={"edit": str(wo["id"])}).text                            # 사용 중지 사양도 수정 저장에서 빠지지 않는다
    assert f'<option value="{spec}" selected>' in page and "(사용 중지)" in page
    conn.x("update work_order set status = '진행' where id = %s", (wo["id"],))
    assert "지시 취소</button>" not in c.get(URL, params={"q": wo["work_order_no"]}).text


@pytest.mark.fn("F-WO-023", "F-WO-024")
def test_filters_and_print(p):
    it, cu, c = make_item(p), make_customer(p), client("pr")
    ids = {}
    for key, due in (("L", "current_date - 1"), ("W", "current_date + 7")):
        rq = make_request(p + key, customer_id=cu["id"], item_id=it["id"], due=due)
        ids[key] = make_order(p + key, request_id=rq["id"], item_id=it["id"])
    conn.x("update work_order set planned_on = current_date where id = %s", (ids["W"]["id"],))
    get = lambda **kw: c.get(URL, params={"q": p, **kw}).text
    late, week = f"지시 {ids['L']['work_order_no']} ", f"지시 {ids['W']['work_order_no']} "
    for due, yes, no in (("late", late, week), ("week", week, late), ("noplan", late, week)):
        page = get(due=due)
        assert yes in page and no not in page, due
    assert late not in get(equipment="없는설비")
    assert c.get(URL, params={"due": "x"}).status_code == 422 and c.get(URL, params={"edit": "x"}).status_code == 404
    page = c.get(f"{URL}/{ids['L']['id']}/print").text
    assert "data-print" in page and "취소된 지시서" not in page
    conn.x("update work_order set status = '취소' where id = %s", (ids["L"]["id"],))
    assert "취소된 지시서" in c.get(f"{URL}/{ids['L']['id']}/print").text and late not in get(due="late")


@pytest.mark.fn("F-HOME-011", "F-WO-023")
def test_home_confirmed_picker(p):
    it, cu, c = make_item(p), make_customer(p), client("pr")
    args = dict(customer_id=cu["id"], item_id=it["id"])
    ready = make_request(p, **args, status="확정")
    pending = make_request(p + "B", **args)
    url = URL + "?edit=new&confirmed=1"
    assert url + "#order-form" in html.unescape(c.get("/").text)
    page = c.get(url, params={"edit": "new", "confirmed": "1", "pq": p}).text
    assert "남은 지시 수량" in page and 'name="confirmed"' in page
    assert f"?request_no={ready['request_no']}#order-form" in page
    assert f"?request_no={pending['request_no']}#order-form" not in page
