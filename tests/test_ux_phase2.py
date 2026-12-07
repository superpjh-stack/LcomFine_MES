"""2차 UX — 상세 조회의 맥락·권한, 일보 한 행 선택, 출하 검토와 서버 재검증."""
from datetime import date
from decimal import Decimal

import pytest

from lcomfine.app.routers.shp import confirmation_reasons
from lcomfine.db import conn
from test_dev3_world import World, login


@pytest.fixture
def w():
    world = World()
    yield world
    world.close()


def test_order_detail_keeps_list_filters_and_respects_actions(w):
    _, second = w.request(w.item_id, Decimal(20), date.today())
    c = login("sl")
    response = c.get("/trk/orders", params={"q": w.tag, "detail": w.request_no})
    assert response.status_code == 200
    html = response.text
    assert f'data-request="{w.request_no}"' in html
    assert second in html and f'value="{w.tag}"' in html
    assert f'/shp/orders?request_no={w.request_no}' in html
    assert '수량이 기록된 마지막 단계' in html
    restricted = login("ds").get("/trk/orders", params={"detail": w.request_no}).text
    assert '생산의뢰 확인·수정' not in restricted and '출하 가능 물량 확인' not in restricted
    assert c.get("/trk/orders?detail=does-not-exist").status_code == 422
    # 한 건뿐인 검색에서도 상세 닫기가 다시 자동으로 상세를 열지 않는다.
    assert 'id="order-detail"' not in c.get("/trk/orders", params={"q": w.request_no}).text


def test_focus_create_then_update_same_day_equipment(w):
    c = login("pr")
    params = {"view": "focus", "work_order": str(w.wo_id), "equipment": "EQ01", "date": str(date.today())}
    assert '생산 실적 입력' in c.get("/prd/daily", params=params).text
    result = c.post("/prd/daily", data={"work_order_id": w.wo_id, "equipment_code": "EQ01", "work_date": str(date.today()),
                                        "produced_qty": "20", "good_qty": "18", "loss_qty": "2"})
    assert result.status_code == 200
    daily_id = result.json()["daily_id"]
    page = c.get("/prd/daily", params=params)
    assert page.status_code == 200 and f'action="/prd/daily/{daily_id}"' in page.text
    assert '등록된 일보 수정' in page.text
    assert 'value="18"' in page.text
    # 다른 설비의 일보를 덮어쓰지 않는다.
    assert '생산 실적 입력' in c.get("/prd/daily", params={**params, "equipment": "EQ02"}).text
    assert login("sl").get("/prd/daily", params=params).status_code == 403


def test_focus_requires_active_order_and_usable_equipment(w):
    c = login("pr")
    page = c.get("/prd/daily", params={"view": "focus", "work_order": w.wo_id, "equipment": "missing"})
    assert page.status_code == 200 and 'id="focus-daily-form"' not in page.text
    conn.x("update work_order set status = '완료' where id = %s", (w.wo_id,))
    assert c.get("/prd/daily", params={"view": "focus", "work_order": w.wo_id}).status_code == 422


def create_shipment(w, lot):
    result = login("sl").post("/shp/orders", data={"customer_id": w.customer_id, "due_date": str(date.today()),
                                                  "stock_id": str(lot["stock_id"]), "qty": "2"})
    assert result.status_code == 200
    return result.json()["shipment_no"]


def test_shipping_review_filters_and_rechecks_changed_judgement(w):
    lot = w.lot("10")
    no = create_shipment(w, lot)
    c = login("sh")
    good = c.get("/shp/confirm", params={"no": no})
    assert good.status_code == 200 and 'class="shipment-final-form"' in good.text
    assert good.text.count('type="checkbox" required') == 3
    assert 'class="shipment-final-form"' not in login("sl").get("/shp/confirm", params={"no": no}).text
    oid = w.order(no)["id"]
    w.judge(lot["id"], "불합격", "보류")
    blocked = c.get("/shp/confirm", params={"no": no, "readiness": "blocked"})
    assert '확정 불가 1 LOT' in blocked.text and '재고 상태 보류' in blocked.text
    assert 'class="shipment-final-form"' not in blocked.text
    assert c.post(f"/shp/confirm/{oid}/confirm").status_code == 422
    assert w.stock(lot["stock_id"])["qty"] == Decimal(10)
    assert w.order(no)["status"] == "지시"
    # 필터 결과에서 확인 필요 주문은 확정 가능 목록에 나오지 않는다.
    ready_list = c.get("/shp/confirm", params={"readiness": "ready"}).text
    assert no not in ready_list


def test_confirmation_explains_stock_and_allocation_shortages():
    line = {"stock_id": 1, "stock_status": "가용", "stock_qty": Decimal(1),
            "stock_allocated_qty": Decimal(0), "qty": Decimal(2)}
    assert confirmation_reasons(line, {"result": "합격", "seq": 1}) == ["현재고 부족", "할당 수량 부족"]
    assert confirmation_reasons({**line, "stock_id": None}, None) == ["검사 미판정", "재고 행 없음"]
