# tests/test_executive_flow_ux.py — 경영진 흐름 사용성(D-539 · 경영진 점검 2026-12-20):
# 경영 요약 → 수주별 진행현황 → 주문 · 거래처 → 위험·조치. 경영진은 거의 조회만 한다 — 본 숫자에서 한 번에 내려가야 한다.
# 전략부 점검(리포트 표 · 위험 · 목표 · 기준)이 이은 길은 test_strategy_flow_ux 가 본다. 여기는 그 밖의 길.
from datetime import date
from decimal import Decimal

import pytest

from test_dev3_rpt import F, M, T, Y, c, w  # noqa: F401

PERIOD = {"date_from": F.isoformat(), "date_to": T.isoformat()}


def _table(text: str, name: str) -> str:
    return text.split(f'data-table="{name}"', 1)[1].split("</details>", 1)[0]


@pytest.mark.fn("F-RPT-071")
def test_order_flow_rows_lead_to_order_progress_and_receivable(c, w):
    lot = w.lot("20")
    w.ship(date(Y, M, 15), lot, 20, request_id=w.request_id)
    w.erp([(date(Y, M, 3), Decimal("1000"), None), (date(Y, M, 20), None, Decimal("400"))])
    page = c["ex"].get("/rpt/order-flow", params={**PERIOD, "customer": str(w.customer_id)})
    assert page.status_code == 200
    assert f'href="/trk/orders?request={w.request_no}"' in _table(page.text, "rows")
    assert f"/col/receivables?customer={w.customer_id}" in _table(page.text, "collection_by_customer")


@pytest.mark.fn("F-RPT-061")
def test_collection_report_customer_leads_to_receivable(c, w):
    lot = w.lot("20")
    w.ship(date(Y, M, 15), lot, 20, request_id=w.request_id)
    w.erp([(date(Y, M, 3), Decimal("1000"), None), (date(Y, M, 20), None, Decimal("400"))])
    page = c["ex"].get("/rpt/collection", params={**PERIOD, "customer": str(w.customer_id)})
    assert page.status_code == 200
    assert f"/col/receivables?customer={w.customer_id}" in _table(page.text, "by_customer")


@pytest.mark.fn("F-RPT-081")
def test_summary_scoreboard_points_to_targets_due_and_quality(c, w):
    page = c["ex"].get("/rpt/summary", params={"tab": "monthly", "asof": date(Y, M, 15).isoformat()})
    assert page.status_code == 200
    ctx = page.text.split('class="cockpit-context"', 1)[1].split("</p></div>", 1)[0]
    assert 'href="/mgt/targets"' in ctx and 'href="/mgt/thresholds"' in ctx
    causes = page.text.split('class="cockpit-causes"', 1)[1].split("</section>", 1)[0]
    assert 'href="/trk/due"' in causes and 'href="/rpt/quality' in causes and 'href="/rpt/order-flow' in causes


@pytest.mark.fn("F-PRP-031")
def test_completion_customer_leads_to_overview(c, w):
    w.lot("10", received_on=date(Y, M, 7))
    params = {**PERIOD, "customer": str(w.customer_id)}
    page = c["ex"].get("/prp/completion", params=params)
    assert page.status_code == 200
    assert f'href="/trk/customers?customer={w.customer_id}"' in page.text
    pr = c["pr"].get("/prp/completion", params=params)                      # 생산부 — 거래처 종합 칸 없음
    assert pr.status_code == 200 and "/trk/customers" not in pr.text
