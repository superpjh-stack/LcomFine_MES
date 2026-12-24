# tests/test_production_flow_ux.py — 생산부 흐름 사용성(D-539 · 생산부 점검 2026-12-20 · 독립 기록):
# 생산일보 → 검사일보 → 제품 입고 → 판정 가운데 끊겨 있던 검사 쪽 길, 로스율 두 화면, 검사 이력에서 다음 일로.
# 의뢰 → 지시 → 불출 → 일보 → 입고 · 재고의 길은 앞선 생산부 작업(1–8차)의 테스트가 본다.
import re
from datetime import date

import pytest

from lcomfine.db import conn
from test_dev3_rpt import F, M, T, Y, c, w  # noqa: F401

SPAN = {"from": F.isoformat(), "to": T.isoformat()}


def _wo(w) -> str:
    return conn.q1("select work_order_no from work_order where id = %s", (w.wo_id,))["work_order_no"]


@pytest.mark.fn("F-PRD-013")
def test_saved_production_daily_leads_to_inspection_daily(c, w):
    day = date(Y, M, 5)
    w.daily(day, 100, 90, 10, 300, 100)
    did = conn.q1("select id from production_daily where work_order_id = %s", (w.wo_id,))["id"]
    page = c["pr"].get("/prd/daily", params={"date": day.isoformat(), "done": did})
    assert page.status_code == 200
    box = page.text.split('class="panel receipt-done"', 1)[1].split("</section>", 1)[0]
    assert f'href="/ins/daily?date={day.isoformat()}&amp;wo={_wo(w)}#daily-form"' in box
    assert "/mat/product-receipts?wo=" in box                                   # 원래 있던 길도 그대로


@pytest.mark.fn("F-INS-013")
def test_saved_inspection_daily_leads_to_receipt_and_production(c, w):
    day = date(Y, M, 5)
    w.inspection(day, 100, 4, {"DF01": "4"})
    did = conn.q1("select id from inspection_daily where work_order_id = %s", (w.wo_id,))["id"]
    page = c["pr"].get("/ins/daily", params={"date": day.isoformat(), "done": did})
    assert page.status_code == 200
    box = page.text.split('class="panel receipt-done"', 1)[1].split("</section>", 1)[0]
    assert f'href="/mat/product-receipts?wo={_wo(w)}"' in box and f'href="/prd/status?wo={_wo(w)}"' in box
    sel = c["pr"].get("/ins/daily", params={"date": day.isoformat(), "work_order": w.wo_id}).text
    assert f'href="/prd/status?wo={_wo(w)}"' in sel.split('id="daily-form"', 1)[1].split("</section>", 1)[0]


@pytest.mark.fn("F-PRD-041")
@pytest.mark.fn("F-INS-041")
def test_loss_screens_link_each_other_and_the_dailies(c, w):
    w.daily(date(Y, M, 5), 100, 90, 10, 300, 100)
    w.inspection(date(Y, M, 6), 90, 4, {"DF01": "4"})
    no = _wo(w)
    prd = c["pr"].get("/prd/loss-rate", params={**SPAN, "wo": no, "state": "all"})
    assert prd.status_code == 200
    assert f'href="/prd/status?wo={no}&amp;from={SPAN["from"]}&amp;to={SPAN["to"]}"' in prd.text
    assert f'href="/ins/loss-rate?wo={no}&amp;from={SPAN["from"]}&amp;to={SPAN["to"]}&amp;state=all"' in prd.text
    ins = c["pr"].get("/ins/loss-rate", params={**SPAN, "wo": no, "state": "all"})
    assert ins.status_code == 200
    assert f'href="/ins/status?wo={no}&amp;from={SPAN["from"]}&amp;to={SPAN["to"]}"' in ins.text
    assert f'href="/prd/loss-rate?wo={no}&amp;from={SPAN["from"]}&amp;to={SPAN["to"]}&amp;state=all"' in ins.text
    # 넘어간 화면에 그 지시가 실제로 있다
    assert no in c["pr"].get("/ins/loss-rate", params={"wo": no, **SPAN, "state": "all"}).text
    st = c["pr"].get("/ins/status", params={**SPAN, "item": no})
    assert st.status_code == 200 and f'href="/ins/loss-rate?from={SPAN["from"]}&amp;to={SPAN["to"]}&amp;item={no}&amp;state=all"' in st.text


@pytest.mark.fn("F-QC-031")
def test_inspection_history_detail_leads_to_rejudge_stock_and_trace(c, w):
    lot = w.lot("10", judge="불합격")
    listing = c["pr"].get("/qc/history", params={"lot": lot["lot_no"]})
    detail = re.search(r'href="(/qc/history\?[^"]*detail=[^"]*)#history-detail"', listing.text).group(1).replace("&amp;", "&")
    page = c["pr"].get(detail)
    assert page.status_code == 200
    box = page.text.split('id="history-detail"', 1)[1].split("</section>", 1)[0]
    assert f'href="/qc/product?lot={lot["lot_no"]}&amp;edit={lot["id"]}#inspection-editor"' in box
    assert f'href="/inv/stock?lot={lot["lot_no"]}&amp;exact=1"' in box
    assert f'href="/lot/backward?product_lot_no={lot["lot_no"]}"' in box
    # 전략부는 검사 이력은 보지만 판정 화면 · 추적 칸이 없다
    st = c["st"].get(detail).text.split('id="history-detail"', 1)[1].split("</section>", 1)[0]
    assert "/qc/product" not in st and "/lot/backward" not in st and "/inv/stock?lot=" in st


@pytest.mark.fn("F-QC-023")
def test_product_judgement_detail_leads_to_history_and_stock(c, w):
    lot = w.lot("10")
    page = c["pr"].get("/qc/product", params={"lot": lot["lot_no"], "edit": lot["id"]})
    assert page.status_code == 200
    box = page.text.split('id="inspection-editor"', 1)[1].split("</dl>", 1)[0]
    assert f'href="/qc/history?lot={lot["lot_no"]}&amp;kind=제품검사&amp;exact=1"' in box and f'href="/inv/stock?lot={lot["lot_no"]}&amp;exact=1"' in box


@pytest.mark.fn("F-PRD-021", "F-PRD-041", "F-RPT-021", "F-RPT-031", "F-INS-031")
def test_print_to_reports_and_defect_notes(c, w):
    from html import unescape

    pr = c["pr"]
    day = date(Y, M, 5)
    w.daily(day, 100, 90, 10, 300, 100)
    w.eq += "B"
    w.daily(day, 20, 18, 2, 25, 5)
    w.inspection(day, 90, 7, {"DF01": "4", "DF02": "3"})
    conn.x("update inspection_daily set note='외관 확인' where work_order_id=%s", (w.wo_id,))
    loss = f"/prd/loss-rate?from={day}&to={day}"
    assert loss in unescape(pr.get(f"/prd/daily/print?date={day}").text)
    page = unescape(pr.get(loss).text)
    production = f"/rpt/production?date_from={day}&date_to={day}"
    quality = f"/rpt/quality?date_from={day}&date_to={day}"
    assert production in page and "일보 1일" in page and "일보 2일" not in page
    assert quality in unescape(pr.get(production).text)
    by_type = f"/ins/status?defect=DF01&from={day}&to={day}"
    assert by_type in unescape(pr.get(quality).text)
    inspected = pr.get(by_type).text
    assert "외관 확인" in inspected and "해당 일보 전체 불량" in inspected
    assert ">4<" in inspected and ">7<" in inspected


@pytest.mark.fn("F-PRD-041", "F-INS-041", "F-INS-031")
def test_all_period_and_order_filter(c, w):
    pr, no = c["pr"], _wo(w)
    w.daily(F, 100, 90, 10, 300, 100)
    w.inspection(F, 90, 4, {"DF01": "4"})
    page = pr.get("/prd/loss-rate", params={"period": "all", "wo": no}).text
    assert f"/prd/status?wo={no}&amp;period=all" in page
    assert f"/ins/loss-rate?wo={no}&amp;period=all&amp;state=all" in page
    ins = pr.get("/ins/loss-rate", params={"period": "all", "wo": no}).text
    assert f"/ins/status?wo={no}&amp;period=all" in ins
    detail = pr.get("/ins/status", params={"period": "all", "wo": no}).text
    assert f"/ins/loss-rate?period=all&amp;wo={no}&amp;state=all" in detail
    for path in ("/ins/status", "/prd/loss-rate", "/ins/loss-rate"):
        assert f"지시 {no} ·" not in pr.get(path, params={"period": "all", "wo": no[:-1]}).text
