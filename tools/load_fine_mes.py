"""기존 FINE MES 추출 엑셀 → PostgreSQL 스키마 `fine_mes` (원본 보관용 · MES 업무 테이블 `public` 은 건드리지 않는다).

    uv run --with xlrd python tools/load_fine_mes.py "<FINE_MES_데이터 폴더>"

다시 돌려도 된다 — 한 트랜잭션에서 비우고 다시 넣는다. 원본 폴더는 읽기만 한다.
모든 행은 `원본`(jsonb · 셀 값 그대로)과 파일·행 번호를 함께 갖는다. 형식이 안 맞아 못 바꾼 값은 NULL 로 두고 개수를 출력한다.
생산일보는 1개월 파일이 3개월 파일과 겹치므로 3개월 전체 + 1개월에만 있는 행을 넣는다(중복 없음).
PDF 생산계획은 글자 정보가 없는 그림이라 파일 목록(source_file)만 남긴다.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
import psycopg
import xlrd
from psycopg import sql

BAD: collections.Counter = collections.Counter()


def blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def text(v):
    """코드가 엑셀에서 숫자로 저장된 것(1234.0)은 1234 로."""
    if blank(v):
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def num(v):
    if blank(v):
        return None
    try:
        return float(v) if not isinstance(v, int) else v
    except (TypeError, ValueError):
        BAD["숫자"] += 1
        return None


def ts(v):
    """datetime · 엑셀 날짜 번호 · 「2026-10-10 오전 8:00:00」."""
    if blank(v):
        return None
    if isinstance(v, datetime):
        return v
    if isinstance(v, (int, float)):
        return (datetime(1899, 12, 30) + timedelta(days=v)).replace(microsecond=0) if v > 0 else None
    m = re.fullmatch(r"(\d{4})-(\d\d?)-(\d\d?)(?:\s+(오전|오후))?(?:\s+(\d\d?):(\d\d)(?::(\d\d))?)?", v.strip())
    if not m:
        BAD["날짜"] += 1
        return None
    y, mo, d, ap, h, mi, s = m.groups()
    h = int(h or 0)
    if ap:
        h = h % 12 + (12 if ap == "오후" else 0)
    return datetime(int(y), int(mo), int(d), h, int(mi or 0), int(s or 0))


def day(v) -> date | None:
    t = ts(v)
    return t.date() if t else None


TYPES = {text: "text", num: "numeric", ts: "timestamp", day: "date"}


def cols(spec: str, kinds: dict) -> list[tuple[str, object]]:
    return [(n, kinds.get(n, text)) for n in spec.split()]


_DAY = dict.fromkeys(["작업일자", "생산일자", "지시일", "납기일"], day)
_TS = dict.fromkeys(["근무시작시간", "근무마감시간", "시작시간", "마감시간", "삭제일시_추정"], ts)
_NUM = dict.fromkeys("전표코드 상세번호 통수 지급량 사용량 속도 총시간 준비 조시 인쇄 유실 기타 입고수량 색상불량 핀트불량 칼불량 박불량 "
                     "오염불량 코팅불량 인쇄불량 기타불량 S1 S2 S_1 S_2 판 정미사용량 작지수량 열21 열22 가로 세로 수량".split(), num)
K = {**_DAY, **_TS, **_NUM}
PRODUCTION = cols("작업일자 전표코드 근무자 담당기계명 근무조 근무시작시간 근무마감시간 상세번호 표준확인 작지번호 제품코드 제품명 통수 지급량 사용량 시작시간 "
                  "마감시간 속도 총시간 준비 조시 인쇄 유실 유실사유 기타 기타사유 비고 인계사항 특이사항 상태", K)
INSPECTION = cols("작업일자 전표코드 근무자 담당기계명 근무조 근무시작시간 근무마감시간 상세번호 자동검사표기부분 작지번호 제품코드 제품명 시작시간 마감시간 "
                  "입고수량 색상불량 핀트불량 칼불량 박불량 오염불량 코팅불량 인쇄불량 기타불량 생산일자 담당자 처리결과 비고 인계사항 특이사항 상태", K)
# 머리행이 빈 뒤 4칸 — 24번째는 「생산삭제」 58행에만 있는 날짜라 삭제일시로 추정
OPEN_ORDER = cols("작지번호 코드번호 품명 거래처 S1 S2 S_1 S_2 원단 코팅 칼번호 판 도 기계명 정미사용량 구분 통수 지시일 납기일 작지수량 열21 열22 열23 "
                  "삭제일시_추정", K)
DEV = cols("작업일자 전표코드 근무자 담당기계명 근무조 근무시작시간 근무마감시간 상세번호 구분 작지번호 제품코드 제품명 시작시간 마감시간 총시간 작업구분 가로 세로 "
           "실린더 수량 내역 비고 상태", K)
# 제품목록은 머리행이 없다. 미결현황과 코드로 대조해 값이 일치한 열만 이름을 붙인다(_추정 = 값의 모양으로 짐작) — 나머지는 엑셀 열 순서(1부터)
_NAMED = {2: "제품코드", 3: "차수_추정", 4: "품명", 5: "거래처1", 6: "거래처2", 7: "기계명", 8: "칼번호", 9: "S1", 10: "S2",
          35: "판", 37: "도", 42: "S_1", 43: "S_2"}
PRODUCT = [(_NAMED.get(i, f"열{i:02d}"), text) for i in range(1, 60)]

TABLES = {
    "product_list": (PRODUCT, ["제품코드", "품명", "거래처2"], "00 메인화면 제품목록"),
    "production_daily": (PRODUCTION, ["작지번호", "제품코드", "작업일자"], "01 생산일보현황"),
    "inspection_daily": (INSPECTION, ["작지번호", "제품코드", "작업일자"], "02 검사일보현황"),
    "open_work_order": (OPEN_ORDER, ["작지번호", "코드번호", "납기일"], "03 생산지시서 일일미결현황"),
    "dev_daily": (DEV, ["작업일자"], "05 개발실일보현황 (원본에 근무 정보만 있고 작업 내용 칸은 비어 있다)"),
}


def read(p: Path) -> list[list]:
    if p.suffix == ".xlsx":
        return [list(r) for r in openpyxl.load_workbook(p, data_only=True, read_only=False).worksheets[0].iter_rows(values_only=True)]
    w = xlrd.open_workbook(str(p)).sheet_by_index(0)
    return [w.row_values(i) for i in range(w.nrows)]


def main() -> int:
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        print(__doc__, file=sys.stderr)
        return 2
    root = Path(sys.argv[1])
    nfc = lambda p: unicodedata.normalize("NFC", str(p.relative_to(root)))
    files = {nfc(p): p for p in sorted(root.rglob("*")) if p.is_file() and not p.name.startswith(".")}

    def one(prefix: str, has: str = "") -> str:
        hit = [n for n in files if n.startswith(prefix) and has in n and n.endswith((".xls", ".xlsx"))]
        if len(hit) != 1:
            raise SystemExit(f"{prefix}*{has}* 엑셀이 1개여야 한다 — {hit}")
        return hit[0]

    def body(name: str, spec, *, skip_header=True) -> list[tuple[int, list]]:
        rows = read(files[name])
        if skip_header:
            head = [re.sub(r"\s", "", str(h or "")) for h in rows[0]]
            norm = lambda s: re.sub(r"[-_()]", "", s)
            for h, (n, _) in zip(head, spec, strict=True):
                if h and norm(h) != norm(n):
                    raise SystemExit(f"{name}: 머리행이 다르다 — {h!r} ≠ {n!r}")
        out = [(i, r) for i, r in enumerate(rows[1:], start=2) if not all(blank(v) for v in r)]
        if any(len(r) != len(spec) for _, r in out):
            raise SystemExit(f"{name}: 열 수가 다르다")
        return out

    data: dict[str, list[tuple[str, int, list]]] = {}
    src = one("00_")
    data["product_list"] = [(src, i, r) for i, r in body(src, PRODUCT, skip_header=False)]
    for t, pre in (("inspection_daily", "02_"), ("open_work_order", "03_"), ("dev_daily", "05_")):
        src = one(pre)
        data[t] = [(src, i, r) for i, r in body(src, TABLES[t][0])]
    m3, m1 = one("01_", "3개월"), one("01_", "1개월")
    rows3 = body(m3, PRODUCTION)
    left = collections.Counter(tuple(map(str, r)) for _, r in rows3)
    extra = []
    for i, r in body(m1, PRODUCTION):
        k = tuple(map(str, r))
        if left[k]:
            left[k] -= 1
        else:
            extra.append((m1, i, r))
    data["production_daily"] = [(m3, i, r) for i, r in rows3] + extra

    with psycopg.connect(os.environ.get("LCOMFINE_PG_DSN") or "postgresql:///lcomfine_db") as con, con.cursor() as cur:
        cur.execute("create schema if not exists fine_mes")
        cur.execute("comment on schema fine_mes is '기존 FINE MES 추출 자료 원본 — tools/load_fine_mes.py 가 통째로 다시 넣는다. 앱은 쓰지 않는다'")
        cur.execute("""create table if not exists fine_mes.source_file (file_name text primary key, bytes bigint not null,
                       sha256 text not null, loaded_rows int not null, note text, loaded_at timestamptz not null default now())""")
        cur.execute("truncate fine_mes.source_file")
        I = sql.Identifier
        for t, (spec, idx, comment) in TABLES.items():
            tb = I("fine_mes", t)
            cur.execute(sql.SQL("create table if not exists {} (id bigint generated always as identity primary key, {}, "
                                "source_file text not null, source_row int not null, 원본 jsonb not null, unique (source_file, source_row))")
                        .format(tb, sql.SQL(", ").join(sql.SQL("{} {}").format(I(n), sql.SQL(TYPES[f])) for n, f in spec)))
            cur.execute(sql.SQL("comment on table {} is {}").format(tb, sql.Literal(comment)))
            for c in idx:
                cur.execute(sql.SQL("create index if not exists {} on {} ({})").format(I(f"{t}_{c}_idx"), tb, I(c)))
            cur.execute(sql.SQL("truncate {} restart identity").format(tb))
            names = [n for n, _ in spec] + ["source_file", "source_row", "원본"]
            with cur.copy(sql.SQL("copy {} ({}) from stdin").format(tb, sql.SQL(", ").join(map(I, names)))) as cp:
                for f_, i, r in data[t]:
                    raw = [v.isoformat(sep=" ") if isinstance(v, datetime) else v for v in r]
                    js = json.dumps(raw, ensure_ascii=False).replace("\\u0000", "")
                    cp.write_row([fn(v) for (_, fn), v in zip(spec, r)] + [f_, i, js])
            got = cur.execute(sql.SQL("select count(*) from {}").format(tb)).fetchone()[0]
            if got != len(data[t]):
                raise SystemExit(f"{t}: 읽은 {len(data[t])} ≠ 들어간 {got}")
            print(f"fine_mes.{t:18} {got:>7,}행  ({comment})")
        per = collections.Counter(f_ for rows in data.values() for f_, _, _ in rows)
        for name, p in files.items():
            note = ("그림 PDF — 글자를 뽑지 못해 목록만" if p.suffix == ".pdf" else "PDF 묶음" if p.suffix == ".zip"
                    else "3개월 파일에 없는 행만" if name == m1 else None)
            b = p.read_bytes()
            cur.execute("insert into fine_mes.source_file (file_name, bytes, sha256, loaded_rows, note) values (%s,%s,%s,%s,%s)",
                        (name, len(b), hashlib.sha256(b).hexdigest(), per[name], note))
        print(f"fine_mes.source_file {len(files)}개 파일")
    print("바꾸지 못해 NULL 로 둔 값(원본 열에는 남음):", dict(BAD) or 0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
