"""업무 온톨로지 — 공통 참고 페이지 `/guide/ontology` 의 데이터 한 곳 (D-539 · 「업무별 유스케이스」 옆).

정본 화면(70)이 아니다 — `/guide/usecases` 와 같이 nav 화면 · 권한 칸 · 기능 목록에 넣지 않는다(G-01~G-03 기대값 불변).
읽기만 한다. 어떤 업무 표에도 쓰지 않는다.

지식그래프의 네 가지 마디(class)와 관계(predicate):

  부서 ──처리(W) · 조회(R)──▶ 화면          운영 권한 표 `sys_permission`(rbac.level) 에서 계산한다
  화면 ──쓴다──▶ 업무 객체                    그 화면 기능의 「쓰는 테이블」(contracts/function-list.md) 에서 계산한다
  화면 ──본다──▶ 업무 객체                    같은 영역(대메뉴 코드)의 테이블 + 아래 `READS`(조회 화면이 읽는 객체 — 손으로 적는다)
  화면 ──다음 화면──▶ 화면                    아래 `NEXT` — 화면에 실제로 있는 바로가기(소스 파일에 대상 화면 ID 가 있다)
  업무 객체 ──관계──▶ 업무 객체               아래 `RELATIONS` — 근거 FK(테이블 · 컬럼 → 참조 테이블)를 함께 적는다

`tests/test_arch_ontology.py` 가 RELATIONS 의 FK 가 `schema.sql` 에 있는지, NEXT 의 바로가기가 그 소스에 있는지,
ENTITIES 의 테이블이 `db-schema.md` 에 있는지 대조한다. 맞지 않게 되면 그 테스트가 떨어진다.

부서별 점검(`REVIEWS`)은 영업부 → 생산부 → … 순서로 하나씩 채운다. 점검이 끝난 부서는 변경 보고서(독립 HTML)를 함께 남긴다.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import contracts, nav, rbac

PATH = "/guide/ontology"
TITLE = "업무 온톨로지"


@dataclass(frozen=True)
class Entity:
    key: str
    name: str
    tables: tuple[str, ...]
    desc: str


#: 업무 객체 — 업무 흐름 순서(수주 → … → 수금)로 적는다. 그래프의 객체 열도 이 순서다.
ENTITIES: tuple[Entity, ...] = (
    Entity("customer", "거래처", ("customer", "customer_ship_to", "customer_item_name"), "발주하는 곳 · 납품처 · 고객사 발주명"),
    Entity("item", "품목", ("item",), "제품 · 원자재 · 부자재"),
    Entity("sample", "표준견본서", ("sample_sheet",), "제품별 견본 기준"),
    Entity("request", "생산의뢰", ("production_request",), "수주 — 의뢰번호가 전 흐름의 연결 키"),
    Entity("order", "생산지시", ("work_order", "work_sequence"), "의뢰를 설비 · 수량으로 지시"),
    Entity("mlot", "원자재 LOT", ("material_receipt", "material_lot"), "입고된 원자재의 LOT"),
    Entity("issue", "불출", ("material_issue", "material_issue_line"), "지시에 원자재 LOT 를 내어 줌"),
    Entity("daily", "생산일보", ("production_daily",), "지시별 생산 실적"),
    Entity("inspect", "검사일보", ("inspection_daily",), "지시별 공정 검사 기록"),
    Entity("plot", "제품 LOT", ("product_lot", "product_receipt"), "제품 입고로 생긴 LOT"),
    Entity("judge", "판정", ("product_inspection", "incoming_inspection"), "LOT 의 합격 · 불합격 (재판정 포함)"),
    Entity("stock", "재고", ("lot_stock", "stock_move", "stock_adjust"), "LOT · 위치별 재고와 할당"),
    Entity("ship", "출하", ("shipment_order", "shipment_line", "shipment_adjust"), "출하 지시 → 출하 확정 · 반품 · 정정"),
    Entity("collect", "수금 회차", ("erp_upload_batch", "erp_upload_row", "erp_customer_map"), "ERP 수금현황 업로드 회차"),
    Entity("risk", "위험·조치", ("management_issue", "management_action"), "경영 위험과 담당 조치"),
)
ENTITY = {e.key: e for e in ENTITIES}
_TABLE_ENTITY = {t: e.key for e in ENTITIES for t in e.tables}


@dataclass(frozen=True)
class Relation:
    src: str
    verb: str
    dst: str
    fk: tuple[str, str, str]   # (테이블, 컬럼, 참조 테이블) — 이 관계의 근거. 다형 참조는 참조 테이블 대신 "lot_kind"


RELATIONS: tuple[Relation, ...] = (
    Relation("customer", "발주한다", "request", ("production_request", "customer_id", "customer")),
    Relation("item", "의뢰 제품이다", "request", ("production_request", "item_id", "item")),
    Relation("item", "견본 기준을 갖는다", "sample", ("sample_sheet", "item_id", "item")),
    Relation("request", "지시로 이어진다", "order", ("work_order", "request_id", "production_request")),
    Relation("order", "원자재를 불출받는다", "issue", ("material_issue_line", "work_order_id", "work_order")),
    Relation("mlot", "불출된다", "issue", ("material_issue_line", "material_lot_id", "material_lot")),
    Relation("order", "생산일보를 남긴다", "daily", ("production_daily", "work_order_id", "work_order")),
    Relation("order", "검사일보를 남긴다", "inspect", ("inspection_daily", "work_order_id", "work_order")),
    Relation("order", "제품 LOT 를 낳는다", "plot", ("product_lot", "work_order_id", "work_order")),
    Relation("plot", "판정받는다", "judge", ("product_inspection", "product_lot_id", "product_lot")),
    Relation("mlot", "입고검사를 받는다", "judge", ("incoming_inspection", "material_lot_id", "material_lot")),
    Relation("plot", "재고로 놓인다", "stock", ("lot_stock", "lot_id", "lot_kind")),
    Relation("plot", "출하에 할당된다", "ship", ("shipment_line", "product_lot_id", "product_lot")),
    Relation("request", "출하로 끝난다", "ship", ("shipment_order", "request_id", "production_request")),
    Relation("customer", "출하를 받는다", "ship", ("shipment_order", "customer_id", "customer")),
    Relation("customer", "수금이 대응된다", "collect", ("erp_customer_map", "customer_id", "customer")),
)

#: 조회 화면이 읽는 업무 객체 — 쓰는 테이블이 없는 화면(TRK · LOT · RPT 등)과 다른 영역을 읽는 화면만 적는다.
READS: dict[str, tuple[str, ...]] = {
    "HOME-010": ("request", "ship", "plot"),
    "WO-040": ("order", "daily", "inspect"),
    "SHP-010": ("request", "stock"),
    "TRK-010": ("request", "order", "plot", "ship"),
    "TRK-020": ("request", "ship"),
    "TRK-030": ("customer", "request", "ship", "collect"),
    "LOT-010": ("mlot", "issue", "order", "plot", "ship"),
    "LOT-020": ("ship", "plot", "order", "issue", "mlot"),
    "QC-030": ("judge",),
    "RPT-010": ("request",),
    "RPT-020": ("order", "daily"),
    "RPT-030": ("judge", "inspect"),
    "RPT-040": ("stock",),
    "RPT-050": ("ship",),
    "RPT-060": ("collect",),
    "RPT-070": ("request", "order", "plot", "ship", "collect"),
    "RPT-080": ("request", "order", "judge", "stock", "ship", "collect"),
    "COL-070": ("ship", "collect"),
}


@dataclass(frozen=True)
class Next:
    src: str          # 화면 ID
    dst: str          # 화면 ID
    label: str        # 바로가기 단추 · 링크 이름
    source: str       # 바로가기가 있는 소스(app/ 아래) — 테스트가 path_of('dst') 를 찾는다


#: 화면에 있는 「다음 화면」 바로가기 — 업무가 이어지는 방향. 부서마다 점검하며 늘린다.
NEXT: tuple[Next, ...] = (
    Next("MAT-010", "QC-010", "입고 LOT 검사", "templates/mat/receipts.html"),
    Next("MAT-010", "INV-010", "위치별 재고", "templates/mat/receipts.html"),
    Next("QC-010", "QC-030", "입고 LOT 판정 이력", "templates/qc/incoming.html"),
    Next("QC-010", "LOT-010", "입고 LOT 사용처", "templates/qc/incoming.html"),
    Next("QC-020", "LOT-020", "출하와 원자재 추적", "templates/qc/product.html"),
    Next("QC-010", "INV-010", "판정 LOT 재고", "templates/qc/incoming.html"),
    Next("INV-010", "QC-020", "보류 제품 판정 확인", "templates/inv/stock.html"),
    Next("INV-010", "QC-010", "입고검사와 보류 판정 확인", "templates/inv/stock.html"),
    Next("INV-010", "MAT-020", "선택 위치에서 불출", "templates/inv/stock.html"),
    Next("MAT-020", "INV-010", "위치별 재고 확인", "templates/mat/issues.html"),
    Next("HOME-010", "MAT-020", "불출 대기 지시", "routers/home.py"),
    Next("WO-020", "STD-010", "사양 개정 이력", "templates/wo/orders.html"),
    Next("WO-020", "STD-040", "시안 비교", "templates/wo/orders.html"),
    Next("WO-020", "STD-030", "제품별 판 관리", "templates/wo/orders.html"),
    Next("WO-020", "PRD-010", "지시서 작업 자료", "templates/wo/orders.html"),
    Next("PRD-010", "STD-030", "판 사용 기록", "templates/prd/daily.html"),
    Next("STD-030", "WO-020", "사용 지시 조회", "templates/std/plates.html"),
    Next("WO-020", "MAT-020", "자재 불출", "templates/wo/orders.html"),
    Next("MAT-020", "WO-020", "생산지시서 보기", "templates/mat/issues.html"),
    Next("HOME-010", "PRD-010", "일보 미입력 지시", "routers/home.py"),
    Next("PRD-010", "MAT-020", "불출 내역 확인", "templates/prd/daily.html"),
    Next("MAT-030", "PRD-010", "생산일보 확인", "templates/mat/product_receipts.html"),
    Next("MAT-030", "QC-020", "제품 LOT 검사", "templates/mat/product_receipts.html"),
    Next("QC-020", "MAT-030", "지시별 입고 내역", "templates/qc/product.html"),
    Next("PRD-010", "MAT-030", "제품 입고", "templates/prd/daily.html"),
    Next("MAT-020", "PRD-010", "생산일보 입력", "templates/mat/issues.html"),
    Next("HOME-010", "WO-020", "확정 의뢰 지시서 작성", "routers/home.py"),
    Next("HOME-010", "WO-010", "의뢰 확인", "routers/home.py"),
    Next("HOME-010", "SHP-010", "출하 지시 (판정 끝난 LOT)", "routers/home.py"),
    Next("HOME-010", "TRK-020", "납기 현황", "routers/home.py"),
    Next("BAS-020", "TRK-030", "거래처 종합 보기", "templates/bas/customers.html"),
    Next("WO-010", "SHP-010", "출하 지시", "templates/wo/requests.html"),
    Next("WO-010", "TRK-010", "진행 보기", "templates/wo/requests.html"),
    Next("WO-010", "WO-020", "지시서 작성", "templates/wo/requests.html"),
    Next("WO-030", "WO-040", "지시별 공정상태", "templates/wo/sequence.html"),
    Next("WO-040", "WO-030", "설비 순서", "templates/wo/status.html"),
    Next("WO-040", "PRD-030", "지시별 일보 현황", "templates/wo/status.html"),
    Next("PRD-030", "WO-040", "공정상태 보기", "templates/prd/status.html"),
    Next("PRD-030", "PRD-010", "일보 열기", "templates/prd/status.html"),
    Next("WO-040", "TRK-010", "진행 보기", "templates/wo/status.html"),
    Next("INV-010", "INV-020", "이동·분할 및 이력", "templates/inv/stock.html"),
    Next("INV-010", "INV-030", "실사·조정 및 이력", "templates/inv/stock.html"),
    Next("INV-010", "LOT-010", "사용처 추적", "templates/inv/stock.html"),
    Next("INV-010", "LOT-020", "원자재 역추적", "templates/inv/stock.html"),
    Next("INV-020", "INV-010", "원 LOT와 도착 재고", "templates/inv/moves.html"),
    Next("INV-020", "INV-030", "도착 위치 실사", "templates/inv/moves.html"),
    Next("INV-030", "INV-010", "현재 재고 확인", "templates/inv/adjustments.html"),
    Next("INV-030", "INV-020", "이동 이력", "templates/inv/adjustments.html"),
    Next("INV-010", "SHP-010", "출하 지시", "templates/inv/stock.html"),
    Next("SHP-010", "INV-010", "위치별 재고 확인", "templates/shp/orders.html"),
    Next("SHP-010", "SHP-020", "출하 확정", "templates/shp/orders.html"),
    Next("SHP-010", "TRK-010", "이 의뢰 진행 보기 (재고 없음)", "templates/shp/orders.html"),
    Next("SHP-030", "INV-010", "출하 위치의 현재 재고", "templates/shp/history.html"),
    Next("SHP-030", "TRK-010", "의뢰번호 → 주문 진행", "templates/shp/history.html"),
    Next("SHP-030", "LOT-020", "역추적", "templates/shp/history.html"),
    Next("TRK-010", "SHP-010", "출하 지시 작성", "templates/trk/_order_detail.html"),
    Next("TRK-010", "WO-010", "생산의뢰 확인·수정", "templates/trk/_order_detail.html"),
    Next("TRK-010", "TRK-030", "거래처 종합 보기", "templates/trk/_order_detail.html"),
    Next("TRK-020", "SHP-010", "출하 지시 (제품 입고까지 온 의뢰)", "templates/trk/due.html"),
    Next("TRK-020", "WO-010", "의뢰 확인 (의뢰 단계)", "templates/trk/due.html"),
    Next("TRK-020", "TRK-010", "진행 보기", "templates/trk/due.html"),
    Next("TRK-030", "TRK-010", "주문 진행", "templates/trk/customers.html"),
    Next("RPT-010", "WO-010", "미착수 의뢰 → 생산의뢰서", "templates/rpt/orders.html"),
    Next("RPT-050", "TRK-010", "의뢰번호 → 주문 진행", "templates/rpt/shipment.html"),
    Next("RPT-050", "SHP-030", "출하 번호 → 출하 이력", "templates/rpt/shipment.html"),
    Next("RPT-070", "TRK-010", "수주 → 주문 진행", "routers/rpt.py"),
    # 회계부 — ERP 올리기 → 오류 · 미연결 정리 → 수금 확인 → 미수 · 연령 → 출하와 대조 → 거래처 종합
    Next("HOME-010", "COL-030", "미매핑 ERP 거래처", "routers/home.py"),
    Next("HOME-010", "COL-020", "업로드 오류 행", "routers/home.py"),
    Next("HOME-010", "COL-060", "90일 초과 미수", "routers/home.py"),
    Next("COL-010", "COL-030", "미연결 거래처 코드 정리", "templates/col/uploads.html"),
    Next("COL-010", "COL-040", "수금 현황 확인", "templates/col/uploads.html"),
    Next("COL-010", "COL-050", "거래처별 미수 확인", "templates/col/uploads.html"),
    Next("COL-020", "COL-030", "거래처 코드 연결", "templates/col/history.html"),
    Next("COL-040", "COL-050", "거래처 → 미수 잔액", "templates/col/collections.html"),
    Next("COL-040", "COL-020", "회차 번호 → 업로드 이력", "templates/col/collections.html"),
    Next("COL-050", "COL-040", "수금 내역", "templates/col/receivables.html"),
    Next("COL-050", "COL-060", "연령", "templates/col/receivables.html"),
    Next("COL-050", "TRK-030", "거래처 종합", "templates/col/receivables.html"),
    Next("COL-060", "COL-040", "수금 내역 (90일 초과 거래처)", "templates/col/aging.html"),
    Next("COL-060", "COL-070", "출하 대비 수금 (90일 초과 거래처)", "templates/col/aging.html"),
    Next("COL-060", "TRK-030", "거래처 종합 (90일 초과 거래처)", "templates/col/aging.html"),
    Next("COL-060", "COL-050", "거래처 → 미수 잔액", "templates/col/aging.html"),
    Next("COL-070", "SHP-030", "그 달의 출하 이력", "templates/col/shipment_vs_collection.html"),
    Next("COL-070", "COL-040", "그 달의 수금 내역", "templates/col/shipment_vs_collection.html"),
    Next("COL-070", "COL-050", "거래처 → 미수 잔액", "templates/col/shipment_vs_collection.html"),
    Next("RPT-060", "COL-060", "90일 초과 거래처 → 미수 연령", "templates/rpt/collection.html"),
    Next("TRK-030", "COL-040", "이 거래처 수금 내역", "templates/trk/customers.html"),
    Next("TRK-030", "COL-050", "거래처별 미수에서 보기", "templates/trk/customers.html"),
    # 출하실 — 출하 지시 확인 → 출하 확정(판정 · 재고 대조) → 이력 · 반품·정정 → 역추적 · 거래처 · 수금 대조
    Next("HOME-010", "SHP-020", "출하 지시 대기", "routers/home.py"),
    Next("SHP-020", "QC-020", "이 LOT 판정 보기 (확정 불가 LOT)", "templates/shp/_review.html"),
    Next("SHP-020", "INV-010", "이 LOT 재고 보기 (확정 불가 LOT)", "templates/shp/_review.html"),
    Next("SHP-020", "SHP-010", "할당 수정 — 다른 LOT로 바꾸기", "templates/shp/_review.html"),
    Next("SHP-020", "TRK-010", "의뢰번호 → 주문 진행", "templates/shp/confirm.html"),
    Next("SHP-020", "SHP-030", "확정한 출하 → 출하 이력", "templates/shp/confirm.html"),
    Next("SHP-020", "LOT-020", "확정한 출하 → 역추적", "templates/shp/confirm.html"),
    Next("SHP-030", "SHP-020", "반품·정정 등록", "templates/shp/history.html"),
    Next("SHP-030", "TRK-030", "거래처 종합", "templates/shp/history.html"),
    Next("SHP-030", "COL-070", "그 달 출하 대비 수금", "templates/shp/history.html"),
    Next("SHP-010", "SHP-030", "확정된 출하 → 출하 이력", "templates/shp/orders.html"),
    Next("LOT-010", "SHP-020", "출하 후 불합격 → 반품·정정", "templates/lot/forward.html"),
    Next("LOT-020", "SHP-030", "확정 출하 상세", "templates/lot/backward.html"),
    Next("LOT-020", "QC-030", "원 제품 LOT 검사 이력", "templates/lot/backward.html"),
    Next("LOT-020", "TRK-010", "생산의뢰별 주문 진행", "templates/lot/backward.html"),
    Next("LOT-020", "QC-020", "원 제품 LOT 판정", "templates/lot/backward.html"),
    Next("LOT-020", "WO-020", "생산지시서", "templates/lot/backward.html"),
    Next("LOT-020", "SHP-020", "출하 후 불합격 → 반품·정정", "templates/lot/backward.html"),
    # 전략부 — 경영 요약 → 영역별 리포트 → 원인 화면 → 위험·조치 → 목표 · 경보기준
    Next("HOME-010", "RPT-080", "이상 요약", "routers/home.py"),
    Next("RPT-080", "RPT-010", "수주 리포트", "templates/rpt/summary.html"),
    Next("RPT-080", "RPT-020", "생산 리포트", "templates/rpt/summary.html"),
    Next("RPT-080", "RPT-070", "수주별로 보기", "templates/rpt/summary.html"),
    Next("RPT-080", "MGT-040", "재무자료 업로드", "templates/rpt/summary.html"),
    Next("RPT-080", "MGT-030", "위험 → 조치 배정 · 진행", "templates/rpt/_d.html"),
    Next("RPT-010", "TRK-030", "거래처 상위 → 거래처 종합", "templates/rpt/orders.html"),
    Next("PRD-020", "PRD-040", "당일 전체 설비 로스", "templates/prd/daily_print.html"),
    Next("PRD-040", "RPT-020", "같은 기간 생산 리포트", "templates/prd/loss_rate.html"),
    Next("RPT-020", "PRD-040", "지시별 생산 로스", "templates/rpt/production.html"),
    Next("RPT-020", "RPT-030", "불량유형 분석", "templates/rpt/production.html"),
    Next("RPT-030", "RPT-020", "같은 기간 생산 리포트", "templates/rpt/quality.html"),
    Next("RPT-020", "PRD-030", "지시번호 → 생산일보현황", "templates/rpt/production.html"),
    Next("RPT-030", "QC-030", "불합격 · 재판정 LOT → 검사 이력", "templates/rpt/quality.html"),
    Next("RPT-030", "INS-040", "구간별 지시 대비 검사", "templates/rpt/quality.html"),
    Next("RPT-030", "INS-030", "지시번호·불량유형 → 검사일보현황", "templates/rpt/quality.html"),
    Next("RPT-040", "INV-010", "LOT → LOT별 재고", "templates/rpt/inventory.html"),
    Next("MGT-030", "RPT-080", "경영 요약 — 위험 Top 5", "templates/mgt/issues.html"),
    Next("MGT-030", "MGT-020", "경보기준 — 주의 · 위험 조건", "templates/mgt/issues.html"),
    Next("MGT-010", "RPT-080", "경영 요약에서 결과 보기", "templates/mgt/targets.html"),
    Next("MGT-010", "MGT-020", "경보기준 — 이탈 조건 정하기", "templates/mgt/targets.html"),
    Next("MGT-010", "MGT-030", "위험·조치", "templates/mgt/targets.html"),
    Next("MGT-020", "RPT-080", "경영 요약에서 결과 보기", "templates/mgt/thresholds.html"),
    Next("MGT-020", "MGT-010", "경영목표", "templates/mgt/thresholds.html"),
    Next("MGT-020", "MGT-030", "위험·조치", "templates/mgt/thresholds.html"),
    # 경영진 — 경영 요약 → 수주별 진행현황 → 주문 · 거래처 → 위험·조치 (거의 조회만)
    Next("RPT-080", "MGT-010", "경영목표 (달성률의 기준)", "templates/rpt/summary.html"),
    Next("RPT-080", "MGT-020", "경보기준 (주의 · 위험의 기준)", "templates/rpt/summary.html"),
    Next("RPT-080", "TRK-020", "납기 위험 예측 → 납기 현황", "templates/rpt/summary.html"),
    Next("RPT-080", "RPT-030", "품질 불량 Pareto → 품질 리포트", "templates/rpt/summary.html"),
    Next("RPT-070", "COL-050", "거래처·월별 수금 → 거래처별 미수", "templates/rpt/order_flow.html"),
    Next("RPT-060", "COL-050", "출하 대비 수금 거래처 → 거래처별 미수", "templates/rpt/collection.html"),
    Next("PRP-010", "PRD-030", "설비별 월간 일보", "templates/prp/utilization.html"),
    Next("PRP-020", "PRD-030", "설비별 생산일보", "templates/prp/machines.html"),
    Next("PRP-030", "MAT-040", "완료 수량의 제품 입고 내역", "templates/prp/completion.html"),
    Next("MAT-040", "PRP-030", "거래처 완료집계", "templates/mat/history.html"),
    Next("INS-020", "INS-030", "당일 불량유형 보기", "templates/ins/daily_print.html"),
    Next("PRP-030", "TRK-030", "거래처 → 거래처 종합", "templates/prp/completion.html"),
    # 디자인·개발실 — 생산의뢰 확인 → 시안 등록 → 판 등록 · 사용 → 사양 확인 → 주문 진행 (한 제품을 들고 오간다)
    Next("HOME-010", "STD-040", "시안 미등록 의뢰", "routers/home.py"),
    Next("HOME-010", "STD-030", "판 준비 필요 지시", "routers/home.py"),
    Next("WO-010", "STD-040", "시안 (그 의뢰의 제품)", "templates/wo/requests.html"),
    Next("WO-010", "STD-030", "판 (그 의뢰의 제품)", "templates/wo/requests.html"),
    Next("TRK-010", "STD-040", "이 제품 시안", "templates/trk/_order_detail.html"),
    Next("TRK-010", "STD-030", "이 제품 판", "templates/trk/_order_detail.html"),
    Next("STD-040", "WO-010", "이 제품의 생산의뢰", "templates/std/artworks.html"),
    Next("STD-040", "STD-030", "같은 제품의 판", "templates/std/_rel.html"),
    Next("STD-040", "STD-010", "같은 제품의 사양", "templates/std/_rel.html"),
    Next("STD-030", "STD-040", "같은 제품의 시안", "templates/std/_rel.html"),
    Next("STD-030", "STD-010", "같은 제품의 사양", "templates/std/_rel.html"),
    Next("STD-010", "STD-040", "같은 제품의 시안", "templates/std/_rel.html"),
    Next("STD-010", "STD-030", "같은 제품의 판", "templates/std/_rel.html"),
    # 생산부 — 생산일보 → 검사일보 → 제품 입고 → 판정, 로스율 두 화면, 검사 이력에서 다음 일로 (검사 쪽 길)
    Next("PRD-010", "INS-010", "검사일보 입력 (저장 직후)", "templates/prd/daily.html"),
    Next("INS-010", "INS-030", "저장한 작업지시의 당일 검사 현황", "templates/ins/daily.html"),
    Next("INS-010", "MAT-030", "제품 입고 (저장 직후)", "templates/ins/daily.html"),
    Next("INS-010", "PRD-030", "이 지시의 생산일보", "templates/ins/daily.html"),
    Next("INS-030", "INS-010", "일자 → 그 날 검사일보", "templates/ins/status.html"),
    Next("INS-030", "INS-040", "지시 대비 검사 보기 (같은 기간)", "templates/ins/status.html"),
    Next("INS-040", "INS-030", "지시 → 검사일보", "templates/ins/loss_rate.html"),
    Next("INS-040", "PRD-040", "지시 → 생산 로스율", "templates/ins/loss_rate.html"),
    Next("PRD-040", "PRD-030", "지시 → 생산일보", "templates/prd/loss_rate.html"),
    Next("PRD-040", "INS-040", "지시 → 검사 로스율", "templates/prd/loss_rate.html"),
    Next("QC-020", "QC-030", "판정 이력", "templates/qc/product.html"),
    Next("QC-020", "INV-010", "재고 보기", "templates/qc/product.html"),
    Next("QC-030", "QC-020", "제품검사 판정에서 보기", "templates/qc/history.html"),
    Next("QC-030", "QC-010", "입고검사에서 보기", "templates/qc/history.html"),
    Next("QC-030", "LOT-020", "쓰인 원자재 추적", "templates/qc/history.html"),
    Next("QC-030", "LOT-010", "쓰인 곳 추적", "templates/qc/history.html"),
    Next("QC-030", "INV-010", "재고 보기", "templates/qc/history.html"),
    # 전산 관리자 — 사용자 등록 → 부서 권한 확인 → 문서관리 계정 연결 → 로그로 확인 (한 사용자를 들고 오간다)
    Next("SYS-010", "SYS-020", "부서 → 그 부서의 권한", "templates/sys/users.html"),
    Next("SYS-010", "DOC-020", "문서 계정 (그 사용자)", "templates/sys/users.html"),
    Next("SYS-010", "SYS-040", "기록 (그 사용자의 변경 기록)", "templates/sys/users.html"),
    Next("SYS-020", "SYS-010", "정상 사용자 수 → 그 부서 사용자", "templates/sys/roles.html"),
    Next("DOC-020", "SYS-010", "사번 → 사용자 관리", "templates/doc/account_map.html"),
    Next("DOC-020", "SYS-040", "발급 기록 → SSO 로그", "templates/doc/account_map.html"),
    Next("SYS-040", "SYS-010", "사용자 관리에서 보기", "templates/sys/logs.html"),
    Next("SYS-040", "DOC-020", "문서관리 계정 매핑", "templates/sys/logs.html"),
    Next("SYS-040", "COL-010", "ERP 업로드 화면 (ERP 탭)", "templates/sys/logs.html"),
    Next("DOC-010", "DOC-020", "계정 연결 안내 → 계정 매핑", "templates/doc/go.html"),
)


@dataclass(frozen=True)
class Review:
    role: str
    on: str           # 점검일
    report: str       # 변경 보고서(독립 HTML) — 저장소 안 경로
    summary: str


#: 부서별 점검 — 하나씩 채운다(사용자 2026-12-19 「영업부, 생산부, 개발부, 디자인부, 경리부 등으로 순차적으로」).
REVIEWS: dict[str, Review] = {
    "SL": Review("SL", "2026-12-19", "docs/changes/2026-12-19-영업부-화면-개선.html",
                 "생산의뢰서 행 정리 · 출하 지시 할당 제안 · 재고 · 납기 현황 · 리포트에서 다음 화면 바로가기"),
    "AC": Review("AC", "2026-12-20", "docs/changes/2026-12-20-회계부-화면-개선.html",
                 "수금 화면 7개를 거래처 · 회차 · 월로 잇기 · 90일 초과 거래처 표 · 업로드 뒤 다음 단계 · 수금 리포트 · 거래처 종합에서 수금 화면으로"),
    "SH": Review("SH", "2026-12-20", "docs/changes/2026-12-20-출하실-화면-개선.html",
                 "확정 불가 LOT 에서 판정 · 재고 · 할당 수정으로 · 확정한 출하에서 이력 · 역추적 · 반품·정정 · 거래처 종합 · 출하 대비 수금으로"),
    "ST": Review("ST", "2026-12-20", "docs/changes/2026-12-20-전략부-화면-개선.html",
                 "리포트 표의 지시번호 · LOT · 거래처에서 원인 화면으로 · 위험에서 근거 화면과 조치로 · 목표 · 경보기준 · 위험·조치 · 경영 요약을 서로 잇기"),
    "EX": Review("EX", "2026-12-20", "docs/changes/2026-12-20-경영진-화면-개선.html",
                 "경영 요약에서 목표 · 기준 · 납기 현황 · 품질 리포트로 · 수주별 진행현황의 의뢰 · 거래처에서 주문 진행 · 미수로 · 생산완료집계에서 거래처 종합으로"),
    "DS": Review("DS", "2026-12-20", "docs/changes/2026-12-20-디자인개발실-화면-개선.html",
                 "한 제품의 사양 · 시안 · 판을 서로 잇기 · 생산의뢰서와 주문 진행에서 그 제품의 시안 · 판으로 · 시안 등록할 제품에서 생산의뢰로"),
    "PR": Review("PR", "2026-12-20", "docs/changes/2026-12-20-생산부-화면-개선.html",
                 "생산일보 → 검사일보 → 제품 입고 잇기 · 로스율 두 화면과 일보 현황 사이 · 검사 이력에서 판정 · 재고 · 추적으로"),
    "ADM": Review("ADM", "2026-12-20", "docs/changes/2026-12-20-전산관리자-화면-개선.html",
                  "한 사용자를 들고 사용자 관리 · 역할·권한 · 문서관리 계정 매핑 · 로그 사이를 오가기 · ERP 업로드 로그에서 업로드 화면으로"),
}


# ── 계산 ──────────────────────────────────────────────────────────────────

def _screen(sid: str):
    return nav.screen(sid) if hasattr(nav, "screen") else next(s for s in nav.SCREENS if s.screen_id == sid)


def touches(sid: str) -> dict[str, str]:
    """화면이 닿는 업무 객체 — {객체 key: 'W' 쓴다 | 'R' 본다}. 쓰기가 이긴다."""
    out: dict[str, str] = {}
    sc = _screen(sid)
    for t in contracts.tables_of_store(sc.menu_code) if sc.menu_code else []:
        if t.name in _TABLE_ENTITY:
            out[_TABLE_ENTITY[t.name]] = "R"
    for key in READS.get(sid, ()):
        out[key] = "R"
    for fn in contracts.functions_of(sid):
        for t in fn.tables:
            if t in _TABLE_ENTITY:
                out[_TABLE_ENTITY[t]] = "W"
    return out


def role_screens(role: str) -> list[tuple[str, str]]:
    """부서가 여는 화면 — [(화면 ID, 'W' | 'R')] 메뉴 순서."""
    return [(s.screen_id, lv) for s in nav.SCREENS if not getattr(s, "common", False)
            for lv in [rbac.level(role, s.screen_id)] if lv]


# 그래프 좌표
COL_X = (24, 300, 770)        # 부서 · 화면 · 업무 객체 열의 왼쪽 x
ROLE_W, SCREEN_W, ENT_W = 150, 250, 170
ROW_H, NODE_H, TOP = 34, 26, 40
WIDTH = 1060


def graph(role: str, user, *, everything: bool = False) -> dict:
    """한 부서의 지식그래프 — 부서 → 화면(처리 · 조회) → 업무 객체, 화면 사이 「다음 화면」, 객체 사이 관계.
    기본은 핵심 화면만(처리 화면 + 다음 화면 바로가기로 이어진 화면 + 내 할 일). everything=True 면 열 수 있는 화면 전부."""
    opened = dict(role_screens(role))
    nexts = [n for n in NEXT if n.src in opened and n.dst in opened]
    if everything:
        shown = list(opened)
    else:
        core = {sid for sid, lv in opened.items() if lv == "W"} | {"HOME-010"} & set(opened)
        core |= {n.src for n in nexts} | {n.dst for n in nexts}
        shown = [sid for sid in opened if sid in core]
    order = [s.screen_id for s in nav.SCREENS]
    shown.sort(key=lambda sid: (opened[sid] != "W", order.index(sid)))
    screens = []
    for i, sid in enumerate(shown):
        sc = _screen(sid)
        y = TOP + i * ROW_H
        screens.append({"id": sid, "name": sc.name, "menu": sc.menu, "level": opened[sid], "x": COL_X[1], "y": y,
                        "cy": y + NODE_H / 2, "path": nav.path_of(sid), "link": rbac.can(user, sid),
                        "touch": touches(sid)})
    pos = {s["id"]: s for s in screens}
    used = [e for e in ENTITIES if any(e.key in s["touch"] for s in screens)]
    height = max(TOP + len(screens) * ROW_H, TOP + len(used) * 44) + 30
    span = (height - TOP - 30) / max(len(used), 1)
    ents = []
    for i, e in enumerate(used):
        y = TOP + i * span + (span - NODE_H) / 2
        ents.append({"key": e.key, "name": e.name, "desc": e.desc, "x": COL_X[2], "y": y, "cy": y + NODE_H / 2})
    epos = {e["key"]: e for e in ents}
    ry = (height - NODE_H * 2) / 2
    role_node = {"code": role, "name": (rbac.role(role).name if rbac.role(role) else role),
                 "x": COL_X[0], "y": ry, "cy": ry + NODE_H, "h": NODE_H * 2}

    def curve(x1, y1, x2, y2):
        mx = (x1 + x2) / 2
        return f"M{x1:.0f},{y1:.1f} C{mx:.0f},{y1:.1f} {mx:.0f},{y2:.1f} {x2:.0f},{y2:.1f}"

    def loop(x, y1, y2, side):
        bulge = 18 + abs(y2 - y1) * 0.22
        cx = x - bulge if side == "left" else x + bulge
        return f"M{x:.0f},{y1:.1f} C{cx:.0f},{y1:.1f} {cx:.0f},{y2:.1f} {x:.0f},{y2:.1f}"

    rx = COL_X[0] + ROLE_W
    access = [{"d": curve(rx, role_node["cy"], s["x"], s["cy"]), "level": s["level"]} for s in screens]
    touch = [{"d": curve(s["x"] + SCREEN_W, s["cy"], epos[k]["x"], epos[k]["cy"]), "level": lv, "screen": s["id"], "entity": k}
             for s in screens for k, lv in s["touch"].items() if k in epos]
    next_edges = [{"d": loop(COL_X[1], pos[n.src]["cy"] - 4, pos[n.dst]["cy"] + 4, "left"), "src": n.src, "dst": n.dst,
                   "label": n.label} for n in nexts if n.src in pos and n.dst in pos]
    ex = COL_X[2] + ENT_W
    rels = [{"d": loop(ex, epos[r.src]["cy"] - 3, epos[r.dst]["cy"] + 3, "right"), "rel": r}
            for r in RELATIONS if r.src in epos and r.dst in epos]
    return {"width": WIDTH, "height": height, "role": role_node, "screens": screens, "entities": ents,
            "access": access, "touch": touch, "next": next_edges, "relations": rels,
            "sizes": {"role_w": ROLE_W, "screen_w": SCREEN_W, "ent_w": ENT_W, "node_h": NODE_H},
            "opened": len(opened), "hidden": len(opened) - len(screens), "everything": everything}


def entity_view(key: str, user) -> dict | None:
    """업무 객체 하나 — 그 객체를 쓰는 화면 · 보는 화면(부서와 함께), 들어오고 나가는 관계."""
    e = ENTITY.get(key)
    if e is None:
        return None
    names = {r.code: r.name for r in rbac.roles()}
    rows = []
    for sc in nav.SCREENS:
        if getattr(sc, "common", False):
            continue
        lv = touches(sc.screen_id).get(key)
        if lv:
            rows.append({"id": sc.screen_id, "name": sc.name, "menu": sc.menu, "path": nav.path_of(sc.screen_id),
                         "level": lv, "link": rbac.can(user, sc.screen_id),
                         "writers": [names[c] for c in names if rbac.level(c, sc.screen_id) == "W"]})
    rows.sort(key=lambda r: r["level"] != "W")
    return {"entity": e, "screens": rows,
            "out": [r for r in RELATIONS if r.src == key], "in": [r for r in RELATIONS if r.dst == key]}


def page(user, role: str | None, everything: bool = False, entity: str | None = None) -> dict:
    roles = [r for r in rbac.roles()]
    codes = [r.code for r in roles]
    pick = role if role in codes else (user.role_code if user and user.role_code in codes else codes[0])
    g = graph(pick, user, everything=everything)
    by_src: dict[str, list[Next]] = {}
    for n in NEXT:
        by_src.setdefault(n.src, []).append(n)
    return {"roles": roles, "role": pick, "graph": g, "reviews": REVIEWS, "review": REVIEWS.get(pick),
            "entities": ENTITIES, "relations": RELATIONS, "entity_name": {e.key: e.name for e in ENTITIES},
            "next_of": by_src, "screen_name": {s.screen_id: s.name for s in nav.SCREENS},
            "focus": entity_view(entity, user) if entity else None, "path": PATH}
