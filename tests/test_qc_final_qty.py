"""QC-020 최종검수 수량 · 불량유형 (D-538 · 2026-12-15 회의 F1) — 공정검수(INS-010)와 같은 불량유형 공통코드."""
import json

import pytest

from lcomfine.db import conn
from tests.test_dev2_world import pr, sh, world  # noqa: F401 — 픽스처


def _code():
    row = conn.q1("select code from sys_common_code where group_code = '불량유형' and use_yn = 'Y' order by sort_no, code limit 1")
    assert row, "시드에 불량유형 공통코드가 있어야 한다"
    return row["code"]


def _last(lot_no):
    return conn.q1("""select q.seq, q.inspected_qty, q.defect_qty, q.defects from product_inspection q
                        join product_lot p on p.id = q.product_lot_id where p.lot_no = %s order by q.seq desc limit 1""", (lot_no,))


@pytest.mark.fn("F-QC-021", "F-QC-022")
def test_final_inspection_quantities(world, pr):
    out = world.product_receive(pr, 40)
    code = _code()
    base = {"lot_no": out["lot_no"], "result": "합격"}
    # 불량 > 검사 · 유형 합 ≠ 불량 · 검사 > LOT · 없는 코드 → 422, 판정 행도 안 남는다
    assert pr.post("/qc/product", data={**base, "inspected_qty": "10", "defect_qty": "11"}).status_code == 422
    assert pr.post("/qc/product", data={**base, "inspected_qty": "10", "defect_qty": "3", "defect_code": [code], "defect_code_qty": ["2"]}).status_code == 422
    assert pr.post("/qc/product", data={**base, "inspected_qty": "41"}).status_code == 422
    assert pr.post("/qc/product", data={**base, "defect_code": ["없는코드"], "defect_code_qty": ["1"]}).status_code == 422
    assert _last(out["lot_no"]) is None
    # 유형만 적으면 불량 = 합
    r = pr.post("/qc/product", data={**base, "inspected_qty": "40", "defect_code": [code], "defect_code_qty": ["3"]})
    assert r.status_code == 200, r.text
    q = _last(out["lot_no"])
    assert (q["seq"], int(q["inspected_qty"]), int(q["defect_qty"])) == (1, 40, 3)
    assert {k: float(v) for k, v in q["defects"].items()} == {code: 3.0}
    page = pr.get("/qc/product", params={"lot": out["lot_no"], "edit": out["product_lot_id"]}).text
    assert "검사 40" in page and "양품 37" in page and 'name="inspected_qty"' in page
    # 재판정은 새 행 — 수량을 안 적으면 비어 있다(앞 판정 수량은 그대로 보존)
    assert pr.post(f"/qc/product/{out['product_lot_id']}", data={"result": "불합격"}).status_code == 200
    q2 = _last(out["lot_no"])
    assert q2["seq"] == 2 and q2["inspected_qty"] is None and q2["defects"] == {}
    first = conn.q1("""select inspected_qty from product_inspection q join product_lot p on p.id = q.product_lot_id
                        where p.lot_no = %s and q.seq = 1""", (out["lot_no"],))
    assert int(first["inspected_qty"]) == 40
