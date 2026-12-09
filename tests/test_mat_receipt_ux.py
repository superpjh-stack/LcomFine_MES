"""MAT-010 원자재 입고 사용성 — 바코드 입고 화면 · 라벨/바코드표 · 저장 후 화면 · 상태 필터 · 수정."""
import pytest

from lcomfine.app.util import barcode
from lcomfine.db import conn
from test_dev2_world import pr, world  # noqa: F401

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
