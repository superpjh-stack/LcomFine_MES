"""MAT-030 제품 입고 사용성 — 입고할 지시 고르기 · 남은 수량 · 저장 후 라벨 · 상태 필터 · 수정 폼 · 지시 바코드."""
import pytest

from lcomfine.db import conn
from test_dev2_world import pr, world  # noqa: F401

URL = "/mat/product-receipts"
HTML = {"accept": "text/html"}


def _get(c, **params):
    return c.get(URL, params=params, headers=HTML)


@pytest.mark.fn("F-MAT-031", "F-MAT-033")
def test_pick_receive_done_label_and_filters(world, pr):  # noqa: F811
    world.daily(pr, 50)
    page = _get(pr, pq=world.wo_no[:-1]).text
    assert f"?wo={world.wo_no}" in page
    r = pr.get(URL, params={"pq": world.wo_no}, headers=HTML, follow_redirects=False)   # 지시서 바코드 = 정확한 번호
    assert r.status_code == 303 and r.headers["location"].endswith(f"?wo={world.wo_no}")
    page = _get(pr, wo=world.wo_no).text
    assert "남은 입고" in page and 'value="50"' in page
    r = pr.post(URL, data={"work_order_id": str(world.wo), "location_id": str(world.loc1), "qty": "20"},
                headers=HTML, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"{URL}?wo={world.wo_no}&done=")
    page = pr.get(r.headers["location"], headers=HTML).text
    assert "입고했습니다" in page and "라벨 인쇄" in page and 'value="30"' in page          # 남은 30 이 다시 채워짐
    prid = int(r.headers["location"].rsplit("=", 1)[1])
    lot = conn.q1("select p.lot_no from product_receipt r join product_lot p on p.id = r.product_lot_id where r.id = %s",
                  (prid,))["lot_no"]
    label = _get(pr, label=prid).text
    assert f"바코드 {lot}" in label and "제품 입고로" in label
    assert f"<code>{lot}</code>" in _get(pr, state="검사대기", q=lot).text
    assert f"<code>{lot}</code>" not in _get(pr, state="가용", q=lot).text
    assert 'id="product-edit"' in _get(pr, edit=prid).text
    assert _get(pr, state="없음").status_code == 422
    assert _get(pr, label=999999999).status_code == 404


@pytest.mark.fn("F-PRD-013", "F-MAT-031", "F-MAT-033", "F-QC-021")
def test_daily_receipt_inspection_round_trip(world, pr):  # noqa: F811
    import html

    did = world.daily(pr, 30)
    world.daily(pr, 20, day="2026-10-21")
    page = pr.get("/prd/daily?date=2026-10-20", headers=HTML).text
    link = f"{URL}?wo={world.wo_no}&daily={did}"
    assert link in html.unescape(page)
    receipt = pr.get(link, headers=HTML).text
    assert f"/prd/daily?edit={did}#daily-form" in receipt and 'value="50"' in receipt
    assert "일보로 돌아가기" not in _get(pr, wo=world.wo2_no, daily=did).text
    out = world.product_receive(pr, 20)
    rid, pid, lot = out["product_receipt_id"], out["product_lot_id"], out["lot_no"]
    page = _get(pr, wo=world.wo_no, done=rid).text
    target = f"/qc/product?lot={lot}&edit={pid}#inspection-editor"
    assert html.unescape(page).count(target) == 2 and 'value="30"' in page
    assert "입고했습니다" not in _get(pr, wo=world.wo2_no, done=rid).text
    editor = pr.get(target, headers=HTML).text
    assert f'id="product-judge-{pid}"' in editor
    assert f"{URL}?wo={world.wo_no}#receipt-history" in editor
    assert pr.post("/qc/product", data={"product_lot_id": pid, "result": "합격"}).status_code == 200
    page = _get(pr, wo=world.wo_no, done=rid).text
    assert "현재 상태 「가용」" in page and target not in html.unescape(page)


@pytest.mark.fn("F-MAT-031", "F-MAT-032", "F-MAT-033")
def test_manual_receipt_and_cancel_banner(world, pr):  # noqa: F811
    assert "일보에 기록된 양품이 없습니다" in _get(pr, wo=world.wo_no).text
    rid = world.product_receive(pr, 5)["product_receipt_id"]
    page = _get(pr, wo=world.wo_no, done=rid).text
    assert "입고량이 일보 양품 누계보다 5" in page and "모두 입고되었습니다" not in page
    world.daily(pr, 5)
    assert "모두 입고되었습니다" in _get(pr, wo=world.wo_no).text
    assert pr.post(f"{URL}/{rid}", data={"cancel": "1"}).status_code == 200
    page = _get(pr, wo=world.wo_no, done=rid).text
    assert "입고했습니다" not in page and 'value="5"' in page


def test_only_orders_with_remaining_goods(world, pr):  # noqa: F811
    world.daily(pr, 50)
    page = _get(pr, pq=world.p, ready="1").text
    assert f'?wo={world.wo_no}"' in page and f'?wo={world.wo2_no}"' not in page
    assert 'aria-label="자재·입고 업무 순서"' in page
    assert pr.post(URL, data={"work_order_id": world.wo, "location_id": world.loc1, "qty": 50}).status_code == 200
    assert f'?wo={world.wo_no}"' not in _get(pr, pq=world.p, ready="1").text
