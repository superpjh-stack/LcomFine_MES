"""예시 데이터를 지우고 기존 FINE MES 자료(`fine_mes` 스키마)를 MES 업무 테이블로 옮긴다.

    uv run python tools/import_fine_mes.py            # 무엇이 바뀌는지만 본다 (되돌림)
    uv run python tools/import_fine_mes.py --apply    # 실제로 바꾼다 — 먼저 `make backup`

지우는 것: 업무 데이터 전부 · 예시 공통코드. 불변 이력(financial_fact · management_target_version … append_only_guard 가 막는 것)은 지우지 않고,
그 이력이 가리키는 품목 · 거래처는 「사용 중지」로 남긴다. 남기는 것: 계정 · 부서 · 권한 · 채번 규칙 · ERP 열 매핑 · 관리 지표 · 접근/변경 로그.
원본에 없는 값은 만들지 않는다 — 단위는 비우고, 지시 수량 · 납기가 없는 지난 생산·검사일보는 옮기지 않는다(현황 화면이 fine_mes 를 읽는다).
한 번 옮긴 뒤 사람이 업무 데이터를 넣었으면 다시 돌지 않는다.
"""
from __future__ import annotations

import os
import re
import sys
from collections import Counter

import psycopg
from psycopg.rows import dict_row

BY = "fine_mes"
WIPE = """artwork doc_account_map erp_customer_map erp_upload_batch erp_upload_row exception_item
incoming_inspection inspection_daily location lot_stock management_action management_issue
management_threshold material_issue material_issue_line material_lot material_receipt notification plate
plate_usage product_inspection product_lot product_receipt production_daily production_request sample_sheet shipment_line
shipment_order spec_sheet sso_token standard stock_move sys_number_seq warehouse work_order work_sequence""".split()
DEFECTS = ("색상불량", "핀트불량", "칼불량", "박불량", "오염불량", "코팅불량", "인쇄불량", "기타불량")
NOT_NAME = {"", "-", "0", "."}


def customer(text: str | None) -> tuple[str, str] | None:
    """「[10000000] 거래처명」 → (코드, 이름). 코드가 없으면 이름이 곧 코드다."""
    t = (text or "").strip()
    if t in NOT_NAME:
        return None
    m = re.match(r"\[(\d+)\]\s*(.+)", t)
    return (m[1], m[2].strip()) if m else (t, t)


def part(v: str | None) -> str:
    v = (v or "").strip()
    return "" if v in NOT_NAME else v


def run(cur) -> None:
    q = lambda s, p=None: cur.execute(s, p).fetchall()
    mine = q("select count(*) as n from production_request where created_by = %s", (BY,))[0]["n"]
    own = q("select count(*) as n from production_request where created_by is distinct from %s", (BY,))[0]["n"]
    if mine and own:
        raise SystemExit(f"이미 옮긴 뒤 새로 등록한 생산의뢰 {own}건이 있다 — 지우지 않고 멈춘다")
    print("지우는 행:", {t: n for t in WIPE if (n := q(f"select count(*) as n from {t}")[0]["n"])})
    fk = {(r["child"], r["parent"]) for r in q("""select conrelid::regclass::text as child, confrelid::regclass::text as parent
                                                   from pg_constraint where contype = 'f' and conrelid <> confrelid""")}
    todo = set(WIPE)
    while todo:                                          # 가리키는 쪽부터 DELETE — 목록 밖의 행이 가리키면 FK 오류로 멈춘다(cascade 없음)
        leaf = sorted(t for t in todo if not any(p == t and c in todo for c, p in fk))
        if not leaf:
            raise SystemExit(f"서로 가리키는 테이블 — {todo}")
        for t in leaf:
            cur.execute(f"delete from {t}")
        todo -= set(leaf)
    for t in ("customer", "item"):                       # 불변 이력이 가리키는 행은 사용 중지로
        gone = cur.execute(f"delete from {t} x where not exists (select 1 from financial_fact f where f.{t}_id = x.id)").rowcount
        kept = cur.execute(f"update {t} set use_yn = 'N' where use_yn <> 'N'").rowcount
        print(f"  {t}: {gone}행 삭제 · 불변 이력 때문에 사용 중지로 남김 {kept}행")

    # 공통코드
    cur.execute("delete from sys_common_code where code_name like '%%(예시)%%' or (created_by = %s)", (BY,))
    machines = [r["m"] for r in q("""select distinct m from (select 담당기계명 m from fine_mes.production_daily
                                      union select 기계명 from fine_mes.open_work_order) x where m is not null order by m""")]
    for grp, names in (("설비", machines), ("불량유형", DEFECTS)):
        for n, name in enumerate(names, 1):
            cur.execute("insert into sys_common_code (group_code, code, code_name, sort_no, created_by) values (%s,%s,%s,%s,%s)",
                        (grp, name, name, n, BY))

    # 거래처 — 제품목록의 거래처2(비어 있는 행이 거의 없다) + 미결현황의 뒤쪽 거래처
    orders = q("select * from fine_mes.open_work_order where 코드번호 <> '생산삭제' order by 작지번호")
    by_code: dict[str, Counter] = {}
    for r in q("select 거래처2 as c, count(*) as n from fine_mes.product_list group by 1"):
        if c := customer(r["c"]):
            by_code.setdefault(c[0], Counter())[c[1]] += r["n"]
    for o in orders:
        o["거래처앞"], _, o["거래처뒤"] = (o["거래처"] or "").rpartition("/")
        if c := customer(o["거래처뒤"]):
            by_code.setdefault(c[0], Counter())[c[1]] += 1
    cust = {}
    for code, names in sorted(by_code.items()):
        cust[code] = cur.execute("insert into customer (customer_code, customer_name, created_by) values (%s,%s,%s) returning id",
                                 (code, names.most_common(1)[0][0], BY)).fetchone()["id"]

    # 품목 — 제품코드 하나에 공정 차수별 여러 행 → 첫 차수 한 행
    items: dict[str, tuple[str, str | None]] = {}
    for r in q("select * from fine_mes.product_list order by 제품코드, 차수_추정::numeric, id"):
        if r["제품코드"] in items:
            continue
        size = "×".join(x for x in (part(r["S1"]), part(r["S2"])) if x)
        cloth = "/".join(x for x in (" ".join(y for y in (part(r["열12"]), part(r["열13"])) if y), part(r["열14"]), part(r["열15"])) if x)
        items[r["제품코드"]] = (r["품명"], " · ".join(x for x in (size, cloth) if x) or None)

    def base(code: str) -> str:
        """미결현황의 「코드-1」 은 같은 제품의 다음 공정."""
        short = re.sub(r"-\d$", "", code)
        return code if code in items or short not in items else short

    for r in q("""select 코드번호 as c, 품명 as n from fine_mes.open_work_order where 코드번호 <> '생산삭제'
                  union all select 제품코드, 제품명 from fine_mes.production_daily
                  union all select 제품코드, 제품명 from fine_mes.inspection_daily"""):
        if r["c"] and not r["c"].startswith("000000") and base(r["c"]) not in items:
            items[r["c"]] = (r["n"], None)
    with cur.copy("copy item (item_code, item_name, item_type, spec, created_by) from stdin") as cp:
        for code, (name, spec) in items.items():
            cp.write_row((code, name, "제품", spec, BY))
    item_id = {r["item_code"]: r["id"] for r in q("select id, item_code from item where created_by = %s", (BY,))}

    # 미결 생산지시 → 의뢰 + 지시. 다음 공정(코드-1)은 같은 제품·수량·납기의 바로 앞 의뢰에 붙인다
    started = {r["w"] for r in q("select distinct 작지번호 as w from fine_mes.production_daily")}
    last: dict[tuple, int] = {}
    stat: Counter = Counter()
    for o in orders:
        code, c = base(o["코드번호"]), customer(o["거래처뒤"])
        if c is None or not o["작지수량"] or not o["납기일"]:
            stat["건너뜀(거래처·수량·납기 없음)"] += 1
            print("  건너뜀", o["작지번호"], o["거래처"], o["작지수량"])
            continue
        iid, key = item_id[code], (code, o["작지수량"], o["납기일"])
        rid = last.get(key) if code != o["코드번호"] else None
        if rid is None:
            note = f"기존 MES 미결현황 · {o['구분']}" + (f" · 거래처 {o['거래처앞']}" if o["거래처앞"] and o["거래처앞"] != o["거래처뒤"] else "")
            rid = last[key] = cur.execute(
                """insert into production_request (request_no, request_date, customer_id, item_id, qty, due_date, status, note, created_by)
                   values (%s,%s,%s,%s,%s,%s,'지시완료',%s,%s) returning id""",
                (o["작지번호"], o["지시일"], cust[c[0]], iid, o["작지수량"], o["납기일"], note, BY)).fetchone()["id"]
            stat["의뢰"] += 1
        w_note = f"{o['구분']} · 원단 {o['원단'] or '-'} · 정미사용량 {o['정미사용량']:f}".rstrip("0").rstrip(".")
        cur.execute("""insert into work_order (work_order_no, request_id, item_id, qty, equipment_code, status, note, created_at, created_by)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (o["작지번호"], rid, iid, o["작지수량"], o["기계명"], "진행" if o["작지번호"] in started else "발행", w_note, o["지시일"], BY))
        stat["지시"] += 1
    print("넣은 행:", {"품목": len(items), "거래처": len(cust), "설비": len(machines), "불량유형": len(DEFECTS), **stat})
    left = q("""select (select count(*) from item where use_yn = 'Y' and created_by <> 'fine_mes')
                     + (select count(*) from customer where use_yn = 'Y' and created_by <> 'fine_mes') as n""")[0]["n"]
    if left:
        raise SystemExit(f"예시 행이 {left}개 남았다")


def main() -> int:
    apply = sys.argv[1:] == ["--apply"]
    if sys.argv[1:] and not apply:
        print(__doc__, file=sys.stderr)
        return 2
    with psycopg.connect(os.environ.get("LCOMFINE_PG_DSN") or "postgresql:///lcomfine_db", row_factory=dict_row) as con:
        with con.cursor() as cur:
            run(cur)
            print("DB", con.info.dbname, "— 반영" if apply else "— 미리보기(되돌림). 실제 반영은 --apply")
        if not apply:
            con.rollback()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
