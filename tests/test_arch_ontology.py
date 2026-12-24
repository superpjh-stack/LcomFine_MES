# tests/test_arch_ontology.py — 업무 온톨로지(/guide/ontology · D-539)의 데이터가 시스템과 맞는지 소스에서 대조한다.
# RELATIONS 의 근거 FK 는 schema.sql 에, NEXT 의 바로가기는 그 소스 파일에, ENTITIES 의 테이블은 db-schema.md 에 있어야 한다.
import importlib.util
import json
import re
from pathlib import Path

import pytest

from lcomfine.app import contracts, nav, ontology
from lcomfine.db import conn
from test_dev3_world import login

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "lcomfine" / "app"
SCREENS = {s.screen_id for s in nav.SCREENS}


def _schema_columns() -> dict[str, dict[str, str | None]]:
    """schema.sql — {테이블: {컬럼: 참조 테이블 | None}}."""
    text = (ROOT / "src" / "lcomfine" / "db" / "schema.sql").read_text(encoding="utf-8")
    out: dict[str, dict[str, str | None]] = {}
    for m in re.finditer(r"create table (\w+) \((.*?)\n\);", text, re.S):
        cols: dict[str, str | None] = {}
        for line in m.group(2).splitlines():
            c = re.match(r"\s+(\w+)\s+\w+", line)
            if c and c.group(1) not in ("constraint", "primary", "unique", "check", "foreign"):
                ref = re.search(r"references (\w+)", line)
                cols[c.group(1)] = ref.group(1) if ref else None
        out[m.group(1)] = cols
    return out


def test_entity_tables_are_in_the_schema_contract():
    tables = contracts.db_tables()
    for e in ontology.ENTITIES:
        for t in e.tables:
            assert t in tables, f"{e.name}: {t} 가 db-schema.md 에 없다"
    assert len({t for e in ontology.ENTITIES for t in e.tables}) == sum(len(e.tables) for e in ontology.ENTITIES)


def test_every_relation_has_its_foreign_key():
    cols = _schema_columns()
    for r in ontology.RELATIONS:
        assert r.src in ontology.ENTITY and r.dst in ontology.ENTITY, r
        table, column, ref = r.fk
        assert table in cols and column in cols[table], f"{r.verb}: {table}.{column} 가 schema.sql 에 없다"
        if ref == "lot_kind":                          # 다형 참조 — lot_kind + lot_id
            assert "lot_kind" in cols[table]
        else:
            assert cols[table][column] == ref, f"{r.verb}: {table}.{column} → {cols[table][column]} (기대 {ref})"
        assert table in ontology.ENTITY[r.src].tables + ontology.ENTITY[r.dst].tables, f"{r.verb}: {table} 가 두 객체의 테이블이 아니다"


def test_next_screen_links_exist_in_their_source():
    for n in ontology.NEXT:
        assert n.src in SCREENS and n.dst in SCREENS, n
        src = (APP / n.source).read_text(encoding="utf-8")
        assert re.search(r"""['"]%s['"]""" % re.escape(n.dst), src), f"{n.src} → {n.dst}: {n.source} 에 {n.dst} 바로가기가 없다"


def test_reads_point_to_real_screens_and_entities():
    for sid, keys in ontology.READS.items():
        assert sid in SCREENS, sid
        assert all(k in ontology.ENTITY for k in keys), (sid, keys)


def test_reviews_have_data_and_report():
    for code, rv in ontology.REVIEWS.items():
        assert rv.role == code
        data = json.loads((ROOT / "docs" / "changes" / "data" / f"{code}.json").read_text(encoding="utf-8"))
        assert data["role"] == code
        assert all(c["screen"] in SCREENS for c in data["changes"])
        assert all(a in SCREENS and b in SCREENS for a, b in data["new_next"])
        known = {(n.src, n.dst) for n in ontology.NEXT}
        assert all((a, b) in known for a, b in data["new_next"]), "새로 이은 바로가기는 NEXT 에도 있어야 한다"


def test_dept_report_renders_standalone():
    spec = importlib.util.spec_from_file_location("dept_report", ROOT / "tools" / "dept_report.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    html, out = mod.render("SL")
    assert out == ROOT / ontology.REVIEWS["SL"].report
    assert html.startswith("<!DOCTYPE html>") or html.lstrip().startswith("<!DOCTYPE html>")
    assert "<script" not in html and 'href="/static' not in html and 'data-kg="SL"' in html
    assert 'href="#quality"' in html and 'id="quality"' in html and '차수별 검사 이력' in html
    assert 'href="#shipping"' in html and 'id="shipping"' in html and "출하 대기 건 확인" in html
    assert 'href="#production"' in html and 'id="production"' in html and 'href="#sales"' in html
    assert html.count("is-new") >= len(json.loads((ROOT / "docs/changes/data/SL.json").read_text())["new_next"])


@pytest.fixture(scope="module")
def cl():
    return {lid: login(lid) for lid in ("sl", "ex", "pr")}


def test_page_draws_the_department_graph(cl):
    r = cl["sl"].get(ontology.PATH)
    assert r.status_code == 200
    assert 'data-kg="SL"' in r.text and 'data-next="INV-010>SHP-010"' in r.text and 'data-screen-link="SHP-010"' in r.text
    assert 'href="/guide/ontology"' in r.text and "업무 온톨로지" in r.text          # 상단 바 — 업무별 유스케이스 옆
    pr = cl["pr"].get(ontology.PATH, params={"role": "PR"}).text
    assert 'data-kg="PR"' in pr
    allr = cl["sl"].get(ontology.PATH, params={"all": "1"}).text
    assert allr.count("data-node=") == len(ontology.role_screens("SL"))


def test_links_follow_the_viewer_permission(cl):
    page = cl["ex"].get(ontology.PATH, params={"role": "SL"}).text             # 경영진이 영업부 그림을 본다
    assert 'data-node="SHP-010"' in page and 'data-screen-link="SHP-010"' not in page


def test_entity_focus_and_bad_params(cl):
    page = cl["sl"].get(ontology.PATH, params={"entity": "request"}).text
    assert 'id="kg-entity"' in page and "생산의뢰서" in page and "production_request.customer_id" in page
    assert cl["sl"].get(ontology.PATH, params={"role": "XX", "entity": "zz"}).status_code == 200


def test_page_writes_nothing(cl):
    before = conn.q1("select (select count(*) from sys_change_log) c, (select count(*) from notification) n")
    cl["sl"].get(ontology.PATH, params={"entity": "ship"})
    assert conn.q1("select (select count(*) from sys_change_log) c, (select count(*) from notification) n") == before


def test_login_required():
    from fastapi.testclient import TestClient
    from lcomfine.app.main import app
    r = TestClient(app).get(ontology.PATH, headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code in (303, 401)
