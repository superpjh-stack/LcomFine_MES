# tests/test_strategy_flow_ux.py — 전략부 흐름 사용성(D-539 · 전략부 점검 2026-12-20):
# 경영 요약 → 영역별 리포트 → 원인 화면(일보 · 검사 · 재고 · 거래처) → 위험·조치 → 목표 · 경보기준.
# 리포트 표의 지시번호 · LOT · 거래처와 위험의 근거 화면이 링크다. 권한 없는 화면은 가리키지 않는다.
from datetime import date

import pytest

from lcomfine.db import conn
from test_dev3_rpt import F, M, T, Y, c, w  # noqa: F401
from test_dev_mgt_issues import issue  # noqa: F401

PERIOD = {"date_from": F.isoformat(), "date_to": T.isoformat()}


def _table(text: str, name: str) -> str:
    return text.split(f'data-table="{name}"', 1)[1].split("</details>", 1)[0]


@pytest.mark.fn("F-RPT-021")
def test_production_report_work_order_leads_to_daily_status(c, w):
    w.daily(date(Y, M, 5), 100, 90, 10, 300, 100)
    wo = conn.q1("select work_order_no from work_order where id = %s", (w.wo_id,))["work_order_no"]
    page = c["st"].get("/rpt/production", params=PERIOD)
    assert page.status_code == 200
    assert f"/prd/status?wo={wo}&amp;from={F.isoformat()}&amp;to={T.isoformat()}" in _table(page.text, "by_work_order")


@pytest.mark.fn("F-RPT-031")
def test_quality_report_lot_and_work_order_lead_to_history(c, w):
    w.inspection(date(Y, M, 5), 100, 4, {"DF01": "4"})
    lot = w.lot("10", judge="불합격")
    conn.x("update product_inspection set inspected_at = %s where product_lot_id = %s", (date(Y, M, 7), lot["id"]))
    wo = conn.q1("select work_order_no from work_order where id = %s", (w.wo_id,))["work_order_no"]
    page = c["st"].get("/rpt/quality", params=PERIOD)
    assert page.status_code == 200
    assert f"/qc/history?lot={lot['lot_no']}" in _table(page.text, "rejected")
    assert f"/ins/status?wo={wo}&amp;from={F.isoformat()}&amp;to={T.isoformat()}" in _table(page.text, "daily_by_work_order")


@pytest.mark.fn("F-RPT-041")
def test_inventory_report_lot_leads_to_stock(c, w):
    lot = w.lot("10", received_on=date(Y, M, 7))
    page = c["st"].get("/rpt/inventory", params=PERIOD)
    assert page.status_code == 200
    assert "/inv/stock?lot=" in _table(page.text, "long_stay")
    # 그 링크는 그 LOT 을 찾는다
    assert lot["lot_no"] in c["st"].get("/inv/stock", params={"lot": lot["lot_no"], "exact": "1"}).text


@pytest.mark.fn("F-RPT-011")
def test_orders_report_customer_leads_to_overview(c, w):
    page = c["st"].get("/rpt/orders", params={**PERIOD, "customer": str(w.customer_id)})
    assert page.status_code == 200
    assert f"/trk/customers?customer={w.customer_id}" in _table(page.text, "top_customers")
    # 생산부는 수주 리포트는 열지만 거래처 종합 칸이 없다 → 글자
    pr = c["pr"].get("/rpt/orders", params={**PERIOD, "customer": str(w.customer_id)})
    assert pr.status_code == 200 and "/trk/customers" not in pr.text


@pytest.mark.fn("F-MGT-034")
def test_issue_links_its_source_screen_and_thresholds(c, issue):
    conn.x("update management_issue set source_query = 'date_from=2026-10-01&date_to=2026-10-31' where id = %s", (issue["id"],))
    page = c["st"].get("/mgt/issues")
    assert page.status_code == 200
    box = page.text.split(f'id="issue-{issue["id"]}"', 1)[1].split("</section>", 1)[0]
    assert 'href="/rpt/orders?date_from=2026-10-01&amp;date_to=2026-10-31"' in box
    assert 'href="/mgt/thresholds"' in page.text and 'href="/rpt/summary"' in page.text
    # 생산부는 위험·조치는 열지만 경보기준 · 경영 요약 칸이 없다 · 수주 리포트는 연다
    pr = c["pr"].get("/mgt/issues").text
    assert "/mgt/thresholds" not in pr and "/rpt/summary" not in pr and 'href="/rpt/orders?date_from=2026-10-01' in pr
    # 근거 화면 값이 화면 ID 가 아니어도 화면은 열린다(글자 그대로)
    conn.x("update management_issue set source_screen = 'ZZ-000' where id = %s", (issue["id"],))
    odd = c["st"].get("/mgt/issues")
    assert odd.status_code == 200 and "ZZ-000" in odd.text


@pytest.mark.fn("F-RPT-081")
def test_summary_risk_leads_to_action_and_source(c, issue):
    page = c["st"].get("/rpt/summary")
    assert page.status_code == 200
    risks = page.text.split("data-executive-risks", 1)[1].split("</section>", 1)[0]
    assert f'href="/mgt/issues#issue-{issue["id"]}"' in risks and 'href="/rpt/orders"' in risks


@pytest.mark.fn("F-MGT-014")
@pytest.mark.fn("F-MGT-024")
def test_targets_and_thresholds_point_to_where_results_show(c):
    for path in ("/mgt/targets", "/mgt/thresholds"):
        page = c["st"].get(path)
        assert page.status_code == 200
        nxt = page.text.split("data-next-steps", 1)[1].split("</nav>", 1)[0]
        assert 'href="/rpt/summary"' in nxt and 'href="/mgt/issues"' in nxt
    assert 'href="/mgt/thresholds"' in c["st"].get("/mgt/targets").text
    assert 'href="/mgt/targets"' in c["st"].get("/mgt/thresholds").text
    # 회계부는 경영목표는 조회하지만 경영 요약 · 경보기준 칸이 없다
    ac = c["ac"].get("/mgt/targets")
    assert ac.status_code == 200 and "/rpt/summary" not in ac.text and "/mgt/thresholds" not in ac.text


@pytest.mark.fn("F-RPT-031")
def test_quality_period_drilldown_and_judgement_version(c, w):
    from tests.test_history_ux import Links
    from lcomfine.app.routers.rpt import METRICS

    w.inspection(date(Y, 5, 24), 100, 7, {'DF01': '2', 'DF02': '5'})
    w.inspection(date(Y, 5, 25), 10, 3, {})
    w.inspection(date(Y, 6, 1), 20, 1, {'DF01': '1'})
    lot = w.lot('10', judge='불합격')
    w.judge(lot['id'], '합격', '가용')
    conn.x("""update product_inspection set inspected_at = case when seq=1 then %s::date else %s::date end
              where product_lot_id=%s""", (date(Y, 5, 24), date(Y, 6, 30), lot['id']))
    pr = c['pr']
    page = pr.get('/rpt/quality', params={'date_from': '2002-05-20', 'date_to': '2002-06-25'})
    assert page.status_code == 200
    assert '전체 불량 중 3.000' in page.text
    assert 'rejected_lots' not in METRICS.get('RPT-030', {})
    periods = _table(page.text, 'inspection_periods')
    urls = [a.get('href', '') for a in Links(periods).links]
    may = '/ins/status?defect=DF02&from=2002-05-20&to=2002-05-31'
    assert may in urls and '해당 일보 전체 불량' in pr.get(may).text
    assert '/ins/status?defect=DF01&from=2002-06-01&to=2002-06-25' in urls
    assert '/ins/loss-rate?from=2002-06-01&to=2002-06-25&state=all' in urls
    rejected = _table(page.text, 'rejected')
    assert '>불합격</td>' in rejected and '>합격</td>' in rejected
    url = next(a['href'] for a in Links(rejected).links if lot['lot_no'] in a.get('href', ''))
    assert 'exact=1' in url and 'from=2002-05-20' in url and url.endswith('#history-detail')
    history = pr.get(url)
    assert '검사 이력 상세 · 1차' in history.text and '이전 이력' in history.text
