from lcomfine.db import conn
from test_dev1_common import client, cleanup, make_item, make_customer, make_request, make_order, uniq


def test_preflight():
    prefix = uniq("prep")
    eq = prefix + "EQ"
    url = "/wo/preflight"
    try:
        conn.x("insert into sys_common_code(group_code,code,code_name) values ('설비',%s,%s)", (eq,eq))
        item, customer = make_item(prefix), make_customer(prefix)
        req = make_request(prefix, customer_id=customer["id"], item_id=item["id"])
        job = make_order(prefix, request_id=req["id"], item_id=item["id"], equipment_code=eq)
        path = f"{url}/{job['id']}/"
        ds, pr = client("ds"), client("pr")
        assert client("sl").get(url).status_code == 403
        assert ds.get(url).status_code == 200
        info = dict(revision=0, equipment=eq, designer=prefix)
        assert ds.post(path+"ppm",data=info).status_code == 403
        assert ds.post(path+"design",data=info).status_code == 200
        assert ds.post(path+"design",data=info).status_code == 422
        assert ds.post(path+"plate",data=dict(revision=1,equipment=eq,flex="완료",silk="대기")).status_code == 200
        ppm = dict(revision=2,equipment=eq,change="도수 추가",reason="확인",decision="승인",knife="동일",colors=2,plates=1,spec="10")
        assert pr.post(path+"ppm",data=ppm).status_code == 422
        assert pr.post(path+"ppm",data=dict(ppm,cylinder="120")).status_code == 200
        page = ds.get(url,params=dict(job=job["id"],designer=prefix))
        assert page.status_code == 200 and "완료 / 대기" in page.text and "변경 이력 3건" in page.text
        assert job["work_order_no"] not in pr.get(url+"?warning=true").text
        conn.x("update work_order set equipment_code=null where id=%s",(job["id"],))
        assert "설비 변경 · 재검토" in pr.get(url+"?warning=true").text
    finally:
        cleanup(prefix)


def test_outsource():
    prefix = uniq("out")
    item = make_item(prefix)
    url = "/std/outsource"
    try:
        ds, pr = client("ds"), client("pr")
        data = dict(발주일="2026-12-01", 업체=prefix, 제품코드=item["item_code"], 유형="목형", 발주코드=prefix)
        assert pr.post(url,data=data).status_code == 403
        assert ds.post(url,data=data).status_code == 422
        rq=make_request(prefix,customer_id=make_customer(prefix)["id"],item_id=item["id"])
        job=make_order(prefix,request_id=rq["id"],item_id=item["id"])
        data["지시번호"]=job["work_order_no"]
        result = ds.post(url,data=data)
        assert result.status_code == 200
        receive = f"{url}/{result.json()['id']}/receive"
        assert prefix in pr.get(url+"?month=2026-12").text
        assert prefix not in ds.get(url+"?month=2026-11").text
        assert ds.post(receive,data=dict(received="2026-11-30")).status_code == 422
        assert ds.post(receive,data=dict(received="2026-12-02")).status_code == 200
        assert ds.post(receive,data=dict(received="2026-12-02")).status_code == 422
        assert prefix not in ds.get(url+"?pending=true").text
    finally:
        conn.x("delete from outsource_order where item_id=%s",(item["id"],))
        cleanup(prefix)


def test_readiness_through_daily_and_revision():
    prefix = uniq("ready")
    item = make_item(prefix)
    req = make_request(prefix, customer_id=make_customer(prefix)["id"], item_id=item["id"])
    job = make_order(prefix, request_id=req["id"], item_id=item["id"], equipment_code="EQ01")
    wid, number = job["id"], job["work_order_no"]
    ds, pr = client("ds"), client("pr")
    url = "/wo/preflight"
    daily = f"/prd/daily?work_order={wid}&equipment=EQ01"
    def save(actor, area, rev, **data):
        return actor.post(f"{url}/{wid}/{area}", data=dict(revision=rev,equipment="EQ01",**data))
    def pending():
        page = pr.get(url, params=dict(q=number,pending=True))
        assert page.status_code == 200
        return f"?job={wid}&" in page.text
    try:
        sid = pr.post("/std/spec-sheets",data=dict(item_id=item["id"],title="검증")).json()["id"]
        conn.x("update work_order set spec_sheet_id=%s where id=%s", (sid,wid))
        assert pending()
        assert "PPM 미검토" in pr.get(daily).text
        start = dict(knife_ready="완료", material="완료", inspection="완료")
        assert save(ds,"start",0,**start).status_code == 403
        assert save(pr,"start",0,**start).status_code == 200
        assert save(ds,"plate",1,flex="완료",silk="대기",size="10").status_code == 200
        ppm = dict(change="도수 추가",reason="검증",decision="승인",knife="동일",colors=2,plates=1,spec="10",cylinder="120")
        assert save(pr,"ppm",2,**ppm).status_code == 200
        assert pending() and "실크판 대기" in pr.get(daily).text
        assert save(ds,"plate",3,flex="완료",silk="완료",size="10").status_code == 200
        assert not pending() and "착수 전 확인 · 준비 완료" in pr.get(daily).text
        assert save(ds,"plate",4,flex="완료",silk="완료",size="20").status_code == 200
        assert pending()
        assert "제품 사양 변경 · 재검토" in pr.get(daily).text
        assert "제품 사양 변경 · 재검토" in pr.get("/wo/sequence?eq=EQ01").text
        assert save(pr,"ppm",4,**ppm).status_code == 422
        for actor in (ds,pr):
            assert f"{url}?job={wid}" in actor.get("/home/notifications").text
            assert "/wo/preflight?pending=true" in actor.get("/").text
        res = pr.post("/prd/daily",data=dict(work_order_id=wid,work_date="2026-12-29",equipment_code="EQ01",
                                            produced_qty=5,good_qty=4,loss_qty=1))
        assert res.status_code == 200 and "PPM 제품 사양 변경 · 재검토" in res.json()["warnings"]
        assert save(pr,"ppm",6,**dict(ppm,spec="20")).status_code == 200
        assert not pending()
        updated = pr.post(f"/std/spec-sheets/{sid}",data=dict(title="검증",content="도수=3",use_yn="Y"))
        assert updated.status_code == 200 and pending()
        assert "제조사양 변경 · 재검토" in pr.get(daily).text
    finally:
        conn.x("delete from production_daily where work_order_id=%s",(wid,))
        cleanup(prefix)


def test_private_documents(tmp_path, monkeypatch):
    from lcomfine.app.routers import preflight
    monkeypatch.setattr(preflight, "__file__", str(tmp_path / "src/lcomfine/app/routers/preflight.py"))
    root = tmp_path / "docs"
    root.mkdir()
    (root / "MES-production-simulation-plan.html").write_text("sample")
    url = "/wo/preflight/documents/"
    assert client("sl").get(url+"simulation").status_code == 403
    assert client("pr").get(url+"unknown").status_code == 404
    doc = client("ds").get(url+"simulation")
    assert doc.text == "sample" and "attachment" in doc.headers["content-disposition"]
