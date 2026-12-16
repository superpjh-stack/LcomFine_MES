# DB 스키마 계약 v2 (아키텍트 · 2026-10-21 · D-521 · D-522)

> 원본은 `src/lcomfine/db/schema.sql` 이다. **§2.3 · §4 · §5 표는 렌더본**이라 손으로 고치지 않는다 —
> `schema.sql`(또는 `function-list.md`)을 고치고 `make db-schema && make contracts`. `make check-schema` 가 이 문서 ↔ `schema.sql` ↔ 실제 DB 를 대조한다(G-04).
> 데이터가 있는 DB 는 `make db-schema` 로 지우지 않고 **`ALTER` 로 같은 모양을 만든 뒤** `make contracts` 를 돌린다 —
> 새 컬럼은 `schema.sql` 에서도 그 테이블의 맨 끝에 적는다(`ADD COLUMN` 이 맨 끝에 붙으므로 컬럼 순서가 같아야 한다).
> 스키마를 고치는 사람은 아키텍트뿐이다. 개발자는 `progress-devN.md` §3 에 요청을 남긴다.

DB `lcomfine_db` (PostgreSQL 17 · unix socket `/tmp`) · 테이블 **54** (기존 46 + MGT 8) · 뷰 **1**. 데이터 질의의 로그 표 2 · 허용 뷰 8 은 D-529 로 없앴다.
G-04 의 기대값은 아래 §1 표의 **이름 집합**이다(D-521) — 수로 판정하지 않는다. 테이블을 더하거나 빼면 스펙 §4.1 표와 이 표를 함께 고친다.

공통 규칙 — 모든 테이블 `id bigserial primary key`(자연키가 분명한 `sys_role` · `sys_permission` · `sys_number_rule` · `sys_number_seq` · `sso_token` 은 그 키,
골격이 쓰는 `sys_user.user_id` · `sys_access_log.log_id` 는 기존 이름) · `created_at` · `created_by` · `updated_at` · `updated_by`(불변 행 · 로그 테이블은 `updated_*` 없음).
코드 `text` · 수량 `numeric(14,3)` · 금액 `numeric(16,2)` · 날짜 `date` · 시각 `timestamptz` · 상태는 한글 그대로 `check`(§6).

## 1. 영역 → 테이블

영역 = 그 테이블에 쓰는 대메뉴 코드(`nav.py`) 또는 `SYS`. `TRK` 통합 조회 · `LOT` LOT 추적 · `PRP` 생산 보고서는 테이블이 없다 — 읽기만 한다.

| 영역 | 테이블 | 목적 |
|---|---|---|
| BAS | `item` | 품목 — 제품 · 원자재. 품목 코드 중복 금지 · 사용 중지 품목은 의뢰 · 입고 · 출하 지시에서 못 고른다 |
| BAS | `customer` | 거래처 — 의뢰 · 출하의 상대 |
| BAS | `warehouse` | 창고 |
| BAS | `location` | 위치(랙 · 구역) — 창고 아래. 재고가 남은 위치는 지울 수 없다 |
| BAS | `customer_item_name` | 고객사 발주명 — 같은 품목을 거래처마다 다른 이름으로 부른다(D-535) |
| BAS | `customer_ship_to` | 납품처 — 한 거래처의 여러 배송지(D-537) |
| STD | `spec_sheet` | 제조사양기준서 — 제품별 인쇄 사양. 생산지시서가 불러온다 |
| STD | `standard` | 표준 조건 — 등록 · 조회만(적용 규칙 D-519) |
| STD | `plate` | 인쇄 판 — 보유 판 |
| STD | `plate_usage` | 판 사용 이력 — 판을 쓴 지시 · 날짜 |
| STD | `artwork` | 시안 이미지 — 제품에 연결 |
| STD | `sample_sheet` | 표준견본서 — 제품별 작성 · 출력 |
| STD | `exception_item` | 예외제품 지정 — 지정 · 조회만(적용 규칙 D-519) |
| WO | `production_request` | 생산의뢰 = 「수주」. 의뢰번호가 지시 → 일보 → 제품 입고 → 출하의 연결 키 |
| WO | `work_order` | 생산지시서 — 의뢰 한 건에서 만든다 |
| WO | `work_sequence` | 설비별 작업 순서 |
| MAT | `material_receipt` | 원자재 입고 헤더 — 공급사 · 입고일 |
| MAT | `material_lot` | 원자재 입고 LOT — 추적 척추의 맨 앞 |
| MAT | `material_receipt_close` | 자재 입고 월마감 |
| MAT | `material_receipt_correction` | 마감 후 자재 입고 변경 이력 |
| MAT | `material_issue` | 불출 헤더 |
| MAT | `material_issue_line` | 불출 행 — 원자재 LOT → 생산지시 (척추 첫 고리) |
| MAT | `product_receipt` | 제품 입고 — 생산지시 → 제품 LOT (척추 둘째 고리) |
| MAT | `product_lot` | 제품 LOT — 지시번호와 묶인다. 분할 LOT 는 `parent_lot_id` |
| PRD | `production_daily` | 생산일보 — 지시 × 일자 × 설비 |
| INS | `inspection_daily` | 검사일보 — 공정 검사(지시 × 일자) |
| QC | `incoming_inspection` | 입고검사 판정 — 원자재 LOT × 차수. 재판정은 새 행 |
| QC | `product_inspection` | 제품검사 판정 — 제품 LOT × 차수. 재판정은 새 행 |
| INV | `lot_stock` | LOT × 위치 현재고 · 할당량 · 상태(가용 · 검사대기 · 보류) |
| INV | `stock_move` | 재고 이동 — 불출 · 이동 · 분할 · 출하 한 행씩 |
| INV | `stock_adjust` | 재고 조정 — 실사 수량 · 차이 사유. 불변 |
| SHP | `shipment_order` | 출하 지시 — 지시 → 확정 |
| SHP | `shipment_line` | 출하 행 — 출하 지시 → 제품 LOT (척추 마지막 고리) · 할당 |
| SHP | `shipment_adjust` | 확정 후 반품 · 정정 행. 불변 · 재고 불변(D-515) |
| COL | `erp_upload_batch` | ERP 수금현황 업로드 회차 — 반영 / 교체 |
| COL | `erp_upload_row` | 업로드 행 — 원문 · 매핑 값 · 오류 |
| COL | `erp_customer_map` | ERP 거래처코드 ↔ MES 거래처 |
| COL | `erp_column_map` | ERP 엑셀 열 이름 ↔ MES 항목(D-516) |
| MGT | `management_metric` | 경영 지표 사전 — 단위·방향성·집계 키 |
| MGT | `management_target` | 지표·기간·범위별 경영 목표 식별자 |
| MGT | `management_target_version` | 목표값·범위·변경 사유 버전 이력 |
| MGT | `management_threshold` | 지표별 주의·위험 기준 |
| MGT | `management_issue` | 규칙으로 감지한 위험과 근거·업무 키 |
| MGT | `management_action` | 위험별 담당 부서·담당자·기한·상태 |
| MGT | `financial_import_batch` | ERP 재무자료 업로드 회차와 교체 이력 |
| MGT | `financial_fact` | 거래처·품목·월별 수주·출하·원가 사실 |
| DOC | `doc_account_map` | MES 사용자 ↔ 문서관리 계정 ID (1:1) |
| DOC | `sso_token` | 일회용 SSO 토큰 — jti · 만료 · 사용 시각(D-514) |
| HOME | `notification` | 알림 — 수신 부서마다 1행 · (dedupe_key, to_role) 유일(D-522) |
| HOME | `notification_setting` | 개인 추가 알림 켜고 끄기 |
| SYS | `sys_role` | 역할(부서) 8 |
| SYS | `sys_user` | 사용자 계정 |
| SYS | `sys_permission` | 권한 칸 — 부서 × 화면 (W · R). 행이 없으면 권한 없음 |
| SYS | `sys_common_code` | 공통코드 — 설비 · 불량유형 · 수금수단 |
| SYS | `sys_access_log` | 접근 로그 — 로그인 · 조회 · SSO · 오류 |
| SYS | `sys_change_log` | 데이터 변경 로그 — `audit.log_change` |
| SYS | `sys_number_rule` | 채번 형식 6행(D-509) |
| SYS | `sys_number_seq` | 채번 카운터 |

뷰 1 (테이블 수에 세지 않는다 · 읽기 전용 · 열은 §5 렌더본):

| 영역 | 뷰 | 목적 |
|---|---|---|
| WO | `v_work_order_status` | WO-040 공정상태 — 지시별 지시 수량 · 일보 완료 합 · 제품 입고 합 · 출하 합 · 상태 |

## 2. 쓰기 경계 (G-05 의 기대값)

### 2.1 규칙

1. **화면은 자기 대메뉴 영역의 테이블에만 쓴다.** 쓰는 테이블은 `function-list.md` 의 「쓰는 테이블」 열이 원본이다(§2.3 렌더본).
2. 그 밖에 쓰는 것은 §2.2 의 예외 표에 있는 것뿐이다 — `make check-schema` 가 기능마다 대조한다.
3. 모든 쓰기 뒤의 `sys_change_log`(`audit.log_change`)는 공통 규칙이라 「쓰는 테이블」에 적지 않는다.
4. **TRK · LOT · PRP · RPT 대시보드는 어떤 업무 테이블에도 쓰지 않는다.** (데이터 질의는 D-529 로 없앴다.) 추적 · 집계 결과를 캐시 테이블에 쌓지 않는다.
5. 수금 데이터는 업로드 회차 교체로만 바뀐다(MES 는 수금을 고치지 않는다). `stock_adjust` · `shipment_adjust` · `management_target_version` · `financial_fact` 는 불변(트리거가 UPDATE · DELETE 를 막는다).

### 2.2 예외 (영역 밖에 쓰는 것 — 이 표가 전부다)

스펙 §4.3 의 예외 3(QC 판정 → `lot_stock.status` · 출하 지시 → `lot_stock.allocated_qty` · 쓰기 트랜잭션 → `notification`)과,
`function-list.md` 가 이미 그렇게 적어 둔 나머지(입고 · 불출 · 출하 확정의 재고 반영, SSO 로그)를 함께 적는다.

| 기능 | 테이블 | 쓰는 것 | 근거 |
|---|---|---|---|
| F-QC-011 F-QC-012 F-QC-021 F-QC-022 | `lot_stock` | `status` 만 — 검사대기 → 가용 / 보류, 재판정 | 스펙 §4.3 · D-510 · D-515 |
| F-SHP-011 F-SHP-012 | `lot_stock` | `allocated_qty` 만 — 할당을 잡고 다시 잡는다 | 스펙 §4.3 · D-510 |
| F-SHP-021 | `lot_stock` `stock_move` | 확정 수량만큼 `qty` · `allocated_qty` 를 함께 줄이고 `stock_move` 를 LOT 라인마다 1행(출하) | D-510 · function-list F-SHP-021 |
| 모든 쓰기 | `notification` | `notify.emit` 한 곳 · 쓰기 트랜잭션 안 | 스펙 §4.3 · D-511 |
| 모든 쓰기 | `sys_change_log` | 쓰기 성공 직후 `audit.log_change` 한 행 (「쓰는 테이블」 열에 적지 않는 공통 규칙) | §2.1 규칙 3 · G-18 |
| 모든 화면 조회 | `sys_access_log` | 화면 GET 마다 `templating.render` 가 조회 로그 한 행 (로그인 · 오류도 같은 표) | G-18 |
| F-MAT-011 F-MAT-012 F-MAT-031 F-MAT-032 | `lot_stock` | 입고 LOT 의 재고 행 — 검사대기로 넣고 고친다 | D-510 · function-list F-MAT-011 · F-MAT-031 |
| F-MAT-021 F-MAT-022 | `lot_stock` `stock_move` | 불출 수량만큼 `qty` 를 줄이고 `stock_move` 한 행(불출 · 불출 취소) | function-list F-MAT-021 |
| F-INV-021 | `product_lot` `material_lot` | 분할 LOT 의 새 LOT 행 — `parent_lot_id` = 원 LOT · 번호 원 번호 + `-01` 순번 | D-509 · function-list F-INV-021 |
| F-DOC-011 | `sys_access_log` | SSO 진입 로그(구분 SSO) | D-514 · G-18 |
| 모든 채번 (의뢰 · 지시 · 원자재 입고 LOT · 제품 LOT · 출하 · ERP 회차 — `numbering.KINDS` 6) | `sys_number_seq` | `numbering.next` 한 곳 — 종류 · 범위별 카운터 행 upsert. 라우터는 번호를 조립하지 않는다. 분할 LOT 번호(원 번호 + `-NN`)와 불출은 채번이 아니다(F-INV-021 행 · D-509) | CLAUDE.md 한 곳 규칙 · D-509 · QA2 G-05 (DEF-QA2-003) |
| 로그인 · 로그아웃 (`auth`) | `sys_user` | fail_count · last_login_at · revoked_sessions 만 — 비밀번호 · 부서 · 상태는 SYS-010 (F-SYS-011~013) 만 쓴다 | G-20 세션 상태 · QA2 G-05 |

### 2.3 화면 → 쓰는 테이블 (렌더본 — `function-list.md` 에서 찍는다)

<!-- BEGIN:generated writes -->
| 화면 ID | 화면 | 대메뉴 | 쓰기 기능 | 쓰는 테이블 |
|---|---|---|---|---|
| HOME-020 | 알림함 | HOME | F-HOME-022 | `notification` |
| HOME-030 | 알림 설정 | HOME | F-HOME-031 | `notification_setting` |
| BAS-010 | 품목 관리 | BAS | F-BAS-011 F-BAS-012 F-BAS-013 | `item` `customer_item_name` |
| BAS-020 | 거래처 관리 | BAS | F-BAS-021 F-BAS-022 F-BAS-023 | `customer` `customer_ship_to` |
| BAS-030 | 창고·위치 관리 | BAS | F-BAS-031 F-BAS-032 F-BAS-033 | `warehouse` `location` |
| STD-010 | 제조사양기준서 | STD | F-STD-011 F-STD-012 F-STD-013 | `spec_sheet` |
| STD-020 | 표준관리 | STD | F-STD-021 F-STD-022 F-STD-023 | `standard` |
| STD-030 | 판관리 | STD | F-STD-031 F-STD-032 F-STD-033 | `plate` `plate_usage` |
| STD-040 | 시안등록 | STD | F-STD-041 F-STD-042 | `artwork` |
| STD-050 | 표준견본서 | STD | F-STD-051 F-STD-052 | `sample_sheet` |
| STD-060 | 예외제품관리 | STD | F-STD-061 F-STD-062 F-STD-063 | `exception_item` |
| WO-010 | 생산의뢰서 | WO | F-WO-011 F-WO-012 | `production_request` `notification` |
| WO-020 | 생산지시서 | WO | F-WO-021 F-WO-022 | `work_order` `notification` |
| WO-030 | 생산순서관리 | WO | F-WO-031 | `work_sequence` |
| MAT-010 | 원자재 입고 | MAT | F-MAT-011 F-MAT-012 F-MAT-014 | `material_receipt` `material_lot` `lot_stock` `notification` `material_receipt_correction` `material_receipt_close` |
| MAT-020 | 불출 | MAT | F-MAT-021 F-MAT-022 | `material_issue` `material_issue_line` `lot_stock` `stock_move` |
| MAT-030 | 제품 입고 | MAT | F-MAT-031 F-MAT-032 | `product_receipt` `product_lot` `lot_stock` `notification` |
| PRD-010 | 생산일보 | PRD | F-PRD-011 F-PRD-012 | `production_daily` |
| INS-010 | 검사일보 | INS | F-INS-011 F-INS-012 | `inspection_daily` |
| QC-010 | 입고검사 | QC | F-QC-011 F-QC-012 | `incoming_inspection` `lot_stock` |
| QC-020 | 제품검사 판정 | QC | F-QC-021 F-QC-022 | `product_inspection` `lot_stock` `notification` |
| INV-020 | 재고 이동 | INV | F-INV-021 F-INV-022 | `stock_move` `lot_stock` `product_lot` `material_lot` |
| INV-030 | 재고 조정·실사 | INV | F-INV-031 | `stock_adjust` `lot_stock` |
| SHP-010 | 출하 지시 | SHP | F-SHP-011 F-SHP-012 | `shipment_order` `shipment_line` `lot_stock` `notification` |
| SHP-020 | 출하 확정 | SHP | F-SHP-021 F-SHP-023 | `shipment_order` `lot_stock` `stock_move` `notification` `shipment_adjust` |
| COL-010 | ERP 수금현황 업로드 | COL | F-COL-011 | `erp_upload_batch` `erp_upload_row` `erp_column_map` `notification` |
| COL-030 | 거래처 코드 매핑 | COL | F-COL-031 F-COL-032 F-COL-033 | `erp_customer_map` `erp_upload_row` |
| MGT-010 | 경영목표 | MGT | F-MGT-011 F-MGT-012 F-MGT-013 | `management_target` `management_target_version` |
| MGT-020 | 경보기준 | MGT | F-MGT-021 F-MGT-022 F-MGT-023 | `management_threshold` |
| MGT-030 | 위험·조치 | MGT | F-MGT-031 F-MGT-032 F-MGT-033 | `management_action` `management_issue` |
| MGT-040 | 재무자료 업로드 | MGT | F-MGT-041 F-MGT-042 | `financial_import_batch` `financial_fact` |
| DOC-010 | 문서관리 바로가기 | DOC | F-DOC-011 | `sso_token` `sys_access_log` |
| DOC-020 | 문서관리 계정 매핑 | DOC | F-DOC-021 F-DOC-022 F-DOC-023 | `doc_account_map` |
| SYS-010 | 사용자 관리 | SYS | F-SYS-011 F-SYS-012 F-SYS-013 | `sys_user` |
| SYS-020 | 역할·권한 | SYS | F-SYS-021 | `sys_role` `sys_permission` |
| SYS-030 | 공통코드 | SYS | F-SYS-031 | `sys_common_code` |
<!-- END:generated writes -->

## 3. 추적 척추 (완료 기준 — 스펙 §4.2)

출하 번호 또는 제품 LOT 하나에서 원자재 LOT 까지 거슬러 올라갈 수 있어야 한다. 경로는 FK 다섯 고리이고, 추적은 이 FK 를 따라가는 **읽기 전용 조회**(`trace.py`)다.

```
material_receipt ──< material_lot ──< material_issue_line >── material_issue
                       (원자재 LOT)       │ material_lot_id · work_order_id
                                          ▼
production_request ──< work_order  ◄──────┘
   (의뢰 = 수주 키)     (생산지시)
                          │ product_receipt.work_order_id · product_lot_id
                          ▼
                       product_lot ──< product_receipt
                       (제품 LOT)   ◄── parent_lot_id (분할 LOT → 원 LOT)
                          │ shipment_line.product_lot_id · shipment_order_id
                          ▼
                       shipment_order ──< shipment_adjust (확정 후 반품·정정)
                       (출하)
```

| 고리 | FK |
|---|---|
| 원자재 LOT → 지시 | `material_issue_line.material_lot_id → material_lot` · `material_issue_line.work_order_id → work_order` |
| 지시 → 의뢰 | `work_order.request_id → production_request` |
| 지시 → 제품 LOT | `product_receipt.work_order_id → work_order` · `product_receipt.product_lot_id → product_lot` (`product_lot.work_order_id` 도 같은 지시) |
| 제품 LOT → 출하 | `shipment_line.product_lot_id → product_lot` · `shipment_line.shipment_order_id → shipment_order` |
| 분할 LOT → 원 LOT | `product_lot.parent_lot_id → product_lot` · `material_lot.parent_lot_id → material_lot` + `stock_move`(구분 `분할`, `source_lot_id` = 원 LOT) |

- **LOT-020 역방향**: 출하 → `shipment_line` → 제품 LOT →(`parent_lot_id` 를 끝까지)→ 원 제품 LOT → `work_order` → `material_issue_line` → 원자재 LOT(→ `parent_lot_id` 로 원 입고 LOT → `material_receipt`).
- **LOT-010 정방향**: 원자재 LOT(과 그 분할 자식) → `material_issue_line` → `work_order` → `product_lot`(과 분할 자식) → `shipment_line` → `shipment_order`.
- 분할 LOT 는 원 LOT 의 지시(`work_order_id`) · 품목을 그대로 가진다. 분할 번호는 원 번호 + `-01`(D-509).
- `lot_stock` · `stock_move` · `stock_adjust` 의 `lot_id` 는 `lot_kind`(원자재 → `material_lot.id`, 제품 → `product_lot.id`)가 가리키는 다형 키라 FK 가 없다 — 쓰는 쪽(`MAT` · `INV` · `QC` · `SHP` 라우터)이 같은 트랜잭션에서 LOT 행을 확인한다.

## 4. 테이블 · 컬럼 (렌더본 — 손으로 고치지 않는다)

<!-- BEGIN:generated tables -->
#### BAS 기준정보 — 테이블 6

### `item` — BAS · 품목 — 제품과 원자재를 한 테이블에 구분으로. 품목 코드는 바꾸지 않는다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| item_code | text | N | 품목 코드 (중복 금지 · 수정 불가) |
| item_name | text | N | 품목명 |
| item_type | text | N | 구분: 제품 | 원자재 |
| spec | text | Y | 규격 (글자 그대로 — 값은 받은 적 없다) |
| unit | text | Y | 단위 |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N — N 이면 의뢰·입고·출하 지시에서 고를 수 없다 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `customer` — BAS · 거래처 — 의뢰·출하의 상대. ERP 거래처와는 erp_customer_map 으로 잇는다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| customer_code | text | N | 거래처 코드 (중복 금지 · 수정 불가) |
| customer_name | text | N | 거래처명 |
| contact_name | text | Y | 담당자 |
| phone | text | Y | 연락처 |
| address | text | Y | 주소 |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `customer_item_name` — BAS · 고객사 발주명 — 같은 품목을 거래처마다 다른 이름으로 부른다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| customer_id | bigint | N | 거래처 |
| item_id | bigint | N | 품목 (내부 제품명은 item.item_name 그대로) |
| customer_item_name | text | N | 거래처가 발주서 · 거래명세서에 쓰는 이름 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `customer_ship_to` — BAS · 납품처 — 한 거래처의 여러 배송지

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| customer_id | bigint | N | 거래처 |
| ship_to_name | text | N | 납품처 이름 (거래처 안에서 중복 금지) |
| address | text | Y | 주소 · 연락처 (글자 그대로) |
| use_yn | text | N | 사용 여부 Y | N — N 이면 출하 지시에서 고를 수 없다 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `warehouse` — BAS · 창고

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| warehouse_code | text | N | 창고 코드 (중복 금지 · 수정 불가) |
| warehouse_name | text | N | 창고명 |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `location` — BAS · 위치(랙·구역) — 창고 아래에 둔다. 재고(lot_stock)가 남은 위치는 지울 수 없다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| warehouse_id | bigint | N | 창고 |
| location_code | text | N | 위치 코드 (창고 안에서 중복 금지) |
| location_name | text | N | 위치명 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

#### STD 인쇄 기준 — 테이블 7

### `spec_sheet` — STD · 제조사양기준서 — 제품별 인쇄 사양. 생산지시서가 불러온다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| item_id | bigint | N | 제품 (BAS-010) |
| revision | integer | N | 개정 차수 |
| title | text | N | 제목 |
| content | jsonb | N | 사양 항목 → 값 (양식 미수집 — 항목 이름을 정하지 않는다) |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N — N 이면 지시서에서 불러오지 않는다 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `standard` — STD · 표준 조건 — 등록·조회만 한다. 적용 규칙은 미확정 (D-519)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| standard_code | text | N | 표준 코드 (중복 금지) |
| standard_name | text | N | 표준명 |
| content | jsonb | N | 조건 항목 → 값 (FINE_MES 화면 미수집) |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `plate` — STD · 인쇄 판 — 보유 판. 사용 이력은 plate_usage

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| plate_code | text | N | 판 코드 (중복 금지 · 수정 불가) |
| plate_name | text | N | 판 이름 |
| item_id | bigint | Y | 제품 (없을 수 있다) |
| made_on | date | Y | 제작일 |
| storage | text | Y | 보관 위치 (글자) |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `artwork` — STD · 시안 이미지 — 제품에 연결해 작업지시와 함께 본다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| item_id | bigint | N | 제품 |
| title | text | N | 시안 이름 |
| version | integer | N | 시안 차수 |
| file_name | text | N | 올린 파일 이름 |
| content_type | text | N | 이미지 형식 (MIME — 이미지가 아니면 422) |
| image | bytea | N | 이미지 바이트 |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `sample_sheet` — STD · 표준견본서 — 제품별로 만들고 출력한다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| item_id | bigint | N | 제품 |
| title | text | N | 제목 |
| content | jsonb | N | 견본서 항목 → 값 (양식 미수집) |
| issued_on | date | Y | 작성일 |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `exception_item` — STD · 예외제품 지정 — 지정·조회만 한다. 적용 규칙은 미확정 (D-519)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| item_id | bigint | N | 제품 (한 제품에 한 행) |
| reason | text | N | 예외 사유 |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `plate_usage` — STD · 판 사용 이력 — 판을 쓴 지시·날짜 한 행 (지시를 참조하므로 WO 뒤에 만든다)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| plate_id | bigint | N | 판 |
| work_order_id | bigint | Y | 사용한 생산지시 (없을 수 있다) |
| used_on | date | N | 사용일 |
| note | text | Y | 비고 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |
| handed_to | text | Y | 현장에서 받은 사람 (전달 · D-536) |
| returned_on | date | Y | 회수일 — 비어 있으면 현장에 나가 있다 (D-536) |
| returned_by | text | Y | 회수를 기록한 login_id (D-536) |
| return_note | text | Y | 회수 비고 (판 상태 등 · D-536) |

#### WO 작업지시 — 테이블 3

### `production_request` — WO · 생산의뢰 — IA 전체의 「수주」. 의뢰번호가 지시 → 일보 → 제품 입고 → 출하의 연결 키

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| request_no | text | N | 의뢰번호 numbering.next("REQ") (형식 D-509 · 수정 불가) |
| request_date | date | N | 의뢰일 |
| customer_id | bigint | N | 거래처 |
| item_id | bigint | N | 제품 (사용 중지 품목은 고를 수 없다) |
| qty | numeric(14,3) | N | 의뢰 수량 |
| due_date | date | N | 납기 |
| status | text | N | 확인대기 → 확정 → 지시완료 | 취소 |
| note | text | Y | 비고 (발주 내용 요약 — 발주서는 FINE_MES 에 남는다) |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `work_order` — WO · 생산지시서 — 의뢰 한 건에서 만든다. 지시번호는 불출·제품 입고에서 고르는 값

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| work_order_no | text | N | 지시번호 numbering.next("WO") (형식 D-509 · 수정 불가) |
| request_id | bigint | N | 생산의뢰 (수정 불가) |
| item_id | bigint | N | 제품 (의뢰에서 복사) |
| spec_sheet_id | bigint | Y | 불러온 제조사양기준서 (STD-010) |
| artwork_id | bigint | Y | 불러온 시안 (STD-040) |
| qty | numeric(14,3) | N | 지시 수량 |
| equipment_code | text | Y | 설비 (sys_common_code 그룹 설비) |
| planned_on | date | Y | 생산 예정일 |
| status | text | N | 발행 → 진행 → 완료 | 취소 |
| note | text | Y | 비고 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `work_sequence` — WO · 작업 순서 — 설비별로 지시의 순서를 정한다. 같은 설비 안에서 옮긴다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| work_order_id | bigint | N | 생산지시 (한 지시에 한 행) |
| equipment_code | text | N | 설비 (sys_common_code 그룹 설비) |
| seq_no | integer | N | 설비 안의 순서 (1부터) |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

#### MAT 자재·입고 — 테이블 8

### `material_receipt` — MAT · 원자재 입고 헤더 — 공급사 · 입고일. LOT 는 material_lot 행

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| supplier_name | text | N | 공급사 (글자 — 공급사 기준정보는 정본에 없다) |
| received_on | date | N | 입고일 |
| note | text | Y | 비고 |
| canceled_at | timestamp with time zone | Y | 취소 일시 (지우지 않고 표시만 — MAT-040) |
| canceled_by | text | Y | 취소자 login_id |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |
| receipt_kind | text | N | 입고 구분 (원자재 · 부재료 · 소모품 · 외주가공) |

### `material_lot` — MAT · 원자재 입고 LOT — 추적 척추의 맨 앞. 입고 직후 lot_stock 에 검사대기로 잡힌다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| lot_no | text | N | 입고 LOT 번호 numbering.next("MLOT") · 분할 LOT 는 원 번호 + -01 (D-509 · 수정 불가) |
| receipt_id | bigint | N | 입고 헤더 |
| item_id | bigint | N | 원자재 품목 |
| qty | numeric(14,3) | N | 입고 수량 (분할 LOT 는 나눈 수량). 현재고는 lot_stock |
| supplier_lot_no | text | Y | 공급사 LOT 번호 |
| parent_lot_id | bigint | Y | 분할 원 LOT (INV-020) — 없으면 입고 LOT |
| canceled_at | timestamp with time zone | Y | 취소 일시 |
| canceled_by | text | Y | 취소자 login_id |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |
| unit_price | numeric(14,3) | Y | 원 입고 LOT의 입고 단가 (원) |

### `material_receipt_close` — MAT · 자재 입고 월마감

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| month_start | date | N | 마감 대상 월의 첫날 |
| closed_at | timestamp with time zone | N | 마감 일시 |
| closed_by | text | N | 마감자 로그인 ID |

### `material_receipt_correction` — MAT · 마감 후 자재 입고 변경 이력

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| receipt_id | bigint | N | 정정 입고 |
| changed_at | timestamp with time zone | N | 변경 일시 |
| changed_by | text | N | 변경자 로그인 ID |
| reason | text | N | 변경 사유 |
| changes | jsonb | N | 변경 항목별 이전값·이후값 |
| before_amount | numeric | Y | 변경 전 단가 입력 LOT 금액 합계 (원) |
| after_amount | numeric | Y | 변경 후 단가 입력 LOT 금액 합계 (원) |
| before_unpriced | integer | N | 변경 전 단가 미입력 LOT 수 |
| after_unpriced | integer | N | 변경 후 단가 미입력 LOT 수 |

### `material_issue` — MAT · 불출 헤더 — 불출일. LOT·지시·수량은 material_issue_line

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| issued_on | date | N | 불출일 |
| note | text | Y | 비고 |
| canceled_at | timestamp with time zone | Y | 취소 일시 (지우지 않고 표시만 — MAT-040) |
| canceled_by | text | Y | 취소자 login_id |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `material_issue_line` — MAT · 불출 행 — 원자재 LOT → 생산지시. 추적 척추 첫 고리 (가용 LOT 만 · 가용 수량 안에서)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| issue_id | bigint | N | 불출 헤더 |
| material_lot_id | bigint | N | 불출한 원자재 LOT (검사대기·보류 LOT 는 422) |
| work_order_id | bigint | N | 생산지시 (지시서 목록에서 고른다) |
| location_id | bigint | N | 꺼낸 위치 (lot_stock 의 키) |
| qty | numeric(14,3) | N | 불출 수량 (가용 수량 이하) |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `product_lot` — MAT · 제품 LOT — 지시번호와 묶여 LOT 추적에 쓰인다. 분할 LOT 는 parent_lot_id + stock_move

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| lot_no | text | N | 제품 LOT 번호 numbering.next("PLOT") · 분할 LOT 는 원 번호 + -01 (D-509 · 수정 불가) |
| item_id | bigint | N | 제품 품목 |
| work_order_id | bigint | N | 생산지시 (분할 LOT 는 원 LOT 의 지시 · 수정 불가) |
| parent_lot_id | bigint | Y | 분할 원 LOT (INV-020) — 없으면 입고 LOT |
| qty | numeric(14,3) | N | 생성 수량 (분할 LOT 는 나눈 수량). 현재고는 lot_stock |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `product_receipt` — MAT · 제품 입고 — 생산지시 → 제품 LOT. 추적 척추 둘째 고리. 기본 수량 = 일보 완료 수량

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| work_order_id | bigint | N | 생산지시 (수정 불가) |
| product_lot_id | bigint | N | 만든 제품 LOT (입고 한 건에 LOT 하나) |
| location_id | bigint | N | 입고 위치 (lot_stock 의 키) |
| qty | numeric(14,3) | N | 입고 수량 |
| received_on | date | N | 입고일 |
| note | text | Y | 비고 |
| canceled_at | timestamp with time zone | Y | 취소 일시 (지우지 않고 표시만 — MAT-040) |
| canceled_by | text | Y | 취소자 login_id |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

#### PRD 생산일보 — 테이블 1

### `production_daily` — PRD · 생산일보 — 지시 × 일자 × 설비 한 행. 로스율 산식은 미확정 (D-519)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| work_order_id | bigint | N | 생산지시 (수정 불가) |
| work_date | date | N | 일자 (수정 불가) |
| equipment_code | text | N | 설비 (sys_common_code 그룹 설비 · 수정 불가) |
| produced_qty | numeric(14,3) | N | 생산 수량 (투입 기준) |
| good_qty | numeric(14,3) | N | 완료(양품) 수량 — 제품 입고의 기본값 |
| loss_qty | numeric(14,3) | N | 로스 수량 |
| run_minutes | integer | Y | 가동 시간(분) — 가동률 원천 |
| stop_minutes | integer | Y | 정지 시간(분) |
| note | text | Y | 비고 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

#### INS 검사일보 — 테이블 1

### `inspection_daily` — INS · 검사일보 — 공정 검사(지시 × 일자). 입고검사·제품검사 판정(QC)과는 다른 기록

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| work_order_id | bigint | N | 생산지시 |
| work_date | date | N | 일자 |
| inspected_qty | numeric(14,3) | N | 검사 수량 |
| defect_qty | numeric(14,3) | N | 불량 수량 (합) |
| defects | jsonb | N | 불량유형 코드(sys_common_code 그룹 불량유형) → 수량 |
| note | text | Y | 비고 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

#### QC 품질 검사 — 테이블 2

### `incoming_inspection` — QC · 입고검사 판정 — 원자재 LOT 마다 차수(seq). 합격 → lot_stock 가용, 불합격 → 보류

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| material_lot_id | bigint | N | 원자재 LOT |
| seq | integer | N | 판정 차수 (1 = 첫 판정, 2 이상 = 재판정) |
| result | text | N | 합격 | 불합격 |
| items | jsonb | N | 검사 항목 → 값 (항목 미수집) |
| inspected_at | timestamp with time zone | N | 판정 일시 |
| inspector | text | Y | 판정자 login_id |
| note | text | Y | 비고 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 (판정 행은 고치지 않는다 — 재판정은 새 행) |
| updated_by | text | Y | 수정자 login_id |

### `product_inspection` — QC · 제품검사 판정 — 제품 LOT 마다 차수(seq). 미판정·불합격 LOT 는 출하 확정 불가

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| product_lot_id | bigint | N | 제품 LOT |
| seq | integer | N | 판정 차수 (1 = 첫 판정, 2 이상 = 재판정) |
| result | text | N | 합격 | 불합격 |
| items | jsonb | N | 검사 결과 항목 → 값 (항목 미수집) |
| inspected_at | timestamp with time zone | N | 판정 일시 |
| inspector | text | Y | 판정자 login_id |
| note | text | Y | 비고 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 (판정 행은 고치지 않는다 — 재판정은 새 행) |
| updated_by | text | Y | 수정자 login_id |
| inspected_qty | numeric(14,3) | Y | 최종검수 수량 (선택 · D-538) |
| defect_qty | numeric(14,3) | Y | 불량 수량 — 유형별 합 (선택 · D-538) |
| defects | jsonb | N | 불량유형 코드 → 수량 (공통코드 불량유형 · D-538) |

#### INV 재고 — 테이블 3

### `lot_stock` — INV · LOT 재고 — (구분, LOT, 위치) 한 행. 가용 수량 = qty − allocated_qty (D-510)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| lot_kind | text | N | LOT 구분: 원자재 (material_lot.id) | 제품 (product_lot.id) |
| lot_id | bigint | N | LOT 키 — lot_kind 가 가리키는 테이블의 id (다형 키라 FK 없음) |
| location_id | bigint | N | 위치 |
| qty | numeric(14,3) | N | 현재고 — 입고 +, 불출·이동·출하 확정 −, 조정은 실사 수량으로 |
| allocated_qty | numeric(14,3) | N | 출하 지시 할당량 (SHP-010 이 잡고 SHP-020 확정이 qty 와 함께 줄인다) |
| status | text | N | 검사대기 → 가용 | 보류 (QC 판정 · 재판정이 바꾼다) |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `stock_move` — INV · 재고 이동 — 불출 · 위치 이동 · LOT 분할 · 출하 확정 한 행씩. 분할 LOT 는 source_lot_id 로 원 LOT 에 잇는다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| move_kind | text | N | 불출 | 불출 취소 | 이동 | 분할 | 출하 |
| lot_kind | text | N | LOT 구분: 원자재 | 제품 |
| lot_id | bigint | N | 옮긴 LOT (분할이면 새 LOT) |
| source_lot_id | bigint | Y | 분할 원 LOT (분할일 때만) |
| from_location_id | bigint | Y | 출발 위치 (없으면 밖에서 들어옴) |
| to_location_id | bigint | Y | 도착 위치 (없으면 밖으로 나감 — 불출·출하) |
| qty | numeric(14,3) | N | 이동 수량 (가용 수량 이하) |
| ref_table | text | Y | 원천 행의 테이블 (material_issue_line · shipment_order …) |
| ref_id | bigint | Y | 원천 행의 id |
| moved_at | timestamp with time zone | N | 이동 일시 |
| note | text | Y | 비고 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `stock_adjust` — INV · 재고 조정 — 실사 수량 · 차이 사유(필수). 불변 이력: UPDATE · DELETE 는 트리거가 막는다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| lot_kind | text | N | LOT 구분: 원자재 | 제품 |
| lot_id | bigint | N | LOT 키 |
| location_id | bigint | N | 위치 |
| book_qty | numeric(14,3) | N | 조정 전 장부 수량 (lot_stock.qty) |
| actual_qty | numeric(14,3) | N | 실사 수량 — lot_stock.qty 가 이 값이 된다 |
| diff_qty | numeric(14,3) | Y | 차이 = 실사 − 장부 |
| reason | text | N | 차이 사유 (필수 — 빈 글자 금지) |
| adjusted_at | timestamp with time zone | N | 조정 일시 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |

#### SHP 출하 — 테이블 3

### `shipment_order` — SHP · 출하 지시 — 영업부가 등록하고 출하실이 확정한다. 의뢰번호가 있으면 납기 준수율을 낸다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| shipment_no | text | N | 출하 번호 numbering.next("SHP") (형식 D-509 · 수정 불가) |
| request_id | bigint | Y | 생산의뢰 (공정 이관 시 — 없을 수 있다) |
| customer_id | bigint | N | 거래처 |
| due_date | date | N | 납기 |
| status | text | N | 지시 → 확정 | 취소 (확정된 출하는 고치지 않는다) |
| confirmed_at | timestamp with time zone | Y | 확정 일시 |
| confirmed_by | text | Y | 확정자 login_id |
| note | text | Y | 비고 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |
| ship_to_id | bigint | Y | 납품처 (없으면 거래처 주소 · D-537) |
| delivery_method | text | Y | 배송 방법 (택배 · 퀵서비스 등 — 글자 그대로 · D-537) |
| delivery_ref | text | Y | 송장 번호 · 배송 참조 (D-537) |
| delivery_fee | numeric(16,2) | Y | 운임 (원) — 물류 월마감 대조용 (D-537) |

### `shipment_line` — SHP · 출하 행 — 출하 지시 → 제품 LOT(위치). 추적 척추 마지막 고리. 할당 = 이 행의 qty

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| shipment_order_id | bigint | N | 출하 지시 |
| product_lot_id | bigint | N | 할당한 제품 LOT |
| location_id | bigint | N | 할당한 위치 (lot_stock 의 키) |
| qty | numeric(14,3) | N | 할당·출하 수량 (가용 수량 이하) |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `shipment_adjust` — SHP · 반품·정정 — 확정 후 정정은 이 행으로만. 불변 이력 · 재고는 바꾸지 않는다 (D-515)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| shipment_order_id | bigint | N | 원 출하 (확정된 출하만) |
| kind | text | N | 구분: 반품 | 정정 |
| qty | numeric(14,3) | N | 수량 — 음수 = 반품(줄어든 수량), 양수 = 정정으로 늘어난 수량 |
| reason | text | N | 사유 (필수 — 빈 글자 금지) |
| product_lot_id | bigint | Y | 대상 제품 LOT (없을 수 있다) |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |

#### COL 수금리포트 — 테이블 4

### `erp_upload_batch` — COL · ERP 업로드 회차 — 같은 기준 기간을 다시 올리면 새 회차가 반영, 이전 회차는 교체로 남는다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| batch_no | text | N | 회차 번호 numbering.next("ERP") (형식 D-509) |
| period_from | date | N | 기준 기간 시작 |
| period_to | date | N | 기준 기간 끝 |
| round_no | integer | N | 그 기간의 회차 (1부터) |
| status | text | N | 반영 → 교체 (새 회차가 올라오면) |
| replaced_by | bigint | Y | 이 회차를 교체한 새 회차 |
| source_file | text | N | 올린 파일 이름 |
| row_count | integer | N | 읽은 행 수 |
| error_count | integer | N | 오류·미매핑 행 수 (반영에서 뺀다) |
| uploaded_at | timestamp with time zone | N | 업로드 일시 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 (교체 표시) |
| updated_by | text | Y | 수정자 login_id |

### `erp_upload_row` — COL · ERP 업로드 행 — 원문(raw) · 매핑 적용 값(parsed) · 오류. error 가 있으면 반영에서 뺀다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| batch_id | bigint | N | 업로드 회차 |
| row_no | integer | N | 엑셀 행 번호 |
| raw | jsonb | N | 원문 열 이름 → 글자 (양식 변환 없이 그대로) |
| parsed | jsonb | Y | erp_column_map 적용 값 (customer_code · txn_date · sales_amount · collected_amount · balance_amount · method · bill_due_date — D-516) |
| error | text | Y | 오류 사유 (필수 열 · 형식 · 거래처 미매핑). 있으면 반영 제외 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 (매핑 뒤 재반영) |
| updated_by | text | Y | 수정자 login_id |

### `erp_customer_map` — COL · ERP 거래처코드 ↔ MES 거래처 — 출하(MES)와 수금(ERP)을 잇는 유일한 키

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| erp_code | text | N | ERP 거래처코드 (ERP 코드 하나에 MES 거래처 하나) |
| erp_name | text | Y | ERP 거래처명 (참고) |
| customer_id | bigint | N | MES 거래처 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `erp_column_map` — COL · ERP 엑셀 열 매핑 — 처음 한 번 저장하면 다음 업로드부터 자동 적용 (열 구성 미확정 D-516)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| field | text | N | MES 항목 (customer_code · txn_date · sales_amount · collected_amount · balance_amount · method · bill_due_date) |
| column_name | text | N | ERP 엑셀의 열 이름 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

#### RPT 대시보드 — 테이블 0

#### MGT 경영관리 — 테이블 8

### `management_metric` — MGT · 경영 지표 사전 — 단위·방향성과 dashboard 집계 키를 한 곳에서 정한다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| metric_key | text | N | 지표 키 (예 orders.qty · shipment.due_rate) |
| metric_name | text | N | 표시 이름 |
| unit | text | N | 단위 |
| direction | text | N | 높을수록 좋음 | 낮을수록 좋음 | 범위 내 정상 |
| source_key | text | N | dashboard 읽기 모델의 원천 키 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `management_target` — MGT · 경영 목표 식별자 — 같은 지표·기간·범위의 유효 목표는 하나

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| metric_key | text | N | 경영 지표 |
| period_kind | text | N | 연간 | 월간 | 주간 |
| period_from | date | N | 적용 시작일 |
| period_to | date | N | 적용 종료일 |
| scope_kind | text | N | company | department | customer | item | equipment | warehouse |
| scope_key | text | Y | 범위 업무 키 (company 는 null) |
| status | text | N | 사용 | 중지 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `management_target_version` — MGT · 목표 버전 이력 — 변경은 새 행으로만 남긴다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| target_id | bigint | N | 목표 식별자 |
| version_no | integer | N | 버전 번호 |
| target_value | numeric(18,4) | N | 목표값 |
| range_min | numeric(18,4) | Y | 범위형 최솟값 |
| range_max | numeric(18,4) | Y | 범위형 최댓값 |
| change_reason | text | N | 변경 사유 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |

### `management_threshold` — MGT · 지표별 주의·위험 경보기준 — 확정된 행만 위험 판정에 사용

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| metric_key | text | N | 경영 지표 |
| level | text | N | 주의 | 위험 |
| compare_op | text | N | gt | gte | lt | lte | outside |
| value_min | numeric(18,4) | Y | 기준 최솟값 또는 단일값 |
| value_max | numeric(18,4) | Y | 범위 최댓값 |
| period_from | date | N | 적용 시작일 |
| period_to | date | N | 적용 종료일 |
| scope_kind | text | N | 적용 범위 종류 |
| scope_key | text | Y | 적용 범위 업무 키 |
| status | text | N | 사용 | 중지 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `management_issue` — MGT · 규칙으로 감지한 경영 위험 — 근거와 업무 키를 보존한다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| issue_key | text | N | 같은 원인·대상·기간 중복 방지 키 |
| metric_key | text | Y | 근거 지표 |
| severity | text | N | 주의 | 위험 |
| title | text | N | 위험 제목 |
| observed_value | numeric(18,4) | Y | 최근 관측값 |
| evidence | jsonb | N | 근거 수치·업무 키 |
| source_screen | text | N | 출처 화면 ID |
| source_query | text | N | 드릴다운 필터 query string |
| owner_role | text | Y | 담당 부서 |
| status | text | N | 신규 | 진행 | 해결 |
| first_seen_at | timestamp with time zone | N | 최초 감지 |
| last_seen_at | timestamp with time zone | N | 최근 감지 |
| resolved_at | timestamp with time zone | Y | 해결 시각 |
| close_reason | text | Y | 강제 종료 사유 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `management_action` — MGT · 위험별 담당 조치 — 담당·기한·상태와 완료자를 남긴다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| issue_id | bigint | N | 경영 위험 |
| owner_role | text | N | 담당 부서 |
| owner_user_id | bigint | Y | 담당자 |
| due_date | date | N | 조치 기한 |
| action_text | text | N | 조치 내용 |
| status | text | N | 대기 | 진행 | 완료 | 취소 |
| completed_at | timestamp with time zone | Y | 완료 시각 |
| completed_by | bigint | Y | 완료자 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `financial_import_batch` — MGT · ERP 재무자료 업로드 회차 — 같은 기간은 새 회차가 반영되고 이전 회차는 보존한다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| period_from | date | N | 기준 기간 시작 |
| period_to | date | N | 기준 기간 끝 |
| round_no | integer | N | 같은 기간 회차 |
| status | text | N | 검증 | 반영 | 교체 | 오류 |
| source_name | text | N | 원본 파일명(내용은 저장하지 않음) |
| fields | jsonb | N | 업로드에서 확인된 금액 필드 |
| row_count | integer | N | 전체 행 수 |
| error_count | integer | N | 오류 행 수 |
| replaced_by | bigint | Y | 교체한 새 회차 |
| applied_at | timestamp with time zone | Y | 반영 시각 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 상태 변경 시각 |
| updated_by | text | Y | 변경자 login_id |

### `financial_fact` — MGT · 활성 재무회차의 거래처·품목·월별 수주·출하·원가 사실

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| batch_id | bigint | N | 재무 업로드 회차 |
| row_no | integer | N | 원본 행 번호 |
| period_month | date | N | 기준 월의 1일 |
| customer_id | bigint | N | MES 거래처 |
| item_id | bigint | N | MES 품목 |
| order_amount | numeric(16,2) | Y | 수주매출 |
| shipment_amount | numeric(16,2) | Y | 출하매출 |
| standard_cost | numeric(16,2) | Y | 표준원가 |
| actual_cost | numeric(16,2) | Y | 실제원가 |
| raw | jsonb | N | 원문 행(파일 자체는 저장하지 않음) |
| error | text | Y | 오류 사유. 있으면 집계 제외 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |

#### DOC 문서관리 — 테이블 2

### `doc_account_map` — DOC · MES 사용자 ↔ 문서관리 계정 ID (1:1). 매핑이 없으면 SSO 토큰을 발급하지 않는다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| user_id | bigint | N | MES 사용자 |
| account_id | text | N | 문서관리 계정 ID |
| active | boolean | N | 사용 여부 (삭제 대신 false) |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `sso_token` — DOC · 일회용 SSO 토큰 — jti · 만료(60초) · 사용 시각. 재사용을 막는다 (D-514)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| jti | uuid | N | 토큰 ID |
| user_id | bigint | N | 발급받은 사용자 |
| account_id | text | N | 넘긴 문서관리 계정 ID |
| issued_at | timestamp with time zone | N | 발급 시각 |
| expires_at | timestamp with time zone | N | 만료 시각 (발급 + 60초) |
| used_at | timestamp with time zone | Y | 사용 시각 (한 번만 — 있으면 재사용 거부) |
| created_at | timestamp with time zone | N | 등록 일시 |

#### HOME 내 업무 — 테이블 2

### `notification` — HOME · 알림 — 수신 부서마다 1행. (dedupe_key, to_role) 유일. 한 사람이 처리하면 같은 부서에 처리됨 (D-511 · D-522)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| event_key | text | N | 이벤트 키 (notify.EVENTS — request_created · … 9종) |
| to_role | text | N | 수신 부서 |
| link | text | Y | 눌렀을 때 여는 화면 경로 |
| dedupe_key | text | N | 중복 방지 키 (같은 키 재발생은 무시) |
| message | text | N | 알림 문장 |
| handled_at | timestamp with time zone | Y | 처리 일시 (부서 안 누구든 처리하면 채운다) |
| handled_by | text | Y | 처리자 login_id |
| created_at | timestamp with time zone | N | 발생 일시 |

### `notification_setting` — HOME · 개인 추가 알림 설정 — 부서 기본 알림은 끌 수 없다. 메일·메신저는 미확정 (D-518)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| user_id | bigint | N | 사용자 |
| event_key | text | N | 이벤트 키 |
| enabled | boolean | N | 켜짐 여부 |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

#### SYS 시스템 — 테이블 8

### `sys_role` — SYS · 역할(부서) — 정본 8부서. 역할을 늘리려면 행을 넣는다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| role_code | text | N | 부서 코드 (SL · PR · SH · DS · AC · ST · EX · ADM) |
| role_name | text | N | 부서 이름 (영업부 · 생산부 · …) |
| sort_no | integer | N | 표시 순서 (권한 표의 열 순서) |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `sys_user` — SYS · 사용자 계정 — 퇴사자는 지우지 않고 중지로 둔다(SYS-010)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| user_id | bigint | N | 내부 키 |
| login_id | text | N | 로그인 ID (사번) |
| user_name | text | N | 이름 |
| password_hash | text | N | 비밀번호 해시 (PBKDF2 · 화면에 내보내지 않는다) |
| role_code | text | N | 부서(역할) — 요청마다 DB 에서 읽는다 |
| status | text | N | 정상 | 잠금 | 중지. 정상만 로그인한다 |
| fail_count | integer | N | 연속 로그인 실패 횟수 |
| last_login_at | timestamp with time zone | Y | 마지막 로그인 |
| session_epoch | integer | N | 세션 판 번호 — 상태·비밀번호가 바뀌면 트리거가 +1. 로그인 때의 값과 다른 세션은 무효 |
| revoked_sessions | jsonb | N | 로그아웃한 세션 ID → 로그아웃 시각(epoch 초) |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `sys_permission` — SYS · 권한 칸 — 부서 × 화면 한 칸이 한 행 (W | R). 행이 없으면 권한 없음. 코드가 아니라 데이터다

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| role_code | text | N | 부서 |
| screen_id | text | N | 화면 ID (nav.py · 정본 그대로) |
| level | text | N | W = 처리·조회 | R = 조회 |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `sys_common_code` — SYS · 공통코드 — 설비 · 불량유형 · 수금수단. 참조가 있으면 지우지 않고 사용 중지

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| group_code | text | N | 코드 그룹 (설비 · 불량유형 · 수금수단) |
| code | text | N | 코드 값 (그룹 안에서 중복 금지) |
| code_name | text | N | 코드 이름 |
| sort_no | integer | N | 표시 순서 |
| note | text | Y | 비고 |
| use_yn | text | N | 사용 여부 Y | N |
| created_at | timestamp with time zone | N | 등록 일시 |
| created_by | text | Y | 등록자 login_id |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `sys_access_log` — SYS · 접근 로그 — 로그인 성공·실패 · 화면 조회 · SSO 진입 · 오류 (G-18)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| log_id | bigint | N | 내부 키 |
| logged_at | timestamp with time zone | N | 일시 (언제) |
| log_type | text | N | 구분: 로그인 | 조회 | 변경 | 오류 | SSO |
| login_id | text | Y | 누가 (실패한 로그인은 입력한 ID) |
| role_code | text | Y | 그때의 부서 |
| method | text | Y | HTTP 메서드 |
| path | text | Y | 경로 |
| screen_id | text | Y | 화면 ID (nav.py) |
| function_id | text | Y | 기능 ID (function-list.md) |
| target | text | Y | 무엇을 (테이블·업무 번호) |
| result | text | N | 성공 | 실패 |
| detail | text | Y | 내용 |
| client_ip | text | Y | 접속 IP |

### `sys_change_log` — SYS · 데이터 변경 로그 — 쓰기 성공 직후 audit.log_change 가 한 행 (누가 · 언제 · 무엇을)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| id | bigint | N | 내부 키 |
| changed_at | timestamp with time zone | N | 일시 |
| login_id | text | N | 누가 |
| role_code | text | Y | 그때의 부서 |
| function_id | text | N | 기능 ID (function-list.md) |
| screen_id | text | Y | 화면 ID |
| method | text | Y | HTTP 메서드 |
| path | text | Y | 경로 |
| target | text | N | 무엇을 (`테이블:업무 번호`) |
| detail | text | Y | 내용 |
| client_ip | text | Y | 접속 IP |

### `sys_number_rule` — SYS · 채번 형식 — 번호 종류별 한 행 (REQ · WO · MLOT · PLOT · SHP · ERP). 형식은 코드가 아니라 이 행이다 (D-509)

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| seq_kind | text | N | 번호 종류: REQ | WO | MLOT | PLOT | SHP | ERP |
| prefix | text | N | 접두 글자 (예시 — D-509) |
| date_format | text | N | 날짜 부분 형식 (to_char 형식 · 빈 글자면 날짜 없음) |
| seq_digits | integer | N | 일련번호 자릿수 |
| note | text | Y | 비고 (가설 형식의 근거) |
| updated_at | timestamp with time zone | Y | 수정 일시 |
| updated_by | text | Y | 수정자 login_id |

### `sys_number_seq` — SYS · 채번 카운터 — (번호 종류, 범위) 마다 마지막 일련번호

| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| seq_kind | text | N | 번호 종류 |
| seq_scope | text | N | 범위 (날짜 부분 값 · 날짜가 바뀌면 1부터) |
| last_value | bigint | N | 마지막으로 내준 일련번호 |
<!-- END:generated tables -->

## 5. 뷰 (렌더본 — 읽기 전용 · 저장하지 않고 계산한다)

<!-- BEGIN:generated views -->
| 뷰 | 컬럼 | 설명 |
|---|---|---|
| `v_work_order_status` | `work_order_id` `work_order_no` `request_id` `request_no` `item_id` `order_qty` `daily_good_qty` `receipt_qty` `shipped_qty` `status` | 지시별 공정 상태 (WO-040) — 지시 수량 · 일보 완료 합 · 제품 입고 합 · 출하 합(확정 출하 · shipment_adjust 반품·정정은 빼지 않는다 — D-515) · 상태 |
<!-- END:generated views -->

- 수량 합은 취소 표시(`canceled_at`)된 입고 행을 빼고, 출하 수량은 `확정` 출하만 센다.
- 수금 집계(`stats` · `dashboard`)는 `erp_upload_batch.status = '반영'` 회차의 `error` 없는 행만 읽는다. `erp_upload_row.parsed` 의 키는
  `customer_code` · `txn_date` · `sales_amount` · `collected_amount` · `balance_amount` · `method` · `bill_due_date` 이다 — `erp_column_map.field` 와 같은 낱말이고 열 구성은 미확정(D-516).

## 6. 상태값 (한글 그대로 `check`)

| 컬럼 | 값 | 누가 바꾸는가 |
|---|---|---|
| `production_request.status` | `확인대기` → `확정` → `지시완료` / `취소` | WO |
| `work_order.status` | `발행` → `진행` → `완료` / `취소` | WO |
| `material_receipt` · `product_receipt` | 상태 없음 — 입고 행 자체가 사실. 취소는 `canceled_at` 표시(MAT-040) | MAT |
| `lot_stock.status` | `검사대기` → `가용` / `보류` (재판정이 다시 바꾼다). 「할당」은 상태가 아니라 `allocated_qty`(D-510) | MAT(입고) · QC(판정) |
| `incoming_inspection.result` · `product_inspection.result` | `합격` / `불합격` — LOT 의 판정 = 가장 큰 `seq` | QC |
| `stock_move.move_kind` | `불출` · `불출 취소` · `이동` · `분할` · `출하` | MAT · INV · SHP |
| `shipment_order.status` | `지시` → `확정` / `취소` (`확정` ⇔ `confirmed_at` 있음) | SHP |
| `shipment_adjust.kind` | `반품` / `정정` (수량 음수 = 반품) | SHP |
| `erp_upload_batch.status` | `반영` → `교체` (`교체` ⇔ `replaced_by` 있음 · 기간마다 `반영` 은 하나) | COL |
| `sys_permission.level` | `W` / `R` (행 없음 = 권한 없음) | SYS |
| `sys_user.status` | `정상` / `잠금` / `중지` — 바뀌면 트리거 `sys_user_session_epoch_trg` 가 `session_epoch` 를 올려 살아 있는 세션을 끊는다 | SYS |
| `sys_access_log.log_type` | `로그인` · `조회` · `변경` · `오류` · `SSO` | 공통 |
