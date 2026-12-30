"""제품기획 승인과 지시 발행은 한 개정의 이력과 함께 저장한다."""
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, Request
from psycopg.types.json import Jsonb
from .. import notify, rbac, templating, readiness
from ...db import conn
from ..util import http
from ..util.forms import bad, day, integer, pk, qty, text_in, ref_id

router = APIRouter()
URL = "/wo/plans"
STAGES = {
    "basic": ("02 기본정보", "SL", "WO-010"),
    "design": ("03 인쇄사양", "DS", "STD-040"),
    "meeting": ("04 공동 기획회의", "PR", "WO-030"),
    "review": ("05 PPM 검토", "PR", "WO-030"),
    "issue": ("06 지시·발주", "SL", "WO-010"),
    "final": ("07 최종 데이터", "DS", "STD-040"),
    "plate": ("08 제판", "DS", "STD-030"),
    "handover": ("09 판 인계", "DS", "STD-030"),
    "ready": ("10 인쇄 준비", "PR", "WO-030"),
    "closed": ("종료", "", ""),
}
CHANGES = ("신규", "사이즈 변경", "데이터 전체 변경", "도수 추가", "문구 변경", "표기사항 변경", "기타")
LABELS = dict(material="원단", request="생산의뢰번호", machine="기계", spec="작업규격", cylinder="실린더",
              colors="도수", plates="판수", knife="칼 구분", target="색상 타겟", meeting="회의 결과",
              sales="영업 참석자", production="생산 참석자", designer="디자인 참석자",
              reason="판정·반려 사유", change="제품 구분", decision="PPM", order="지시번호", purchase="발주 참조번호",
              final="최종 데이터 위치·차수", plate="판 번호", die="목형 확인", standard="표준 확인",
              receiver="수령인", equipment="전달 기계", customer="업체명", product="제품명", note="변경 내용")
ROLES = {"SL":"영업팀","DS":"디자인·개발실","PR":"생산팀"}
EVENT = {"SL":"plan_sales", "DS":"plan_design", "PR":"plan_production"}


def allowed(user, stage):
    _, role, screen = STAGES[stage]
    return bool(role and user.role_code in (role, "ADM") and rbac.can(user, screen, "W"))


def visible(user):
    return rbac.can(user, "WO-010") and user.role_code in (*ROLES, "ADM")


def event(action, data, user):
    return dict(action=action, actor=user.login_id, at=datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST"), values=data)


def record(cur, plan, target, action, changes, user):
    ident = plan["id"]
    link = f"{URL}?plan={ident}"
    cur.execute("""update product_plan set stage=%s,version=version+1,details=details || %s,
                   history=history || %s, updated_at=now() where id=%s returning version""",
                (target, Jsonb(changes), Jsonb([event(action, changes, user)]), ident))
    version = cur.fetchone()["version"]
    notify.resolve_by_link(cur, link, user)
    title, role, _ = STAGES[target]
    if role:
        notify.emit(cur, EVENT[role], link=link, dedupe_key=f"plan:{ident}:{version}",
                    text=f"기획 #{ident} · {action} → {title}")


def save_ppm(cur, wid, data, user):
    keys = ("change","decision","reason","spec","cylinder","colors","plates","knife","target")
    ppm = {k:data.get(k) or "" for k in keys}
    cur.execute("""insert into work_preflight(work_order_id,revision,area,payload,author)
                   select %s,coalesce(max(revision),0)+1,'ppm',%s,%s from work_preflight
                   where work_order_id=%s""", (wid, Jsonb(dict(ppm, equipment=data["machine"])), user.login_id, wid))


def return_for_review(cur, wid, reason, user):
    cur.execute("select * from product_plan where work_order_id=%s and stage <> 'closed' for update", (wid,))
    row = cur.fetchone()
    if row:
        record(cur, row, "design", reason, {"decision":"재검토","reason":reason,"force_review":True,
               "receiver":"","equipment":"","final":"","plate":"","die":"","standard":""}, user)


@router.get(URL)
def board(request: Request, plan: int = 0, mine: bool = False, user=Depends(rbac.require_login)):
    from .wo import equipment_codes, _SEQ_ORDER
    if not visible(user):
        raise http.forbidden()
    stages = [k for k in STAGES if allowed(user,k)]
    pending = [k for k in stages if k!="ready"]
    rows = conn.q("""select p.id,p.stage,p.version,p.artwork_id,p.work_order_id,p.details,a.item_id,
                      a.title,a.version as art_version,i.item_code,i.item_name,w.work_order_no,w.equipment_code,
                      case when p.id=%s then p.history end history
                      from product_plan p join artwork a on a.id=p.artwork_id join item i on i.id=a.item_id
                      left join work_order w on w.id=p.work_order_id
                      where (not %s or p.stage=any(%s) or p.id=%s)
                      order by p.updated_at desc""",(plan,mine,pending,plan))
    selected = next((r for r in rows if r["id"] == plan),None)
    if plan and not selected:
        raise http.not_found()
    requests, specs = [], []
    if selected and selected["work_order_id"]:
        selected["seq"] = conn.q1(f"""select pos from (
            select w.id,row_number() over(partition by w.equipment_code order by {_SEQ_ORDER}) pos
            from work_order w join production_request r on r.id=w.request_id
            left join work_sequence ws on ws.work_order_id=w.id and ws.equipment_code=w.equipment_code
            where w.status in ('발행','진행') and w.equipment_code is not null
        ) s where id=%s""",(selected["work_order_id"],))
    if selected and selected["stage"]=="issue":
        selected["balance"]=conn.q1("""select r.qty-coalesce(sum(w.qty),0) remaining,r.due_date
            from production_request r left join work_order w on w.request_id=r.id and w.status<>'취소'
            where r.request_no=%s group by r.id""",(selected["details"]["request"],))
    if selected and selected["stage"]=="basic":
        requests = conn.q("""select r.request_no,c.customer_name,r.due_date,r.qty from production_request r
                              join customer c on r.customer_id=c.id where r.item_id=%s and r.status<>'취소'
                              order by r.id desc""",(selected["item_id"],))
    if selected and selected["stage"]=="design":
        specs = conn.q("select id,title,revision from spec_sheet where item_id=%s and use_yn='Y' order by revision desc",
                       (selected["item_id"],))
    return templating.render(request,"wo/plans.html",dict(plans=rows, current=selected, stages=STAGES,
        labels=LABELS, roles=ROLES, actions=stages, changes=CHANGES, equipment=equipment_codes(),
        choices=requests, specifications=specs, mine=mine),screen_id="WO-010")


@router.post(URL)
def begin(request: Request, artwork: str, user=Depends(rbac.require_login)):
    if not visible(user) or not allowed(user,"design"):
        raise http.forbidden()
    with conn.tx() as cur:
        cur.execute("""select a.id from artwork a join item i on i.id=a.item_id
                      where a.id=%s and a.use_yn='Y' and i.use_yn='Y' for share""",(pk(artwork),))
        art = cur.fetchone()
        if not art:
            raise bad("시안","사용 중인 시안을 선택하세요.")
        cur.execute("select pg_advisory_xact_lock(hashtext(%s))",(f"plan-start:{art['id']}",))
        cur.execute("select id from product_plan where artwork_id=%s and stage='basic'",(art["id"],))
        current=cur.fetchone()
        if current:
            return http.saved(request,"이미 접수된 시안입니다.",back=f"{URL}?plan={current['id']}",data=current)
        cur.execute("insert into product_plan(artwork_id,version) values (%s,0) returning id",(art["id"],))
        row = cur.fetchone()
        record(cur,row,"basic","01 시안 접수",{"artwork":art["id"]},user)
    return http.saved(request,"영업팀에 전달했습니다.",back=f"{URL}?plan={row['id']}",data=row)


@router.post(URL+"/{pid}/{action}")
async def transition(request: Request, pid: str, action: str, user=Depends(rbac.require_login)):
    from . import wo
    if not visible(user):
        raise http.forbidden()
    form = await request.form()
    def field(k):
        return text_in(form.get(k), LABELS.get(k,k), required=True,max_len=200)
    def fields(*keys):
        return {k:field(k) for k in keys}
    def machine():
        return wo._equipment(cur,field("machine"))
    ident = pk(pid)
    output = {}
    with conn.tx() as cur:
        cur.execute("select artwork_id,work_order_id from product_plan where id=%s",(ident,))
        base = cur.fetchone()
        if not base:
            raise http.not_found()
        cur.execute("""select a.item_id,a.updated_at,i.item_name from artwork a join item i on i.id=a.item_id
                       where a.id=%s and a.use_yn='Y' and i.use_yn='Y' for share""",(base["artwork_id"],))
        art = cur.fetchone()
        if not art:
            raise bad("시안","사용 중인 시안과 제품이 필요합니다.")
        wid = base["work_order_id"]
        if wid:
            cur.execute("select * from work_order where id=%s for update",(wid,))
            work = cur.fetchone()
            if work["status"] not in wo.ORDER_ACTIVE:
                raise bad("작업","이미 종료된 지시입니다.")
        cur.execute("select * from product_plan where id=%s for update",(ident,))
        p = cur.fetchone()
        stage, data = p["stage"],p["details"]
        if not allowed(user,stage):
            raise http.forbidden()
        if p["version"] != integer(form.get("version"),"개정",required=True) or wid!=p["work_order_id"]:
            raise bad("기획","다른 담당자가 처리했습니다. 새로고침하세요.")
        if action!=stage and not (action=="reject" and stage in ("meeting","review")):
            raise bad("단계","현재 단계에서 처리할 수 없습니다.")
        title = STAGES[stage][0]
        if stage=="basic":
            cur.execute("""select r.id,r.customer_id,c.customer_name from production_request r join customer c on c.id=r.customer_id
                           where r.request_no=%s and r.item_id=%s and r.status<>'취소' for update of r""",
                        (field("request"),art["item_id"]))
            rq=cur.fetchone()
            if not rq:
                raise bad("생산의뢰","같은 제품의 유효한 의뢰가 필요합니다.")
            cur.execute("update product_plan set request_id=%s where id=%s",(rq["id"],ident))
            changes=dict(fields("material","request"),customer=rq["customer_name"],product=art["item_name"],customer_id=rq["customer_id"])
            target="design"
        elif action=="reject":
            changes=dict(fields("reason"),decision="반려",force_review=True)
            target,title="design",title+" 반려"
        elif stage=="design":
            kinds=list(dict.fromkeys(form.getlist("change")))
            if not kinds or not set(kinds)<=set(CHANGES) or ("신규" in kinds and len(kinds)>1):
                raise bad("변경 범위","신규 또는 해당 시변 항목을 선택하세요.")
            if data.get("new") and kinds!=["신규"]:
                raise bad("구분","신규 기획은 시변으로 변경할 수 없습니다.")
            new=kinds==["신규"]
            exempt=set(kinds)<={"문구 변경","표기사항 변경"} and not data.get("force_review")
            changes=fields("spec","cylinder","knife","note")
            for key in ("colors","plates"):
                changes[key]=str(integer(form.get(key),LABELS[key],minimum=1,required=True))
            sid=ref_id(form.get("sheet"),"기준서",required=False)
            wo._spec_art(cur,art["item_id"],sid,p["artwork_id"])
            changes.update(machine=machine(),sheet=sid,change=" · ".join(kinds),new=new,
                           decision="면제" if exempt else "검토중",reason="문구·표기사항만 변경" if exempt else "",
                           target=text_in(form.get("target"),"색상 타겟"),art_stamp=str(art["updated_at"]))
            target="issue" if exempt else "meeting" if new else "review"
        elif stage=="meeting":
            changes=fields("sales","production","designer","meeting")
            target="review"
        elif stage=="review":
            changes=dict(fields("reason"),decision="승인",machine=machine())
            target="issue"
            if wid:
                wo._spec_art(cur,art["item_id"],data.get("sheet"),p["artwork_id"])
                cur.execute("update work_order set equipment_code=%s,spec_sheet_id=%s,updated_by=%s,updated_at=now() where id=%s",
                            (changes["machine"],data.get("sheet"),user.login_id,wid))
                save_ppm(cur,wid,{**data,**changes},user)
                readiness.alert(cur,wid,work["work_order_no"],"기획 재승인 · 판 인계 재확인")
                target="final"
        elif stage=="issue":
            if wid or data.get("decision") not in ("승인","면제") or data.get("art_stamp")!=str(art["updated_at"]):
                raise bad("승인","최신 기획의 승인 또는 면제가 필요합니다.")
            cur.execute("select * from production_request where id=%s for update",(p["request_id"],))
            rq=cur.fetchone()
            if rq["status"] not in wo.REQUEST_ORDERABLE or rq["item_id"]!=art["item_id"] or rq["customer_id"]!=data["customer_id"]:
                raise bad("의뢰","기획과 일치하는 유효한 의뢰가 필요합니다.")
            cur.execute("select coalesce(sum(qty),0) n from work_order where request_id=%s and status<>'취소'",(rq["id"],))
            amount=qty(form.get("qty"),"지시 수량")
            if amount>rq["qty"]-cur.fetchone()["n"]:
                raise bad("수량","의뢰 잔량을 초과합니다.")
            changes=fields("purchase")
            eq=wo._equipment(cur,data["machine"])
            wo._spec_art(cur,art["item_id"],data.get("sheet"),p["artwork_id"])
            wid,no=wo.issue_planned(cur,user,rq,data.get("sheet"),p["artwork_id"],amount,eq,
                                    day(form.get("planned_on"),"생산 예정일",required=False),changes["purchase"])
            cur.execute("update product_plan set work_order_id=%s where id=%s",(wid,ident))
            save_ppm(cur,wid,data,user)
            changes.update(order=no,amount=str(amount))
            output=dict(id=wid,work_order_no=no)
            target="final"
        elif stage=="final":
            changes=fields("final")
            target="plate"
        elif stage=="plate":
            changes=fields("plate","die","standard")
            target="handover"
        elif stage=="handover":
            if field("equipment")!=work["equipment_code"]:
                raise bad("설비","실제 배정 기계를 확인하세요.")
            changes=fields("equipment","receiver")
            changes["attached"]=True
            target="ready"
            readiness.alert(cur,wid,work["work_order_no"],"판 인계 완료 · 현장 준비 확인")
        else:
            raise bad("단계","작업 준비 화면에서 진행하세요.")
        record(cur,p,target,title,changes,user)
    return http.saved(request,title+" 처리 완료",back=f"{URL}?plan={ident}",data=output)
