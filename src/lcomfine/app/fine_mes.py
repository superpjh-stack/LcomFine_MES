"""기존 FINE MES 실적 조회(읽기만) — `fine_mes` 스키마(tools/load_fine_mes.py). 생산일보현황 · 검사일보현황이 쓴다.

지난 일보는 지시 수량 · 납기가 원본에 없어 업무 테이블로 옮기지 않았다 — 원본 열 그대로 보인다. 스키마가 없는 DB 에서는 None(그 칸을 그리지 않는다).
"""
from __future__ import annotations

from ..db import conn

LIMIT = 2000
DEFECTS = ("색상불량", "핀트불량", "칼불량", "박불량", "오염불량", "코팅불량", "인쇄불량", "기타불량")


def _list(table: str, sums: str, f_from, f_to, item: str | None, machine: str | None, *, jobs_only: bool = False) -> dict | None:
    if conn.q1("select to_regclass(%s) as t", (f"fine_mes.{table}",))["t"] is None:
        return None
    where = """(%(f)s::date is null or 작업일자 >= %(f)s) and (%(t)s::date is null or 작업일자 <= %(t)s)
               and (%(i)s::text is null or 제품코드 ilike %(i)s or 제품명 ilike %(i)s)
               and (%(m)s::text is null or 담당기계명 = %(m)s)"""
    if jobs_only:                                   # 000000-… 은 청소 · 되감기 같은 작업 — 수량 칸에 분(分)이 들어 있어 수량과 섞지 않는다
        where += " and 작지번호 not like '000000%%'"
    p = {"f": f_from, "t": f_to, "i": f"%{item}%" if item else None, "m": machine or None}
    total = conn.q1(f"select count(*) as n, min(작업일자) as first, max(작업일자) as last, {sums} from fine_mes.{table} where {where}", p)
    rows = conn.q(f"select * from fine_mes.{table} where {where} order by 작업일자 desc, 담당기계명, 시작시간, id limit {LIMIT}", p)
    return {"rows": rows, "total": total, "limit": LIMIT}


def production(f_from, f_to, item: str | None, machine: str | None) -> dict | None:
    return _list("production_daily", "sum(사용량) as used, sum(총시간) as minutes, sum(유실) as lost", f_from, f_to, item, machine)


def inspection(f_from, f_to, item: str | None) -> dict | None:
    out = _list("inspection_daily", "sum(입고수량) as qty, sum(" + " + ".join(f"coalesce({d}, 0)" for d in DEFECTS) + ") as defects",
                f_from, f_to, item, None, jobs_only=True)
    if out:
        out["defects"] = DEFECTS
    return out


def spec_hint(item_code: str) -> dict[str, str]:
    """제조사양기준서 등록 폼에 미리 채울 기존 MES 값 — 저장은 사람이 확인하고 한다. 공정이 둘 이상이면 「1차 · 2차 …」 로 나눈다.

    이름이 있는 열만 쓴다(S1×S2 · 기계명 · 칼번호 · 판 · 도). 예외는 열47 — 원본 글이 작업사양 메모라서 「작업 메모」 로 싣는다."""
    if conn.q1("select to_regclass('fine_mes.product_list') as t")["t"] is None:
        return {}
    rows = conn.q("select * from fine_mes.product_list where 제품코드 = %s order by 차수_추정::numeric, id", (item_code,))
    clean = lambda v: "" if (t := " ".join(str(v or "").split())) in ("-", ".", "0") else t
    out: dict[str, str] = {}
    if rows and (size := "×".join(x for x in (clean(rows[0]["S1"]), clean(rows[0]["S2"])) if x)):
        out["규격(S1×S2)"] = size
    for n, r in enumerate(rows, 1):
        for k in ("기계명", "칼번호", "판", "도"):
            if v := clean(r[k]):
                out[f"{n}차 {k}" if len(rows) > 1 else k] = v
    memos = [m for m in (clean(r["열47"]) for r in rows) if m]
    if memos:
        out["작업 메모"] = memos[0]
    return out
