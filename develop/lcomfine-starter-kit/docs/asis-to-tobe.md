# 엘컴화인 화면 기준 매핑

2026-10-31 저장소 contracts/screen-map.md의 실제 표를 복사한 참고본이다. 70개 화면이며 구현 완료 판정표가 아니다.
기존 외부 MES의 AS-IS 화면 자료는 이 킷에 없으므로 AS-IS 대응을 추측하지 않는다.
현재 시스템의 화면 ID·이름·경로를 개발 기준으로 보존하며 변경 시 최신 계약과 다시 대조한다.
표의 담당은 계약의 담당 구분이다. 자동으로 에이전트를 생성하거나 작업을 위임하라는 지시가 아니다.

| ID | 화면 | 유형 | 경로 | 대메뉴 | 묶음 | 담당 |
|---|---|---|---|---|---|---|
| HOME-010 | 내 할 일 | 조회 | `/` | HOME 내 업무 | ⓪ 내 업무 | 개발1 |
| HOME-020 | 알림함 | 조회 | `/home/notifications` | HOME 내 업무 | ⓪ 내 업무 | 개발1 |
| HOME-030 | 알림 설정 | 설정 | `/home/notification-settings` | HOME 내 업무 | ⓪ 내 업무 | 개발1 |
| BAS-010 | 품목 관리 | 목록·등록 | `/bas/items` | BAS 기준정보 | ① 기준 | 개발1 |
| BAS-020 | 거래처 관리 | 목록·등록 | `/bas/customers` | BAS 기준정보 | ① 기준 | 개발1 |
| BAS-030 | 창고·위치 관리 | 목록·등록 | `/bas/warehouses` | BAS 기준정보 | ① 기준 | 개발1 |
| STD-010 | 제조사양기준서 | 목록·등록 | `/std/spec-sheets` | STD 인쇄 기준 | ① 기준 | 개발1 |
| STD-020 | 표준관리 | 목록·등록 | `/std/standards` | STD 인쇄 기준 | ① 기준 | 개발1 |
| STD-030 | 판관리 | 목록·등록 | `/std/plates` | STD 인쇄 기준 | ① 기준 | 개발1 |
| STD-040 | 시안등록 | 등록 | `/std/artworks` | STD 인쇄 기준 | ① 기준 | 개발1 |
| STD-050 | 표준견본서 | 등록·출력 | `/std/sample-sheets` | STD 인쇄 기준 | ① 기준 | 개발1 |
| STD-060 | 예외제품관리 | 목록·등록 | `/std/exception-items` | STD 인쇄 기준 | ① 기준 | 개발1 |
| WO-010 | 생산의뢰서 | 등록 | `/wo/requests` | WO 작업지시 | ② 수주·지시 | 개발1 |
| WO-020 | 생산지시서 | 등록·출력 | `/wo/orders` | WO 작업지시 | ② 수주·지시 | 개발1 |
| WO-030 | 생산순서관리 | 처리 | `/wo/sequence` | WO 작업지시 | ② 수주·지시 | 개발1 |
| WO-040 | 공정상태 | 조회 | `/wo/status` | WO 작업지시 | ② 수주·지시 | 개발1 |
| MAT-010 | 원자재 입고 | 등록 | `/mat/receipts` | MAT 자재·입고 | ③ 자재·생산 | 개발2 |
| MAT-020 | 불출 | 등록 | `/mat/issues` | MAT 자재·입고 | ③ 자재·생산 | 개발2 |
| MAT-030 | 제품 입고 | 등록 | `/mat/product-receipts` | MAT 자재·입고 | ③ 자재·생산 | 개발2 |
| MAT-040 | 입고·불출 내역 | 조회 | `/mat/history` | MAT 자재·입고 | ③ 자재·생산 | 개발2 |
| PRD-010 | 생산일보 | 등록 | `/prd/daily` | PRD 생산일보 | ③ 자재·생산 | 개발2 |
| PRD-020 | 생산일보출력 | 출력 | `/prd/daily/print` | PRD 생산일보 | ③ 자재·생산 | 개발2 |
| PRD-030 | 생산일보현황 | 조회 | `/prd/status` | PRD 생산일보 | ③ 자재·생산 | 개발2 |
| PRD-040 | 생산지시서 대비 생산 로스율 | 리포트 | `/prd/loss-rate` | PRD 생산일보 | ③ 자재·생산 | 개발2 |
| INS-010 | 검사일보 | 등록 | `/ins/daily` | INS 검사일보 | ③ 자재·생산 | 개발2 |
| INS-020 | 검사일보출력 | 출력 | `/ins/daily/print` | INS 검사일보 | ③ 자재·생산 | 개발2 |
| INS-030 | 검사일보현황 | 조회 | `/ins/status` | INS 검사일보 | ③ 자재·생산 | 개발2 |
| INS-040 | 생산지시서 대비 검사 로스율 | 리포트 | `/ins/loss-rate` | INS 검사일보 | ③ 자재·생산 | 개발2 |
| QC-010 | 입고검사 | 등록 | `/qc/incoming` | QC 품질 검사 | ④ 품질·재고 | 개발2 |
| QC-020 | 제품검사 판정 | 등록 | `/qc/product` | QC 품질 검사 | ④ 품질·재고 | 개발2 |
| QC-030 | 검사 이력 | 조회 | `/qc/history` | QC 품질 검사 | ④ 품질·재고 | 개발2 |
| INV-010 | LOT별 재고 조회 | 조회 | `/inv/stock` | INV 재고 | ④ 품질·재고 | 개발2 |
| INV-020 | 재고 이동 | 등록 | `/inv/moves` | INV 재고 | ④ 품질·재고 | 개발2 |
| INV-030 | 재고 조정·실사 | 등록 | `/inv/adjustments` | INV 재고 | ④ 품질·재고 | 개발2 |
| SHP-010 | 출하 지시 | 등록 | `/shp/orders` | SHP 출하 | ⑤ 출하·수금 | 개발3 |
| SHP-020 | 출하 확정 | 처리 | `/shp/confirm` | SHP 출하 | ⑤ 출하·수금 | 개발3 |
| SHP-030 | 출하 이력 | 조회 | `/shp/history` | SHP 출하 | ⑤ 출하·수금 | 개발3 |
| COL-010 | ERP 수금현황 업로드 | 등록 | `/col/uploads` | COL 수금리포트 | ⑤ 출하·수금 | 개발3 |
| COL-020 | 업로드 이력 | 조회 | `/col/upload-history` | COL 수금리포트 | ⑤ 출하·수금 | 개발3 |
| COL-030 | 거래처 코드 매핑 | 목록·등록 | `/col/customer-map` | COL 수금리포트 | ⑤ 출하·수금 | 개발3 |
| COL-040 | 수금 현황 조회 | 조회 | `/col/collections` | COL 수금리포트 | ⑤ 출하·수금 | 개발3 |
| COL-050 | 거래처별 미수 조회 | 조회 | `/col/receivables` | COL 수금리포트 | ⑤ 출하·수금 | 개발3 |
| COL-060 | 미수 연령 조회 | 조회 | `/col/aging` | COL 수금리포트 | ⑤ 출하·수금 | 개발3 |
| COL-070 | 출하 대비 수금 조회 | 조회 | `/col/shipment-vs-collection` | COL 수금리포트 | ⑤ 출하·수금 | 개발3 |
| TRK-010 | 주문 진행 조회 | 조회 | `/trk/orders` | TRK 통합 조회 | ⑥ 추적·분석 | 개발1 |
| TRK-020 | 납기 현황 | 조회 | `/trk/due` | TRK 통합 조회 | ⑥ 추적·분석 | 개발1 |
| TRK-030 | 거래처 종합 조회 | 조회 | `/trk/customers` | TRK 통합 조회 | ⑥ 추적·분석 | 개발1 |
| LOT-010 | 정방향 추적 | 조회 | `/lot/forward` | LOT LOT 추적 | ⑥ 추적·분석 | 개발2 |
| LOT-020 | 역방향 추적 | 조회 | `/lot/backward` | LOT LOT 추적 | ⑥ 추적·분석 | 개발2 |
| PRP-010 | 월별 가동률 | 리포트 | `/prp/utilization` | PRP 생산 보고서 | ⑥ 추적·분석 | 개발3 |
| PRP-020 | 기계별통계 | 리포트 | `/prp/machines` | PRP 생산 보고서 | ⑥ 추적·분석 | 개발3 |
| PRP-030 | 생산완료집계 | 리포트 | `/prp/completion` | PRP 생산 보고서 | ⑥ 추적·분석 | 개발3 |
| RPT-010 | 수주 리포트 | 리포트 | `/rpt/orders` | RPT 대시보드 | ⑥ 추적·분석 | 개발3 |
| RPT-020 | 생산 리포트 | 리포트 | `/rpt/production` | RPT 대시보드 | ⑥ 추적·분석 | 개발3 |
| RPT-030 | 품질 리포트 | 리포트 | `/rpt/quality` | RPT 대시보드 | ⑥ 추적·분석 | 개발3 |
| RPT-040 | 재고·창고 리포트 | 리포트 | `/rpt/inventory` | RPT 대시보드 | ⑥ 추적·분석 | 개발3 |
| RPT-050 | 출하 리포트 | 리포트 | `/rpt/shipment` | RPT 대시보드 | ⑥ 추적·분석 | 개발3 |
| RPT-060 | 수금 리포트 | 리포트 | `/rpt/collection` | RPT 대시보드 | ⑥ 추적·분석 | 개발3 |
| RPT-070 | 주문 흐름 리포트 | 리포트 | `/rpt/order-flow` | RPT 대시보드 | ⑥ 추적·분석 | 개발3 |
| RPT-080 | 경영 요약 | 리포트 | `/rpt/summary` | RPT 대시보드 | ⑥ 추적·분석 | 개발3 |
| MGT-010 | 경영목표 | 목록·등록 | `/mgt/targets` | MGT 경영관리 | ⑥ 추적·분석 | 아키텍트 |
| MGT-020 | 경보기준 | 목록·등록 | `/mgt/thresholds` | MGT 경영관리 | ⑥ 추적·분석 | 아키텍트 |
| MGT-030 | 위험·조치 | 목록·등록 | `/mgt/issues` | MGT 경영관리 | ⑥ 추적·분석 | 아키텍트 |
| MGT-040 | 재무자료 업로드 | 등록 | `/mgt/financial-imports` | MGT 경영관리 | ⑥ 추적·분석 | 아키텍트 |
| DOC-010 | 문서관리 바로가기 | 외부 연계(SSO) | `/doc/go` | DOC 문서관리 | ⑦ 지원 | 개발1 |
| DOC-020 | 문서관리 계정 매핑 | 목록·등록 | `/doc/account-map` | DOC 문서관리 | ⑦ 지원 | 개발1 |
| SYS-010 | 사용자 관리 | 목록·등록 | `/sys/users` | SYS 시스템 | ⑦ 지원 | 개발1 |
| SYS-020 | 역할·권한 | 설정 | `/sys/roles` | SYS 시스템 | ⑦ 지원 | 개발1 |
| SYS-030 | 공통코드 | 설정 | `/sys/codes` | SYS 시스템 | ⑦ 지원 | 개발1 |
| SYS-040 | 로그 | 조회 | `/sys/logs` | SYS 시스템 | ⑦ 지원 | 개발1 |

## 변경 기록 방법

추가 화면 자료가 확보되면 원본 파일·페이지, 현재 화면 ID, 유지/변경/통합, 근거 결정 ID를 기록한다.
실제 구현 상태는 라우터·테스트와 progress.md의 최신 실측으로 확인한다. 표에 있다는 이유만으로 완료로 표시하지 않는다.
