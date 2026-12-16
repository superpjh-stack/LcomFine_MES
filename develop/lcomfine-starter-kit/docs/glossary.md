# 엘컴화인 업무 용어

| 용어 | 코드·테이블 | 의미 |
|---|---|---|
| 생산의뢰 | production_request | 수주에 해당하는 생산 요청 |
| 생산지시 | work_order | 생산의뢰에서 연결되는 작업 단위 |
| 제조사양기준서 | spec_sheet | 제품별 인쇄 사양 |
| 판 | plate / plate_usage | 인쇄 판과 사용 이력 |
| 원자재 LOT | material_lot | 원자재 입고·추적 단위 |
| 불출 | material_issue / material_issue_line | 원자재 LOT를 생산지시에 연결하는 자재 출고 |
| 생산일보 | production_daily | 지시·일자·설비별 생산 기록 |
| 검사일보 | inspection_daily | 지시·일자별 공정 검사 기록 |
| 제품 입고 | product_receipt | 생산지시와 제품 LOT 연결 |
| 제품 LOT | product_lot | 제품 추적 단위, parent_lot_id로 분할 관계 보존 |
| 판정·재판정 | incoming_inspection / product_inspection | LOT 검사 결과, 재판정은 새 이력 |
| 가용재고 | lot_stock | 현재고에서 할당량을 뺀 수량, 품질 상태도 확인 |
| 출하 지시·확정 | shipment_order / shipment_line | 제품 LOT 할당 및 출하 확정 |
| 회차 | erp_upload_batch | ERP 수금 업로드 단위, 교체 시 이전 회차 보존 |
| 미수 연령 | COL | 계약 기준으로 구간화한 미수 내역 |
| 대시보드 | RPT | 업무·경영 실적 읽기 전용 분석 |
| 경영관리 | MGT | 목표·기준·위험·조치·재무 업로드 관리 |
| SSO | DOC / sso_token | 외부 문서관리 바로가기 인증 |

기본 부서 코드: SL 영업부, PR 생산부, SH 출하실, DS 디자인·개발실, AC 회계부, ST 전략부, EX 경영진, ADM 전산 관리자.
화면별 권한은 contracts/permission-matrix.md와 sys_permission을 따른다.
