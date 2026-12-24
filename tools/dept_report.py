"""부서별 화면 점검 보고서(독립 HTML) — `uv run python tools/dept_report.py SL`.

입력: `docs/changes/data/<부서 코드>.json`(점검 내용 — 사람이 적는다) + `app/ontology.py`(지식그래프 — 권한 표 · 기능 계약에서 계산).
출력: `ontology.REVIEWS[<부서>].report` 경로의 HTML 한 장. CSS 는 `static/style.css` 를 그대로 넣는다(서버 · 네트워크 없이 열린다).
권한 표는 DB `sys_permission` 을 읽기만 한다. 외부 전송 없음.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "lcomfine" / "app"


def render(role: str) -> tuple[str, Path]:
    """(HTML, 저장 경로) — 쓰지는 않는다(테스트가 이것만 부른다)."""
    from lcomfine.app import nav, ontology, rbac, templating

    data_file = ROOT / "docs" / "changes" / "data" / f"{role}.json"
    if not data_file.exists():
        raise SystemExit(f"점검 데이터 없음: {data_file.relative_to(ROOT)}")
    d = json.loads(data_file.read_text(encoding="utf-8"))
    review = ontology.REVIEWS.get(role)
    if review is None:
        raise SystemExit(f"ontology.REVIEWS 에 {role} 이 없다 — 점검 기록을 먼저 넣는다")
    g = ontology.graph(role, None)
    names = {s.screen_id: s.name for s in nav.SCREENS}
    roles = {r.code: r.name for r in rbac.roles()}
    order = [role] + [c for c in d.get("next_roles", []) if c != role]
    html = templating.env.get_template("_dept_report.html").render(
        d=d, graph=g, new=[f"{a}>{b}" for a, b in d.get("new_next", [])], screen_name=names, role_name=roles,
        shipping_review=json.loads((data_file.parent / "SH.json").read_text(encoding="utf-8")) if role == "SL" else None,
        production_screens=ontology.role_screens("PR") if role == "SL" else [],
        order=order, w_count=sum(1 for _sid, lv in ontology.role_screens(role) if lv == "W"),
        css=(APP / "static" / "style.css").read_text(encoding="utf-8"), made_at=datetime.now().strftime("%Y-%m-%d %H:%M"))
    return html, ROOT / review.report


def build(role: str) -> Path:
    html, out = render(role)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("사용: uv run python tools/dept_report.py <부서 코드 — SL · PR · DS · AC …>")
    print(build(sys.argv[1].upper()).relative_to(ROOT))
