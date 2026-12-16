#!/usr/bin/env python
"""(예시) 매출 · 매입 샘플 — RPT-080 「매출 대비 매입 현황」을 화면에서 볼 수 있게 한다.

    uv run python tools/sample_finance.py           넣기 (이미 넣었으면 안내하고 멈춘다)
    uv run python tools/sample_finance.py --clean   넣은 것을 되돌린다

무엇을 바꾸나 — `tools/sample_data.py` 가 만든 `SMP-` 데이터만 쓴다. 실제 데이터(다른 품목 · 거래처 · 입고)는 건드리지 않는다.
  매입: `SMP-` 원자재 LOT 의 입고 단가(`material_lot.unit_price`)를 품목별 예시 단가 ±5% 로 채운다.
        약 10% 는 일부러 비워 「단가 미입력」 표시가 보이게 한다. `updated_by = 'sample_finance'` 로 표시한다.
  매출: ERP 재무자료 회차 하나(`financial_import_batch` · 원본명 `(예시) 샘플 재무자료.xlsx` · 상태 반영)와
        `SMP-` 거래처 × 제품의 월별 출하매출 행(`financial_fact`). 매입이 있는 달에만 만든다(매입률 28~42% 예시).
회차 반영은 앱의 `financial.stage` · `financial.apply` 를 그대로 쓴다(같은 기간에 반영된 회차가 있으면 「교체」로 남는다 — 지우지 않는다).
지어내지 않는다 — 금액은 고정 난수 시드의 예시 값이고, 이름은 모두 `(예시)` · `SMP-` 이다.
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lcomfine.app import financial  # noqa: E402
from lcomfine.db import conn  # noqa: E402

BY = "sample_finance"
SOURCE = "(예시) 샘플 재무자료.xlsx"


@dataclass
class _User:
    login_id: str = BY


def _lots(cur) -> list[dict]:
    cur.execute("""select m.id, m.qty, m.unit_price, m.updated_by, i.item_code, r.received_on
                     from material_lot m join material_receipt r on r.id = m.receipt_id join item i on i.id = m.item_id
                    where i.item_code like 'SMP-%%' and m.parent_lot_id is null and m.canceled_at is null and r.canceled_at is null
                    order by m.id""")
    return cur.fetchall()


def load() -> None:
    rnd = random.Random(20261216)
    with conn.tx() as cur:
        cur.execute("select count(*) as n from financial_import_batch where source_name = %s", (SOURCE,))
        if cur.fetchone()["n"]:
            sys.exit("이미 넣었습니다 — 다시 넣으려면 먼저 --clean")
        lots = _lots(cur)
        if not lots:
            sys.exit("SMP- 원자재 입고가 없습니다 — 먼저 `uv run python tools/sample_data.py`")
        if any(x["unit_price"] is not None and x["updated_by"] != BY for x in lots):
            sys.exit("SMP- LOT 에 사람이 넣은 단가가 있습니다 — 덮어쓰지 않으려고 멈춥니다")
        base = {code: Decimal(rnd.randrange(1800, 6500, 50)) for code in sorted({x["item_code"] for x in lots})}
        buy = defaultdict(Decimal)
        for x in lots:
            if rnd.random() < 0.1:
                continue                                        # 단가 미입력 예시
            price = (base[x["item_code"]] * Decimal(str(rnd.uniform(0.95, 1.05)))).quantize(Decimal("1"))
            cur.execute("update material_lot set unit_price = %s, updated_at = now(), updated_by = %s where id = %s",
                        (price, BY, x["id"]))
            buy[x["received_on"].replace(day=1)] += x["qty"] * price
        cur.execute("select id, customer_code from customer where customer_code like 'SMP-%%' order by customer_code")
        customers = cur.fetchall()
        cur.execute("select id, item_code from item where item_code like 'SMP-%%' and item_type = '제품' order by item_code")
        products = cur.fetchall()
        if not customers or not products:
            sys.exit("SMP- 거래처 · 제품이 없습니다 — 먼저 `uv run python tools/sample_data.py`")
        rows, row_no = [], 2
        for month in sorted(buy):
            sales = buy[month] / Decimal(str(rnd.uniform(0.28, 0.42)))
            picks = rnd.sample(customers, k=min(4, len(customers)))
            weights = [rnd.uniform(1, 3) for _ in picks]
            for cu, w in zip(picks, weights):
                amount = (sales * Decimal(str(w / sum(weights)))).quantize(Decimal("0.01"))
                item = rnd.choice(products)
                raw = {"기간": month.strftime("%Y-%m"), "거래처 코드": cu["customer_code"], "품목 코드": item["item_code"], "출하매출": str(amount)}
                rows.append({"row_no": row_no, "raw": raw, "error": None,
                             "parsed": {"period_month": month, "customer_id": cu["id"], "item_id": item["id"], "shipment_amount": amount}})
                row_no += 1
        months = sorted(buy)
        end = months[-1]
        after = end.replace(year=end.year + 1, month=1) if end.month == 12 else end.replace(month=end.month + 1)
        batch = financial.stage(cur, months[0], after - timedelta(days=1),
                                {"fields": ["shipment_amount"], "rows": rows}, _User(), SOURCE)
        financial.apply(cur, batch, _User())
    print(f"넣음 — 단가 {len(lots)} LOT 중 일부(약 90%) · 재무 회차 #{batch} · 출하매출 {len(rows)}행 · {len(buy)}개월")


def clean() -> None:
    with conn.tx() as cur:
        cur.execute("select id from financial_import_batch where source_name = %s", (SOURCE,))
        ids = [r["id"] for r in cur.fetchall()]
        if ids:
            cur.execute("update financial_import_batch set status = '반영', replaced_by = null, updated_at = now(), updated_by = %s "
                        "where replaced_by = any(%s)", (BY, ids))                # 넣을 때 교체한 회차를 되살린다
            cur.execute("delete from financial_fact where batch_id = any(%s)", (ids,))
            cur.execute("delete from financial_import_batch where id = any(%s)", (ids,))
        cur.execute("update material_lot set unit_price = null, updated_at = now(), updated_by = %s "
                    "where updated_by = %s and unit_price is not null", (BY, BY))
        n = cur.rowcount
    print(f"지움 — 재무 회차 {len(ids)}개 · 단가 {n} LOT")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--clean", action="store_true")
    (clean if ap.parse_args().clean else load)()
