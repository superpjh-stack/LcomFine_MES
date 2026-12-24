"""업무 화면별 안내와 권한에 따른 이동 경로."""
from lcomfine.app import nav
from lcomfine.app.screen_guidance import GUIDANCE
from tests.test_arch_layout import HTML, _client
from lcomfine.app.main import app


def test_guidance_covers_each_menu_screen():
    assert set(GUIDANCE) == {s.screen_id for s in nav.SCREENS}
    assert len(set(GUIDANCE.values())) == len(nav.SCREENS)


def test_inspection_navigation_keeps_selected_day():
    client = _client(app, "pr")
    page = client.get("/ins/daily?date=2026-10-21", headers=HTML).text
    assert 'data-work-guide="INS-010"' in page
    assert "/ins/daily/print?date=2026-10-21" in page
    assert "/ins/status?from=2026-10-21&amp;to=2026-10-21" in page
    assert "/ins/loss-rate?from=2026-10-21&amp;to=2026-10-21" in page


def test_single_menu_navigation():
    client = _client(app, "pr")
    for url in ("/wo/orders", "/mat/issues", "/prd/daily"):
        page = client.get(url, headers=HTML).text
        assert page.count('class="workflow-steps"') == 1
        assert 'class="dash-tabs"' not in page


def test_cross_tab_filters_only_keep_compatible_fields():
    from lcomfine.app.screen_guidance import related_filters

    query = {"edit": "9", "lot": "L+1", "kind": "제품", "exact": "1", "source": "3"}
    tabs = related_filters("INV-010", query, {})
    assert tabs["INV-020"] == {"kind": "제품", "lot": "L+1", "source_q": "L+1"}
    assert related_filters("QC-010", query, {})["QC-030"] == {"kind": "입고검사", "lot": "L+1"}
    ctx = {"data": {"period": ("2026-10-01", "2026-10-31")}, "with_customer": True}
    tabs = related_filters("RPT-010", {"customer": "4", "edit": "9"}, ctx)
    assert tabs["RPT-020"] == {"date_from": "2026-10-01", "date_to": "2026-10-31"}
    assert tabs["RPT-050"]["customer"] == "4"
