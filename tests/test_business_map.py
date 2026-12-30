from lcomfine.app import business_map, nav
from test_dev2_world import login


def test_routes_are_connected():
    links = {frozenset((a,b)) for a,b,_ in business_map.EDGES}
    assert {k for link in links for k in link} == set(business_map.STEPS)
    for _, path in business_map.ROUTES.values():
        for a,b in zip(path,path[1:]):
            assert frozenset((a,b)) in links
    for step in business_map.STEPS.values():
        for sid in step.screens:
            assert nav.by_id(sid)


def test_explore_and_permissions():
    client = login("sl")
    for route, (_, trail) in business_map.ROUTES.items():
        page = client.get("/guide/ontology",params={"journey":route})
        assert page.status_code == 200
        canvas = page.text.split('id="business-map"')[1].split('</section>')[0]
        assert canvas.count("data-business=") == len(business_map.STEPS)
        assert 'd=""' not in canvas
        if trail:
            assert canvas.count("bm-live") == len(trail)-1
    page = client.get("/guide/ontology?journey=return&step=make").text
    assert page.count('marker-start="url(#bm-hot)"') == 2
    assert nav.path_of("PRD-010") not in page.split('class="bm-open"')[1].split('</div>')[0]
    page = client.get("/guide/ontology?journey=unknown&step=unknown").text
    assert business_map.STEPS["sale"].question in page


def test_revised_art_handoffs():
    trail = business_map.ROUTES["art"][1]
    assert trail == ("design", "sale", "order", "plate", "make")
    links = {(a,b) for a,b,_ in business_map.EDGES}
    assert all(pair in links for pair in zip(trail,trail[1:]))
    page = login("sl").get("/guide/ontology?journey=art").text
    assert "미승인·반려 시 생산지시 불가" in page
    assert "문구·표기사항만 변경 → 06" in page
    assert "09 개발실 판 부착·기계 전달" in page
