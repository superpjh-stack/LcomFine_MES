"""BAS 기준정보 — 품목(BAS-010) · 거래처(BAS-020) · 창고·위치(BAS-030). 담당 개발1.

입력 검증은 `app.util.forms`에서 가져온다. 선택 목록·존재 확인은 `app.lookups`, DB 수정 헬퍼는 이 파일에 둔다.
입력 오류는 사람이 읽는 문장으로 422, 경로의 키가 없거나 숫자가 아니면 404 (api-contract.md §1).
「참조가 있으면 지우지 않고 사용 중지로 바꾼다」는 `remove_or_disable` 한 곳 — 그 테이블을 가리키는 FK 를 DB 카탈로그에서 읽어 확인한다.
"""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from ...db import conn
from .. import nav, rbac, templating
from ..util import audit, http
from ..lookups import (
    edit_row, exists_or_404, item_choice, items_for_select,
)
from ..util.forms import (
    BAS_QTY_MAX as QTY_MAX, BIGINT_MAX, NUL_REASON,
    bad, choice, day, integer, kv_lines, kv_text, like, need, pk, qty, ref_id, s, yn,
)

router = APIRouter()

# ── DB 조회·수정 헬퍼 ───────────────────────────────────────────────────


#: 그 행에 딸린 이름표 — 이것만 남았으면 「참조」로 세지 않고 함께 지운다(고객사 발주명 D-535 · 납품처 D-537)
OWNED = ("customer_item_name", "customer_ship_to")


def referencing(cur, table: str, id_: int) -> list[str]:
    """그 행을 가리키는 FK(단일 열)가 있는 테이블 이름 목록 — DB 카탈로그에서 읽는다(목록을 코드에 적지 않는다)."""
    cur.execute(
        """select c.conrelid::regclass::text as tbl, a.attname as col
             from pg_constraint c
             join pg_attribute a on a.attrelid = c.conrelid and a.attnum = c.conkey[1]
            where c.contype = 'f' and c.confrelid = %s::regclass and array_length(c.conkey, 1) = 1
            order by 1, 2""", (table,))
    hits = []
    for fk in cur.fetchall():
        if fk["tbl"] in OWNED:
            continue
        cur.execute(f'select 1 from {fk["tbl"]} where "{fk["col"]}" = %s limit 1', (id_,))
        if cur.fetchone():
            hits.append(fk["tbl"])
    return sorted(set(hits))


def referenced_ids(table: str, ids: list[int]) -> set[int]:
    """목록용 — 주어진 행 중 어딘가에서 쓰이고 있는 것(`referencing` 과 같은 FK). 지우면 「사용 중지」가 될 행이다."""
    hits: set[int] = set()
    for fk in conn.q("""select c.conrelid::regclass::text as tbl, a.attname as col
                          from pg_constraint c
                          join pg_attribute a on a.attrelid = c.conrelid and a.attnum = c.conkey[1]
                         where c.contype = 'f' and c.confrelid = %s::regclass and array_length(c.conkey, 1) = 1""", (table,)):
        if fk["tbl"] in OWNED:
            continue
        hits.update(r["id"] for r in conn.q(
            f'select distinct "{fk["col"]}" as id from {fk["tbl"]} where "{fk["col"]}" = any(%s)', (ids,)))
    return hits


def remove_or_disable(cur, table: str, id_: int, user, *, extra_refs: list[str] | None = None) -> str:
    """참조가 있으면 `use_yn = 'N'`(사용 중지), 없으면 지운다. 반환 = 「사용 중지」 | 「삭제」."""
    refs = referencing(cur, table, id_) + list(extra_refs or [])
    if refs:
        cur.execute(f"update {table} set use_yn = 'N', updated_at = now(), updated_by = %s where id = %s",
                    (user.login_id, id_))
        return "사용 중지"
    col = {"item": "item_id", "customer": "customer_id"}.get(table)
    if col:
        cur.execute(f"delete from customer_item_name where {col} = %s", (id_,))
    if table == "customer":
        cur.execute("delete from customer_ship_to where customer_id = %s", (id_,))
    cur.execute(f"delete from {table} where id = %s", (id_,))
    return "삭제"


# ── BAS-010 품목 관리 ───────────────────────────────────────────────────
ITEM_TYPES = ("제품", "원자재", "부자재", "소모품", "외주가공")
CUSTOMER_NAMES = "고객사 발주명"


def customer_names_in(cur, raw: str | None) -> dict[int, str]:
    """`거래처 코드=발주명` 한 줄에 하나 → {customer_id: 발주명}. 없는 거래처 코드 · 빈 이름 · 200자 초과는 422."""
    lines = kv_text(raw, CUSTOMER_NAMES)
    if not lines:
        return {}
    cur.execute("select id, customer_code from customer where customer_code = any(%s)", (list(lines),))
    ids = {r["customer_code"]: r["id"] for r in cur.fetchall()}
    out: dict[int, str] = {}
    for code, name in lines.items():
        if code not in ids:
            raise bad(CUSTOMER_NAMES, f"거래처 코드 `{code}` 가 없습니다 — BAS-020 거래처 코드를 그대로 적습니다")
        if not name:
            raise bad(CUSTOMER_NAMES, f"`{code}` 의 발주명이 비었습니다")
        if len(name) > 200:
            raise bad(CUSTOMER_NAMES, f"`{code}` 의 발주명이 200자를 넘습니다")
        out[ids[code]] = name
    return out


def save_customer_names(cur, item_id: int, names: dict[int, str], user) -> None:
    """그 품목의 발주명을 적은 그대로 맞춘다 — 빠진 거래처는 지우고, 바뀐 이름만 고친다."""
    cur.execute("delete from customer_item_name where item_id = %s and not (customer_id = any(%s))", (item_id, list(names)))
    for cid, name in names.items():
        cur.execute("""insert into customer_item_name (customer_id, item_id, customer_item_name, created_by)
                       values (%s, %s, %s, %s)
                       on conflict (customer_id, item_id) do update
                          set customer_item_name = excluded.customer_item_name, updated_at = now(), updated_by = %s
                        where customer_item_name.customer_item_name <> excluded.customer_item_name""",
                    (cid, item_id, name, user.login_id, user.login_id))


def customer_names_of(item_ids: list[int]) -> dict[int, list[dict]]:
    """품목별 발주명 [{code, customer_name, name}] — 거래처 코드 순."""
    out: dict[int, list[dict]] = {}
    for r in conn.q("""select n.item_id, c.customer_code as code, c.customer_name, n.customer_item_name as name
                         from customer_item_name n join customer c on c.id = n.customer_id
                        where n.item_id = any(%s) order by c.customer_code""", (item_ids,)):
        out.setdefault(r["item_id"], []).append(r)
    return out


@router.get(nav.path_of("BAS-010"), response_class=HTMLResponse)
def items(request: Request, page: int = 1, q: str | None = None, item_type: str | None = None, use: str | None = None,
          missing: str | None = None, customer: str | None = None, edit: str | None = None, user: rbac.User = rbac.require_screen("BAS-010")):
    """F-BAS-014 품목 조회 — 코드·이름·규격·사용 여부로 검색. `missing=unit` 은 단위가 빈 품목만. 사용 중지는 맨 뒤."""
    miss = choice(missing, "빠진 정보", ("unit",), required=False)
    search = ("(%(q)s::text is null or item_code ilike %(q)s or item_name ilike %(q)s or spec ilike %(q)s"
              " or exists (select 1 from customer_item_name n where n.item_id = item.id and n.customer_item_name ilike %(q)s))")
    if customer:
        search += """ and exists (select 1 from customer_item_name n join customer c on c.id=n.customer_id
                                   where n.item_id=item.id and c.customer_code=%(customer)s)"""
    params = {"customer": customer, "q": like(q), "t": s(item_type, "구분"), "u": s(use, "사용 여부"), "m": miss}
    conditions = f"""{search.replace("item.id", "i.id")}
               and (%(t)s::text is null or item_type = %(t)s)
               and (%(u)s::text is null or use_yn = %(u)s)
               and (%(m)s::text is null or coalesce(trim(unit), '') = '')"""
    size = 50
    matched = conn.q1(f"select count(*) as n from item i where {conditions}", params)["n"]
    pages = max(1, (matched + size - 1) // size)
    page = min(max(1, page), pages)
    params.update(limit=size, offset=(page - 1) * size)
    rows = conn.q(
        f"""select i.id, i.item_code, i.item_name, i.item_type, i.inspection_required, i.spec, i.unit, i.note, i.use_yn, i.updated_at,
                   (select count(*) from spec_sheet x where x.item_id = i.id and x.use_yn = 'Y') as spec_n,
                   (select count(*) from artwork x where x.item_id = i.id and x.use_yn = 'Y') as artwork_n,
                   (select count(*) from plate x where x.item_id = i.id and x.use_yn = 'Y') as plate_n
              from item i
             where {conditions}
             order by use_yn desc, item_code limit %(limit)s offset %(offset)s""", params)
    used = referenced_ids("item", [r["id"] for r in rows])
    names = customer_names_of([r["id"] for r in rows])
    for r in rows:
        r["used"] = r["id"] in used
        r["customer_names"] = names.get(r["id"], [])
    counts = conn.q1(f"""select count(*) as total, count(*) filter (where item_type = '제품') as product,
                                count(*) filter (where item_type = '원자재') as material,
                                count(*) filter (where use_yn = 'N') as stopped,
                                count(*) filter (where coalesce(trim(unit), '') = '') as no_unit
                           from item where {search}""", params)
    type_counts = {x["item_type"]: x["n"] for x in conn.q(f"select item_type, count(*) n from item where {search} group by item_type", params)}
    units = [r["unit"] for r in conn.q("select distinct unit from item where coalesce(trim(unit), '') <> '' order by unit")]
    row = edit_row("item", edit)
    if row:
        row["customer_names"] = kv_lines({n["code"]: n["name"] for n in customer_names_of([row["id"]]).get(row["id"], [])})
    return templating.render(request, "bas/items.html",
                             {"rows": rows, "edit": row, "types": [(t, t) for t in ITEM_TYPES], "type_counts": type_counts, "matched": matched, "page": page, "pages": pages, "counts": counts, "units": units,
                              "form": {"q": q or "", "item_type": item_type or "", "use": use or "", "missing": miss or "", "customer": customer or ""}},
                             screen_id="BAS-010")


@router.post("/bas/items")
def item_create(request: Request, item_code: str | None = Form(None), item_name: str | None = Form(None),
                item_type: str | None = Form(None), inspection: str | None = Form(None), spec: str | None = Form(None), unit: str | None = Form(None),
                note: str | None = Form(None), customer_names: str | None = Form(None),
                user: rbac.User = rbac.require_fn("F-BAS-011")):
    code = need(item_code, "품목 코드")
    name = need(item_name, "품목명")
    typ = choice(item_type, "구분", ITEM_TYPES)
    with conn.tx() as cur:
        cur.execute("select 1 from item where item_code = %s", (code,))
        if cur.fetchone():
            raise bad("품목 코드", code, "이미 있는 품목 코드입니다")
        cur.execute("""insert into item (item_code, item_name, item_type, spec, unit, note, created_by, inspection_required)
                       values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                    (code, name, typ, s(spec, "규격"), s(unit, "단위"), s(note, "비고"), user.login_id,
                     not (typ in ("부자재", "소모품") and inspection == "skip")))
        new_id = cur.fetchone()["id"]
        save_customer_names(cur, new_id, customer_names_in(cur, customer_names), user)
    resp = http.saved(request, "품목을 등록했습니다", back=nav.path_of("BAS-010"), data={"id": new_id})
    audit.log_change(request, user, "F-BAS-011", f"item:{code}", "품목 등록")
    return resp


@router.post("/bas/items/{id}")
def item_update(request: Request, id: str, item_code: str | None = Form(None), item_name: str | None = Form(None),
                item_type: str | None = Form(None), inspection: str | None = Form(None), spec: str | None = Form(None), unit: str | None = Form(None),
                note: str | None = Form(None), use_yn: str | None = Form(None), customer_names: str | None = Form(None),
                customer_names_sent: str | None = Form(None),
                user: rbac.User = rbac.require_fn("F-BAS-012")):
    iid = pk(id)
    name = need(item_name, "품목명")
    typ = choice(item_type, "구분", ITEM_TYPES)
    use = yn(use_yn)
    with conn.tx() as cur:
        row = exists_or_404(cur, "item", iid, "id, item_code, item_type, inspection_required")
        if s(item_code, "품목 코드") is not None and s(item_code, "품목 코드") != row["item_code"]:
            raise bad("품목 코드", "품목 코드는 바꾸지 않습니다", "품목 코드는 바꿀 수 없습니다")
        if typ != row["item_type"] and referencing(cur, "item", iid):
            raise bad("구분", "사용 이력이 있는 품목은 구분을 변경할 수 없습니다.")
        required = typ not in ("부자재", "소모품") or (row["inspection_required"] if inspection is None else inspection != "skip")
        cur.execute("""update item set inspection_required = %s, item_name = %s, item_type = %s, spec = %s, unit = %s, note = %s, use_yn = %s,
                              updated_at = now(), updated_by = %s where id = %s""",
                    (required, name, typ, s(spec, "규격"), s(unit, "단위"), s(note, "비고"), use, user.login_id, iid))
        if customer_names_sent or customer_names is not None:   # 칸이 있는 폼만(빈 칸 = 모두 지움) — 「다시 사용」 단추는 건드리지 않는다
            save_customer_names(cur, iid, customer_names_in(cur, customer_names), user)
    resp = http.saved(request, "품목을 수정했습니다", back=nav.path_of("BAS-010"), data={"id": iid})
    audit.log_change(request, user, "F-BAS-012", f"item:{row['item_code']}", f"품목 수정 · 사용 {use}")
    return resp


@router.post("/bas/items/{id}/delete")
def item_delete(request: Request, id: str, user: rbac.User = rbac.require_fn("F-BAS-013")):
    iid = pk(id)
    with conn.tx() as cur:
        row = exists_or_404(cur, "item", iid, "id, item_code, item_type, inspection_required")
        done = remove_or_disable(cur, "item", iid, user)
    msg = "참조가 있어 지우지 않고 사용 중지로 바꿨습니다" if done == "사용 중지" else "품목을 삭제했습니다"
    resp = http.saved(request, msg, back=nav.path_of("BAS-010"), data={"id": iid, "result": done})
    audit.log_change(request, user, "F-BAS-013", f"item:{row['item_code']}", f"품목 {done}")
    return resp


# ── BAS-020 거래처 관리 ─────────────────────────────────────────────────
SHIP_TO = "납품처"


def ship_to_in(raw: str | None) -> dict[str, str | None]:
    """`납품처 이름=주소 · 연락처` 한 줄에 하나 → {이름: 주소}. `=` 없이 이름만 적어도 된다."""
    if raw and "\x00" in raw:
        raise bad(SHIP_TO, NUL_REASON)
    out: dict[str, str | None] = {}
    for n, line in enumerate((raw or "").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        name, _, addr = (x.strip() for x in line.partition("="))
        if not name:
            raise bad(SHIP_TO, f"{n}번째 줄의 납품처 이름이 비었습니다")
        if name in out:
            raise bad(SHIP_TO, f"납품처 `{name}` 이(가) 두 번 나옵니다")
        if len(name) > 100 or len(addr) > 300:
            raise bad(SHIP_TO, f"{n}번째 줄이 너무 깁니다 — 이름 100자 · 주소 300자까지")
        out[name] = addr or None
    return out


def save_ship_to(cur, customer_id: int, rows: dict[str, str | None], user) -> None:
    """적은 그대로 맞춘다 — 빠진 납품처는 출하에 쓰였으면 사용 중지, 아니면 지운다."""
    cur.execute("select id, ship_to_name from customer_ship_to where customer_id = %s", (customer_id,))
    for old in cur.fetchall():
        if old["ship_to_name"] in rows:
            continue
        cur.execute("select 1 from shipment_order where ship_to_id = %s limit 1", (old["id"],))
        if cur.fetchone():
            cur.execute("update customer_ship_to set use_yn = 'N', updated_at = now(), updated_by = %s where id = %s",
                        (user.login_id, old["id"]))
        else:
            cur.execute("delete from customer_ship_to where id = %s", (old["id"],))
    for name, addr in rows.items():
        cur.execute("""insert into customer_ship_to (customer_id, ship_to_name, address, created_by) values (%s, %s, %s, %s)
                       on conflict (customer_id, ship_to_name) do update
                          set address = excluded.address, use_yn = 'Y', updated_at = now(), updated_by = %s
                        where customer_ship_to.address is distinct from excluded.address or customer_ship_to.use_yn <> 'Y'""",
                    (customer_id, name, addr, user.login_id, user.login_id))


def ship_tos_of(customer_ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for r in conn.q("""select id, customer_id, ship_to_name, address, use_yn from customer_ship_to
                        where customer_id = any(%s) order by use_yn desc, ship_to_name""", (customer_ids,)):
        out.setdefault(r["customer_id"], []).append(r)
    return out

@router.get(nav.path_of("BAS-020"), response_class=HTMLResponse)
def customers(request: Request, q: str | None = None, use: str | None = None, edit: str | None = None,
              user: rbac.User = rbac.require_screen("BAS-020")):
    """F-BAS-024 거래처 조회."""
    rows = conn.q(
        """select id, customer_code, customer_name, contact_name, phone, address, note, use_yn,
                  (select count(*) from customer_item_name n where n.customer_id = customer.id) as named_items
             from customer
            where (%(q)s::text is null or customer_code ilike %(q)s or customer_name ilike %(q)s
                   or contact_name ilike %(q)s or phone ilike %(q)s or address ilike %(q)s
                   or exists (select 1 from customer_ship_to t where t.customer_id = customer.id and t.use_yn = 'Y'
                              and (t.ship_to_name ilike %(q)s or t.address ilike %(q)s)))
              and (%(u)s::text is null or use_yn = %(u)s)
            order by customer_code limit 1000""", {"q": like(q), "u": s(use, "사용 여부")})
    tos = ship_tos_of([r["id"] for r in rows])
    for r in rows:
        r["ship_tos"] = tos.get(r["id"], [])
    row = edit_row("customer", edit)
    if row:
        row["ship_to_lines"] = "\n".join(t["ship_to_name"] + (f"={t['address']}" if t["address"] else "")
                                         for t in ship_tos_of([row["id"]]).get(row["id"], []) if t["use_yn"] == "Y")
    return templating.render(request, "bas/customers.html",
                             {"rows": rows, "edit": row,
                              "form": {"q": q or "", "use": use or ""}}, screen_id="BAS-020")


@router.post("/bas/customers")
def customer_create(request: Request, customer_code: str | None = Form(None), customer_name: str | None = Form(None),
                    contact_name: str | None = Form(None), phone: str | None = Form(None),
                    address: str | None = Form(None), note: str | None = Form(None), ship_to: str | None = Form(None),
                    user: rbac.User = rbac.require_fn("F-BAS-021")):
    code = need(customer_code, "거래처 코드")
    name = need(customer_name, "거래처명")
    with conn.tx() as cur:
        cur.execute("select 1 from customer where customer_code = %s", (code,))
        if cur.fetchone():
            raise bad("거래처 코드", code, "이미 있는 거래처 코드입니다")
        cur.execute("""insert into customer (customer_code, customer_name, contact_name, phone, address, note, created_by)
                       values (%s, %s, %s, %s, %s, %s, %s) returning id""",
                    (code, name, s(contact_name, "담당자"), s(phone, "연락처"), s(address, "주소"), s(note, "비고"), user.login_id))
        new_id = cur.fetchone()["id"]
        save_ship_to(cur, new_id, ship_to_in(ship_to), user)
    resp = http.saved(request, "거래처를 등록했습니다", back=nav.path_of("BAS-020"), data={"id": new_id})
    audit.log_change(request, user, "F-BAS-021", f"customer:{code}", "거래처 등록")
    return resp


@router.post("/bas/customers/{id}")
def customer_update(request: Request, id: str, customer_code: str | None = Form(None),
                    customer_name: str | None = Form(None), contact_name: str | None = Form(None),
                    phone: str | None = Form(None), address: str | None = Form(None), note: str | None = Form(None),
                    use_yn: str | None = Form(None), ship_to: str | None = Form(None), ship_to_sent: str | None = Form(None),
                    user: rbac.User = rbac.require_fn("F-BAS-022")):
    cid = pk(id)
    name = need(customer_name, "거래처명")
    use = yn(use_yn)
    with conn.tx() as cur:
        row = exists_or_404(cur, "customer", cid, "id, customer_code")
        if s(customer_code, "거래처 코드") is not None and s(customer_code, "거래처 코드") != row["customer_code"]:
            raise bad("거래처 코드", "거래처 코드는 바꾸지 않습니다", "거래처 코드는 바꿀 수 없습니다")
        cur.execute("""update customer set customer_name = %s, contact_name = %s, phone = %s, address = %s, note = %s,
                              use_yn = %s, updated_at = now(), updated_by = %s where id = %s""",
                    (name, s(contact_name, "담당자"), s(phone, "연락처"), s(address, "주소"), s(note, "비고"), use, user.login_id, cid))
        if ship_to_sent or ship_to is not None:   # 칸이 있는 폼만(빈 칸 = 모두 뺌) — 이 칸을 보내지 않는 폼은 건드리지 않는다
            save_ship_to(cur, cid, ship_to_in(ship_to), user)
    resp = http.saved(request, "거래처를 수정했습니다", back=nav.path_of("BAS-020"), data={"id": cid})
    audit.log_change(request, user, "F-BAS-022", f"customer:{row['customer_code']}", f"거래처 수정 · 사용 {use}")
    return resp


@router.post("/bas/customers/{id}/delete")
def customer_delete(request: Request, id: str, user: rbac.User = rbac.require_fn("F-BAS-023")):
    cid = pk(id)
    with conn.tx() as cur:
        row = exists_or_404(cur, "customer", cid, "id, customer_code")
        done = remove_or_disable(cur, "customer", cid, user)
    msg = "참조가 있어 지우지 않고 사용 중지로 바꿨습니다" if done == "사용 중지" else "거래처를 삭제했습니다"
    resp = http.saved(request, msg, back=nav.path_of("BAS-020"), data={"id": cid, "result": done})
    audit.log_change(request, user, "F-BAS-023", f"customer:{row['customer_code']}", f"거래처 {done}")
    return resp


# ── BAS-030 창고·위치 관리 ──────────────────────────────────────────────
#  한 화면 · 한 API 로 창고와 그 아래 위치를 같이 다룬다 — 폼의 `target` = warehouse(기본) | location.
TARGETS = ("warehouse", "location")


@router.get(nav.path_of("BAS-030"), response_class=HTMLResponse)
def warehouses(request: Request, warehouse: int | None = None, edit: str | None = None, edit_location: str | None = None,
               user: rbac.User = rbac.require_screen("BAS-030")):
    """F-BAS-034 창고·위치 조회 — 창고 목록 · 위치(랙·구역) · 위치별 현재고."""
    whs = conn.q("""select w.id, w.warehouse_code, w.warehouse_name, w.note, w.use_yn,
                           (select count(*) from location l where l.warehouse_id = w.id) as location_count
                      from warehouse w order by w.warehouse_code""")
    locs = conn.q("""select l.id, l.warehouse_id, w.warehouse_code, l.location_code, l.location_name, l.use_yn,
                            coalesce((select sum(qty) from lot_stock s where s.location_id = l.id), 0) as stock_qty
                       from location l join warehouse w on w.id = l.warehouse_id
                      where (%(wh)s::bigint is null or w.id = %(wh)s)
                      order by w.warehouse_code, l.location_code""", {"wh": warehouse})
    return templating.render(request, "bas/warehouses.html",
                             {"warehouses": whs, "selected_wh": warehouse, "locations": locs, "edit": edit_row("warehouse", edit),
                              "edit_location": edit_row("location", edit_location)}, screen_id="BAS-030")


@router.post("/bas/warehouses")
def warehouse_create(request: Request, target: str | None = Form(None), warehouse_code: str | None = Form(None),
                     warehouse_name: str | None = Form(None), note: str | None = Form(None),
                     warehouse_id: str | None = Form(None), location_code: str | None = Form(None),
                     initial_locations: str = Form(""),
                     location_name: str | None = Form(None), user: rbac.User = rbac.require_fn("F-BAS-031")):
    tgt = choice(target or "warehouse", "대상", TARGETS)
    with conn.tx() as cur:
        if tgt == "warehouse":
            code = need(warehouse_code, "창고 코드")
            name = need(warehouse_name, "창고명")
            cur.execute("select 1 from warehouse where warehouse_code = %s", (code,))
            if cur.fetchone():
                raise bad("창고 코드", code, "이미 있는 창고 코드입니다")
            cur.execute("insert into warehouse (warehouse_code, warehouse_name, note, created_by) "
                        "values (%s, %s, %s, %s) returning id", (code, name, s(note, "비고"), user.login_id))
            target_txt, msg = f"warehouse:{code}", "창고를 등록했습니다"
        else:
            wid = ref_id(warehouse_id, "창고")
            code = need(location_code, "위치 코드")
            name = need(location_name, "위치명")
            cur.execute("select warehouse_code, use_yn from warehouse where id = %s", (wid,))
            wh = cur.fetchone()
            if wh is None:
                raise bad("창고", "없는 창고입니다")
            if wh["use_yn"] != "Y":
                raise bad("창고", f"사용 중지 창고에는 위치를 둘 수 없습니다 ({wh['warehouse_code']})")
            cur.execute("select 1 from location where warehouse_id = %s and location_code = %s", (wid, code))
            if cur.fetchone():
                raise bad("위치 코드", code, "그 창고에 이미 있는 위치 코드입니다")
            cur.execute("insert into location (warehouse_id, location_code, location_name, created_by) "
                        "values (%s, %s, %s, %s) returning id", (wid, code, name, user.login_id))
            target_txt, msg = f"location:{wh['warehouse_code']}/{code}", "위치를 등록했습니다"
        new_id = cur.fetchone()["id"]
        if tgt == "warehouse" and initial_locations.strip():
            seen = set()
            for n, line in enumerate(initial_locations.splitlines(), 1):
                if not line.strip():
                    continue
                key, _, label = line.replace("\t", "=", 1).partition("=")
                key, label = key.strip(), label.strip()
                if not key or not label or key in seen:
                    raise bad("위치", f"{n}행의 위치 코드와 이름 또는 중복 여부를 확인하세요.")
                seen.add(key)
                cur.execute("insert into location (warehouse_id,location_code,location_name,created_by) values (%s,%s,%s,%s)",
                            (new_id, key, label, user.login_id))
            msg = f"창고와 위치 {len(seen)}곳을 등록했습니다"
    resp = http.saved(request, msg, back=nav.path_of("BAS-030"), data={"id": new_id, "target": tgt})
    audit.log_change(request, user, "F-BAS-031", target_txt, msg)
    return resp


@router.post("/bas/warehouses/{id}")
def warehouse_update(request: Request, id: str, target: str | None = Form(None),
                     warehouse_code: str | None = Form(None), warehouse_name: str | None = Form(None),
                     note: str | None = Form(None), location_code: str | None = Form(None),
                     location_name: str | None = Form(None), use_yn: str | None = Form(None),
                     user: rbac.User = rbac.require_fn("F-BAS-032")):
    rid = pk(id)
    tgt = choice(target or "warehouse", "대상", TARGETS)
    use = yn(use_yn)
    with conn.tx() as cur:
        if tgt == "warehouse":
            row = exists_or_404(cur, "warehouse", rid, "id, warehouse_code")
            name = need(warehouse_name, "창고명")
            if s(warehouse_code, "창고 코드") is not None and s(warehouse_code, "창고 코드") != row["warehouse_code"]:
                raise bad("창고 코드", "코드는 바꾸지 않습니다", "창고 코드는 바꿀 수 없습니다")
            cur.execute("update warehouse set warehouse_name = %s, note = %s, use_yn = %s, updated_at = now(), "
                        "updated_by = %s where id = %s", (name, s(note, "비고"), use, user.login_id, rid))
            target_txt, msg = f"warehouse:{row['warehouse_code']}", "창고를 수정했습니다"
        else:
            row = exists_or_404(cur, "location", rid, "id, location_code")
            name = need(location_name, "위치명")
            if s(location_code, "위치 코드") is not None and s(location_code, "위치 코드") != row["location_code"]:
                raise bad("위치 코드", "코드는 바꾸지 않습니다", "위치 코드는 바꿀 수 없습니다")
            cur.execute("update location set location_name = %s, use_yn = %s, updated_at = now(), updated_by = %s "
                        "where id = %s", (name, use, user.login_id, rid))
            target_txt, msg = f"location:{row['location_code']}", "위치를 수정했습니다"
    resp = http.saved(request, msg, back=nav.path_of("BAS-030"), data={"id": rid, "target": tgt})
    audit.log_change(request, user, "F-BAS-032", target_txt, f"{msg} · 사용 {use}")
    return resp


def _stock_left(cur, location_ids: list[int]) -> bool:
    cur.execute("select 1 from lot_stock where location_id = any(%s) and qty > 0 limit 1", (location_ids,))
    return cur.fetchone() is not None


@router.post("/bas/warehouses/{id}/delete")
def warehouse_delete(request: Request, id: str, target: str | None = Form(None),
                     user: rbac.User = rbac.require_fn("F-BAS-033")):
    rid = pk(id)
    tgt = choice(target or "warehouse", "대상", TARGETS)
    with conn.tx() as cur:
        if tgt == "warehouse":
            row = exists_or_404(cur, "warehouse", rid, "id, warehouse_code")
            cur.execute("select id from location where warehouse_id = %s", (rid,))
            loc_ids = [r["id"] for r in cur.fetchall()]
            if loc_ids and _stock_left(cur, loc_ids):
                raise bad("창고", row["warehouse_code"], "재고가 남은 위치가 있는 창고는 삭제할 수 없습니다")
            done = remove_or_disable(cur, "warehouse", rid, user)
            if done == "사용 중지":
                cur.execute("update location set use_yn = 'N', updated_at = now(), updated_by = %s "
                            "where warehouse_id = %s", (user.login_id, rid))
            target_txt, what = f"warehouse:{row['warehouse_code']}", "창고"
        else:
            row = exists_or_404(cur, "location", rid, "id, location_code")
            if _stock_left(cur, [rid]):
                raise bad("위치", row["location_code"], "재고가 남은 위치는 삭제할 수 없습니다")
            done = remove_or_disable(cur, "location", rid, user)
            target_txt, what = f"location:{row['location_code']}", "위치"
    msg = "참조가 있어 지우지 않고 사용 중지로 바꿨습니다" if done == "사용 중지" else f"{what}를 삭제했습니다"
    resp = http.saved(request, msg, back=nav.path_of("BAS-030"), data={"id": rid, "target": tgt, "result": done})
    audit.log_change(request, user, "F-BAS-033", target_txt, f"{what} {done}")
    return resp
