"""MAT-010 원자재 입고 사용성 — 바코드 입고 화면 · 라벨/바코드표 · 저장 후 화면 · 상태 필터 · 수정."""
import pytest

from lcomfine.app.util import barcode
from lcomfine.db import conn
from test_dev2_world import login, pr, world  # noqa: F401

URL = "/mat/receipts"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


def _receipt(lot):
    return conn.q1("select id, receipt_id from material_lot where lot_no = %s", (lot,))


def test_barcode_svg():
    assert barcode.svg("한글") is None and barcode.svg("") is None
    assert len(barcode._WIDTHS) == 107
    assert all(sum(map(int, w)) == (13 if len(w) == 7 else 11) for w in barcode._WIDTHS) and len(set(barcode._WIDTHS)) == 107
    svg = barcode.svg("A<1")
    assert "바코드 A&lt;1" in svg and 'viewBox="0 0 88 1"' in svg        # 시작 11 + 글자 3×11 + 검사 11 + 끝 13 + 여백 20


@pytest.mark.fn("F-MAT-011", "F-MAT-013")
def test_scan_form_and_saved_view(world, pr):  # noqa: F811
    page = _get(pr).text
    assert "data-receipt-scan" in page and f'data-code="{world.p}RM"' in page and f'data-code="{world.p}L1"' in page
    assert f'data-code="{world.p}RMX"' not in page and f'data-code="{world.p}FG"' not in page        # 사용 중지 · 제품은 찍히지 않는다
    r = pr.post(URL, data={"supplier_name": "공급사 (예시)", "item_id": [str(world.rm)] * 2, "qty": ["3", "4"],
                           "supplier_lot_no": ["S1", ""], "location_id": [str(world.loc1)] * 2}, headers=HTML, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"{URL}?receipt=")
    rid = r.headers["location"].split("=")[1]
    page = _get(pr, receipt=rid).text
    assert "data-receipt-done" in page and "입고 2개 LOT" in page and "LOT 2개가 모두 취소됩니다" in page
    lots = [x["lot_no"] for x in conn.q("select lot_no from material_lot where receipt_id = %s", (rid,))]
    label = _get(pr, label=rid).text
    assert all(f"바코드 {n}" in label for n in lots)
    codes = _get(pr, codes="1").text
    assert f"바코드 {world.p}RM" in codes and f"바코드 {world.p}L1" in codes
    assert _get(pr, label="999999999").status_code == 404


@pytest.mark.fn("F-MAT-012", "F-MAT-013")
def test_state_filter_and_edit(world, pr):  # noqa: F811
    (lot,) = world.receive(pr, 10)
    m = _receipt(lot)
    has = lambda **kw: f"<code>{lot}</code>" in _get(pr, q=lot, **kw).text
    assert has() and has(state="검사대기") and not has(state="가용")
    world.pass_incoming(pr, lot)
    assert has(state="가용") and not has(state="검사대기")
    assert _get(pr, state="x").status_code == 422
    form = _get(pr, edit=m["receipt_id"]).text
    assert 'id="receipt-edit"' in form and 'name="qty" value="10"' in form
    assert _get(pr, edit="999999999").status_code == 404
    r = pr.post(f"{URL}/{m['receipt_id']}", data={"cancel": "1"}, follow_redirects=False,
                headers={**HTML, "referer": f"http://testserver{URL}?edit={m['receipt_id']}"})
    assert r.headers["location"] == URL                                    # 수정 칸이 닫힌다
    assert has(state="취소") and _get(pr, edit=m["receipt_id"]).status_code == 404


def test_receipt_tabs_and_item_costs(world, pr):
    with conn.tx() as cur:
        cur.execute("update item set item_type='부자재' where id=%s", (world.rm,))
    code = world.p + "RM"
    body = {"supplier_name": "공급사 (예시)", "item_id": [str(world.rm)] * 3, "qty": ["2", "3", "4"],
            "location_id": [str(world.loc1)] * 3, "unit_price": ["100", "200", ""], "receipt_kind": "auxiliary"}
    assert pr.post(URL, data={**body, "unit_price": ["-1", "200", ""]}).status_code == 422
    response = pr.post(URL, data=body)
    assert response.status_code == 200, response.text
    rid = response.json()["receipt_id"]
    lot = response.json()["lot_nos"][0]
    assert f"<code>{lot}</code>" not in _get(pr, q=lot).text
    page = _get(pr, tab="auxiliary", q=lot)
    assert page.status_code == 200
    assert f"<code>{lot}</code>" in page.text
    assert 'name="receipt_kind" value="auxiliary"' in page.text
    for kind, label in (("consumables", "소모품 입고"), ("outsourcing", "외주가공")):
        other = _get(pr, tab=kind, q=lot)
        assert other.status_code == 200
        assert label in other.text and f"<code>{lot}</code>" not in other.text

    costs = _get(pr, tab="cost", kind="auxiliary", q=code)
    assert costs.status_code == 200
    assert "<td class=\"num\">800</td>" in costs.text
    assert "<td class=\"num\">160</td>" in costs.text
    assert "<td class=\"num\">1</td>" in costs.text
    past = _get(pr, tab="cost", q=code, **{"to": "2000-01-01"})
    assert "조회 조건에 맞는 입고가 없습니다." in past.text

    history = pr.get("/mat/history", params={"q": lot, "period": "all"}, headers=HTML)
    assert history.status_code == 200 and f"q={lot}&amp;tab=auxiliary" in history.text

    edited = pr.post(f"{URL}/{rid}", data={"lot_id": str(_receipt(lot)["id"]), "unit_price": "0"})
    assert edited.status_code == 200, edited.text
    assert "<td class=\"num\">600</td>" in _get(pr, tab="cost", kind="auxiliary", q=code).text
    assert pr.post(f"{URL}/{rid}", data={"cancel": "1"}).status_code == 200
    assert "조회 조건에 맞는 입고가 없습니다." in _get(pr, tab="cost", kind="auxiliary", q=code).text


@pytest.mark.fn("F-MAT-014")
def test_month_close_requires_admin_correction_and_preserves_amounts(world, pr):
    admin = login("admin")
    month = "2001-06"
    body = {"supplier_name": "공급사 (예시)", "received_on": f"{month}-15", "item_id": [str(world.rm)] * 2,
            "qty": ["2", "3"], "location_id": [str(world.loc1)] * 2, "unit_price": ["100", ""]}
    response = pr.post(URL, data=body)
    assert response.status_code == 200, response.text
    rid = response.json()["receipt_id"]
    lot = _receipt(response.json()["lot_nos"][0])
    url = f"{URL}/{rid}"
    change = {"lot_id": str(lot["id"]), "unit_price": "125"}
    open_receipt = pr.post(URL, data={**body, "received_on": "2001-07-01"})
    assert open_receipt.status_code == 200, open_receipt.text

    try:
        last_log = conn.q1("select coalesce(max(id),0) as n from sys_change_log")["n"]
        assert pr.post(f"{URL}/month-close", data={"month": month}).status_code == 403
        assert admin.post(f"{URL}/month-close", data={"month": month}).status_code == 200
        assert admin.post(f"{URL}/month-close", data={"month": month}).status_code == 200
        assert conn.q1("select count(*) as n from sys_change_log where function_id = 'F-MAT-014' and target = %s and id > %s",
                       (f"material_receipt_close:{month}", last_log))["n"] == 1
        assert admin.post(URL, data=body).status_code == 422
        assert pr.post(url, data={**change, "correction_reason": "단가 정정"}).status_code == 403
        assert pr.post(url, data={"received_on": "2001-07-01"}).status_code == 403
        assert pr.post(f"{URL}/{open_receipt.json()['receipt_id']}", data={"received_on": f"{month}-20"}).status_code == 403
        assert pr.post(url, data={"cancel": "1"}).status_code == 403
        assert admin.post(url, data=change).status_code == 422
        assert admin.post(url, data={"note": "", "correction_reason": "실제 변경 없음"}).status_code == 422
        assert admin.post(url, data={**change, "correction_reason": "단가 정정"}).status_code == 200

        history = _get(pr, tab="corrections", receipt=rid)
        assert history.status_code == 200 and "단가 정정" in history.text and "입고 단가 (원)" in history.text
        assert _get(pr, receipt=rid).status_code == 200
        assert admin.post(url, data={"cancel": "1", "correction_reason": "중복 입고"}).status_code == 200
        records = conn.q("""select changed_by, changed_at, reason, changes, before_amount, after_amount, before_unpriced,
                                   after_unpriced from material_receipt_correction where receipt_id = %s order by id""", (rid,))
        assert len(records) == 2
        update, cancel = records
        assert update["changed_by"] == "admin" and update["changed_at"]
        assert update["reason"] == "단가 정정" and update["changes"][0]["field"].endswith("입고 단가 (원)")
        assert (update["before_amount"], update["after_amount"], update["before_unpriced"], update["after_unpriced"]) == (200, 250, 1, 1)
        assert (cancel["reason"], cancel["before_amount"], cancel["after_amount"], cancel["after_unpriced"]) == ("중복 입고", 250, 0, 0)
    finally:
        conn.x("delete from material_receipt_correction where receipt_id = %s", (rid,))
        conn.x("delete from material_receipt_close where month_start = %s", (f"{month}-01",))


@pytest.mark.parametrize(("kind", "title"), [
    ("auxiliary", "부자재 입고"),
    ("consumables", "소모품 입고"),
    ("outsourcing", "외주가공"),
])
@pytest.mark.fn("F-MAT-011")
def test_manual_receipt_tabs(world, pr, kind, title):  # noqa: F811
    typ = {"auxiliary": "부자재", "consumables": "소모품", "outsourcing": "외주가공"}[kind]
    with conn.tx() as cur:
        cur.execute("update item set item_type=%s where id=%s", (typ, world.rm))
    page = _get(pr, tab=kind)
    assert page.status_code == 200
    assert f"{title} 등록" in page.text and "data-manual-receipt" in page.text
    assert "data-receipt-scan" not in page.text and "바코드표 인쇄" not in page.text
    assert "data-copy-line" in page.text and "data-find-item" in page.text
    assert f'name="receipt_kind" value="{kind}"' in page.text
    assert ("가공 단가" in page.text) == (kind == "outsourcing")
    result = pr.post(URL, data={
        "receipt_kind": kind, "supplier_name": "수기 테스트", "note": "두 줄 입력",
        "item_id": [str(world.rm)] * 2, "qty": ["1.25", "2"],
        "location_id": [str(world.loc1), str(world.loc2)],
        "supplier_lot_no": ["A1", ""], "unit_price": ["1,200", ""],
    })
    assert result.status_code == 200, result.text
    rid = result.json()["receipt_id"]
    assert len(result.json()["lot_nos"]) == 2
    assert "입고 2개 LOT" in _get(pr, tab=kind, receipt=rid).text
    assert "입고 2개 LOT" not in _get(pr, receipt=rid).text


def test_skip_and_duplicate(world, pr):
    from uuid import uuid4
    data = {"item_id": str(world.rm), "location_id": str(world.loc1), "supplier_name": "업체",
            "receipt_kind": "consumables", "qty": "1", "submission_id": str(uuid4())}
    assert pr.post(URL, data=data).status_code == 422
    with conn.tx() as cur:
        cur.execute("update item set item_type='소모품', inspection_required=false where id=%s", (world.rm,))
    result = pr.post(URL, data=data)
    assert result.status_code == 200, result.text
    lot = result.json()["lot_nos"][0]
    assert pr.post(URL, data=data).status_code == 422
    assert conn.q1("""select s.status from lot_stock s join material_lot m on m.id=s.lot_id
                      where s.lot_kind='원자재' and m.lot_no=%s""", (lot,))["status"] == "가용"
    assert lot not in pr.get("/qc/incoming", params={"receipt": result.json()["receipt_id"]}, headers=HTML).text
