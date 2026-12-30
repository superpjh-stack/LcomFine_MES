"""엘컴화인 업무 인수인계 지도. 업무상 연결과 데이터베이스 관계를 구분한다."""
from dataclasses import dataclass

from . import nav, rbac


@dataclass(frozen=True)
class Step:
    col: int
    row: int
    title: str
    owner: str
    question: str
    action: str
    evidence: str
    screens: tuple[str, ...]


STEPS = {
    "design": Step(0, 0, "원화·시안 등록", "디자인팀", "고객 원화를 누가 등록하나요?",
        "고객은 디자인팀이나 영업팀에 원화를 전달합니다. 01 디자인팀이 MES에 제품 시안을 등록하고 영업팀이 기본정보를 입력할 수 있도록 전달합니다.",
        "원화 · 시안 차수", ("STD-040",)),
    "sale": Step(0, 1, "제품 기본정보", "영업팀", "시안에 어떤 제품 정보를 연결하나요?",
        "02 영업팀이 원단·업체명·제품명을 입력합니다. 03 디자인팀이 기계명·작업규격·실린더를 설정하고 신규와 시변을 구분합니다.",
        "원단 · 업체명 · 제품명", ("WO-010","TRK-010","TRK-030")),
    "order": Step(1, 1, "기획·생산지시", "생산팀 · 영업팀", "영업팀이 생산지시를 등록할 수 있는 시점은 언제인가요?",
        "신규는 04 공동 기획회의를 거칩니다. 신규와 승인 대상 시변은 05 생산팀의 검토·승인 및 기계 배정 후 06 영업팀이 생산지시와 발주를 등록합니다. 문구·표기사항만 바뀌면 06으로 바로 진행합니다.",
        "변경 범위 · 기획 승인 · 작업지시번호", ("STD-010","WO-020","WO-030","WO-040")),
    "plate": Step(1, 0, "외주·제판·인계", "디자인팀 · 개발실", "인쇄 데이터와 판은 현장까지 어떻게 전달되나요?",
        "07 디자인팀이 최종 데이터를 제작하고 목형·책자·동판·필름 등을 발주합니다. 08 개발실이 제판 후 목형과 표준을 확인합니다. 09 생산순서대로 판을 부착하고 해당 생산기계로 전달합니다.",
        "최종 인쇄 데이터 · 판 · 목형 · 표준", ("STD-030","STD-050")),
    "material": Step(0, 2, "원자재 입고", "생산부", "어떤 자재를 생산에 투입할 수 있나요?",
        "공급사 LOT과 사내 LOT을 연결하고 보관 위치를 기록합니다. 검사 대상은 입고 판정을 확인하고 보류된 자재는 구분합니다.",
        "공급사 LOT · 원자재 LOT · 위치", ("MAT-010","QC-010","INV-010")),
    "issue": Step(1, 2, "자재 불출", "생산부", "이 작업에 실제로 어떤 원자재를 썼나요?",
        "지시번호와 가용 원자재 LOT을 대조해 불출량을 기록합니다. 이 연결을 통해 출하 후에도 사용한 자재를 찾을 수 있습니다.",
        "작업지시번호 · 원자재 LOT · 불출량", ("MAT-020","MAT-040","LOT-010")),
    "make": Step(2, 1, "인쇄·생산", "생산팀", "계획한 수량 중 실제 양품은 얼마나 나왔나요?",
        "10 생산팀이 전달받은 판과 자재를 확인하고 인쇄를 진행합니다. 설비별 생산량·양품·로스를 기록합니다. 검사일보의 불량 사유와 대조한 뒤 제품 입고량을 정합니다.",
        "작업지시번호 · 생산일보 · 검사일보", ("PRD-010","INS-010","WO-040")),
    "check": Step(3, 1, "제품 입고·검사", "생산부", "어느 제품 LOT을 출하할 수 있나요?",
        "양품을 제품 LOT으로 입고하고 판정 결과를 확인합니다. 검사대기·보류 재고와 이미 할당한 수량을 구분해 영업부에 알립니다.",
        "제품 LOT · 검사 판정 · 가용 수량", ("MAT-030","QC-020","INV-010")),
    "ship": Step(4, 1, "출하·납품", "영업부 · 출하실", "주문한 물량이 납품처로 모두 나갔나요?",
        "영업부가 제품 LOT을 배정하면 출하실이 실물과 납품처를 대조해 확정합니다. 부분 출하와 반품·정정은 잔량에 반영해 확인합니다.",
        "출하번호 · 제품 LOT · 확정 수량", ("SHP-010","SHP-020","SHP-030")),
    "claim": Step(4, 0, "고객 클레임", "영업부 · 출하실", "고객이 받은 제품은 어떤 출하 건인가요?",
        "고객이 알려준 납품일과 제품 정보를 출하 이력에서 대조합니다. 출하번호 또는 제품 LOT을 찾아 생산부에 원인 확인을 요청합니다.",
        "납품처 · 출하번호 · 제품 LOT", ("SHP-030","LOT-020")),
    "trace": Step(3, 0, "원인 추적", "생산부 · 출하실", "같은 원자재가 다른 제품에도 쓰였나요?",
        "제품 LOT에서 작업지시와 불출 이력을 거슬러 원자재 LOT을 찾습니다. 그 자재를 다시 정방향으로 추적해 다른 출하 건의 영향 범위를 확인합니다.",
        "제품 LOT → 작업지시 → 원자재 LOT", ("LOT-020","LOT-010","QC-030")),
    "cash": Step(4, 2, "수금 대조", "회계부", "출하한 거래처의 매출과 수금이 맞나요?",
        "ERP 거래처 코드를 연결하고 같은 기간의 매출과 수금을 맞춥니다. 출하 수량과 수금액의 단위가 다르므로 거래처별 잔액과 경과 기간을 따로 확인합니다.",
        "거래처 코드 · ERP 반영 기간 · 미수 잔액", ("COL-070","COL-050","COL-060")),
    "review": Step(3, 2, "경영 판단", "전략부 · 경영진", "어느 문제에 먼저 사람과 시간을 배정할까요?",
        "납기 지연과 미수, 품질 문제를 함께 살펴봅니다. 영향이 큰 건부터 담당 부서와 기한을 정하고 다음 업무 계획에 반영합니다.",
        "목표 대비 실적 · 담당 부서 · 조치 기한", ("RPT-080","RPT-070","MGT-030")),
}

# 앞 단계에서 다음 단계로 전달하는 내용. 점선은 결과를 확인하러 되짚는 관계다.
EDGES = (
    ("sale","order","제품기획과 변경 범위 확인"), ("plate","make","생산기계에 판 전달"),
    ("make","check","생산 실적과 양품"), ("check","ship","출하 가능한 제품 LOT"),
    ("design","sale","등록한 제품 시안"),
    ("order","plate","생산지시 후 최종 데이터 제작"), ("material","issue","사용 가능한 원자재"),
    ("order","issue","작업별 자재 요청"), ("issue","make","불출한 원자재 LOT"),
    ("ship","claim","납품 제품에 대한 문의"), ("claim","trace","문제의 출하번호"),
    ("trace","make","생산 이력 확인"), ("ship","cash","거래처별 출하 내역"),
    ("cash","review","미수와 수금 현황"), ("check","review","품질과 출하 가능 여부"),
    ("review","order","납기 우선순위 재검토"),
)

ROUTES = {
    "whole": ("전체 업무", ()),
    "delivery": ("시안부터 수금까지", ("design","sale","order","plate","make","check","ship","cash")),
    "art": ("신규·시변 절차", ("design","sale","order","plate","make")),
    "stock": ("자재의 이동", ("material","issue","make","check","ship")),
    "return": ("클레임 역추적", ("claim","trace","make","issue","material")),
    "delay": ("납기 지연 대응", ("check","review","order","plate","make")),
}


def explore(user, route=None, step=None):
    route = route if route in ROUTES else "whole"
    trail = ROUTES[route][1]
    selected = step if step in (trail or STEPS) else (trail[0] if trail else "sale")
    near, links = [], []
    pairs = list(zip(trail, trail[1:]))
    for src, dst, label in EDGES:
        reverse = (dst, src) in pairs
        active = (reverse or (src, dst) in pairs) if trail else selected in (src, dst)
        links.append(dict(src=src, dst=dst, text=label, active=active, reverse=reverse))
        if selected in (src, dst):
            near.append(dict(key=dst if src == selected else src,
                             outgoing=(src == selected) != reverse, text=label))
    screens = [nav.by_id(sid) for sid in STEPS[selected].screens if rbac.can(user,sid)]
    return dict(steps=STEPS, routes=ROUTES, route=route, trail=trail, selected=selected,
                current=STEPS[selected], links=links, near=near, screens=screens)
