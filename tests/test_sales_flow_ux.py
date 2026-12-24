# tests/test_sales_flow_ux.py — 영업부 흐름 사용성: WO-010 의뢰 목록의 다음 할 일 · 「더보기」 · 출하 지시 바로가기,
# SHP-010 출하 지시의 「출하할 의뢰」 목록 · 남은 수량 자동 할당 제안 · 재고 없을 때 안내.
import re
from decimal import Decimal
from datetime import date, timedelta

import pytest

from test_dev3_shp import c, w, _order  # noqa: F401
from test_shipment_orders_ux import Options

QTY = re.compile(r'name="qty" type="number"[^>]*value="([^"]*)"')


def _request_options(text: str) -> list[str]:
    block = text.split('name="request_no"><option', 1)[1].split("</select>", 1)[0]
    return re.findall(r'<option value="([^"]+)"', block)


@pytest.mark.fn("F-SHP-013")
def test_request_prefill_suggests_allocation_for_remaining_qty(c, w):
    first, second = w.lot("30"), w.lot("30")
    page = c["sl"].get("/shp/orders", params={"request_no": w.request_no})
    assert page.status_code == 200
    selected = [o["value"] for o in Options(page.text).options if "selected" in o and "data-available" in o]
    assert selected == [str(first["stock_id"]), str(second["stock_id"])]          # LOT 번호 순
    assert [Decimal(v) for v in QTY.findall(page.text) if v][:2] == [Decimal("30"), Decimal("20")]   # 남은 50 = 30 + 20
    assert "남은 50 를 가용 LOT 2줄" in page.text and "모자랍니다" not in page.text


@pytest.mark.fn("F-SHP-013")
def test_suggestion_reports_shortage(c, w):
    w.lot("10")
    page = c["sl"].get("/shp/orders", params={"request_no": w.request_no})
    assert [Decimal(v) for v in QTY.findall(page.text) if v] == [Decimal("10")]
    assert "재고가 40 모자랍니다" in page.text


@pytest.mark.fn("F-SHP-013")
def test_picker_lists_only_requests_with_remaining_qty(c, w):
    lot = w.lot("60")
    assert w.request_no in _request_options(c["sl"].get("/shp/orders").text)
    assert _order(c["sl"], w, [(lot["stock_id"], "50")], request_no=w.request_no).status_code == 200
    assert w.request_no not in _request_options(c["sl"].get("/shp/orders").text)
    # 불러온 의뢰는 남은 수량이 없어도 목록에 남고, 추가 출하인지 묻는다
    page = c["sl"].get("/shp/orders", params={"request_no": w.request_no})
    assert w.request_no in _request_options(page.text) and "남은 수량이 없습니다" in page.text


@pytest.mark.fn("F-SHP-013")
def test_no_stock_shows_reason_instead_of_empty_rows(c, w):
    page = c["sl"].get("/shp/orders", params={"request_no": w.request_no})
    assert page.status_code == 200
    assert "data-allocation-row" not in page.text and "출하 지시 등록</button>" not in page.text
    assert "할당할 수 있는 가용 제품 LOT 가 없어" in page.text


@pytest.mark.fn("F-WO-013")
def test_request_rows_show_next_step_and_fold_the_rest(c, w):
    page = c["sl"].get("/wo/requests", params={"q": w.request_no}).text
    assert f'/shp/orders?request_no={w.request_no}#ship-form' in page                # 확정 · 미출하 → 출하 지시 바로가기
    assert '<details class="row-more">' in page and "다시 의뢰</a>" in page
    readonly = c["ex"].get("/wo/requests", params={"q": w.request_no}).text     # 조회만 부서 — 더보기 · 출하 지시 없음
    assert '<details class="row-more">' not in readonly and "#ship-form" not in readonly


# ── 화면 사이 연결 — 영업부가 다음 화면으로 바로 넘어간다 ─────────────────────────────

@pytest.mark.fn("F-SHP-013")
def test_lot_link_also_loads_its_request_and_starts_with_that_lot(c, w):
    first, picked = w.lot("30"), w.lot("30")                       # 홈 「판정 끝난 출하 대기」 · 재고 화면은 ?lot= 만 넘긴다
    page = c["sl"].get("/shp/orders", params={"lot": picked["lot_no"]})
    assert page.status_code == 200
    assert f'name="request_no" value="{w.request_no}"' in page.text                    # 의뢰(거래처 · 납기)를 함께 불러온다
    selected = [o["value"] for o in Options(page.text).options if "selected" in o and "data-available" in o]
    assert selected == [str(picked["stock_id"]), str(first["stock_id"])]              # 고른 LOT 부터
    assert [Decimal(v) for v in QTY.findall(page.text) if v] == [Decimal("30"), Decimal("20")]


@pytest.mark.fn("F-INV-011")
def test_stock_row_offers_shipment_order_only_to_writers(c, w):
    lot = w.lot("10")
    w.lot("5", judge=None)                                                              # 검사대기 — 출하 지시 없음
    page = c["sl"].get("/inv/stock", params={"lot": w.tag}).text
    assert page.count('/shp/orders?lot=') == 1 and f'/shp/orders?lot={lot["lot_no"]}&amp;stock_id={lot["stock_id"]}#ship-form' in page
    assert '/shp/orders?lot=' not in c["ex"].get("/inv/stock", params={"lot": w.tag}).text  # 경영진 — 출하 지시 권한 없음


@pytest.mark.fn("F-TRK-021")
def test_due_rows_point_to_the_next_step(c, w):
    w.lot("10")                                                                         # 제품 입고까지 → 출하 지시
    late_id, late_no = w.request(w.item_id, Decimal("5"), date.today() - timedelta(days=2))   # 의뢰만 → 의뢰 확인
    ready = c["sl"].get("/trk/due", params={"bucket": "여유", "customer": w.customer_id}).text
    assert f'/shp/orders?request_no={w.request_no}#ship-form' in ready
    late = c["sl"].get("/trk/due", params={"bucket": "지연", "customer": w.customer_id}).text
    assert f'/wo/requests?q={late_no}' in late and "#ship-form" not in late
    assert "#ship-form" not in c["ex"].get("/trk/due", params={"bucket": "여유", "customer": w.customer_id}).text


@pytest.mark.fn("F-RPT-011")
def test_not_started_requests_link_to_request_screen(c, w):
    late_id, late_no = w.request(w.item_id, Decimal("5"), date.today() + timedelta(days=3))
    page = c["sl"].get("/rpt/orders", params={"customer": w.customer_id}).text
    assert f'href="/wo/requests?q={late_no}"' in page


@pytest.mark.fn("F-SHP-031")
def test_shipment_history_links_request_to_order_progress(c, w):
    lot = w.lot("10")
    oid = _order(c["sl"], w, [(lot["stock_id"], "4")], request_no=w.request_no).json()["id"]
    assert c["sh"].post(f"/shp/confirm/{oid}/confirm").status_code == 200
    page = c["sl"].get("/shp/history", params={"customer": w.customer_id}).text
    assert f'/trk/orders?request={w.request_no}' in page
