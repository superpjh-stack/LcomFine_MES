import pytest
from lcomfine.db import conn
from test_dev1_common import client,cleanup,make_item,make_customer,make_request,uniq

URL="/wo/plans"


def begin(it,rq):
    aid=conn.q1("""insert into artwork(item_id,title,file_name,content_type,image)
                      values (%s,'시안','sample.png','image/png',%s) returning id""",(it["id"],b"sample"))["id"]
    r=client("ds").post(f"{URL}?artwork={aid}")
    assert r.status_code==200,r.text
    ident=r.json()["id"]
    submit(ident,"sl","basic",request=rq["request_no"],material="원단")
    return ident


def plan(ident):
    return conn.q1("select * from product_plan where id=%s",(ident,))


def submit(ident,role,step,expected=200,**values):
    c=client(role)
    r=c.get(URL,params=dict(plan=ident))
    assert r.status_code==200,r.text[:160]
    values.setdefault("version",plan(ident)["version"])
    res=c.post(f"{URL}/{ident}/{step}",data=values)
    assert res.status_code==expected,(res.status_code,res.text[:300])
    return res


def design(ident,change,**more):
    submit(ident,"ds","design",machine="EQ01",spec="20x30",cylinder="100",colors=3,plates=2,
           knife="동일",note="변경 근거",change=change,**more)


def dispose(it):
    with conn.tx() as cur:
        cur.execute("""select p.id,w.work_order_no from product_plan p join artwork a on a.id=p.artwork_id
                       left join work_order w on w.id=p.work_order_id where a.item_id=%s""",(it["id"],))
        for row in cur.fetchall():
            cur.execute("delete from notification where link=%s or message like %s",
                        (f"{URL}?plan={row['id']}",f"%{row['work_order_no']}%" if row["work_order_no"] else None))
            cur.execute("delete from product_plan where id=%s",(row["id"],))
        cur.execute("delete from outsource_order where item_id=%s",(it["id"],))
        cur.execute("delete from work_order where item_id=%s",(it["id"],))


@pytest.fixture
def flow():
    p=uniq("plan")
    it=make_item(p)
    rq=make_request(p,customer_id=make_customer(p)["id"],item_id=it["id"])
    try:
        yield begin(it,rq),it,rq
    finally:
        dispose(it)
        cleanup(p)


@pytest.mark.parametrize("change,stage",[
    ("신규","meeting"),("사이즈 변경","review"),("데이터 전체 변경","review"),("도수 추가","review"),
    ("문구 변경","issue"),("표기사항 변경","issue"),(["문구 변경","도수 추가"],"review"),("기타","review")])
def test_classification(flow,change,stage):
    ident,it,rq=flow
    design(ident,change)
    assert plan(ident)["stage"]==stage
    assert client("pr").post("/wo/orders",data=dict(request_id=rq["id"],qty=1)).status_code==422
    assert client("sh").get(URL).status_code==403
    if stage!="issue":
        submit(ident,"sl","issue",403,purchase="A",qty=1)
    else:
        assert plan(ident)["details"]["decision"]=="면제"


def test_meeting_reject_reapprove_handoff(flow):
    ident,it,rq=flow
    design(ident,"신규")
    submit(ident,"pr","review",422,reason="skip",machine="EQ01")
    meeting=dict(sales="영업",production="생산",designer="디자인",meeting="검토함")
    submit(ident,"pr","meeting",**meeting)
    submit(ident,"ds","review",403,reason="시도",machine="EQ01")
    submit(ident,"pr","reject",reason="규격 보완")
    submit(ident,"sl","issue",403,purchase="A",qty=1)
    submit(ident,"ds","design",422,version=1)
    design(ident,"신규")
    submit(ident,"pr","meeting",**meeting)
    submit(ident,"pr","review",machine="EQ01",reason="확인")
    submit(ident,"sl","issue",422,purchase="A",qty=11)
    job=submit(ident,"sl","issue",purchase="A",qty=10).json()
    submit(ident,"sl","issue",403,purchase="A",qty=10)
    assert client("pr").post(f"/wo/preflight/{job['id']}/ppm",data=dict(revision=1,equipment="EQ01")).status_code==422
    assert "판 인계 미완료" in client("pr").get("/prd/daily",params={"work_order":job["id"]}).text
    submit(ident,"ds","final",final="파일 v1")
    submit(ident,"ds","plate",plate="P1",die="완료",standard="정상")
    submit(ident,"ds","handover",422,equipment="EQ02",receiver="현장")
    submit(ident,"ds","handover",equipment="EQ01",receiver="현장")
    assert "판 인계 미완료" not in client("pr").get("/prd/daily",params={"work_order":job["id"]}).text
    assert plan(ident)["stage"]=="ready"
    assert "판 인계 완료" in client("ds").get(URL,params=dict(plan=ident)).text


def test_artwork_revision(flow):
    ident,it,rq=flow
    design(ident,"문구 변경")
    aid=plan(ident)["artwork_id"]
    assert client("ds").post(f"/std/artworks/{aid}",data=dict(title="수정",use_yn="Y")).status_code==200
    assert plan(ident)["stage"]=="design"
    design(ident,"문구 변경")
    assert plan(ident)["stage"]=="review"


def test_first_artwork_before_order_and_later_reapproval():
    prefix=uniq("first")
    it=make_item(prefix)
    ds,sl,pr=client("ds"),client("sl"),client("pr")
    try:
        assert it["item_code"] in ds.get("/std/artworks",params={"view":"todo","q":prefix}).text
        upload=ds.post("/std/artworks",data=dict(item_id=it["id"],title="원화"),
                       files={"image":("art.png",b"\x89PNG\r\n\x1a\n"+b"\x00"*32,"image/png")})
        aid=upload.json()["id"]
        start=f"{URL}?artwork={aid}"
        assert start in ds.get("/std/artworks",params={"view":"list","item":it["id"]}).text
        ident=ds.post(start).json()["id"]
        assert ds.post(start).json()["id"]==ident
        assert f"{URL}?plan={ident}" in sl.get("/home/notifications").text
        rq=make_request(prefix,customer_id=make_customer(prefix)["id"],item_id=it["id"])
        submit(ident,"sl","basic",request=rq["request_no"],material="원단")
        design(ident,"표기사항 변경")
        job=submit(ident,"sl","issue",purchase="PO-1",qty=6).json()
        assert "설비 순번" in ds.get(URL,params=dict(plan=ident)).text
        assert ds.post(f"/std/artworks/{aid}",data=dict(title="개정",use_yn="Y")).status_code==200
        assert plan(ident)["stage"]=="design"
        data=dict(지시번호=job["work_order_no"],제품코드=it["item_code"],발주일="2026-12-30",업체="검증",유형="목형",발주코드=prefix)
        assert ds.post("/std/outsource",data=data).status_code==422
        design(ident,"사이즈 변경")
        submit(ident,"pr","review",reason="재승인",machine="EQ02")
        assert plan(ident)["stage"]=="final"
        assert ds.post("/std/outsource",data=data).status_code==200
        assert conn.q1("select count(*) n from work_order where request_id=%s",(rq["id"],))["n"]==1
        assert "EQ02" in pr.get("/wo/preflight",params=dict(job=job["id"])).text
    finally:
        dispose(it)
        cleanup(prefix)
