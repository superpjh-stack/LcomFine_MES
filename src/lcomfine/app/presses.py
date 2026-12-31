"""후렉소 8대 공통 입력. m와 기존 일보 수량을 구분하고 원본별 시각을 보존한다."""
from datetime import datetime, timedelta, timezone
from math import ceil, isfinite
import json
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

KST = ZoneInfo("Asia/Seoul")
PRESSES = {f"{brand}{n}":f"{model} · {n}호기" for brand, model in
           (("갈루스","Gallus EMS 430"),("닐피터","Nilpeter FA 17")) for n in range(1,5)}
SOURCES = dict(maker="제조사",encoder="엔코더",sensor="독립 센서",qc="검수",manual="작업자")
STATES = ("가동","정지","대기","에러")
NUMBERS = dict(speed="인쇄 속도 (m/min)",unwind="언와인더 잔량 (m)",rewind="리와인더 권취량 (m)",
               travel="누적 이송 (m)",used="작업 사용량 (m)",good="양품 (m)",target="목표 양품 (m)",
               setup_loss="준비 로스 (m)",loss="생산 로스 (m)",colors="도수")
TIMES = dict(start="작업 시작",change="잡체인지 시작",printing="생산 개시",end="작업 종료")
LABELS = dict(state="가동 상태",job="Job Name",**NUMBERS,**TIMES,tensions="구간별 장력",stations="유니트별 인쇄조건")
FAST = {"state","speed","unwind","rewind","travel","used","good","tensions"}
MAX_AGE = 120
ALLOWED = {"encoder":{"speed","unwind","rewind","travel","used"},
           "sensor":{"speed","unwind","rewind","travel","used","tensions","state"},
           "qc":{"good","loss","setup_loss"}}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def number(value, name):
    check(isinstance(value,(float,int,str)) and not isinstance(value,bool), name+" 숫자 필요")
    try:
        n=float(value)
    except (ValueError,OverflowError):
        raise ValueError(name+" 숫자 오류") from None
    check(isfinite(n) and 0<=n<=1e12, name+" 범위 오류")
    return n


def timestamp(raw):
    check(isinstance(raw,str),"시각 형식 오류")
    try:
        t=datetime.fromisoformat(raw)
    except ValueError:
        raise ValueError("ISO 8601 시각을 입력하세요.") from None
    check(t.tzinfo is not None,"시각에는 시간대가 필요합니다.")
    return t.astimezone(KST)


def clean(raw, source, observed):
    check(isinstance(raw,dict) and raw and set(raw)<=set(LABELS),"수집 항목을 확인하세요.")
    check(set(raw)<=ALLOWED.get(source,set(LABELS)), "해당 출처에서 측정할 수 없는 항목입니다.")
    data={}
    for key,value in raw.items():
        if key in NUMBERS:
            n=number(value,LABELS[key])
            if key=="colors":
                check(n.is_integer() and 1<=n<=100,"도수는 1~100 정수입니다.")
                n=int(n)
            if key=="target":
                check(n>0,"목표 길이는 양수여야 합니다.")
            data[key]=n
        elif key in TIMES:
            t=timestamp(value)
            check(t<=observed,"관측시각 이후 작업시간입니다.")
            data[key]=t.isoformat()
        elif key in ("stations","tensions"):
            check(isinstance(value,list) and 0<len(value)<=100,"구간·유니트 목록을 확인하세요.")
            out={}
            identity="zone" if key=="tensions" else "station"
            for row in value:
                required={identity,"unit"}|({"actual","set"} if key=="tensions" else {"color","pressure"})
                check(isinstance(row,dict) and set(row)==required, "장력·인압 필드를 확인하세요.")
                for field in required & {identity,"unit","color"}:
                    check(isinstance(row[field],str) and 0<len(row[field].strip())<=80,"구간·유니트·단위·색상이 필요합니다.")
                label=row[identity].strip()
                check(label not in out,"중복 구간 또는 유니트입니다.")
                out[label]=dict(row)
                for k in required & {"actual","set","pressure"}:
                    out[label][k]=number(row[k],k)
            data[key]=list(out.values())
        elif key=="state":
            check(value in STATES,"잘못된 설비 상태입니다.")
            data[key]=value
        else:
            check(isinstance(value,str) and 0<len(value.strip())<=160,"작업명을 확인하세요.")
            data[key]=value.strip()
    return data


def ingest(cur, frame, source, actor):
    check(source in SOURCES and isinstance(frame,dict),"출처를 확인하세요.")
    check(set(frame)<={"equipment","work_order_no","observed_at","event_key","readings"},"프레임 항목 오류")
    eq=frame.get("equipment")
    check(isinstance(eq,str) and eq in PRESSES,"등록된 후렉소 8대만 지원합니다.")
    token=frame.get("event_key")
    check(isinstance(token,str) and 0<len(token.strip())<=120,"이벤트 ID가 필요합니다.")
    at=timestamp(frame.get("observed_at"))
    check(at<=datetime.now(timezone.utc),"미래 관측시각입니다.")
    check(r"\u0000" not in json.dumps(frame), "제어문자는 저장할 수 없습니다.")
    values=clean(frame.get("readings"),source,at)
    check(chr(0) not in str(token) and chr(0) not in str(frame.get("work_order_no","")), "제어문자 오류")
    no=frame.get("work_order_no")
    wid=None
    if no is None:
        check(set(values)<={"state","speed","unwind","rewind","travel","tensions"},
              "작업 데이터에는 작업지시번호가 필요합니다.")
    else:
        check(isinstance(no,str) and no.strip(),"작업지시번호가 필요합니다.")
        cur.execute("""select w.id,w.equipment_code,w.status from work_order w
                       where w.work_order_no=%s for share""",(no,))
        work=cur.fetchone()
        check(work and work["equipment_code"]==eq and work["status"] in ("발행","진행"),
              "해당 설비에 배정된 발행·진행 지시가 필요합니다.")
        wid=work["id"]
    cur.execute("select pg_advisory_xact_lock(hashtext(%s))",("press:"+eq,))
    if set(values)&set(TIMES):
        times=latest(cur,eq,wid,at)[0]
        times.update(values)
        timeline=[timestamp(times[k]) for k in ("start","printing","end") if k in times]
        check(timeline==sorted(timeline) and ("change" not in times or "printing" not in times or timestamp(times["change"])<=timestamp(times["printing"])),"잡체인지·시작·생산 개시·종료 순서를 확인하세요.")
    cur.execute("""insert into press_event(equipment_code,work_order_id,observed_at,source,event_key,readings,created_by)
                   values (%s,%s,%s,%s,%s,%s,%s) on conflict do nothing returning id""",
                (eq,wid,at,source,token,Jsonb(values),actor))
    if cur.fetchone():
        return True
    cur.execute("""select 1 from press_event where equipment_code=%s and source=%s and event_key=%s
                   and work_order_id is not distinct from %s and readings=%s and observed_at=%s""",
                (eq,source,token,wid,Jsonb(values),at))
    check(cur.fetchone(),"이미 사용한 이벤트 ID의 내용이 다릅니다.")
    return False


def latest(cur, eq, wid, now):
    # 항목별 최근값. 신선한 값 중 장비 우선, 품질 수치는 검수 확정값 우선.
    cur.execute("""select distinct on (k) k,v,e.source,e.observed_at
        from press_event e cross join lateral jsonb_each(e.readings) f(k,v)
        where work_order_id is not distinct from %s and equipment_code=%s and observed_at<=%s
        order by k,(observed_at>=%s) desc,
          case when k='state' then observed_at end desc,
          case when k in ('good','loss','setup_loss') and source='qc' then 0
               when source='maker' then 1 when source='manual' then 3 else 2 end,
          observed_at desc,id desc""",(wid,eq,now,now-timedelta(seconds=MAX_AGE)))
    info={r["k"]:r for r in cur.fetchall()}
    return {k:r["v"] for k,r in info.items()},info


def snapshot(cur, eq, wid=None, now=None):
    now=now or datetime.now(KST)
    cur.execute("""select w.id,w.work_order_no,i.item_name,i.id as item_id,e.observed_at,w.status,w.equipment_code
         from press_event e left join work_order w on w.id=e.work_order_id left join item i on i.id=w.item_id
         where e.equipment_code=%s and e.observed_at<=%s and (%s::bigint is null or w.id=%s)
         order by e.observed_at desc,e.id desc limit 1""",(eq,now,wid,wid))
    job=cur.fetchone()
    if not job:
        return None
    values,info=latest(cur,eq,job["id"],now)
    stale={k for k in FAST if k in info and (now-info[k]["observed_at"]).total_seconds()>MAX_AGE}
    state="미수집" if "state" not in values else "수신 지연" if "state" in stale else values["state"]
    active=job["status"] in ("진행","발행") and job["equipment_code"]==eq and not values.get("end")
    if job["id"] and not active:
        state="종료·배정 해제"
    eta=minutes=remaining=None
    if {"target","good"}<=values.keys():
        remaining=max(0,values["target"]-values["good"])
        if active and state=="가동" and not stale & {"good","speed"} and values.get("speed",0)>0 and remaining:
            duration=remaining/values["speed"]
            minutes=ceil(duration) if duration<=525600 else 525601
            if minutes<=525600:
                eta=now+timedelta(minutes=minutes)
            else:
                minutes=None
    if wid is not None:
        # 이전 작업을 열었을 때 현재 가동 중인 것처럼 예측하지 않는다.
        eta=minutes=None
    return dict(job=job,data=values,info=info,stale=stale,state=state,eta=eta,minutes=minutes,remaining=remaining)


def durations(cur, eq, wid):
    cur.execute("""with cutoff as (
        select coalesce((select (readings->>'end')::timestamptz from press_event
          where equipment_code=%s and work_order_id=%s and readings ? 'end'
          order by observed_at desc,id desc limit 1), now()) as until
    ), raw as (
        select observed_at t,readings->>'state' s,id,work_order_id wid,until
          from press_event cross join cutoff
         where equipment_code=%s and readings ? 'state' and observed_at<=until
    ), spans as (
        select *,lag(s) over w prev,lag(wid) over w prev_id,lead(t) over w nxt
          from raw window w as (order by t,id)
    ) select s,sum(least(extract(epoch from (coalesce(nxt,until)-t)),%s)) seconds,
             count(*) filter(where prev is distinct from s or prev_id is distinct from wid) entries
        from spans where wid=%s group by s""",(eq,wid,eq,MAX_AGE,wid))
    return {r["s"]:r for r in cur.fetchall()}
