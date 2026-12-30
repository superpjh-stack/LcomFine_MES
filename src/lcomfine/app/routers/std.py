"""STD 인쇄 기준 — 제조사양기준서 · 표준관리 · 판관리 · 시안등록 · 표준견본서 · 예외제품관리. 담당 개발1.

- 사양 · 견본서 · 표준의 항목은 양식을 받은 적이 없어 `항목=값` 줄(jsonb)로 사람이 적는 그대로 둔다(항목 이름을 정하지 않는다).
- STD-020 표준 · STD-060 예외제품의 적용 규칙은 미확정 (D-519) — 등록 · 조회만 하고 다른 화면에 적용하지 않는다.
- 시안 이미지는 DB(`artwork.image`)에 두고 목록에서 data URI 로 그린다(계약 밖 이미지 전용 경로를 만들지 않는다).
"""

from __future__ import annotations

import base64
from datetime import date

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse
from psycopg.types.json import Jsonb

from ...db import conn
from .. import fine_mes, nav, rbac, templating
from ..util import audit, http
from ..util.forms import bad, choice, day, integer, kv_lines, kv_text, like, need, pk, ref_id, s, yn
from ..lookups import edit_row, exists_or_404, item_choice, item_ref
from .bas import remove_or_disable

router = APIRouter()

DISABLED_MSG = "참조가 있어 지우지 않고 사용 중지로 바꿨습니다"


def _saved(request, user, fn_id: str, screen_id: str, msg: str, target: str, detail: str = "", data=None):
    resp = http.saved(request, msg, back=nav.path_of(screen_id), data=data)
    audit.log_change(request, user, fn_id, target, detail or msg)
    return resp


# ── STD-010 제조사양기준서 ──────────────────────────────────────────────
#: 사용 중 사양이 없는 제품 — 검색어가 없으면 진행 중인 지시가 있는 제품만(지금 필요한 것)
_SPEC_TODO = """from item i
        left join lateral (select count(*) as n, min(r.due_date) as due from work_order w
                             join production_request r on r.id = w.request_id
                            where w.item_id = i.id and w.status in ('발행', '진행')) o on true
       where i.item_type = '제품' and i.use_yn = 'Y'
         and not exists (select 1 from spec_sheet s where s.item_id = i.id and s.use_yn = 'Y')
         and (%(item)s::bigint is null or i.id = %(item)s)
         and (%(q)s::text is null or i.item_code ilike %(q)s or i.item_name ilike %(q)s)
         and (o.n > 0 or %(item)s::bigint is not null or %(q)s::text is not null)"""
_SPEC_LIST = """from spec_sheet s join item i on i.id = s.item_id
       where (%(item)s::bigint is null or s.item_id = %(item)s)
         and (%(q)s::text is null or s.title ilike %(q)s or i.item_code ilike %(q)s or i.item_name ilike %(q)s
              or s.content::text ilike %(q)s)"""


def _spec_new(item_id: int) -> dict:
    """등록 폼의 처음 값 — 이전 개정이 있으면 그 내용, 없으면 기존 MES 값. 저장 전에는 아무것도 쓰지 않는다."""
    it = conn.q1("select id, item_code, item_name from item where id = %s and item_type = '제품' and use_yn = 'Y'", (item_id,))
    if it is None:
        raise http.not_found()
    last = conn.q1("select revision, title, content from spec_sheet where item_id = %s order by revision desc limit 1", (item_id,))
    if last:
        return {**it, "revision": last["revision"] + 1, "title": last["title"], "content": last["content"], "source": "이전 개정"}
    hint = fine_mes.spec_hint(it["item_code"])
    return {**it, "revision": 1, "title": it["item_name"], "content": hint, "source": "기존 MES" if hint else ""}


@router.get(nav.path_of("STD-010"), response_class=HTMLResponse)
def spec_sheets(request: Request, item: str | None = None, q: str | None = None, use: str | None = None,
                view: str | None = None, edit: str | None = None, user: rbac.User = rbac.require_screen("STD-010")):
    """F-STD-014 — 제품별 사양 목록. 생산지시서를 만들 때 이 사양을 불러온다(사용 중지 사양은 불러오지 않는다).

    `view=todo` 는 사양을 등록할 제품, `view=list` 는 등록된 사양. `edit=<사양 id>` 는 수정, `edit=new:<제품 id>` 는 등록·새 개정."""
    params = {"item": ref_id(item, "제품", required=False), "q": like(q), "u": choice(use, "사용 여부", ("Y", "N"), required=False)}
    view = choice(view, "보기", ("todo", "list"), required=False)
    counts = conn.q1(f"""select (select count(*) {_SPEC_TODO}) as todo,
                                (select count(*) {_SPEC_LIST} and s.use_yn = 'Y') as active,
                                (select count(*) {_SPEC_LIST} and s.use_yn = 'N') as stopped""", params)
    if view is None:                      # 따로 고르지 않았으면 — 찾은 사양이 있으면 사양, 없으면 등록할 제품
        found = counts["active"] + counts["stopped"] if (params["q"] or params["item"]) else 0
        view = "list" if params["u"] or found or not counts["todo"] else "todo"
    rows, todo = [], []
    if view == "list":
        rows = conn.q(f"""select s.id, s.item_id, i.item_code, i.item_name, i.use_yn as item_use, s.revision, s.title, s.content,
                                 s.note, s.use_yn, (select count(*) from work_order w where w.spec_sheet_id = s.id) as order_count
                          {_SPEC_LIST} and (%(u)s::text is null or s.use_yn = %(u)s)
                          order by s.use_yn desc, i.item_code, s.revision desc limit 1000""", params)
    else:
        todo = conn.q(f"""select i.id, i.item_code, i.item_name, i.spec, o.n as order_n, o.due {_SPEC_TODO}
                          order by o.due nulls last, i.item_code limit 500""", params)
    for r in rows:
        r["lines"] = kv_lines(r["content"])
    new = _spec_new(pk(edit[4:])) if edit and edit.startswith("new:") else None
    ed = None if new else edit_row("spec_sheet", edit)
    ed_item = conn.q1("select item_code, item_name from item where id = %s", (ed["item_id"],)) if ed else None
    return templating.render(request, "std/spec_sheets.html",
                             {"rows": rows, "todo": todo, "counts": counts, "view": view, "new": new, "edit": ed, "edit_item": ed_item,
                              "form_content": kv_lines((new or ed or {}).get("content")),
                              "form": {"item": item or "", "q": q or "", "use": use or ""}},
                             screen_id="STD-010")


@router.post("/std/spec-sheets")
def spec_sheet_create(request: Request, item_id: str | None = Form(None), revision: str | None = Form(None),
                      title: str | None = Form(None), content: str | None = Form(None), note: str | None = Form(None),
                      user: rbac.User = rbac.require_fn("F-STD-011")):
    iid = ref_id(item_id, "제품")
    ttl = need(title, "제목")
    body = kv_text(content, "사양 항목")
    rev = integer(revision, "개정 차수", minimum=1)
    with conn.tx() as cur:
        it = item_choice(cur, iid, "제품")
        if rev is None:
            cur.execute("select coalesce(max(revision), 0) + 1 as r from spec_sheet where item_id = %s", (iid,))
            rev = cur.fetchone()["r"]
        cur.execute("select 1 from spec_sheet where item_id = %s and revision = %s", (iid, rev))
        if cur.fetchone():
            raise bad("개정 차수", str(rev), f"그 제품에 이미 있는 개정 차수입니다 ({it['item_code']} · {rev})")
        cur.execute("""insert into spec_sheet (item_id, revision, title, content, note, created_by)
                       values (%s, %s, %s, %s, %s, %s) returning id""",
                    (iid, rev, ttl, Jsonb(body), s(note, "비고"), user.login_id))
        new_id = cur.fetchone()["id"]
    return _saved(request, user, "F-STD-011", "STD-010", "제조사양기준서를 등록했습니다",
                  f"spec_sheet:{it['item_code']}#{rev}", data={"id": new_id, "revision": rev})


@router.post("/std/spec-sheets/{id}")
def spec_sheet_update(request: Request, id: str, title: str | None = Form(None), content: str | None = Form(None),
                      note: str | None = Form(None), use_yn: str | None = Form(None),
                      user: rbac.User = rbac.require_fn("F-STD-012")):
    sid = pk(id)
    ttl = need(title, "제목")
    body = kv_text(content, "사양 항목")
    use = yn(use_yn)
    with conn.tx() as cur:
        row = exists_or_404(cur, "spec_sheet", sid, "id, item_id, revision")
        cur.execute("""update spec_sheet set title = %s, content = %s, note = %s, use_yn = %s, updated_at = now(),
                              updated_by = %s where id = %s""",
                    (ttl, Jsonb(body), s(note, "비고"), use, user.login_id, sid))
        from .. import readiness
        readiness.source_changed(cur, "spec_sheet_id", sid, user)
    return _saved(request, user, "F-STD-012", "STD-010", "제조사양기준서를 수정했습니다",
                  f"spec_sheet:{sid}#{row['revision']}", f"사양 수정 · 사용 {use}", data={"id": sid})


@router.post("/std/spec-sheets/{id}/delete")
def spec_sheet_delete(request: Request, id: str, user: rbac.User = rbac.require_fn("F-STD-013")):
    sid = pk(id)
    with conn.tx() as cur:
        exists_or_404(cur, "spec_sheet", sid, "id")
        done = remove_or_disable(cur, "spec_sheet", sid, user)
    return _saved(request, user, "F-STD-013", "STD-010", DISABLED_MSG if done == "사용 중지" else "사양을 삭제했습니다",
                  f"spec_sheet:{sid}", f"사양 {done}", data={"id": sid, "result": done})


# ── STD-020 표준관리 (적용 규칙 미확정 D-519) ───────────────────────────
@router.get(nav.path_of("STD-020"), response_class=HTMLResponse)
def standards(request: Request, q: str | None = None, use: str | None = None, edit: str | None = None,
              user: rbac.User = rbac.require_screen("STD-020")):
    """F-STD-024 — 표준 조건 목록. `edit=<id>` 수정 · `edit=new` 등록 · `edit=copy:<id>` 조건을 복사해 등록."""
    search = """from standard where (%(q)s::text is null or standard_code ilike %(q)s or standard_name ilike %(q)s
                                     or content::text ilike %(q)s or note ilike %(q)s)"""
    params = {"q": like(q), "u": choice(use, "사용 여부", ("Y", "N"), required=False)}
    rows = conn.q(f"""select id, standard_code, standard_name, content, note, use_yn, coalesce(updated_at, created_at) as changed_at,
                             coalesce(updated_by, created_by) as changed_by
                      {search} and (%(u)s::text is null or use_yn = %(u)s)
                      order by use_yn desc, standard_code limit 1000""", params)
    for r in rows:
        r["lines"] = kv_lines(r["content"])
    counts = conn.q1(f"""select count(*) as total, count(*) filter (where use_yn = 'Y') as active,
                                count(*) filter (where use_yn = 'N') as stopped {search}""", params)
    keys = [r["k"] for r in conn.q("select distinct jsonb_object_keys(content) as k from standard order by k limit 200")]
    source = edit_row("standard", edit[5:]) if edit and edit.startswith("copy:") else None
    if edit == "copy:":
        raise http.not_found()
    ed = None if source or edit == "new" else edit_row("standard", edit)
    adding = bool(source) or edit == "new" or (ed is None and not conn.q1("select 1 from standard limit 1"))
    return templating.render(request, "std/standards.html",
                             {"rows": rows, "counts": counts, "keys": keys, "edit": ed, "adding": adding, "source": source,
                              "edit_content": kv_lines((ed or source or {}).get("content")),
                              "form": {"q": q or "", "use": use or ""}}, screen_id="STD-020")


@router.post("/std/standards")
def standard_create(request: Request, standard_code: str | None = Form(None), standard_name: str | None = Form(None),
                    content: str | None = Form(None), note: str | None = Form(None),
                    user: rbac.User = rbac.require_fn("F-STD-021")):
    code = need(standard_code, "표준 코드")
    name = need(standard_name, "표준명")
    body = kv_text(content, "조건 항목")
    with conn.tx() as cur:
        cur.execute("select 1 from standard where standard_code = %s", (code,))
        if cur.fetchone():
            raise bad("표준 코드", code, "이미 있는 표준 코드입니다")
        cur.execute("""insert into standard (standard_code, standard_name, content, note, created_by)
                       values (%s, %s, %s, %s, %s) returning id""", (code, name, Jsonb(body), s(note, "비고"), user.login_id))
        new_id = cur.fetchone()["id"]
    return _saved(request, user, "F-STD-021", "STD-020", "표준을 등록했습니다", f"standard:{code}", data={"id": new_id})


@router.post("/std/standards/{id}")
def standard_update(request: Request, id: str, standard_code: str | None = Form(None),
                    standard_name: str | None = Form(None), content: str | None = Form(None),
                    note: str | None = Form(None), use_yn: str | None = Form(None),
                    user: rbac.User = rbac.require_fn("F-STD-022")):
    sid = pk(id)
    name = need(standard_name, "표준명")
    body = kv_text(content, "조건 항목")
    use = yn(use_yn)
    with conn.tx() as cur:
        row = exists_or_404(cur, "standard", sid, "id, standard_code")
        if s(standard_code, "표준 코드") is not None and s(standard_code, "표준 코드") != row["standard_code"]:
            raise bad("표준 코드", "코드는 바꾸지 않습니다", "표준 코드는 바꿀 수 없습니다")
        cur.execute("""update standard set standard_name = %s, content = %s, note = %s, use_yn = %s, updated_at = now(),
                              updated_by = %s where id = %s""", (name, Jsonb(body), s(note, "비고"), use, user.login_id, sid))
    return _saved(request, user, "F-STD-022", "STD-020", "표준을 수정했습니다", f"standard:{row['standard_code']}",
                  f"표준 수정 · 사용 {use}", data={"id": sid})


@router.post("/std/standards/{id}/delete")
def standard_delete(request: Request, id: str, user: rbac.User = rbac.require_fn("F-STD-023")):
    sid = pk(id)
    with conn.tx() as cur:
        row = exists_or_404(cur, "standard", sid, "id, standard_code")
        done = remove_or_disable(cur, "standard", sid, user)
    return _saved(request, user, "F-STD-023", "STD-020", DISABLED_MSG if done == "사용 중지" else "표준을 삭제했습니다",
                  f"standard:{row['standard_code']}", f"표준 {done}", data={"id": sid, "result": done})


# ── STD-030 판관리 (판 + 사용 이력) ─────────────────────────────────────
def _usage(cur, plate_id: int, used_on, work_order_no: str | None, usage_note: str | None, user,
           handed_to: str | None = None) -> str | None:
    """사용 이력(= 현장 전달) 한 행 — 사용일이 있을 때만. 지시번호는 사용자가 입력한 값이라 없으면 422.
    받은 사람을 적으면 그 판은 회수할 때까지 「현장에 나감」이다(D-536)."""
    if used_on is None:
        if s(work_order_no, "지시번호") or s(usage_note, "사용 비고") or s(handed_to, "받은 사람"):
            raise bad("사용일", "필수 항목입니다", "사용 이력을 남기려면 사용일을 입력해 주세요")
        return None
    wo_id = None
    if s(work_order_no, "지시번호"):
        cur.execute("select id from work_order where work_order_no = %s", (s(work_order_no, "지시번호"),))
        hit = cur.fetchone()
        if hit is None:
            raise bad("지시번호", s(work_order_no, "지시번호"), "없는 지시번호입니다")
        wo_id = hit["id"]
    cur.execute("""insert into plate_usage (plate_id, work_order_id, used_on, note, handed_to, created_by)
                   values (%s, %s, %s, %s, %s, %s)""",
                (plate_id, wo_id, used_on, s(usage_note, "사용 비고"), s(handed_to, "받은 사람"), user.login_id))
    return f" · 사용 이력 {used_on}" + (f" · 전달 {s(handed_to, '받은 사람')}" if s(handed_to, "받은 사람") else "")


def _return(cur, plate_id: int, usage_id: str, returned_on: str | None, return_note: str | None, user) -> str:
    """현장에 나간 판의 회수 — 그 판의 아직 회수 안 된 사용 이력 한 행에 회수일을 적는다(D-536)."""
    uid = ref_id(usage_id, "회수할 사용 이력")
    back = day(returned_on, "회수일")
    cur.execute("select id, used_on, returned_on from plate_usage where id = %s and plate_id = %s for update", (uid, plate_id))
    row = cur.fetchone()
    if row is None:
        raise http.not_found()
    if row["returned_on"] is not None:
        raise bad("회수일", str(row["returned_on"]), "이미 회수한 기록입니다")
    if back < row["used_on"]:
        raise bad("회수일", str(back), f"회수일은 전달일({row['used_on']}) 이후여야 합니다")
    cur.execute("""update plate_usage set returned_on = %s, returned_by = %s, return_note = %s, updated_at = now(), updated_by = %s
                    where id = %s""", (back, user.login_id, s(return_note, "회수 비고"), user.login_id, uid))
    return f" · 회수 {back}"


#: 사용 중인 판이 없는 제품 — 검색어가 없으면 진행 중인 지시가 있는 제품만
_PLATE_TODO = """from item i
        left join lateral (select count(*) as n, min(r.due_date) as due from work_order w
                             join production_request r on r.id = w.request_id
                            where w.item_id = i.id and w.status in ('발행', '진행')) o on true
       where i.item_type = '제품' and i.use_yn = 'Y'
         and not exists (select 1 from plate p where p.item_id = i.id and p.use_yn = 'Y')
         and (%(item)s::bigint is null or i.id = %(item)s)
         and (%(q)s::text is null or i.item_code ilike %(q)s or i.item_name ilike %(q)s)
         and (o.n > 0 or %(item)s::bigint is not null or %(q)s::text is not null)"""
_PLATE_LIST = """from plate p left join item i on i.id = p.item_id
       where (%(item)s::bigint is null or p.item_id = %(item)s)
         and (%(q)s::text is null or p.plate_code ilike %(q)s or p.plate_name ilike %(q)s or p.storage ilike %(q)s
              or i.item_code ilike %(q)s or i.item_name ilike %(q)s)"""


@router.get(nav.path_of("STD-030"), response_class=HTMLResponse)
def plates(request: Request, q: str | None = None, use: str | None = None, edit: str | None = None,
           plate: str | None = None, item: str | None = None, view: str | None = None, missing: str | None = None,
           user: rbac.User = rbac.require_screen("STD-030")):
    """F-STD-034 — 판 목록 · 판 등록·사용 이력. `view=todo` 판을 등록할 제품 · `view=list` 보유 판.

    `edit=<id>` 수정 · `edit=new` · `edit=new:<제품 id>` 등록 · `edit=use:<판 id>` 사용 기록."""
    params = {"q": like(q), "u": choice(use, "사용 여부", ("Y", "N"), required=False), "item": ref_id(item, "제품", required=False),
              "m": choice(missing, "빠진 정보", ("storage", "out"), required=False)}
    view = choice(view, "보기", ("todo", "list"), required=False)
    pid = pk(plate) if plate else None
    counts = conn.q1(f"""select (select count(*) {_PLATE_TODO}) as todo,
                                (select count(*) {_PLATE_LIST} and p.use_yn = 'Y') as active,
                                (select count(*) {_PLATE_LIST} and p.use_yn = 'N') as stopped,
                                (select count(*) {_PLATE_LIST} and p.use_yn = 'Y' and coalesce(trim(p.storage), '') = '') as no_storage,
                                (select count(*) {_PLATE_LIST} and exists (select 1 from plate_usage u where u.plate_id = p.id
                                     and u.handed_to is not null and u.returned_on is null)) as out""",
                     params)
    if view is None:                      # 따로 고르지 않았으면 — 찾은 판이 있으면 판, 없으면 등록할 제품
        found = counts["active"] + counts["stopped"] if (params["q"] or params["item"]) else 0
        view = "list" if pid or params["u"] or params["m"] or found or not counts["todo"] else "todo"
    rows, todo = [], []
    if view == "list":
        rows = conn.q(f"""select p.id, p.plate_code, p.plate_name, p.item_id, i.item_code, i.item_name, p.made_on, p.storage, p.note,
                                 p.use_yn, (select count(*) from plate_usage u where u.plate_id = p.id) as usage_count,
                                 (select max(used_on) from plate_usage u where u.plate_id = p.id) as last_used_on,
                                 (select count(*) from plate_usage u where u.plate_id = p.id and u.handed_to is not null
                                     and u.returned_on is null) as out_count
                          {_PLATE_LIST} and (%(u)s::text is null or p.use_yn = %(u)s)
                            and (%(m)s::text is null or (%(m)s = 'storage' and p.use_yn = 'Y' and coalesce(trim(p.storage), '') = '')
                                 or (%(m)s = 'out' and exists (select 1 from plate_usage u where u.plate_id = p.id
                                     and u.handed_to is not null and u.returned_on is null)))
                          order by p.use_yn desc, p.plate_code limit 1000""", params)
    else:
        todo = conn.q(f"""select i.id, i.item_code, i.item_name, i.spec, o.n as order_n, o.due {_PLATE_TODO}
                          order by o.due nulls last, i.item_code limit 500""", params)
    new, ed, using = None, None, None
    if edit == "new":
        new = {"item_code": "", "item_name": ""}
    elif edit and edit.startswith("new:"):
        new = conn.q1("select item_code, item_name from item where id = %s and item_type = '제품' and use_yn = 'Y'", (pk(edit[4:]),))
        if new is None:
            raise http.not_found()
    elif edit:
        is_use = edit.startswith("use:")
        row = edit_row("plate", str(pk(edit[4:])) if is_use else edit)
        it = conn.q1("select item_code, item_name from item where id = %s", (row["item_id"],)) if row["item_id"] else None
        row = {**row, "item_code": it["item_code"] if it else "", "item_name": it["item_name"] if it else ""}
        ed, using = (None, row) if is_use else (row, None)
    context_no = request.query_params.get("wo", "").strip()
    if context_no and not (params["item"] and conn.q1(
            "select 1 from work_order where work_order_no = %s and item_id = %s and status in ('발행', '진행')",
            (context_no, params["item"]))):
        context_no = ""
    if using:
        pid = using["id"]
        if using["item_id"] != params["item"]:
            context_no = ""
    usage = conn.q(
        """select u.id, u.plate_id, p.plate_code, p.plate_name, u.used_on, w.work_order_no, u.note, u.created_by,
                  u.handed_to, u.returned_on, u.returned_by, u.return_note
             from plate_usage u join plate p on p.id = u.plate_id left join work_order w on w.id = u.work_order_id
            where (%(p)s::bigint is null or u.plate_id = %(p)s)
            order by u.used_on desc, u.id desc limit 200""", {"p": pid})
    form_open = new is not None or ed is not None
    items = conn.q("""select distinct i.item_code, i.item_name from work_order w join item i on i.id = w.item_id
                       where w.status in ('발행', '진행') and i.use_yn = 'Y' order by i.item_code""") if form_open else []
    orders = conn.q("""select work_order_no, equipment_code from work_order where status in ('발행', '진행')
                        and (%(i)s::bigint is null or item_id = %(i)s) order by work_order_no desc limit 500""",
                    {"i": using["item_id"]}) if using else []
    storages = [r["storage"] for r in conn.q("select distinct storage from plate where coalesce(trim(storage), '') <> '' order by 1")]
    return templating.render(request, "std/plates.html",
                             {"rows": rows, "todo": todo, "usage": usage, "counts": counts, "view": view, "new": new, "edit": ed,
                              "using": using, "plate_id": pid, "context_no": context_no,
                              "plate_row": conn.q1("select plate_code, plate_name from plate where id = %s", (pid,)) if pid else None,
                              "items": items, "orders": orders, "storages": storages, "today": date.today().isoformat(),
                              "form": {"q": q or "", "use": use or "", "item": item or "", "missing": missing or ""}},
                             screen_id="STD-030")


@router.post("/std/plates")
def plate_create(request: Request, plate_code: str | None = Form(None), plate_name: str | None = Form(None),
                 item_id: str | None = Form(None), item_code: str | None = Form(None), made_on: str | None = Form(None), storage: str | None = Form(None),
                 note: str | None = Form(None), used_on: str | None = Form(None),
                 work_order_no: str | None = Form(None), usage_note: str | None = Form(None), handed_to: str | None = Form(None),
                 user: rbac.User = rbac.require_fn("F-STD-031")):
    code = need(plate_code, "판 코드")
    name = need(plate_name, "판 이름")
    made = day(made_on, "제작일", required=False)
    used = day(used_on, "사용일", required=False)
    with conn.tx() as cur:
        iid = item_ref(cur, item_id, item_code)
        item_choice(cur, iid, "제품")
        cur.execute("select 1 from plate where plate_code = %s", (code,))
        if cur.fetchone():
            raise bad("판 코드", code, "이미 있는 판 코드입니다")
        cur.execute("""insert into plate (plate_code, plate_name, item_id, made_on, storage, note, created_by)
                       values (%s, %s, %s, %s, %s, %s, %s) returning id""",
                    (code, name, iid, made, s(storage, "보관 위치"), s(note, "비고"), user.login_id))
        new_id = cur.fetchone()["id"]
        extra = _usage(cur, new_id, used, work_order_no, usage_note, user, handed_to) or ""
    return _saved(request, user, "F-STD-031", "STD-030", "판을 등록했습니다", f"plate:{code}", "판 등록" + extra,
                  data={"id": new_id})


@router.post("/std/plates/{id}")
def plate_update(request: Request, id: str, plate_code: str | None = Form(None), plate_name: str | None = Form(None),
                 item_id: str | None = Form(None), item_code: str | None = Form(None), made_on: str | None = Form(None), storage: str | None = Form(None),
                 note: str | None = Form(None), use_yn: str | None = Form(None), used_on: str | None = Form(None),
                 work_order_no: str | None = Form(None), usage_note: str | None = Form(None), handed_to: str | None = Form(None),
                 return_usage_id: str | None = Form(None), returned_on: str | None = Form(None), return_note: str | None = Form(None),
                 user: rbac.User = rbac.require_fn("F-STD-032")):
    pid = pk(id)
    if return_usage_id is not None:       # 회수만 — 판 정보는 건드리지 않는다
        with conn.tx() as cur:
            row = exists_or_404(cur, "plate", pid, "id, plate_code")
            extra = _return(cur, pid, return_usage_id, returned_on, return_note, user)
        return _saved(request, user, "F-STD-032", "STD-030", "판 회수를 기록했습니다", f"plate:{row['plate_code']}",
                      "판 회수" + extra, data={"id": pid})
    name = need(plate_name, "판 이름")
    made = day(made_on, "제작일", required=False)
    used = day(used_on, "사용일", required=False)
    use = yn(use_yn)
    with conn.tx() as cur:
        row = exists_or_404(cur, "plate", pid, "id, plate_code, item_id")
        if s(plate_code, "판 코드") is not None and s(plate_code, "판 코드") != row["plate_code"]:
            raise bad("판 코드", "코드는 바꾸지 않습니다", "판 코드는 바꿀 수 없습니다")
        iid = item_ref(cur, item_id, item_code)
        item_choice(cur, iid, "제품", allow_inactive_id=row["item_id"])
        cur.execute("""update plate set plate_name = %s, item_id = %s, made_on = %s, storage = %s, note = %s, use_yn = %s,
                              updated_at = now(), updated_by = %s where id = %s""",
                    (name, iid, made, s(storage, "보관 위치"), s(note, "비고"), use, user.login_id, pid))
        extra = _usage(cur, pid, used, work_order_no, usage_note, user, handed_to) or ""
    return _saved(request, user, "F-STD-032", "STD-030", "사용 이력을 남겼습니다" if extra else "판을 수정했습니다", f"plate:{row['plate_code']}",
                  f"판 수정 · 사용 {use}{extra}", data={"id": pid})


@router.post("/std/plates/{id}/delete")
def plate_delete(request: Request, id: str, user: rbac.User = rbac.require_fn("F-STD-033")):
    pid = pk(id)
    with conn.tx() as cur:
        row = exists_or_404(cur, "plate", pid, "id, plate_code")
        done = remove_or_disable(cur, "plate", pid, user)
    return _saved(request, user, "F-STD-033", "STD-030", DISABLED_MSG if done == "사용 중지" else "판을 삭제했습니다",
                  f"plate:{row['plate_code']}", f"판 {done}", data={"id": pid, "result": done})


# ── STD-040 시안등록 ────────────────────────────────────────────────────
#: 받는 이미지 형식 — 파일 머리 바이트로 확인한다(형식 이름만 믿지 않는다). 크기 상한은 가설 D-602
IMAGE_MAGIC: dict[str, tuple[bytes, ...]] = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/webp": (b"RIFF",),
}
IMAGE_MAX_BYTES = 5 * 1024 * 1024


async def _image(file: UploadFile | None, *, required: bool) -> tuple[str, str, bytes] | None:
    if file is None or not (file.filename or "").strip():
        if required:
            raise bad("시안 이미지", "필수 항목입니다", "필수 항목을 입력해 주세요 — 시안 이미지")
        return None
    data = await file.read()
    if not data:
        raise bad("시안 이미지", "빈 파일입니다", "이미지 형식 오류 — 빈 파일입니다")
    if len(data) > IMAGE_MAX_BYTES:
        raise bad("시안 이미지", f"{IMAGE_MAX_BYTES // (1024 * 1024)}MB 이하만 올릴 수 있습니다 (D-602)")
    ctype = (file.content_type or "").lower()
    heads = IMAGE_MAGIC.get(ctype)
    if heads is None or not any(data.startswith(h) for h in heads) or (ctype == "image/webp" and data[8:12] != b"WEBP"):
        raise bad("시안 이미지", f"PNG · JPEG · GIF · WEBP 이미지가 아닙니다 ({ctype or '형식 없음'})", "이미지 형식 오류")
    return file.filename.strip(), ctype, data


def data_uri(content_type: str, image: bytes | memoryview | None) -> str | None:
    if image is None:
        return None
    return f"data:{content_type};base64,{base64.b64encode(bytes(image)).decode('ascii')}"


#: 한 쪽에 그리는 시안 수 — 이미지를 data URI 로 싣기 때문에 적게 나눈다
ART_PAGE = 12
#: 사용 중인 시안이 없는 제품 — 검색어가 없으면 취소되지 않은 의뢰가 있는 제품만(내 할 일 「시안 미등록 의뢰」와 같은 기준)
_ART_TODO = """from item i
        left join lateral (select count(*) as n, min(r.due_date) as due from production_request r
                            where r.item_id = i.id and r.status <> '취소') o on true
       where i.item_type = '제품' and i.use_yn = 'Y'
         and not exists (select 1 from artwork a where a.item_id = i.id and a.use_yn = 'Y')
         and (%(item)s::bigint is null or i.id = %(item)s)
         and (%(q)s::text is null or i.item_code ilike %(q)s or i.item_name ilike %(q)s)
         and (o.n > 0 or %(item)s::bigint is not null or %(q)s::text is not null)"""
_ART_LIST = """from artwork a join item i on i.id = a.item_id
       where (%(item)s::bigint is null or a.item_id = %(item)s)
         and (%(q)s::text is null or a.title ilike %(q)s or a.note ilike %(q)s or a.file_name ilike %(q)s
              or i.item_code ilike %(q)s or i.item_name ilike %(q)s)"""
_ART_COLS = """a.id, a.item_id, i.item_code, i.item_name, i.use_yn as item_use, a.title, a.version, a.file_name, a.content_type, a.image,
       a.note, a.use_yn, a.updated_at, a.created_at,
       (select count(*) from work_order w where w.artwork_id = a.id and w.status <> '취소') as linked_orders,
       (select x.id from artwork x where x.item_id = a.item_id and x.version < a.version order by x.version desc limit 1) as prev_id"""


def _with_src(rows: list[dict]) -> list[dict]:
    for r in rows:
        r["src"] = data_uri(r["content_type"], r.pop("image"))
    return rows


def _compare(values: list[str]) -> list[dict]:
    """나란히 볼 시안 둘 — 같은 제품의 서로 다른 시안, 낮은 차수가 먼저."""
    if not values:
        return []
    if len(values) > 2:
        raise bad("시안 비교", "두 시안만 선택해 주세요")
    ids = list({pk(v) for v in values})
    if len(ids) != 2:
        raise bad("시안 비교", "서로 다른 두 시안을 선택해 주세요")
    picked = conn.q(f"select {_ART_COLS} from artwork a join item i on i.id = a.item_id where a.id = any(%s) order by a.version", (ids,))
    if len(picked) != 2:
        raise bad("시안 비교", "없는 시안입니다")
    if picked[0]["item_id"] != picked[1]["item_id"]:
        raise bad("시안 비교", "같은 제품의 시안 두 개를 선택해 주세요")
    return _with_src(picked)


@router.get(nav.path_of("STD-040"), response_class=HTMLResponse)
def artworks(request: Request, item: str | None = None, use: str | None = None, edit: str | None = None,
             q: str | None = None, view: str | None = None, page: str | None = None,
             user: rbac.User = rbac.require_screen("STD-040")):
    """F-STD-043 — 제품별 시안 목록. 시안 이미지를 제품에 연결해 작업지시와 함께 볼 수 있게 한다.

    `view=todo` 시안을 등록할 제품 · `view=list` 시안 카드. `edit=<id>` 수정 · `edit=new:<제품 id>` 등록·새 차수."""
    params = {"q": like(q), "u": choice(use, "사용 여부", ("Y", "N"), required=False), "item": ref_id(item, "제품", required=False)}
    view = choice(view, "보기", ("todo", "list"), required=False)
    picked = _compare(request.query_params.getlist("compare"))
    counts = conn.q1(f"""select (select count(*) {_ART_TODO}) as todo,
                                (select count(*) {_ART_LIST} and a.use_yn = 'Y') as active,
                                (select count(*) {_ART_LIST} and a.use_yn = 'N') as stopped""", params)
    if view is None:                      # 따로 고르지 않았으면 — 찾은 시안이 있으면 시안, 없으면 등록할 제품
        found = counts["active"] + counts["stopped"] if (params["q"] or params["item"]) else 0
        view = "list" if picked or params["u"] or found or not counts["todo"] else "todo"
    rows, todo = [], []
    total = counts["active"] if params["u"] == "Y" else counts["stopped"] if params["u"] == "N" else counts["active"] + counts["stopped"]
    pages = max(1, -(-total // ART_PAGE))
    page_no = min(integer(page, "쪽", minimum=1) or 1, pages)
    if view == "list":
        rows = _with_src(conn.q(f"""select {_ART_COLS} {_ART_LIST} and (%(u)s::text is null or a.use_yn = %(u)s)
                                    order by a.use_yn desc, coalesce(a.updated_at, a.created_at) desc, a.id desc
                                    limit {ART_PAGE} offset %(off)s""", {**params, "off": (page_no - 1) * ART_PAGE}))
    else:
        todo = conn.q(f"""select i.id, i.item_code, i.item_name, i.spec, o.n as request_n, o.due {_ART_TODO}
                          order by o.due nulls last, i.item_code limit 500""", params)
    new, ed = None, None
    if edit and edit.startswith("new:"):
        new = conn.q1("""select i.id, i.item_code, i.item_name, (select coalesce(max(version), 0) + 1 from artwork a where a.item_id = i.id) as version
                           from item i where i.id = %s and i.item_type = '제품' and i.use_yn = 'Y'""", (pk(edit[4:]),))
        if new is None:
            raise http.not_found()
    elif edit and (ed := edit_row("artwork", edit)):
        ed["src"] = data_uri(ed["content_type"], ed.pop("image"))
        ed.update(conn.q1("select item_code, item_name from item where id = %s", (ed["item_id"],)))
    versions = conn.q("select id, version, title from artwork where item_id = %s order by version desc",
                      (picked[0]["item_id"],)) if picked else []
    return templating.render(request, "std/artworks.html",
                             {"rows": rows, "todo": todo, "counts": counts, "view": view, "new": new, "edit": ed, "total": total,
                              "page_no": page_no, "pages": pages, "comparison": picked, "versions": versions,
                              "max_bytes": IMAGE_MAX_BYTES,
                              "form": {"item": item or "", "q": q or "", "use": use or ""}}, screen_id="STD-040")


@router.post("/std/artworks")
async def artwork_create(request: Request, item_id: str | None = Form(None), title: str | None = Form(None),
                         note: str | None = Form(None), image: UploadFile | None = File(None),
                         user: rbac.User = rbac.require_fn("F-STD-041")):
    iid = ref_id(item_id, "제품")
    ttl = need(title, "시안 이름")
    file_name, ctype, data = await _image(image, required=True)
    with conn.tx() as cur:
        it = item_choice(cur, iid, "제품")
        cur.execute("select coalesce(max(version), 0) + 1 as v from artwork where item_id = %s", (iid,))
        ver = cur.fetchone()["v"]
        cur.execute("""insert into artwork (item_id, title, version, file_name, content_type, image, note, created_by)
                       values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                    (iid, ttl, ver, file_name, ctype, data, s(note, "비고"), user.login_id))
        new_id = cur.fetchone()["id"]
    return _saved(request, user, "F-STD-041", "STD-040", "시안을 등록했습니다", f"artwork:{it['item_code']}#{ver}",
                  data={"id": new_id, "version": ver})


@router.post("/std/artworks/{id}")
async def artwork_update(request: Request, id: str, title: str | None = Form(None), note: str | None = Form(None),
                         use_yn: str | None = Form(None), image: UploadFile | None = File(None),
                         user: rbac.User = rbac.require_fn("F-STD-042")):
    aid = pk(id)
    ttl = need(title, "시안 이름")
    use = yn(use_yn)
    new_image = await _image(image, required=False)
    with conn.tx() as cur:
        row = exists_or_404(cur, "artwork", aid, "id, item_id, version")
        cur.execute("update artwork set title = %s, note = %s, use_yn = %s, updated_at = now(), updated_by = %s "
                    "where id = %s", (ttl, s(note, "비고"), use, user.login_id, aid))
        if new_image:
            cur.execute("update artwork set file_name = %s, content_type = %s, image = %s where id = %s",
                        (*new_image, aid))
        from .. import readiness
        readiness.source_changed(cur, "artwork_id", aid, user)
    return _saved(request, user, "F-STD-042", "STD-040", "시안을 수정했습니다", f"artwork:{aid}#{row['version']}",
                  f"시안 수정 · 사용 {use}" + (" · 이미지 교체" if new_image else ""), data={"id": aid})


# ── STD-050 표준견본서 ──────────────────────────────────────────────────
#: 사용 중인 견본서가 없는 제품 — 검색어가 없으면 취소되지 않은 의뢰가 있는 제품만
_SAMPLE_TODO = """from item i
        left join lateral (select count(*) as n, min(r.due_date) as due from production_request r
                            where r.item_id = i.id and r.status <> '취소') o on true
       where i.item_type = '제품' and i.use_yn = 'Y'
         and not exists (select 1 from sample_sheet s where s.item_id = i.id and s.use_yn = 'Y')
         and (%(item)s::bigint is null or i.id = %(item)s)
         and (%(q)s::text is null or i.item_code ilike %(q)s or i.item_name ilike %(q)s)
         and (o.n > 0 or %(item)s::bigint is not null or %(q)s::text is not null)"""
_SAMPLE_LIST = """from sample_sheet s join item i on i.id = s.item_id
       where (%(item)s::bigint is null or s.item_id = %(item)s)
         and (%(q)s::text is null or s.title ilike %(q)s or s.note ilike %(q)s or s.content::text ilike %(q)s
              or i.item_code ilike %(q)s or i.item_name ilike %(q)s)"""


def _sample_new(user: rbac.User, item_id: int) -> dict:
    """작성 폼의 처음 값 — 그 제품의 지난 견본서, 없으면 제조사양(볼 수 있는 부서만), 없으면 기존 MES 의 규격 · 도.

    견본서는 밖으로 나갈 수 있는 종이라 기존 MES 의 기계 · 칼번호 · 작업 메모는 채우지 않는다."""
    it = conn.q1("select id, item_code, item_name from item where id = %s and item_type = '제품' and use_yn = 'Y'", (item_id,))
    if it is None:
        raise http.not_found()
    last = conn.q1("select title, content from sample_sheet where item_id = %s order by id desc limit 1", (item_id,))
    if last:
        return {**it, **last, "source": "지난 견본서"}
    spec = conn.q1("select content from spec_sheet where item_id = %s and use_yn = 'Y' order by revision desc limit 1",
                   (item_id,)) if rbac.can(user, "STD-010") else None
    if spec and spec["content"]:
        return {**it, "title": it["item_name"], "content": spec["content"], "source": "제조사양기준서"}
    hint = {k: v for k, v in fine_mes.spec_hint(it["item_code"]).items() if k.startswith("규격") or k == "도" or k.endswith(" 도")}
    return {**it, "title": it["item_name"], "content": hint, "source": "기존 MES" if hint else ""}


@router.get(nav.path_of("STD-050"), response_class=HTMLResponse)
def sample_sheets(request: Request, item: str | None = None, use: str | None = None, edit: str | None = None,
                  q: str | None = None, view: str | None = None, user: rbac.User = rbac.require_screen("STD-050")):
    """F-STD-053 — 제품별 견본서 목록. `view=todo` 견본서를 작성할 제품 · `view=list` 견본서.

    `edit=<id>` 수정 · `edit=new:<제품 id>` 작성(지난 견본서가 있으면 그 내용으로)."""
    params = {"q": like(q), "u": choice(use, "사용 여부", ("Y", "N"), required=False), "item": ref_id(item, "제품", required=False)}
    view = choice(view, "보기", ("todo", "list"), required=False)
    counts = conn.q1(f"""select (select count(*) {_SAMPLE_TODO}) as todo,
                                (select count(*) {_SAMPLE_LIST} and s.use_yn = 'Y') as active,
                                (select count(*) {_SAMPLE_LIST} and s.use_yn = 'N') as stopped""", params)
    if view is None:                      # 작성하는 부서는 작성할 제품부터, 보기만 하는 부서는 견본서부터
        found = counts["active"] + counts["stopped"] if (params["q"] or params["item"]) else 0
        writer = rbac.can_do(user, "F-STD-051")
        view = "list" if params["u"] or found or not counts["todo"] or not writer else "todo"
    rows, todo = [], []
    if view == "list":
        rows = conn.q(f"""select s.id, s.item_id, i.item_code, i.item_name, i.use_yn as item_use, s.title, s.content, s.issued_on,
                                 s.note, s.use_yn
                          {_SAMPLE_LIST} and (%(u)s::text is null or s.use_yn = %(u)s)
                          order by s.use_yn desc, s.issued_on desc nulls last, s.id desc limit 1000""", params)
        for r in rows:
            r["lines"] = kv_lines(r["content"])
    else:
        todo = conn.q(f"""select i.id, i.item_code, i.item_name, i.spec, o.n as request_n, o.due {_SAMPLE_TODO}
                          order by o.due nulls last, i.item_code limit 500""", params)
    new = _sample_new(user, pk(edit[4:])) if edit and edit.startswith("new:") else None
    ed = None if new else edit_row("sample_sheet", edit)
    if ed:
        ed.update(conn.q1("select item_code, item_name from item where id = %s", (ed["item_id"],)))
    keys = [r["k"] for r in conn.q("select distinct jsonb_object_keys(content) as k from sample_sheet order by k limit 200")] if new or ed else []
    return templating.render(request, "std/sample_sheets.html",
                             {"rows": rows, "todo": todo, "counts": counts, "view": view, "new": new, "edit": ed, "keys": keys,
                              "form_content": kv_lines((new or ed or {}).get("content")), "today": date.today().isoformat(),
                              "form": {"item": item or "", "q": q or "", "use": use or ""}},
                             screen_id="STD-050")


@router.post("/std/sample-sheets")
def sample_sheet_create(request: Request, item_id: str | None = Form(None), title: str | None = Form(None),
                        content: str | None = Form(None), issued_on: str | None = Form(None),
                        note: str | None = Form(None), user: rbac.User = rbac.require_fn("F-STD-051")):
    iid = ref_id(item_id, "제품")
    ttl = need(title, "제목")
    body = kv_text(content, "견본서 항목")
    issued = day(issued_on, "작성일", required=False)
    with conn.tx() as cur:
        it = item_choice(cur, iid, "제품")
        cur.execute("""insert into sample_sheet (item_id, title, content, issued_on, note, created_by)
                       values (%s, %s, %s, %s, %s, %s) returning id""",
                    (iid, ttl, Jsonb(body), issued, s(note, "비고"), user.login_id))
        new_id = cur.fetchone()["id"]
    # 작성하면 그 제품의 견본서로 — 바로 출력할 수 있게
    resp = http.saved(request, "표준견본서를 등록했습니다 — 「출력」을 눌러 인쇄하세요",
                      back=f"{nav.path_of('STD-050')}?view=list&item={iid}", data={"id": new_id})
    audit.log_change(request, user, "F-STD-051", f"sample_sheet:{it['item_code']}#{new_id}", "표준견본서를 등록했습니다")
    return resp


@router.post("/std/sample-sheets/{id}")
def sample_sheet_update(request: Request, id: str, title: str | None = Form(None), content: str | None = Form(None),
                        issued_on: str | None = Form(None), note: str | None = Form(None),
                        use_yn: str | None = Form(None), user: rbac.User = rbac.require_fn("F-STD-052")):
    sid = pk(id)
    ttl = need(title, "제목")
    body = kv_text(content, "견본서 항목")
    issued = day(issued_on, "작성일", required=False)
    use = yn(use_yn)
    with conn.tx() as cur:
        exists_or_404(cur, "sample_sheet", sid, "id")
        cur.execute("""update sample_sheet set title = %s, content = %s, issued_on = %s, note = %s, use_yn = %s,
                              updated_at = now(), updated_by = %s where id = %s""",
                    (ttl, Jsonb(body), issued, s(note, "비고"), use, user.login_id, sid))
    return _saved(request, user, "F-STD-052", "STD-050", "표준견본서를 수정했습니다", f"sample_sheet:{sid}",
                  f"견본서 수정 · 사용 {use}", data={"id": sid})


@router.get("/std/sample-sheets/{id}/print", response_class=HTMLResponse)
def sample_sheet_print(request: Request, id: str, user: rbac.User = rbac.require_fn("F-STD-054")):
    """F-STD-054 — 견본서 한 건을 출력 양식으로 연다."""
    row = conn.q1("""select s.*, i.item_code, i.item_name, i.spec, i.unit
                       from sample_sheet s join item i on i.id = s.item_id where s.id = %s""", (pk(id),))
    if row is None:
        raise http.not_found()
    return templating.render(request, "std/sample_sheet_print.html", {"row": row, "page_title": "표준견본서 출력"},
                             screen_id="STD-050")


# ── STD-060 예외제품관리 (적용 규칙 미확정 D-519) ───────────────────────
#: 한 번에 보이는 「지정할 제품」 검색 결과 수
EXC_FOUND = 50


@router.get(nav.path_of("STD-060"), response_class=HTMLResponse)
def exception_items(request: Request, use: str | None = None, edit: str | None = None, q: str | None = None,
                    user: rbac.User = rbac.require_screen("STD-060")):
    """F-STD-064 — 예외 제품 목록. 검색하면 아직 지정하지 않은 제품도 함께 찾는다. `edit=<id>` 수정 · `edit=new:<제품 id>` 지정."""
    params = {"q": like(q), "u": choice(use, "사용 여부", ("Y", "N"), required=False)}
    search = """from exception_item e join item i on i.id = e.item_id
                where (%(q)s::text is null or i.item_code ilike %(q)s or i.item_name ilike %(q)s or e.reason ilike %(q)s
                       or e.note ilike %(q)s)"""
    running = "(select count(*) from work_order w where w.item_id = i.id and w.status in ('발행', '진행')) as order_n"
    rows = conn.q(f"""select e.id, e.item_id, i.item_code, i.item_name, i.spec, e.reason, e.note, e.use_yn, {running},
                             coalesce(e.updated_at, e.created_at) as changed_at, coalesce(e.updated_by, e.created_by) as changed_by
                      {search} and (%(u)s::text is null or e.use_yn = %(u)s)
                      order by e.use_yn desc, changed_at desc, e.id desc limit 1000""", params)
    counts = conn.q1(f"""select count(*) as total, count(*) filter (where e.use_yn = 'Y') as active,
                                count(*) filter (where e.use_yn = 'N') as stopped {search}""", params)
    found, found_total = [], 0
    if params["q"] and rbac.can_do(user, "F-STD-061"):
        pick = """from item i where i.item_type = '제품' and i.use_yn = 'Y' and (i.item_code ilike %(q)s or i.item_name ilike %(q)s)
                    and not exists (select 1 from exception_item e where e.item_id = i.id)"""
        found = conn.q(f"select i.id, i.item_code, i.item_name, i.spec, {running} {pick} order by order_n desc, i.item_code limit {EXC_FOUND}", params)
        found_total = conn.q1(f"select count(*) as n {pick}", params)["n"]
    new, ed = None, None
    if edit and edit.startswith("new:"):
        new = conn.q1("""select i.id, i.item_code, i.item_name from item i where i.id = %s and i.item_type = '제품' and i.use_yn = 'Y'
                          and not exists (select 1 from exception_item e where e.item_id = i.id)""", (pk(edit[4:]),))
        if new is None:
            raise http.not_found()
    elif edit and (ed := edit_row("exception_item", edit)):
        ed.update(conn.q1("select item_code, item_name from item where id = %s", (ed["item_id"],)))
    reasons = [r["reason"] for r in conn.q("select reason from exception_item group by reason order by count(*) desc, reason limit 100")] \
        if new or ed else []
    return templating.render(request, "std/exception_items.html",
                             {"rows": rows, "counts": counts, "found": found, "found_total": found_total, "new": new, "edit": ed,
                              "reasons": reasons, "form": {"use": use or "", "q": q or ""}}, screen_id="STD-060")


@router.post("/std/exception-items")
def exception_item_create(request: Request, item_id: str | None = Form(None), reason: str | None = Form(None),
                          note: str | None = Form(None), user: rbac.User = rbac.require_fn("F-STD-061")):
    iid = ref_id(item_id, "제품")
    why = need(reason, "예외 사유")
    with conn.tx() as cur:
        it = item_choice(cur, iid, "제품")
        cur.execute("select 1 from exception_item where item_id = %s", (iid,))
        if cur.fetchone():
            raise bad("제품", it["item_code"], "이미 예외로 지정된 제품입니다")
        cur.execute("insert into exception_item (item_id, reason, note, created_by) values (%s, %s, %s, %s) returning id",
                    (iid, why, s(note, "비고"), user.login_id))
        new_id = cur.fetchone()["id"]
    return _saved(request, user, "F-STD-061", "STD-060", "예외제품을 지정했습니다", f"exception_item:{it['item_code']}",
                  data={"id": new_id})


@router.post("/std/exception-items/{id}")
def exception_item_update(request: Request, id: str, reason: str | None = Form(None), note: str | None = Form(None),
                          use_yn: str | None = Form(None), user: rbac.User = rbac.require_fn("F-STD-062")):
    eid = pk(id)
    why = need(reason, "예외 사유")
    use = yn(use_yn)
    with conn.tx() as cur:
        exists_or_404(cur, "exception_item", eid, "id")
        cur.execute("update exception_item set reason = %s, note = %s, use_yn = %s, updated_at = now(), updated_by = %s "
                    "where id = %s", (why, s(note, "비고"), use, user.login_id, eid))
    return _saved(request, user, "F-STD-062", "STD-060", "예외제품을 수정했습니다", f"exception_item:{eid}",
                  f"예외제품 수정 · 사용 {use}", data={"id": eid})


@router.post("/std/exception-items/{id}/delete")
def exception_item_delete(request: Request, id: str, user: rbac.User = rbac.require_fn("F-STD-063")):
    eid = pk(id)
    with conn.tx() as cur:
        exists_or_404(cur, "exception_item", eid, "id")
        done = remove_or_disable(cur, "exception_item", eid, user)
    return _saved(request, user, "F-STD-063", "STD-060",
                  DISABLED_MSG if done == "사용 중지" else "예외제품 지정을 삭제했습니다",
                  f"exception_item:{eid}", f"예외제품 {done}", data={"id": eid, "result": done})

