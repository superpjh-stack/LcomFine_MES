# tests/test_accounting_flow_ux.py — 회계부 흐름 사용성(D-539 · 회계부 점검 2026-12-20):
# 수금 화면에서 본 거래처 · 회차 · 월을 들고 다음 화면으로 넘어가는 바로가기. 권한 없는 화면은 가리키지 않는다.
# 준비물(열 매핑 · 회차 · 거래처)은 test_dev3_col 의 것을 그대로 쓴다. 기준 기간은 1990~1993년.
from datetime import date

import pytest

from lcomfine.app.routers import col
from test_dev3_col import P1, c, column_map, row, w  # noqa: F401


@pytest.fixture
def loaded(c, w):
    """매핑된 거래처 하나 · 1990-01 매출 1000 · 수금 600 (미수 400)."""
    assert w.map_code(c["ac"]).status_code == 200
    r = w.upload(c["ac"], *P1, [row(w.code, "1990-01-05", "1000", "0", "1000", "PM01", None),
                                row(w.code, "1990-01-20", "0", "600", "400", "PM02", None)])
    assert r.status_code == 200, r.text
    return w


def _row(text: str, cid: int) -> str:
    """`id="cust-<id>"` 행의 HTML."""
    return text.split(f'id="cust-{cid}"', 1)[1].split("</tr>", 1)[0]


@pytest.mark.fn("F-COL-051")
def test_receivable_row_leads_to_collections_aging_and_customer(c, loaded):
    cid = loaded.customer_id
    page = c["ac"].get("/col/receivables", params={"asof": "1990-01-31"})
    assert page.status_code == 200
    cells = _row(page.text, cid)
    assert f"/col/collections?customer={cid}&amp;date_from=1990-01-01&amp;date_to=1990-01-31" in cells
    assert f"/col/aging?asof=1990-01-31&amp;customer={cid}#cust-{cid}" in cells
    assert f"/trk/customers?customer={cid}" in cells


@pytest.mark.fn("F-COL-051")
def test_receivable_highlights_the_customer_it_was_given(c, loaded):
    cid = loaded.customer_id
    plain = c["ac"].get("/col/receivables", params={"asof": "1990-01-31"}).text
    assert "is-selected" not in plain.split(f'id="cust-{cid}"', 1)[0].rsplit("<tr", 1)[1]
    picked = c["ac"].get("/col/receivables", params={"asof": "1990-01-31", "customer": str(cid)}).text
    assert "is-selected" in picked.split(f'id="cust-{cid}"', 1)[0].rsplit("<tr", 1)[1]
    assert "목록에 없습니다" not in picked
    # 강조는 거르지 않는다 — 합계는 그대로
    missing = c["ac"].get("/col/receivables", params={"asof": "1990-01-31", "customer": "999999999"})
    assert missing.status_code == 200 and "목록에 없습니다" in missing.text and f'id="cust-{cid}"' in missing.text
    assert c["ac"].get("/col/receivables", params={"customer": "abc"}).status_code == 422


@pytest.mark.fn("F-COL-061")
def test_over90_customers_are_a_table_with_next_steps(c, loaded):
    cid = loaded.customer_id
    page = c["ac"].get("/col/aging", params={"asof": "1993-12-31", "customer": str(cid)})
    assert page.status_code == 200
    over = page.text.split('data-table="over90"', 1)[1].split("</table>", 1)[0]
    mine = over.split(f'data-customer="{cid}"', 1)[1].split("</tr>", 1)[0]
    assert f"/col/collections?customer={cid}" in mine
    assert f"/col/shipment-vs-collection?customer={cid}" in mine
    assert f"/trk/customers?customer={cid}" in mine
    assert "is-selected" in page.text.split(f'id="cust-{cid}"', 1)[0].rsplit("<tr", 1)[1]
    assert c["ac"].get("/col/aging", params={"customer": "abc"}).status_code == 422
    gone = c["ac"].get("/col/aging", params={"asof": "1993-12-31", "customer": "999999999"})
    assert gone.status_code == 200 and "목록에 없습니다" in gone.text


@pytest.mark.fn("F-COL-041")
def test_collection_rows_link_customer_and_batch(c, loaded):
    cid, bid = loaded.customer_id, loaded.batches[-1]
    page = c["ac"].get("/col/collections", params={"date_from": "1990-01-01", "date_to": "1990-01-31", "customer": str(cid)})
    assert page.status_code == 200
    assert f"/col/receivables?customer={cid}#cust-{cid}" in page.text
    assert f"/col/upload-history?batch={bid}" in page.text


def test_month_range_handles_year_end_and_leap_year():
    assert col._month_range("1990-12") == (date(1990, 12, 1), date(1990, 12, 31))
    assert col._month_range("1992-02") == (date(1992, 2, 1), date(1992, 2, 29))


@pytest.mark.fn("F-COL-071")
def test_shipment_vs_collection_links_month_and_customer(c, loaded):
    cid = loaded.customer_id
    params = {"ym_from": "1990-01", "ym_to": "1990-01", "customer": str(cid)}
    page = c["ac"].get("/col/shipment-vs-collection", params=params)
    assert page.status_code == 200
    assert f"/shp/history?date_from=1990-01-01&amp;date_to=1990-01-31&amp;customer={cid}" in page.text
    assert f"/col/collections?customer={cid}&amp;date_from=1990-01-01&amp;date_to=1990-01-31" in page.text
    assert f"/col/receivables?customer={cid}#cust-{cid}" in page.text
    # 출하실은 COL-070 · SHP-030 은 열지만 수금 현황 · 미수는 열지 못한다 — 그 링크는 없다
    sh = c["sh"].get("/col/shipment-vs-collection", params=params)
    assert sh.status_code == 200 and "/shp/history?date_from=1990-01-01" in sh.text
    from tests.test_history_ux import Links
    month = sh.text.split('data-month="1990-01"', 1)[1].split('</tr>', 1)[0]
    href = next(a['href'] for a in Links(month).links if a.get('href', '').startswith('/shp/history?'))
    assert href == f"/shp/history?date_from=1990-01-01&date_to=1990-01-31&customer={cid}"
    assert c["sh"].get(href).status_code == 200
    assert "/col/collections" not in sh.text and "/col/receivables" not in sh.text


@pytest.mark.fn("F-TRK-031")
def test_customer_overview_leads_to_collection_screens(c, loaded):
    cid = loaded.customer_id
    page = c["ac"].get("/trk/customers", params={"customer": str(cid)})
    assert page.status_code == 200
    sec = page.text.split('id="customer-collections"', 1)[1]
    assert f"/col/collections?customer={cid}" in sec and f"/col/receivables?customer={cid}#cust-{cid}" in sec
    sh = c["sh"].get("/trk/customers", params={"customer": str(cid)})
    assert sh.status_code == 200 and "/col/collections" not in sh.text and "/col/receivables" not in sh.text


@pytest.mark.fn("F-COL-011")
def test_upload_screen_points_to_what_comes_next(c, loaded):
    page = c["ac"].get("/col/uploads").text
    nxt = page.split('data-next-steps', 1)[1].split("</nav>", 1)[0]
    assert 'href="/col/collections"' in nxt and 'href="/col/receivables"' in nxt and 'href="/col/customer-map"' in nxt


@pytest.mark.fn("F-RPT-061")
def test_collection_report_over90_leads_to_aging(c, loaded):
    page = c["ac"].get("/rpt/collection")
    assert page.status_code == 200
    over = page.text.split('data-table="over90"', 1)[1].split("</details>", 1)[0]
    assert 'href="/col/aging"' in over
