"""수주 중심의 읽기 전용 현황. 동일한 조회 스냅샷에서 진단, 단계, 목록을 만든다."""
from collections import Counter
from urllib.parse import urlencode

from . import business_map, intelligence, planning, rbac
from .util import http

LIMIT = 3000
PAGE = 15
KINDS = {
    "request": ("수주번호", "TRK-010"),
    "customer": ("거래처명·코드", "TRK-030"),
    "work": ("작업지시번호", "TRK-010"),
    "product": ("제품 LOT", "LOT-020"),
    "material": ("원자재 LOT", "LOT-010"),
    "shipment": ("출하번호", "SHP-030"),
}
# 수주 단계는 가장 뒤에 기록된 실적을 기준으로 구분한다. 분할 지시 누락은 별도로 진단한다.
STAGES = {"sale":"지시 전", "order":"생산 대기", "make":"생산 기록", "check":"제품 입고",
          "ship":"부분 출하", "done":"수량 충족"}
RULES = {
    "dated": ("납기 후 등록", "과거 이관 여부와 실제 수주일을 대조하세요."),
    "dates": ("납기 역전", "수주일보다 이른 납기입니다. 원발주서를 확인하세요."),
    "nojob": ("확정 후 지시 없음", "취소되지 않은 작업지시가 있는지 확인하세요."),
    "nodaily": ("일보 미확인", "예정일·납기가 지났거나 완료된 작업지시에 생산일보가 없습니다. 미착수인지 과거 실적이 빠졌는지 확인하세요."),
    "noissue": ("생산 후 불출 없음", "생산한 지시의 자재 불출 또는 취소 이력을 확인하세요."),
    "gap": ("양품·입고 차이", "입고 대기, 부분 입고 또는 중복 기록을 지시별로 대조하세요."),
    "nolot": ("입고 후 LOT 없음", "제품 입고와 지시의 제품 LOT 연결을 확인하세요."),
    "noship": ("기한 경과·미출하", "입고 후 확정 출하가 없습니다. 검사와 출하 연결을 확인하세요."),
    "conflict": ("출하 연결 불일치", "출하 지시의 수주와 제품 LOT의 원수주가 다릅니다. 대체 출하 여부를 확인하세요."),
    "ambiguous": ("정정 귀속 불명", "여러 수주가 연결된 출하에 LOT 미지정 정정이 있어 순출하에서 제외했습니다."),
    "quantity": ("순출하 범위 초과", "음수 또는 수주량 초과입니다. 출하·정정·반품 내역을 대조하세요."),
}
SEARCH = {
    "request":"(case when %(exact)s then r.request_no=%(q)s else strpos(lower(r.request_no),lower(%(q)s))>0 end)",
    "customer":"(strpos(lower(c.customer_code),lower(%(q)s))>0 or strpos(lower(c.customer_name),lower(%(q)s))>0)",
    "work":"exists(select from work_order w where w.request_id=r.id and w.status<>'취소' and (case when %(exact)s then w.work_order_no=%(q)s else strpos(lower(w.work_order_no),lower(%(q)s))>0 end))",
    "product":"""exists(select from product_lot p join work_order w on w.id=p.work_order_id
        where w.request_id=r.id and w.status<>'취소' and (case when %(exact)s then p.lot_no=%(q)s else strpos(lower(p.lot_no),lower(%(q)s))>0 end))""",
    "material":"""exists(select from issued l join work_order w on w.id=l.work_order_id
        join family f on f.id=l.material_lot_id where w.request_id=r.id and w.status<>'취소')""",
    "shipment":"exists(select from moves m where m.rid=r.id and (case when %(exact)s then m.shipment_no=%(q)s else strpos(lower(m.shipment_no),lower(%(q)s))>0 end))",
}

SQL = f"""
with recursive moves as ({intelligence.MOVEMENTS}),
issued as (
 select l.work_order_id,l.material_lot_id,m.lot_no from material_issue_line l
 join material_issue h on h.id=l.issue_id and h.canceled_at is null
 join material_lot m on m.id=l.material_lot_id and m.canceled_at is null
 join material_receipt rc on rc.id=m.receipt_id and rc.canceled_at is null
), family as (
 select id from material_lot where %(use_material)s and canceled_at is null
 and (case when %(exact)s then lot_no=%(q)s else strpos(lower(lot_no),lower(%(q)s))>0 end)
 union select m.id from material_lot m join family f on m.parent_lot_id=f.id where m.canceled_at is null
), requests as (
 select r.id,r.request_no,r.customer_id,c.customer_name,c.customer_code,i.item_name,r.qty,r.status,
 r.request_date,r.due_date,r.due_date-current_date as days,r.created_at::date as registered
 from production_request r join customer c on c.id=r.customer_id join item i on i.id=r.item_id
 where r.status<>'취소' and {intelligence.SAMPLE_SQL}=%(sample)s
 and (not %(past)s or (r.due_date between current_date-365 and current_date-1 and r.request_date<=r.due_date))
 and /*SEARCH*/
 order by r.due_date desc,r.id desc limit %(cap)s
), jobs as (
 select w.id,w.request_id,w.work_order_no,w.status,w.planned_on,w.qty,w.artwork_id,
 exists(select from plate_usage pu where pu.work_order_id=w.id) has_plate from work_order w
 join requests r on r.id=w.request_id where w.status<>'취소'
), daily as (
 select work_order_id,sum(good_qty) good from production_daily group by work_order_id
), receipts as (
 select work_order_id,sum(qty) received from product_receipt where canceled_at is null group by work_order_id
), products as (
 select p.work_order_id,array_agg(distinct p.lot_no order by p.lot_no) lots,
 bool_or(s.status='검사대기' and s.qty>0) waiting,bool_or(s.status='보류' and s.qty>0) held
 from product_lot p left join lot_stock s on s.lot_id=p.id and s.lot_kind='제품'
 group by p.work_order_id
), used as (
 select work_order_id,array_agg(distinct lot_no order by lot_no) lots from issued group by work_order_id
), work as (
 select j.request_id,count(*) jobs,count(d.good) reports,sum(d.good) good,sum(p.received) received,
 bool_or(j.artwork_id is not null) design, bool_or(j.has_plate) plate, bool_or(u.lots is not null) material,
 bool_or(d.good is null and (j.status='완료' or j.planned_on<current_date or r.days<0)) nodaily,
 bool_or(d.good is not null and u.lots is null) noissue,
 bool_or(coalesce(d.good,0)<>coalesce(p.received,0)) gap,
 bool_or(p.received>0 and pl.lots is null) nolot,
 bool_or(pl.waiting) waiting,bool_or(pl.held) held,
 jsonb_agg(jsonb_build_object('no',j.work_order_no,'qty',j.qty,'good',d.good,'received',p.received,
 'products',case when %(products)s then pl.lots end,'materials',case when %(materials)s then u.lots end)
 order by j.id) links
 from jobs j join requests r on r.id=j.request_id left join daily d on d.work_order_id=j.id
 left join receipts p on p.work_order_id=j.id left join products pl on pl.work_order_id=j.id
 left join used u on u.work_order_id=j.id group by j.request_id
), ship as (
 select m.rid,sum(m.qty) filter(where m.status='확정') net,
 sum(m.qty) filter(where m.status='확정' and m.occurred<r.due_date+1) ontime,
 bool_or(m.status='확정') confirmed,bool_or(m.status='지시') pending,
 array_agg(distinct m.shipment_no order by m.shipment_no) filter(where %(shipments)s) shipments
 from moves m join requests r on r.id=m.rid group by m.rid
), origins as (
 select distinct o.id, o.request_id, w.request_id original from shipment_order o
 join shipment_line l on l.shipment_order_id=o.id join product_lot p on p.id=l.product_lot_id
 join work_order w on w.id=p.work_order_id where o.status<>'취소'
), uncertain as (
 select id from origins where request_id is null group by id having count(*)>1
)
select r.*,w.design,w.plate,w.material,w.jobs,w.reports,w.good,w.received,w.nodaily,w.noissue,w.gap,w.nolot,w.waiting,w.held,w.links,
 coalesce(s.net,0) net,coalesce(s.ontime,0) ontime,s.confirmed,s.pending,s.shipments,
 r.id in (select request_id from origins where request_id<>original) conflict,
 r.id in (select o.original from origins o join uncertain u on u.id=o.id
          join shipment_adjust a on a.shipment_order_id=o.id where a.product_lot_id is null) ambiguous
from requests r left join work w on w.request_id=r.id left join ship s on s.rid=r.id
order by r.due_date desc,r.id desc
"""


def classify(r, flags):
    r["remaining"] = r["qty"] - r["net"]
    r["stage"] = ("done" if r["remaining"]<=0 else "ship" if r["net"]>0 else
                  "check" if r["received"] else "make" if r["reports"] else "order" if r["jobs"] else "sale")
    r["late"] = r["days"]<0 and r["remaining"]>0
    r["risk"] = r["days"]<0 and r["ontime"]<r["qty"]
    checks = dict(dated=r["registered"]>r["due_date"], dates=r["request_date"]>r["due_date"],
                  nojob=r["status"]!="확인대기" and not r["jobs"],
                  noship=r["days"]<0 and r["received"] and not r["confirmed"],
                  quantity=r["net"]<0 or r["net"]>r["qty"])
    r["issues"] = [key for key in flags if checks.get(key,r.get(key))]
    r["tags"] = [r["stage"], *r["issues"]]
    if r["issues"]:
        r["tags"].append("audit")
    for key in ("late","risk","waiting","held","pending"):
        if r.get(key):
            r["tags"].append(key)


def snapshot(cur, options, access):
    cur.execute("set local time zone 'Asia/Seoul'")
    cur.execute("select current_timestamp as stamp")
    stamp = cur.fetchone()["stamp"]
    kind, q = options["kind"], options["q"]
    where = SEARCH[kind] if q else "true"
    if options["cid"]:
        where = "r.customer_id=%(cid)s"
    cur.execute(SQL.replace("/*SEARCH*/",where),
                dict(q=q, exact=options['exact'], re=intelligence.SAMPLE, sample=options["sample"], cap=LIMIT+1,
                     past=options["past"], use_material=kind=="material" and bool(q),
                     cid=options["cid"], **access))
    rows = cur.fetchall()
    capped = len(rows)>LIMIT
    rows = rows[:LIMIT]
    rules = dict(RULES)
    extra = {}
    if not access["materials"]:
        rules.pop("noissue")
    if not access["products"]:
        rules.pop("nolot")
    if access["quality"]:
        extra.update(waiting="검사대기 재고",held="보류 재고")
    if access["shipments"]:
        extra["pending"]="출하 지시 중"
    if access["materials"]:
        extra["material"]="자재 연결"
    if access["design"]:
        extra["design"]="시안 연결"
    if access["plate"]:
        extra["plate"]="판 사용 기록"
    for row in rows:
        for key in ("waiting","held","pending"):
            if key not in extra:
                row.pop(key,None)
        classify(row,rules)
        row["tags"].extend(k for k in ("design","plate","material") if k in extra and row[k])
    rows.sort(key=lambda r:(not r["late"], r["stage"]=="done",r["due_date"],r["id"]))
    counts = Counter(k for r in rows for k in r["tags"])
    counts["all"] = len(rows)
    labels = {"all":"전체 수주","late":"납기 경과 잔량","risk":"납기 내 미충족","audit":"점검 대상",
              **STAGES,**extra,**{k:v[0] for k,v in rules.items()}}
    selected = options["filter"] if options["filter"] in labels else "all"
    found = [r for r in rows if selected=="all" or selected in r["tags"]]
    pages = max(1,(len(found)+PAGE-1)//PAGE)
    page = min(pages,options["page"])
    mapping = dict(sale="all",order="nojob",make="nodaily",check="gap",ship="pending" if access["shipments"] else "ship",
                   material="material",issue="noissue",design="design",plate="plate",review="audit",trace="conflict")
    badges = {node: key for node,key in mapping.items() if key in labels}
    return dict(badges=badges, stamp=stamp, capped=capped, counts=counts, rules=rules, labels=labels,
                stages=STAGES, extra=extra, selected=selected, total=len(found), page=page, pages=pages,
                rows=found[(page-1)*PAGE:page*PAGE])


def context(request, user):
    if not rbac.can(user,"TRK-010"):
        raise http.forbidden("주문 진행 조회 권한이 필요합니다.")
    kinds = {k:v[0] for k,v in KINDS.items() if rbac.can(user,v[1])}
    args = request.query_params
    kind = args.get("kind","request")
    if kind not in kinds:
        raise http.forbidden("조회할 수 없는 검색 조건입니다.")
    cid = args.get("cid","")
    if cid and "customer" not in kinds:
        raise http.forbidden("거래처 조회 권한이 필요합니다.")
    if cid and not (kind=="customer" and cid.isascii() and cid.isdigit() and len(cid)<=18 and int(cid)>0):
        raise http.validation_error("거래처 번호를 확인하세요.")
    q = args.get("q","").strip()
    if len(q)>150:
        raise http.validation_error("검색어는 150자 이하로 입력하세요.")
    page = args.get("page","1")
    valid_page = page.isascii() and page.isdigit() and 0<len(page)<6 and int(page)>0
    opts = dict(kind=kind,q=q,sample=args.get("sample")=="1",past=args.get("period")=="past",
                cid=int(cid) if cid else None, exact=kind!="customer" and bool(q) and args.get("exact")=="1",
                filter=args.get("filter","all"),page=int(page) if valid_page else 1)
    access = dict(products="product" in kinds, materials="material" in kinds, shipments="shipment" in kinds,
                  design=rbac.can(user,"STD-040"),plate=rbac.can(user,"STD-030"),
                  quality=rbac.can(user,"QC-020") or rbac.can(user,"QC-030"))
    report = planning.analyze(snapshot,opts,access)

    def link(**changes):
        params = dict(view="live", kind=kind,q=q,sample=int(opts["sample"]),
                      period="past" if opts["past"] else "all",filter=opts["filter"])
        if opts["exact"]:
            params["exact"]=1
        if opts["cid"]:
            params["cid"]=opts["cid"]
        if "kind" in changes:
            for key in ("exact","cid","filter","q"):
                params.pop(key,None)
        params.update(changes)
        return "?" + urlencode(params)
    return dict(journey=business_map.explore(user,step="sale"),live=report, opts=opts, kinds=kinds, link=link, limit=LIMIT)
