# tests/test_design_flow_ux.py — 디자인·개발실 흐름 사용성(D-539 · 디자인·개발실 점검 2026-12-20):
# 내 할 일 → 생산의뢰 확인 → 시안 등록 → 판 등록 · 사용 → 사양 확인 → 주문 진행. 한 제품을 들고 시안 · 판 · 사양 · 의뢰 사이를 오간다.
from urllib.parse import quote

import pytest

from test_dev1_common import cleanup, client, make_customer, make_item, make_order, make_request, uniq
from test_std_artwork_ux import _art


@pytest.fixture
def p():
    prefix = uniq("dsux")
    yield prefix
    cleanup(prefix)


@pytest.fixture
def world(p):
    it, cu = make_item(p), make_customer(p)
    rq = make_request(p, customer_id=cu["id"], item_id=it["id"], status="확정")
    wo = make_order(p, request_id=rq["id"], item_id=it["id"])
    return {"item": it, "request": rq, "order": wo}


@pytest.mark.fn("F-STD-043")
def test_artwork_todo_shows_the_requests_and_the_other_standards(world):
    it = world["item"]
    page = client("ds").get("/std/artworks", params={"q": it["item_code"], "view": "todo"})
    assert page.status_code == 200
    assert f'href="/wo/requests?q={quote(it["item_code"])}"' in page.text     # 이 제품의 생산의뢰
    assert f'href="/std/plates?item={it["id"]}"' in page.text and f'href="/std/spec-sheets?item={it["id"]}"' in page.text


@pytest.mark.fn("F-STD-043")
def test_artwork_card_leads_to_plate_and_spec(world):
    it = world["item"]
    _art(it["id"])
    page = client("ds").get("/std/artworks", params={"q": it["item_code"], "view": "list"})
    assert page.status_code == 200
    card = page.text.split('class="artwork-card', 1)[1].split("</article>", 1)[0]
    assert f'href="/std/plates?item={it["id"]}"' in card and f'href="/std/spec-sheets?item={it["id"]}"' in card
    assert "/std/artworks?item=" not in card                                   # 지금 있는 화면은 가리키지 않는다


@pytest.mark.fn("F-STD-034")
def test_plate_todo_leads_to_artwork_and_spec(world):
    it = world["item"]
    page = client("ds").get("/std/plates", params={"q": it["item_code"], "view": "todo"})
    assert page.status_code == 200
    assert f'href="/std/artworks?item={it["id"]}"' in page.text and f'href="/std/spec-sheets?item={it["id"]}"' in page.text


@pytest.mark.fn("F-STD-014")
def test_spec_todo_leads_to_artwork_and_plate(world):
    it = world["item"]
    page = client("ds").get("/std/spec-sheets", params={"q": it["item_code"], "view": "todo"})
    assert page.status_code == 200
    assert f'href="/std/artworks?item={it["id"]}"' in page.text and f'href="/std/plates?item={it["id"]}"' in page.text


@pytest.mark.fn("F-WO-013")
def test_request_row_gives_designer_artwork_and_plate(world):
    it, no = world["item"], world["request"]["request_no"]
    page = client("ds").get("/wo/requests", params={"q": no})
    assert page.status_code == 200
    assert f'href="/std/artworks?item={it["id"]}"' in page.text and f'href="/std/plates?item={it["id"]}"' in page.text
    sl = client("sl").get("/wo/requests", params={"q": no})                     # 영업부 — 시안 · 판 칸 없음
    assert sl.status_code == 200 and "/std/artworks" not in sl.text and "/std/plates" not in sl.text


@pytest.mark.fn("F-TRK-011")
def test_order_progress_gives_designer_artwork_and_plate(world):
    it, no = world["item"], world["request"]["request_no"]
    page = client("ds").get("/trk/orders", params={"request": no})
    assert page.status_code == 200
    nxt = page.text.split('class="order-next"', 1)[1].split("</div>", 1)[0]
    assert f'href="/std/artworks?item={it["id"]}"' in nxt and f'href="/std/plates?item={it["id"]}"' in nxt
    sl = client("sl").get("/trk/orders", params={"request": no})
    assert sl.status_code == 200 and "/std/artworks" not in sl.text
