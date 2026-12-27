# 기능 목록 — 화면 70 → 기능 150 (아키텍트 · 2026-10-26 · D-508 · D-531)

> **이 표가 기능의 원본이다.** `src/lcomfine/app/contracts.py` 가 §2 의 표를 그대로 파싱해 placeholder 화면 · 우측 계약 패널 ·
> `rbac.require_fn` · 게이트에 준다. 표를 고치면 앱이 다음 기동부터 그 값을 쓴다 — 다른 곳에 같은 목록을 또 적지 않는다.
> **전개 전체가 `가설` 이다(D-508).** 정본은 화면(D-505 · D-529 를 뺀 66)과 그 유형만 준다. FP 산정서 원본이 `docs/` 에 오면 이 파일을 그것으로 교체한다.
> 초안은 `tools/gen_function_list.py --draft` 가 한 번 찍었고, 계약 문장은 아키텍트가 손으로 나눠 담았다. 이후 이 파일이 원본이다(생성기는 이 파일을 덮어쓰지 않는다).

## 1. 읽는 법

| 열 | 뜻 |
|---|---|
| ID | `F-<대메뉴 코드>-<화면 번호 앞 두 자리><순번>` — WO-010 의 첫 기능 `F-WO-011`, SHP-020 의 셋째 기능 `F-SHP-023`. 그 기능을 검증하는 테스트에 **표식 `@pytest.mark.fn("F-WO-011")`** 을 붙여야 테스트에 이어진 것으로 센다 |
| 대메뉴 · 화면 ID | `nav.py` 의 코드 · 화면 ID(정본 그대로). 화면명은 `nav.by_id(...)` 에서 읽는다 |
| 기능명 | 아키텍트가 붙인 이름(정본에 없음) |
| 유형 | 쓰기 = `등록` `수정` `삭제` `처리` `저장` `진입` · 읽기 = `조회` `출력`. 화면 유형(정본 type)에서 규칙 A 로 전개한다(아래) |
| 쓰는 테이블 | 그 기능이 **쓰는** 테이블. 읽기 기능은 `-`. 화면은 자기 대메뉴 테이블에만 쓴다 — 예외(QC-010 · QC-020 의 `lot_stock.status`, SHP-010 의 `lot_stock.allocated_qty`, 쓰기 트랜잭션의 `notification`)는 계약 문장에 적었다. 모든 쓰기 뒤의 `sys_change_log`(`audit.log_change`)는 공통 규칙이라 적지 않는다 |
| 권한 | 쓰기 기능: 그 화면에서 `W` 인 부서 이름(정본 순서 영업부 · 생산부 · 출하실 · 디자인·개발실 · 회계부 · 전략부 · 경영진 · 전산 관리자, `·` 로 잇는다). 읽기 기능: `R 이상` = 그 화면 칸이 `R` 또는 `W` 인 부서 전부. 「권한 예외」 쓰기 기능: `R 이상(권한 예외)` — W 부서 없이 화면 R 이상이 실행한다. 칸의 원본은 `permission-matrix.md` |
| API | 그 기능의 엔드포인트 하나. 읽기는 `GET`, 쓰기는 `POST`. 경로의 앞부분은 `nav.path_of(화면 ID)` 와 같다 |
| 담당 | `nav.py` 의 담당(goal.md §3.2) |
| 계약 | 정본 L3 · logic 문장을 **글자 그대로** 앞에 두고, 아키텍트 보강은 뒤에 `·` / `—` 로 잇는다. 정해지지 않은 것은 `미확정 (D-nnn)`. 오류 코드는 `api-contract.md` |

규칙 A (D-508) — 화면 유형 → 기능 (순번 순서):

| 정본 type | 기능 | API 꼴 (`<p>` = `nav.path_of`) |
|---|---|---|
| 조회 · 리포트 · 출력 | 조회 1 | `GET <p>` |
| 등록 | 등록 · 수정 · 조회 3 | `POST <p>` · `POST <p>/{id}` · `GET <p>` |
| 목록·등록 | 등록 · 수정 · 삭제 · 조회 4 | … · `POST <p>/{id}/delete` · … |
| 등록·출력 | 등록 · 수정 · 조회 · 출력 4 | … · `GET <p>/{id}/print` |
| 처리 | 처리 · 조회 2 | `POST <p>/{id}/<동사>` · `GET <p>` |
| 설정 | 저장 · 조회 2 | `POST <p>` · `GET <p>` |
| 외부 연계(SSO) | 진입 · 조회 2 | `POST <p>` · `GET <p>` |

예외는 계약 문장의 표지로만 허용한다(`contracts._validate` · `tests/test_arch_contracts.py` 가 이 낱말을 본다):
- **「수정 없음」** — 정본 logic 이 수정을 막는 등록 화면: INV-030(조정 이력 불변) · COL-010(MES 는 수금 데이터를 고치지 않는다).
- **「유형 예외」** — 정본 type 밖 쓰기 기능 하나를 그 화면 끝에 더한다. 둘뿐이다(데이터 질의 실행은 D-529 로 없앴다): SHP-020 반품·정정 등록(정본 「확정 후 정정은 반품·정정 행」 · `shipment_adjust` · D-515) · HOME-020 알림 처리(정본 「처리하면 닫힘」 · `notification` · D-511).
- **「권한 예외」** — 정본 칸에 W 가 없는 화면의 쓰기 기능: F-DOC-011 문서관리 진입 · F-HOME-022 알림 처리. 권한 칸 `R 이상(권한 예외)` · `Function.permission_exception` 이 참이고, `rbac.require_fn` 은 이 둘에 화면 R 이상을 본다(D-511 · D-514).
- 삭제는 경로를 `/{id}/delete` 로 통일하되, 참조가 생기는 기준 데이터는 「참조가 있으면 지우지 않고 사용 중지로 바꾼다」(SYS-010 은 비활성).

공통 규칙 — 쓰기는 `rbac.require_fn("<ID>")`, 쓰기 뒤에는 `audit.log_change(...)`, 번호는 `numbering.next(kind)` 한 곳(형식 D-509),
알림은 `notify.emit(...)` 한 곳(쓰기 트랜잭션 안 · D-511), 추적은 `trace`, 집계 SQL 은 `stats` · `dashboard` 뿐. 쓰기 기능은 공통으로 「누락 422 · 없는 ID 404」.

## 2. 기능 134줄

| ID | 대메뉴 | 화면 ID | 기능명 | 유형 | 쓰는 테이블 | 권한 | API | 담당 | 계약 |
|---|---|---|---|---|---|---|---|---|---|
| F-HOME-011 | HOME | HOME-010 | 내 할 일 조회 | 조회 | - | R 이상 | `GET /` | 개발1 | 부서별 대기 건 카드 (건수 + 바로가기) · 납기 임박·지연 · 오늘 처리한 건 · 로그인한 사람의 부서에 맞는 대기 건만 모아 보여 준다 · 영업부: 단가·납기 확인이 필요한 의뢰, 납기 D-3 미출하, 판정 끝난 출하 대기 · 생산부: 지시 대기 의뢰, 불출 대기 지시, 입고검사·제품검사 대기 LOT, 일보 미입력 지시 · 출하실: 출하 지시 대기, 판정 완료 LOT · 디자인·개발실: 시안 미등록 의뢰, 판 준비 필요 지시 · 회계부: 미매핑 ERP 거래처, 업로드 오류 행, 90일 초과 미수 · 전략부·경영진: 확정 대기 리포트, 이상 요약 · 카드를 누르면 해당 처리 화면이 조건이 걸린 채 열린다 · 할 일은 저장하지 않고 질의로 센다(스펙 §4.1) · 메인 경로 `/` 이다 · 연결: HOME-020 · TRK-010 |
| F-HOME-021 | HOME | HOME-020 | 알림 조회 | 조회 | - | R 이상 | `GET /home/notifications` | 개발1 | 알림 목록 (읽음·안 읽음) · 알림 → 해당 화면 바로가기 · 앞 단계 부서가 일을 끝내면 다음 부서에 자동으로 알린다 (아래 배치 목록) · 알림은 부서 단위로 가고, 한 사람이 처리하면 같은 부서의 다른 사람에게는 "처리됨"으로 바뀐다 · 알림을 눌러 연 화면에서 처리하면 알림이 닫힌다 · 이벤트 9종과 수신 부서는 D-511 · 「처리됨」·닫힘은 처리 화면의 쓰기 트랜잭션 안에서 `notify` 가 바꾼다 · 알림함에서 직접 처리는 F-HOME-022 · 연결: HOME-010 · HOME-030 |
| F-HOME-022 | HOME | HOME-020 | 알림 처리 | 처리 | notification | R 이상(권한 예외) | `POST /home/notifications/{id}/handle` | 개발1 | 알림은 부서 단위로 가고, 한 사람이 처리하면 같은 부서의 다른 사람에게는 "처리됨"으로 바뀐다 · 알림을 눌러 연 화면에서 처리하면 알림이 닫힌다 — 자기 부서(`to_role` = 사용자 부서)의 알림만 — 다른 부서 알림 ID 는 404 · 그 부서의 행 하나(handled_at · handled_by)를 채운다(D-522 · `notify` 를 통해서만) · 이미 처리된 건은 그대로 200 · 유형 예외: 정본 logic 처리하면 닫힘 (D-511) · 권한 예외: 모든 부서가 알림을 받는데 정본 칸에 W 가 없어 화면 R 이상이면 처리한다 · 누락 422 · 없는 ID 404 |
| F-HOME-031 | HOME | HOME-030 | 알림 설정 저장 | 저장 | notification_setting | 영업부·생산부·출하실·디자인·개발실·회계부·전략부·경영진·전산 관리자 | `POST /home/notification-settings` | 개발1 | 받을 알림 종류 · 부서 기본 알림은 끌 수 없고, 개인 추가 알림만 켜고 끈다 — 부서 기본 알림을 끄려 하면 422 · 받는 방법 (MES 안, 메일, 메신저 연동은 확인 필요) — 메일·메신저는 미확정 (D-518): 칸은 보이되 저장하지 않는다 · 누락 422 · 없는 ID 404 · 자기 부서가 수신하는 이벤트의 끄기만 — 다른 부서 이벤트 구독은 범위 밖(D-511) |
| F-HOME-032 | HOME | HOME-030 | 알림 설정 조회 | 조회 | - | R 이상 | `GET /home/notification-settings` | 개발1 | 받을 알림 종류 · 받는 방법 (MES 안, 메일, 메신저 연동은 확인 필요) · 부서 기본 알림과 개인 추가 알림을 나눠 보인다 · 메일·메신저 칸은 미확정 (D-518) |
| F-BAS-011 | BAS | BAS-010 | 품목 등록 | 등록 | item, customer_item_name | 생산부·전산 관리자 | `POST /bas/items` | 개발1 | 품목 등록·수정 · 규격·단위 · 품목코드 중복 금지 — 코드 중복 422 · 누락 422 · 없는 ID 404 |
| F-BAS-012 | BAS | BAS-010 | 품목 수정 | 수정 | item, customer_item_name | 생산부·전산 관리자 | `POST /bas/items/{id}` | 개발1 | 품목 등록·수정 · 규격·단위 · 품목코드는 바꾸지 않는다 · 사용 여부 변경 포함 · 누락 422 · 없는 ID 404 |
| F-BAS-013 | BAS | BAS-010 | 품목 삭제 | 삭제 | item | 생산부·전산 관리자 | `POST /bas/items/{id}/delete` | 개발1 | 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 사용 중지 품목은 입고·출하 지시에서 고를 수 없다 · 누락 422 · 없는 ID 404 |
| F-BAS-014 | BAS | BAS-010 | 품목 조회 | 조회 | - | R 이상 | `GET /bas/items` | 개발1 | 품목 목록 · 코드·이름·사용 여부로 검색 · 사용 중지 품목은 입고·출하 지시에서 고를 수 없다 |
| F-BAS-021 | BAS | BAS-020 | 거래처 등록 | 등록 | customer, customer_ship_to | 영업부·전산 관리자 | `POST /bas/customers` | 개발1 | 등록·수정 · 거래처 코드 중복 422 · 누락 422 · 없는 ID 404 |
| F-BAS-022 | BAS | BAS-020 | 거래처 수정 | 수정 | customer, customer_ship_to | 영업부·전산 관리자 | `POST /bas/customers/{id}` | 개발1 | 등록·수정 · 거래처 코드는 바꾸지 않는다 · 사용 여부 변경 포함 · 누락 422 · 없는 ID 404 |
| F-BAS-023 | BAS | BAS-020 | 거래처 삭제 | 삭제 | customer | 영업부·전산 관리자 | `POST /bas/customers/{id}/delete` | 개발1 | 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 누락 422 · 없는 ID 404 |
| F-BAS-024 | BAS | BAS-020 | 거래처 조회 | 조회 | - | R 이상 | `GET /bas/customers` | 개발1 | 거래처 목록 · ERP 거래처 코드와의 짝은 수금리포트의 거래처 코드 매핑에서 관리한다 · 연결: COL-030 |
| F-BAS-031 | BAS | BAS-030 | 창고·위치 등록 | 등록 | warehouse, location | 생산부·전산 관리자 | `POST /bas/warehouses` | 개발1 | 창고 목록 · 위치(랙·구역) — 위치는 창고 아래에 둔다 · 코드 중복 422 · 누락 422 · 없는 ID 404 |
| F-BAS-032 | BAS | BAS-030 | 창고·위치 수정 | 수정 | warehouse, location | 생산부·전산 관리자 | `POST /bas/warehouses/{id}` | 개발1 | 창고 목록 · 위치(랙·구역) · 코드는 바꾸지 않는다 · 누락 422 · 없는 ID 404 |
| F-BAS-033 | BAS | BAS-030 | 창고·위치 삭제 | 삭제 | warehouse, location | 생산부·전산 관리자 | `POST /bas/warehouses/{id}/delete` | 개발1 | 재고가 남은 위치는 삭제할 수 없다 — 재고가 남은 위치는 422 · 그 밖에 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 누락 422 · 없는 ID 404 |
| F-BAS-034 | BAS | BAS-030 | 창고·위치 조회 | 조회 | - | R 이상 | `GET /bas/warehouses` | 개발1 | 창고 목록 · 위치(랙·구역) |
| F-STD-011 | STD | STD-010 | 제조사양기준서 등록 | 등록 | spec_sheet | 생산부·전산 관리자 | `POST /std/spec-sheets` | 개발1 | 사양 등록·수정 · 제품별 인쇄 사양 기준을 관리한다 · 제품은 BAS-010 품목에서 고른다 · 누락 422 · 없는 ID 404 |
| F-STD-012 | STD | STD-010 | 제조사양기준서 수정 | 수정 | spec_sheet | 생산부·전산 관리자 | `POST /std/spec-sheets/{id}` | 개발1 | 사양 등록·수정 · 생산지시서를 만들 때 이 사양을 불러온다 · 누락 422 · 없는 ID 404 |
| F-STD-013 | STD | STD-010 | 제조사양기준서 삭제 | 삭제 | spec_sheet | 생산부·전산 관리자 | `POST /std/spec-sheets/{id}/delete` | 개발1 | 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 사용 중지 사양은 생산지시서에서 불러오지 않는다 · 누락 422 · 없는 ID 404 |
| F-STD-014 | STD | STD-010 | 제조사양기준서 조회 | 조회 | - | R 이상 | `GET /std/spec-sheets` | 개발1 | 제품별 사양 목록 · 생산지시서를 만들 때 이 사양을 불러온다 · 연결: WO-020 |
| F-STD-021 | STD | STD-020 | 표준 등록 | 등록 | standard | 생산부·전산 관리자 | `POST /std/standards` | 개발1 | 등록·수정 · 표준 조건을 관리한다 (FINE_MES 화면 내용 확인 필요) — 적용 규칙은 미확정 (D-519): 등록·조회만 하고 다른 화면에 적용하지 않는다 · 누락 422 · 없는 ID 404 |
| F-STD-022 | STD | STD-020 | 표준 수정 | 수정 | standard | 생산부·전산 관리자 | `POST /std/standards/{id}` | 개발1 | 등록·수정 · 적용 규칙은 미확정 (D-519) · 누락 422 · 없는 ID 404 |
| F-STD-023 | STD | STD-020 | 표준 삭제 | 삭제 | standard | 생산부·전산 관리자 | `POST /std/standards/{id}/delete` | 개발1 | 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 누락 422 · 없는 ID 404 |
| F-STD-024 | STD | STD-020 | 표준 조회 | 조회 | - | R 이상 | `GET /std/standards` | 개발1 | 표준 조건 목록 · 표준 조건을 관리한다 (FINE_MES 화면 내용 확인 필요) |
| F-STD-031 | STD | STD-030 | 판 등록 | 등록 | plate, plate_usage | 생산부·디자인·개발실·전산 관리자 | `POST /std/plates` | 개발1 | 판 등록·사용 이력 · 인쇄 판의 보유와 사용 이력을 관리한다 — 판은 `plate`, 사용 이력은 `plate_usage` 한 행 · 누락 422 · 없는 ID 404 |
| F-STD-032 | STD | STD-030 | 판 수정 | 수정 | plate, plate_usage | 생산부·디자인·개발실·전산 관리자 | `POST /std/plates/{id}` | 개발1 | 판 등록·사용 이력 · 판 코드는 바꾸지 않는다 · 누락 422 · 없는 ID 404 |
| F-STD-033 | STD | STD-030 | 판 삭제 | 삭제 | plate | 생산부·디자인·개발실·전산 관리자 | `POST /std/plates/{id}/delete` | 개발1 | 참조가 있으면 지우지 않고 사용 중지로 바꾼다 (사용 이력도 참조다) · 사용 이력(`plate_usage`)은 정본 l3 「판 등록·사용 이력」대로 F-STD-031 · F-STD-032 가 쓰고, 삭제는 `plate` 만 바꾼다 · 누락 422 · 없는 ID 404 |
| F-STD-034 | STD | STD-030 | 판 조회 | 조회 | - | R 이상 | `GET /std/plates` | 개발1 | 판 목록 · 판 등록·사용 이력 |
| F-STD-041 | STD | STD-040 | 시안 등록 | 등록 | artwork | 디자인·개발실·전산 관리자 | `POST /std/artworks` | 개발1 | 시안 이미지 등록 · 제품 연결 · 시안 이미지를 제품에 연결해 작업지시와 함께 볼 수 있게 한다 — 이미지 형식 오류 422 · 누락 422 · 없는 ID 404 |
| F-STD-042 | STD | STD-040 | 시안 수정 | 수정 | artwork | 디자인·개발실·전산 관리자 | `POST /std/artworks/{id}` | 개발1 | 시안 이미지 등록 · 제품 연결 · 누락 422 · 없는 ID 404 |
| F-STD-043 | STD | STD-040 | 시안 조회 | 조회 | - | R 이상 | `GET /std/artworks` | 개발1 | 시안 이미지를 제품에 연결해 작업지시와 함께 볼 수 있게 한다 · 제품별 시안 목록 · 연결: WO-020 |
| F-STD-051 | STD | STD-050 | 표준견본서 등록 | 등록 | sample_sheet | 영업부·전산 관리자 | `POST /std/sample-sheets` | 개발1 | 견본서 작성 · 제품별 표준 견본서를 만들고 출력한다 · 누락 422 · 없는 ID 404 |
| F-STD-052 | STD | STD-050 | 표준견본서 수정 | 수정 | sample_sheet | 영업부·전산 관리자 | `POST /std/sample-sheets/{id}` | 개발1 | 견본서 작성 · 누락 422 · 없는 ID 404 |
| F-STD-053 | STD | STD-050 | 표준견본서 조회 | 조회 | - | R 이상 | `GET /std/sample-sheets` | 개발1 | 제품별 견본서 목록 · 제품별 표준 견본서를 만들고 출력한다 |
| F-STD-054 | STD | STD-050 | 표준견본서 출력 | 출력 | - | R 이상 | `GET /std/sample-sheets/{id}/print` | 개발1 | 출력 — 견본서 한 건을 출력 양식으로 연다 · 없는 ID 404 |
| F-STD-061 | STD | STD-060 | 예외제품 등록 | 등록 | exception_item | 전산 관리자 | `POST /std/exception-items` | 개발1 | 등록 · 예외로 다루는 제품을 지정한다 (적용 규칙은 FINE_MES 확인 필요) — 적용 규칙은 미확정 (D-519): 지정·조회만 하고 다른 화면에 적용하지 않는다 · 누락 422 · 없는 ID 404 |
| F-STD-062 | STD | STD-060 | 예외제품 수정 | 수정 | exception_item | 전산 관리자 | `POST /std/exception-items/{id}` | 개발1 | 등록 · 적용 규칙은 미확정 (D-519) · 누락 422 · 없는 ID 404 |
| F-STD-063 | STD | STD-060 | 예외제품 삭제 | 삭제 | exception_item | 전산 관리자 | `POST /std/exception-items/{id}/delete` | 개발1 | 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 누락 422 · 없는 ID 404 |
| F-STD-064 | STD | STD-060 | 예외제품 조회 | 조회 | - | R 이상 | `GET /std/exception-items` | 개발1 | 예외 제품 목록 |
| F-WO-011 | WO | WO-010 | 생산의뢰 등록 | 등록 | production_request, notification | 영업부·생산부·전산 관리자 | `POST /wo/requests` | 개발1 | 의뢰 등록 (거래처·제품·수량·납기) · 이 화면의 의뢰가 IA 전체의 "수주" 기준이다 · 의뢰번호가 생산지시서 → 일보 → 제품 입고 → 출하로 이어지는 연결 키가 된다 · 영업지원의 발주서는 FINE_MES에 남고, 발주 내용을 의뢰로 등록한다 — 의뢰번호 `numbering.next("REQ")`(형식 D-509) · 사용 중지 품목은 고를 수 없다(BAS-010) · `notify.emit("request_created")` → 생산부·디자인·개발실(D-511) · 누락 422 · 없는 ID 404 |
| F-WO-012 | WO | WO-010 | 생산의뢰 수정 | 수정 | production_request | 영업부·생산부·전산 관리자 | `POST /wo/requests/{id}` | 개발1 | 의뢰 등록 (거래처·제품·수량·납기) · 의뢰번호는 바꾸지 않는다 · 알림 없음 · 누락 422 · 없는 ID 404 |
| F-WO-013 | WO | WO-010 | 생산의뢰 조회 | 조회 | - | R 이상 | `GET /wo/requests` | 개발1 | 의뢰 목록 · 의뢰번호·거래처·납기로 검색 · 연결: WO-020 · RPT-010 · RPT-070 |
| F-WO-021 | WO | WO-020 | 생산지시서 작성 | 등록 | work_order, notification | 생산부·전산 관리자 | `POST /wo/orders` | 개발1 | 지시서 작성 (사양·시안 불러오기) · 생산의뢰 한 건에서 지시서를 만든다 · 지시번호는 불출·제품 입고에서 고르는 값이 된다 (이관할 때) — 지시번호 `numbering.next("WO")`(형식 D-509) · 사양은 STD-010, 시안은 STD-040 에서 불러온다 · 없는 의뢰 404 · `notify.emit("order_issued")` → 생산부(D-511) · 누락 422 · 없는 ID 404 |
| F-WO-022 | WO | WO-020 | 생산지시서 수정 | 수정 | work_order | 생산부·전산 관리자 | `POST /wo/orders/{id}` | 개발1 | 지시서 작성 (사양·시안 불러오기) · 지시번호·의뢰번호는 바꾸지 않는다 · 알림 없음 · 누락 422 · 없는 ID 404 |
| F-WO-023 | WO | WO-020 | 생산지시서 조회 | 조회 | - | R 이상 | `GET /wo/orders` | 개발1 | 지시 목록 · 연결: WO-010 · STD-010 · MAT-020 · MAT-030 |
| F-WO-024 | WO | WO-020 | 생산지시서 출력 | 출력 | - | R 이상 | `GET /wo/orders/{id}/print` | 개발1 | 지시서 출력 — 지시서 한 건을 출력 양식으로 연다 · 없는 ID 404 |
| F-WO-031 | WO | WO-030 | 작업 순서 변경 | 처리 | work_sequence | 생산부·전산 관리자 | `POST /wo/sequence/{id}/move` | 개발1 | 순서 변경 · 설비별로 지시의 작업 순서를 정한다 — 같은 설비 안에서 지시의 순서를 옮긴다 · 설비는 SYS-030 공통코드 · 누락 422 · 없는 ID 404 |
| F-WO-032 | WO | WO-030 | 생산순서 조회 | 조회 | - | R 이상 | `GET /wo/sequence` | 개발1 | 설비별 작업 순서 |
| F-WO-041 | WO | WO-040 | 공정상태 조회 | 조회 | - | R 이상 | `GET /wo/status` | 개발1 | 지시별 공정 진행 상태 · 지시별 진행 단계를 한 화면에서 본다 · 뷰 `v_work_order_status` 를 읽기만 한다 · 연결: RPT-020 |
| F-MAT-011 | MAT | MAT-010 | 원자재 입고 등록 | 등록 | material_receipt, material_lot, lot_stock, notification | 생산부·전산 관리자 | `POST /mat/receipts` | 개발2 | 입고 헤더(공급사·입고일) · LOT 행 입력 · 입고 LOT 번호 자동 채번 · 입고검사 대상은 검사 대기 상태로 재고에 잡힌다 — LOT 번호 `numbering.next("MLOT")`(형식 D-509) · `lot_stock` 에 검사대기로 넣는다(D-510) · 사용 중지 품목은 고를 수 없다(BAS-010) · `notify.emit("material_received")` → 생산부(D-511) · 누락 422 · 없는 ID 404 |
| F-MAT-012 | MAT | MAT-010 | 원자재 입고 수정 | 수정 | material_receipt, material_lot, lot_stock, material_receipt_correction | 생산부·전산 관리자 | `POST /mat/receipts/{id}` | 개발2 | 입고 헤더(공급사·입고일) · LOT 행 입력 · LOT 번호는 바꾸지 않는다 · 수정 가능 범위는 D-703 · 취소는 지우지 않고 취소 표시로 남긴다(MAT-040) · 마감 후에는 관리자만 변경 사유를 입력해 정정 가능 · 변경 전후 금액과 항목을 같은 트랜잭션에서 기록 · 알림 없음 · 누락 422 · 없는 ID 404 |
| F-MAT-013 | MAT | MAT-010 | 원자재 입고 조회 | 조회 | - | R 이상 | `GET /mat/receipts` | 개발2 | 입고 목록 · 라벨 출력(입고 건의 LOT 라벨 양식을 연다 — 읽기) · 입고 원가 · 마감 변경이력 조회 · 연결: QC-010 · INV-010 |
| F-MAT-014 | MAT | MAT-010 | 자재 입고 월마감 | 처리 | material_receipt_close | 전산 관리자 | `POST /mat/receipts/month-close` | 개발2 | 유형 예외 · 전산 관리자만 입고일 기준으로 월마감 확정 · 마감 월 신규 입고 제한 · 동일 월 재요청은 멱등 |
| F-MAT-021 | MAT | MAT-020 | 불출 등록 | 등록 | material_issue, material_issue_line, lot_stock, stock_move | 생산부·전산 관리자 | `POST /mat/issues` | 개발2 | 작업지시 번호 · 불출 LOT 선택 · 변경 (공정 이관 시): 작업지시 번호를 직접 입력하지 않고 생산지시서 목록에서 고른다 · 공정을 FINE_MES에 두면 번호를 직접 입력한다 · 검사 대기·불합격 LOT는 불출할 수 없다 — 검사대기·보류 LOT 는 422(D-510) · 불출 수량은 가용 수량 안에서 · 누락 422 · 없는 ID 404 |
| F-MAT-022 | MAT | MAT-020 | 불출 수정 | 수정 | material_issue, material_issue_line, lot_stock, stock_move | 생산부·전산 관리자 | `POST /mat/issues/{id}` | 개발2 | 불출 LOT 선택 · 수정 가능 범위는 D-703 · 취소는 지우지 않고 취소 표시로 남긴다(MAT-040) · 누락 422 · 없는 ID 404 |
| F-MAT-023 | MAT | MAT-020 | 불출 조회 | 조회 | - | R 이상 | `GET /mat/issues` | 개발2 | 불출 목록 · 지시번호·LOT 로 검색 · 연결: WO-020 · LOT-010 |
| F-MAT-031 | MAT | MAT-030 | 제품 입고 등록 | 등록 | product_receipt, product_lot, lot_stock, notification | 생산부·전산 관리자 | `POST /mat/product-receipts` | 개발2 | 작업지시 번호 · 제품 LOT·수량 · 변경 (공정 이관 시): 지시를 고르면 생산일보의 완료 수량을 기본값으로 불러온다 · 제품 LOT는 지시번호와 묶여 LOT 추적에 쓰인다 · 제품검사 판정 전까지 검사 대기 상태다 — 제품 LOT `numbering.next("PLOT")`(형식 D-509) · `lot_stock` 에 검사대기로 넣는다(D-510) · `notify.emit("product_received")` → 생산부(D-511) · 누락 422 · 없는 ID 404 |
| F-MAT-032 | MAT | MAT-030 | 제품 입고 수정 | 수정 | product_receipt, product_lot, lot_stock | 생산부·전산 관리자 | `POST /mat/product-receipts/{id}` | 개발2 | 제품 LOT·수량 · LOT 번호·지시번호는 바꾸지 않는다 · 취소는 지우지 않고 취소 표시로 남긴다(MAT-040) · 알림 없음 · 누락 422 · 없는 ID 404 |
| F-MAT-033 | MAT | MAT-030 | 제품 입고 조회 | 조회 | - | R 이상 | `GET /mat/product-receipts` | 개발2 | 제품 입고 목록 · 지시번호·제품 LOT 로 검색 · 연결: WO-020 · PRD-010 · QC-020 |
| F-MAT-041 | MAT | MAT-040 | 입고·불출 내역 조회 | 조회 | - | R 이상 | `GET /mat/history` | 개발2 | 기간·품목·공급사 조건 · 엑셀 · 취소 건은 취소 표시로 남긴다 |
| F-PRD-011 | PRD | PRD-010 | 생산일보 등록 | 등록 | production_daily | 생산부·전산 관리자 | `POST /prd/daily` | 개발2 | 일자·설비 선택 · 지시별 생산량·로스 입력 · 지시번호별로 생산량과 로스를 일 단위로 입력한다 — 지시 × 일자 × 설비 한 행(스펙 §4.1) · 같은 조합 중복 422 · 설비는 SYS-030 공통코드 · 누락 422 · 없는 ID 404 |
| F-PRD-012 | PRD | PRD-010 | 생산일보 수정 | 수정 | production_daily | 생산부·전산 관리자 | `POST /prd/daily/{id}` | 개발2 | 지시별 생산량·로스 입력 · 지시 × 일자 × 설비는 바꾸지 않는다 · 누락 422 · 없는 ID 404 |
| F-PRD-013 | PRD | PRD-010 | 생산일보 조회 | 조회 | - | R 이상 | `GET /prd/daily` | 개발2 | 일자·설비별 일보 목록 · 연결: WO-020 · MAT-030 |
| F-PRD-021 | PRD | PRD-020 | 생산일보 출력 | 조회 | - | R 이상 | `GET /prd/daily/print` | 개발2 | 일자 선택 · 출력 양식 · 입력한 일보를 양식으로 출력한다 — PRD-010 이 입력한 일보를 읽기만 한다 |
| F-PRD-031 | PRD | PRD-030 | 생산일보현황 조회 | 조회 | - | R 이상 | `GET /prd/status` | 개발2 | 기간·설비·제품 조건 · 기간별 일보를 모아 본다 |
| F-PRD-041 | PRD | PRD-040 | 생산 로스율 조회 | 조회 | - | R 이상 | `GET /prd/loss-rate` | 개발2 | 기간·지시 조건 · 지시별 로스율 · 지시 수량 대비 생산 로스를 비율로 본다 (산식은 FINE_MES 확인 필요) — 산식은 미확정 (D-519): 원 수량(지시 · 생산 · 로스)을 함께 보인다 · 연결: RPT-020 |
| F-INS-011 | INS | INS-010 | 검사일보 등록 | 등록 | inspection_daily | 생산부·전산 관리자 | `POST /ins/daily` | 개발2 | 일자 선택 · 지시별 검사 수량·불량 입력 · 공정 검사 결과를 일 단위로 입력한다 · 입고검사·제품검사 판정(품질 검사 메뉴)과는 다른 공정 검사 기록이다 · 누락 422 · 없는 ID 404 |
| F-INS-012 | INS | INS-010 | 검사일보 수정 | 수정 | inspection_daily | 생산부·전산 관리자 | `POST /ins/daily/{id}` | 개발2 | 지시별 검사 수량·불량 입력 · 누락 422 · 없는 ID 404 |
| F-INS-013 | INS | INS-010 | 검사일보 조회 | 조회 | - | R 이상 | `GET /ins/daily` | 개발2 | 일자별 검사일보 목록 · 연결: QC-020 |
| F-INS-021 | INS | INS-020 | 검사일보 출력 | 조회 | - | R 이상 | `GET /ins/daily/print` | 개발2 | 일자 선택 · 출력 양식 · 입력한 검사일보를 양식으로 출력한다 — INS-010 이 입력한 일보를 읽기만 한다 |
| F-INS-031 | INS | INS-030 | 검사일보현황 조회 | 조회 | - | R 이상 | `GET /ins/status` | 개발2 | 기간·제품 조건 · 기간별 검사일보를 모아 본다 |
| F-INS-041 | INS | INS-040 | 검사 로스율 조회 | 조회 | - | R 이상 | `GET /ins/loss-rate` | 개발2 | 기간·지시 조건 · 지시별 검사 로스율 · 지시 수량 대비 검사 로스를 비율로 본다 (산식은 FINE_MES 확인 필요) — 산식은 미확정 (D-519): 원 수량(지시 · 검사 · 불량)을 함께 보인다 · 연결: RPT-030 |
| F-QC-011 | QC | QC-010 | 입고검사 판정 | 등록 | incoming_inspection, lot_stock | 생산부·전산 관리자 | `POST /qc/incoming` | 개발2 | 검사 항목 · 판정 · 합격 시 가용, 불합격 시 보류로 재고 상태가 바뀐다 — 쓰기 경계 예외: `lot_stock.status` 를 검사대기 → 가용/보류로 바꾼다(D-510) · 검사대기 LOT 가 아니면 422 · 누락 422 · 없는 ID 404 |
| F-QC-012 | QC | QC-010 | 입고검사 재판정 | 수정 | incoming_inspection, lot_stock | 생산부·전산 관리자 | `POST /qc/incoming/{id}` | 개발2 | 재판정은 고치지 않고 새 행으로 남긴다 — 이전 판정은 QC-030 에 함께 보인다(D-515) · 합격 시 가용, 불합격 시 보류로 재고 상태가 바뀐다 · 누락 422 · 없는 ID 404 |
| F-QC-013 | QC | QC-010 | 입고검사 조회 | 조회 | - | R 이상 | `GET /qc/incoming` | 개발2 | 검사 대기 LOT · 연결: MAT-010 |
| F-QC-021 | QC | QC-020 | 제품검사 판정 | 등록 | product_inspection, lot_stock, notification | 생산부·전산 관리자 | `POST /qc/product` | 개발2 | 검사 결과 · 판정 · 미판정·불합격 제품 LOT는 출하 확정 불가 — 쓰기 경계 예외: `lot_stock.status` 를 검사대기 → 가용/보류로 바꾼다(D-510) · `notify.emit("judged")` → 출하실·영업부(D-511) · 누락 422 · 없는 ID 404 |
| F-QC-022 | QC | QC-020 | 제품검사 재판정 | 수정 | product_inspection, lot_stock, notification | 생산부·전산 관리자 | `POST /qc/product/{id}` | 개발2 | `{id}` 는 제품 LOT id(D-701) · 재판정은 `product_inspection` 의 새 행 — LOT 의 판정은 가장 최근 행 · 불합격 → 합격은 보류 → 가용 · 출하 확정 후의 재판정은 나간 출하를 바꾸지 않는다(D-515) · `notify.emit("judged")` · 누락 422 · 없는 ID 404 |
| F-QC-023 | QC | QC-020 | 제품검사 조회 | 조회 | - | R 이상 | `GET /qc/product` | 개발2 | 제품 LOT 목록 · 연결: MAT-030 · SHP-020 |
| F-QC-031 | QC | QC-030 | 검사 이력 조회 | 조회 | - | R 이상 | `GET /qc/history` | 개발2 | 기간·품목·판정 조건 · 재판정 건은 이전 판정을 함께 보여 준다 |
| F-INV-011 | INV | INV-010 | LOT별 재고 조회 | 조회 | - | R 이상 | `GET /inv/stock` | 개발2 | 품목·창고·LOT 조건 · 상태 필터(가용·검사 대기·보류) · 가용 수량 = 현재고 − 출하 지시 할당량 — 상태 칩 4: 검사대기 · 가용 · 보류 · 할당(D-510) |
| F-INV-021 | INV | INV-020 | 재고 이동 등록 | 등록 | stock_move, lot_stock, product_lot, material_lot | 생산부·전산 관리자 | `POST /inv/moves` | 개발2 | 출발·도착 위치 · LOT·수량 · LOT를 나눠 옮기면 원 LOT 번호에 분할 순번을 붙인다 — 분할 순번 `-01`(D-509) · 분할 LOT 는 새 LOT 행(`parent_lot_id` = 원 LOT · 번호 `-01` 순번 · D-509) · 이동 수량이 가용 수량을 넘으면 422 · 누락 422 · 없는 ID 404 |
| F-INV-022 | INV | INV-020 | 재고 이동 수정 | 수정 | stock_move, lot_stock | 생산부·전산 관리자 | `POST /inv/moves/{id}` | 개발2 | 출발·도착 위치 · LOT·수량 · 누락 422 · 없는 ID 404 |
| F-INV-023 | INV | INV-020 | 재고 이동 조회 | 조회 | - | R 이상 | `GET /inv/moves` | 개발2 | 이동 목록 · LOT·위치로 검색 |
| F-INV-031 | INV | INV-030 | 재고 조정 등록 | 등록 | stock_adjust, lot_stock | 생산부·전산 관리자 | `POST /inv/adjustments` | 개발2 | 실사 수량 · 차이 사유 · 차이 사유는 필수 — 사유가 없으면 422 · 수정 없음(정본 「조정 이력은 수정·삭제하지 않는다」) · 누락 422 · 없는 ID 404 |
| F-INV-032 | INV | INV-030 | 재고 조정 조회 | 조회 | - | R 이상 | `GET /inv/adjustments` | 개발2 | 조정 이력 목록 · 조정 이력은 수정·삭제하지 않는다 · 연결: RPT-040 |
| F-SHP-011 | SHP | SHP-010 | 출하 지시 등록 | 등록 | shipment_order, shipment_line, lot_stock, notification | 영업부·출하실·전산 관리자 | `POST /shp/orders` | 개발3 | 거래처·납기 · 품목·수량 · LOT 할당 · 생산의뢰 번호 (공정 이관 시) · 가용 재고 안에서만 LOT를 할당한다 · 변경 (공정 이관 시): 생산의뢰 번호를 고르면 거래처·제품·수량·납기를 불러온다. 수주와 출하가 이어져 납기 준수율을 낼 수 있다 — 쓰기 경계 예외: `lot_stock.allocated_qty` 를 잡는다(D-510) · 가용 수량을 넘는 할당 422 · 사용 중지 품목은 고를 수 없다(BAS-010) · 출하 번호 `numbering.next("SHP")`(형식 D-509) · `notify.emit("shipment_ordered")` → 출하실(D-511 · D-523) · 누락 422 · 없는 ID 404 |
| F-SHP-012 | SHP | SHP-010 | 출하 지시 수정 | 수정 | shipment_order, shipment_line, lot_stock | 영업부·출하실·전산 관리자 | `POST /shp/orders/{id}` | 개발3 | 품목·수량 · LOT 할당 · 할당을 바꾸면 `lot_stock.allocated_qty` 를 다시 잡는다(쓰기 경계 예외) · 확정된 출하는 422 · 알림 없음 · 누락 422 · 없는 ID 404 · 라인을 전부 제거하면 지시 취소(status 취소 · 할당 전부 해제) — 별도 취소 기능 없음(Ruling 21) |
| F-SHP-013 | SHP | SHP-010 | 출하 지시 조회 | 조회 | - | R 이상 | `GET /shp/orders` | 개발3 | 출하 지시 목록 · 거래처·납기·상태로 검색 · 연결: WO-010 · INV-010 |
| F-SHP-021 | SHP | SHP-020 | 출하 확정 | 처리 | shipment_order, lot_stock, stock_move, notification | 출하실·전산 관리자 | `POST /shp/confirm/{id}/confirm` | 개발3 | 검사 판정 확인 · 검사 미판정·불합격 LOT가 있으면 확정을 막는다 — 미판정·불합격 LOT 가 하나라도 있으면 422(D-515) · 출하 수량만큼 `lot_stock.qty` 와 `allocated_qty` 를 함께 줄이고(가용은 그대로 · D-510) `stock_move` 를 LOT 라인마다 1행(사유 출하) · `notify.emit("shipment_confirmed")` → 영업부·회계부(D-511) · 확정 후 정정은 F-SHP-023 반품·정정 등록 · 누락 422 · 없는 ID 404 |
| F-SHP-022 | SHP | SHP-020 | 출하 확정 대상 조회 | 조회 | - | R 이상 | `GET /shp/confirm` | 개발3 | 확정 대상 · 연결: QC-020 · LOT-010 |
| F-SHP-023 | SHP | SHP-020 | 반품·정정 등록 | 처리 | shipment_adjust | 출하실·전산 관리자 | `POST /shp/confirm/{id}/adjust` | 개발3 | 확정 후 정정은 반품·정정 행으로 남긴다 — 확정된 출하만(확정 전이면 422) · 구분(반품 · 정정) · 수량 · 사유 필수 — 재고(`lot_stock` · `stock_move`)는 바꾸지 않는다, 재고 반영은 미확정 (D-515) · 불변 행(고치거나 지우지 않는다) · 원 출하 번호로 SHP-030 이 묶어 보여 준다 · 유형 예외: 정본 logic 의 반품·정정 행(D-515) · 누락 422 · 없는 ID 404 |
| F-SHP-031 | SHP | SHP-030 | 출하 이력 조회 | 조회 | - | R 이상 | `GET /shp/history` | 개발3 | 기간·거래처·품목 조건 · 반품·정정 행을 원 출하 아래에 묶어 보여 준다 · FINE_MES 출하실 > 완료현황에 해당한다 — 반품·정정 행은 F-SHP-023 이 쓴 `shipment_adjust` 를 원 출하 번호로 묶는다 · 연결: COL-070 |
| F-COL-011 | COL | COL-010 | ERP 수금현황 업로드 | 등록 | erp_upload_batch, erp_upload_row, erp_column_map, notification | 회계부·전산 관리자 | `POST /col/uploads` | 개발3 | 기준 기간 선택 · ERP 엑셀 파일 올리기 · 검증 결과 미리보기 · 반영 · ERP에서 내려받은 수금현황 엑셀을 양식 변환 없이 그대로 올린다 · 처음 한 번 열 이름 매핑(거래처코드, 일자, 매출액, 수금액, 수단, 어음 만기 등)을 저장해 두고 다음부터 자동 적용한다 · 검증: 필수 열, 숫자·날짜 형식, 거래처 코드 매핑 여부. 오류 행은 빨간색으로 표시하고 반영에서 뺀다 · 같은 기준 기간을 다시 올리면 이전 회차를 새 회차로 바꾼다. 이전 회차는 지우지 않고 이력에 남는다 — 열 구성은 미확정 (D-516): 열 매핑(`erp_column_map`)이 흡수한다 · 회차 `numbering.next("ERP")`(형식 D-509) · 오류·미매핑 행이 있으면 `notify.emit("erp_upload_error")` → 회계부(D-511) · 수정 없음(정본 「MES는 수금 데이터를 고치지 않는다. 원본은 ERP이고 틀리면 ERP에서 고쳐 다시 올린다」) · 누락 422 · 없는 ID 404 |
| F-COL-012 | COL | COL-010 | 업로드 결과 조회 | 조회 | - | R 이상 | `GET /col/uploads` | 개발3 | 검증 결과 미리보기 · 현재 반영 회차의 건수·오류 건 · 연결: COL-020 · COL-030 |
| F-COL-021 | COL | COL-020 | 업로드 이력 조회 | 조회 | - | R 이상 | `GET /col/upload-history` | 개발3 | 회차 목록 (기간·건수·오류 건·올린 사람) · 회차별 오류 행 보기 · 현재 반영된 회차와 교체된 회차를 구분해 보여 준다 |
| F-COL-031 | COL | COL-030 | 거래처 코드 매핑 등록 | 등록 | erp_customer_map, erp_upload_row | 회계부·전산 관리자 | `POST /col/customer-map` | 개발3 | ERP 거래처코드 ↔ MES 거래처 · 매핑하면 해당 오류 행을 다시 반영할 수 있다 · 이 매핑이 출하(MES)와 수금(ERP)을 잇는 유일한 키다 — ERP 코드 하나에 MES 거래처 하나 · 중복 422 · 누락 422 · 없는 ID 404 |
| F-COL-032 | COL | COL-030 | 거래처 코드 매핑 수정 | 수정 | erp_customer_map, erp_upload_row | 회계부·전산 관리자 | `POST /col/customer-map/{id}` | 개발3 | ERP 거래처코드 ↔ MES 거래처 · 매핑하면 해당 오류 행을 다시 반영할 수 있다 · 누락 422 · 없는 ID 404 |
| F-COL-033 | COL | COL-030 | 거래처 코드 매핑 삭제 | 삭제 | erp_customer_map | 회계부·전산 관리자 | `POST /col/customer-map/{id}/delete` | 개발3 | 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 재반영은 F-COL-031 · F-COL-032 가 `erp_upload_row` 를 쓴다 — 사용 중지는 매핑만 바꾼다 · 누락 422 · 없는 ID 404 |
| F-COL-034 | COL | COL-030 | 거래처 코드 매핑 조회 | 조회 | - | R 이상 | `GET /col/customer-map` | 개발3 | 미매핑 코드 목록 · 업로드에서 처음 보는 ERP 코드는 미매핑 목록에 쌓인다 · 연결: BAS-020 · COL-010 |
| F-COL-041 | COL | COL-040 | 수금 현황 조회 | 조회 | - | R 이상 | `GET /col/collections` | 개발3 | 기간·거래처·수단 조건 · 일자별 수금 목록 · 엑셀 · 어음은 만기일과 만기 도래 여부를 함께 보여 준다 |
| F-COL-051 | COL | COL-050 | 거래처별 미수 조회 | 조회 | - | R 이상 | `GET /col/receivables` | 개발3 | 기준일 · 거래처별 매출·수금·미수 잔액 · ERP 수금현황에 매출(청구)액과 잔액 열이 있다는 가정이다 (확인 필요) · 미수 0인 거래처는 기본으로 숨긴다 — 매출액·잔액 열이 매핑되지 않으면 미확정 (D-516) |
| F-COL-061 | COL | COL-060 | 미수 연령 조회 | 조회 | - | R 이상 | `GET /col/aging` | 개발3 | 기준일 · 구간별 금액 (30·60·90일, 90일 초과) · 매출일 기준 경과일로 나눈다 · 90일 초과는 AI 리포트의 수금 리포트에서 따로 짚는다 — 매출 열이 매핑되지 않으면 미확정 (D-516) · 연결: RPT-060 |
| F-COL-071 | COL | COL-070 | 출하 대비 수금 조회 | 조회 | - | R 이상 | `GET /col/shipment-vs-collection` | 개발3 | 월·거래처 선택 · MES 출하 수량·건수와 ERP 매출·수금 나란히 · 거래처 코드 매핑으로 MES 출하와 ERP 수금을 월·거래처 단위로 맞춘다 · 출하 건 하나와 수금 한 건을 짝짓지는 않는다 (ERP 수금이 거래처 단위이기 때문) · 연결: SHP-030 · COL-030 |
| F-TRK-011 | TRK | TRK-010 | 주문 진행 조회 | 조회 | - | R 이상 | `GET /trk/orders` | 개발1 | 의뢰번호·거래처·제품 검색 · 단계 막대 (의뢰 → 지시 → 생산 → 검사 → 제품 입고 → 출하) · 단계별 날짜·수량·담당 부서 · 생산의뢰 번호 하나로 지금 어느 단계인지와 남은 수량을 실시간으로 보여 준다 · 고객 납기 문의에 영업부가 생산부에 묻지 않고 바로 답할 수 있게 하는 화면이다 · 공정을 FINE_MES에 두면 의뢰·지시·일보는 연계로 받은 값으로 보여 준다 — 읽기만(어떤 업무 테이블에도 쓰지 않는다) · 수치 집계(준수율 · 수금 · 미수 연령)는 `stats` 뿐, 의뢰별 진행 · 단계 조회 SQL 은 라우터(D-607 · Ruling 26) · 연결: WO-010 · WO-040 · MAT-030 · SHP-030 |
| F-TRK-021 | TRK | TRK-020 | 납기 현황 조회 | 조회 | - | R 이상 | `GET /trk/due` | 개발1 | 납기 임박 (D-7, D-3) · 납기 지연 · 거래처·제품별 · 납기는 생산의뢰서 값, 완료는 출하 확정일 기준 · 지연 건은 어느 단계에서 멈췄는지 함께 보여 준다 — 읽기만 · 납기 준수율 수치는 `stats.due_compliance(period)`(Ruling 23 · D-804 · 조회 인자 `period=YYYY-MM` · 기본 이번 달 · 반영 없음 = 미수집) · 임박 · 지연 · 단계 조회 SQL 은 라우터(D-607 · Ruling 26) · 연결: TRK-010 · RPT-050 |
| F-TRK-031 | TRK | TRK-030 | 거래처 종합 조회 | 조회 | - | R 이상 | `GET /trk/customers` | 개발1 | 거래처 선택 · 진행 중 주문 · 가용 재고 (그 거래처 제품) · 최근 출하 · 수금·미수 (ERP 업로드 기준일 표시) · 영업부가 고객 통화 중에 한 화면으로 주문·재고·출하·미수를 확인한다 · 미수는 회계부가 올린 ERP 데이터를 그대로 보여 주고 고치지 않는다 — 읽기만 · 수금 칸은 `stats.customer_receivable(customer_id)`(W2 공표 · status 미수집 / 미확정 (D-516) / ok · ERP 업로드 기준일 = `asof`) · 연결: COL-050 · INV-010 · SHP-030 |
| F-LOT-011 | LOT | LOT-010 | 정방향 추적 | 조회 | - | R 이상 | `GET /lot/forward` | 개발2 | 원자재 LOT 입력 · 불출 → 지시 → 제품 입고 → 출하 · 작업지시 번호로 불출과 제품 입고를 잇는다 — 분할 LOT 는 `stock_move` 의 원 LOT 로 잇는다(스펙 §4.2) · `trace` 로 읽기만 |
| F-LOT-021 | LOT | LOT-020 | 역방향 추적 | 조회 | - | R 이상 | `GET /lot/backward` | 개발2 | 출하 번호·제품 LOT 입력 · 원자재 LOT 목록 · 클레임 대응: 출하 한 건에서 원자재 LOT까지 거슬러 올라간다 — 출하 번호 또는 제품 LOT 하나에서 원자재 LOT 목록까지(완료 기준 · 스펙 §4.2) · 분할 LOT 는 `stock_move` 의 원 LOT 로 잇는다 · `trace` 로 읽기만 |
| F-PRP-011 | PRP | PRP-010 | 월별 가동률 조회 | 조회 | - | R 이상 | `GET /prp/utilization` | 개발3 | 연·월 선택 · 설비별 가동률 · 월 단위 설비 가동률을 본다 — 집계 SQL 은 `stats` 뿐 · 읽기만 · 연결: RPT-020 |
| F-PRP-021 | PRP | PRP-020 | 기계별통계 조회 | 조회 | - | R 이상 | `GET /prp/machines` | 개발3 | 기간 선택 · 기계별 생산·로스 통계 · 기계별 생산 통계를 본다 — 집계 SQL 은 `stats` 뿐 · 읽기만 |
| F-PRP-031 | PRP | PRP-030 | 생산완료집계 조회 | 조회 | - | R 이상 | `GET /prp/completion` | 개발3 | 기간·거래처 조건 · 완료 수량 집계 · 생산 완료 건을 집계한다 — 집계 SQL 은 `stats` 뿐 · 읽기만 · 연결: MAT-030 |
| F-RPT-011 | RPT | RPT-010 | 수주 리포트 조회 | 조회 | - | R 이상 | `GET /rpt/orders` | 개발3 | 기간별 생산의뢰 건수·수량 · 거래처 상위 · 납기 분포 · 미착수 의뢰 · 원천: 생산의뢰서 · 의뢰는 있는데 지시서가 없는 건을 "미착수"로 짚는다 — 집계 정의 D-512 · 집계 SQL 은 `dashboard` 뿐 · 기간·거래처 필터 · 읽기만 · 연결: WO-010 |
| F-RPT-021 | RPT | RPT-020 | 생산 리포트 조회 | 조회 | - | R 이상 | `GET /rpt/production` | 개발3 | 지시 대비 생산 실적 · 생산 로스율 · 가동률·기계별 · 원천: 생산일보, 생산 로스율, 월별 가동률, 기계별통계 — 집계 정의 D-512 · 로스율 산식은 미확정 (D-519) · 집계 SQL 은 `dashboard` 뿐 · 기간 필터 · 읽기만 · 연결: PRD-040 · PRP-010 |
| F-RPT-031 | RPT | RPT-030 | 품질 리포트 조회 | 조회 | - | R 이상 | `GET /rpt/quality` | 개발3 | 검사 로스율 · 입고·제품 불합격 LOT · 재판정 · 원천: 검사일보(공정), 입고검사·제품검사 판정 — 집계 정의 D-512 · 로스율 산식은 미확정 (D-519) · 집계 SQL 은 `dashboard` 뿐 · 기간 필터 · 읽기만 · 연결: INS-040 · QC-030 |
| F-RPT-041 | RPT | RPT-040 | 재고·창고 리포트 조회 | 조회 | - | R 이상 | `GET /rpt/inventory` | 개발3 | 입고·불출 · 재고 변동 상위 · 장기 체류 LOT · 실사 차이 · 원천: 자재·입고, 재고 — 집계 정의 D-512 · 집계 SQL 은 `dashboard` 뿐 · 기간 필터 · 읽기만 · 연결: INV-030 |
| F-RPT-051 | RPT | RPT-050 | 출하 리포트 조회 | 조회 | - | R 이상 | `GET /rpt/shipment` | 개발3 | 출하 건수·수량 · 거래처별 · 납기 준수율 · 원천: 출하 · 납기 준수율은 출하 지시에 생산의뢰 번호가 있을 때(공정 이관 시)만 낸다 — 집계 정의 D-512 · 집계 SQL 은 `dashboard` 뿐 · 기간·거래처 필터 · 읽기만 · 연결: SHP-010 |
| F-RPT-061 | RPT | RPT-060 | 수금 리포트 조회 | 조회 | - | R 이상 | `GET /rpt/collection` | 개발3 | 월별 수금액 · 출하 대비 수금 · 미수 연령 · 90일 초과 거래처 · 원천: ERP 수금현황 업로드분 · 가장 최근 업로드 기준일을 리포트에 명시한다 — 집계 정의 D-512 · 집계 SQL 은 `dashboard` 뿐 · 기간·거래처 필터 · 읽기만 · 연결: COL-060 · COL-070 |
| F-RPT-071 | RPT | RPT-070 | 수주별 진행현황 조회 | 조회 | - | R 이상 | `GET /rpt/order-flow` | 개발3 | 수주별 진행 단계 · 상태(정상 · 주의 · 지연 · D-532) · 의뢰별 단계 소요일 (의뢰 → 지시 → 생산 완료 → 제품 입고 → 출하) · 병목 단계 · 거래처·월별 수금 · 생산의뢰 번호를 키로 의뢰부터 출하까지 단계별 날짜를 잇는다 · 수금은 거래처·월 단위로 붙인다 (건 단위로 짝짓지 않음) · 수금을 보이는 화면이므로 ERP 업로드 기준일을 함께 명시한다(RPT-060 과 같이 · Ruling 29 · DEF-QA2-005) · 단계 소요일이 기준보다 긴 의뢰를 병목으로 짚는다 (기준일 수는 설계 때 확정) — 병목 기준일은 미확정 (D-520): 단계 소요일만 보인다 · 집계 정의 D-512 · 집계 SQL 은 `dashboard` 뿐 · 읽기만 · 연결: WO-010 · WO-020 · MAT-030 · SHP-030 · COL-070 |
| F-RPT-081 | RPT | RPT-080 | 경영 요약 조회 | 조회 | - | R 이상 | `GET /rpt/summary` | 개발3 | 일일 · 주간 · 월간 · 위 리포트의 핵심 수치와 짧은 해설 · 일일은 창고·출하 중심, 주간·월간에 수주·생산·수금을 더한다 — 집계 정의 D-512 · 집계 SQL 은 `dashboard` 뿐 · 읽기만 |
| F-MGT-011 | MGT | MGT-010 | 경영목표 등록 | 등록 | management_target, management_target_version | 전략부 · 전산 관리자 | `POST /mgt/targets` | 아키텍트 | 연간·월간·주간 목표 · 지표·기간·범위·값·단위·방향성을 등록한다 · 겹치는 유효 목표는 422 · 변경 감사 로그 |
| F-MGT-012 | MGT | MGT-010 | 경영목표 새 버전 | 수정 | management_target, management_target_version | 전략부 · 전산 관리자 | `POST /mgt/targets/{id}` | 아키텍트 | 목표 버전·변경 사유 · 기존 버전을 덮어쓰지 않고 새 버전을 만든다 · 없는 ID 404 · 변경 사유 누락 422 |
| F-MGT-013 | MGT | MGT-010 | 경영목표 중지 | 삭제 | management_target | 전략부 · 전산 관리자 | `POST /mgt/targets/{id}/delete` | 아키텍트 | 목표를 삭제하지 않고 중지한다 · 없는 ID 404 |
| F-MGT-014 | MGT | MGT-010 | 경영목표 조회 | 조회 | - | R 이상 | `GET /mgt/targets` | 아키텍트 | 연간·월간·주간 목표 · 현재 유효 목표와 버전 이력을 읽는다 |
| F-MGT-021 | MGT | MGT-020 | 경보기준 등록 | 등록 | management_threshold | 전략부 · 전산 관리자 | `POST /mgt/thresholds` | 아키텍트 | 지표별 주의·위험 기준 · 확정된 기준만 위험 판정에 사용한다 · 겹치는 유효 기준은 422 |
| F-MGT-022 | MGT | MGT-020 | 경보기준 수정 | 수정 | management_threshold | 전략부 · 전산 관리자 | `POST /mgt/thresholds/{id}` | 아키텍트 | 지표별 주의·위험 기준 · 변경 전후 값을 감사 로그에 남긴다 · 없는 ID 404 |
| F-MGT-023 | MGT | MGT-020 | 경보기준 중지 | 삭제 | management_threshold | 전략부 · 전산 관리자 | `POST /mgt/thresholds/{id}/delete` | 아키텍트 | 기준을 삭제하지 않고 중지한다 · 없는 ID 404 |
| F-MGT-024 | MGT | MGT-020 | 경보기준 조회 | 조회 | - | R 이상 | `GET /mgt/thresholds` | 아키텍트 | 지표별 주의·위험 기준과 적용 기간·범위를 읽는다 |
| F-MGT-031 | MGT | MGT-030 | 조치 배정 | 등록 | management_action, management_issue | 영업부 · 생산부 · 출하실 · 디자인·개발실 · 회계부 · 전략부 · 경영진 · 전산 관리자 | `POST /mgt/issues/{id}/actions` | 아키텍트 | 위험 근거 · 담당 부서·담당자·기한·상태 · 납기 추천은 id=due:화면:수주ID로 근거 재검증 후 위험과 조치를 함께 등록 · 담당 범위 밖 배정은 403 · 없는 위험 404 |
| F-MGT-032 | MGT | MGT-030 | 조치 상태 변경 | 수정 | management_action | 영업부 · 생산부 · 출하실 · 디자인·개발실 · 회계부 · 전략부 · 경영진 · 전산 관리자 | `POST /mgt/issues/actions/{id}` | 아키텍트 | 담당 부서는 자기 조치만 변경한다 · 완료자·완료시각과 감사 로그를 남긴다 · 범위 밖 403 |
| F-MGT-033 | MGT | MGT-030 | 위험 강제 종료 | 삭제 | management_issue | 영업부 · 생산부 · 출하실 · 디자인·개발실 · 회계부 · 전략부 · 경영진 · 전산 관리자 | `POST /mgt/issues/{id}/delete` | 아키텍트 | 위험을 삭제하지 않고 해결 상태로 바꾼다 · 강제 종료 사유 필수 · 없는 ID 404 |
| F-MGT-034 | MGT | MGT-030 | 위험·조치 조회 | 조회 | - | R 이상 | `GET /mgt/issues` | 아키텍트 | 위험 근거 · 담당 부서·담당자·기한·상태 · 담당 부서는 자기 부서 조치, 경영 권한은 전사를 읽는다 |
| F-MGT-041 | MGT | MGT-040 | 재무자료 업로드 | 등록 | financial_import_batch, financial_fact | 회계부 · 전산 관리자 | `POST /mgt/financial-imports` | 아키텍트 | ERP 재무자료 회차 · 수주·출하·원가 · 파일을 디스크에 저장하지 않고 오류 행은 반영에서 제외한다 |
| F-MGT-042 | MGT | MGT-040 | 재무자료 회차 반영 | 수정 | financial_import_batch, financial_fact | 회계부 · 전산 관리자 | `POST /mgt/financial-imports/{id}` | 아키텍트 | 같은 기간 재업로드는 새 회차로 교체하고 이전 회차를 보존한다 · 없는 ID 404 |
| F-MGT-043 | MGT | MGT-040 | 재무자료 업로드 조회 | 조회 | - | R 이상 | `GET /mgt/financial-imports` | 아키텍트 | ERP 재무자료 회차 · 오류 행 · 활성 필드와 최근 기준일을 읽는다 |
| F-DOC-011 | DOC | DOC-010 | 문서관리 진입 | 진입 | sso_token, sys_access_log | R 이상(권한 예외) | `POST /doc/go` | 개발1 | 메뉴를 누르면 MES 서버가 로그인 사용자 기준으로 일회용 SSO 토큰을 발급한다 (서명된 토큰, 유효 60초, 한 번만 사용) · 새 창으로 문서관리 시스템의 SSO 진입 주소를 열고 토큰을 넘긴다. 토큰은 주소창에 남지 않게 POST로 보낸다 · 문서관리 시스템이 서명·만료·재사용 여부를 확인하고 세션을 만든다 · 계정 매핑이 없거나 비활성 사용자면 토큰을 발급하지 않고 "관리자에게 계정 연결을 요청하세요" 안내를 띄운다 · SSO 호출(사용자, 시각, 성공·실패)은 로그에 남긴다 · 방식은 문서관리 시스템이 지원하는 표준(SAML 2.0 또는 OIDC)을 먼저 쓰고, 지원하지 않으면 서명 토큰 방식으로 붙인다 — 토큰 규격 D-514 · 방식은 미확정 (D-517) · SSO 주소가 없으면 미확정 (D-517) 안내 화면 · 권한 예외: 정본 칸에 W 가 없어 화면 R 이상이면 진입한다 · 누락 422 · 없는 ID 404 |
| F-DOC-012 | DOC | DOC-010 | 문서관리 바로가기 조회 | 조회 | - | R 이상 | `GET /doc/go` | 개발1 | 메뉴 클릭 → 새 창 · 문서관리 시스템 첫 화면 (로그인된 상태) · 토큰 검증이 실패하면 문서관리 시스템의 로그인 화면으로 넘어가 직접 로그인할 수 있다 · 메뉴는 역할·권한에서 "문서관리 접근"이 있는 사용자에게만 보인다. 문서별 권한은 문서관리 시스템이 관리한다 · 연결: DOC-020 · SYS-020 · SYS-040 |
| F-DOC-021 | DOC | DOC-020 | 계정 매핑 등록 | 등록 | doc_account_map | 전산 관리자 | `POST /doc/account-map` | 개발1 | MES 사용자 ↔ 문서관리 계정 ID · 엑셀 일괄 등록 · MES 사번과 문서관리 계정 ID를 1:1로 잇는다 — 1:1 이 깨지면 422 · 누락 422 · 없는 ID 404 |
| F-DOC-022 | DOC | DOC-020 | 계정 매핑 수정 | 수정 | doc_account_map | 전산 관리자 | `POST /doc/account-map/{id}` | 개발1 | MES 사용자 ↔ 문서관리 계정 ID · MES 사번과 문서관리 계정 ID를 1:1로 잇는다 · 누락 422 · 없는 ID 404 |
| F-DOC-023 | DOC | DOC-020 | 계정 매핑 삭제 | 삭제 | doc_account_map | 전산 관리자 | `POST /doc/account-map/{id}/delete` | 개발1 | 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 매핑이 없으면 SSO 토큰을 발급하지 않는다(DOC-010) · 누락 422 · 없는 ID 404 |
| F-DOC-024 | DOC | DOC-020 | 계정 매핑 조회 | 조회 | - | R 이상 | `GET /doc/account-map` | 개발1 | 미연결 사용자 목록 · MES에서 사용자를 비활성으로 바꾸면 SSO 토큰 발급도 바로 막힌다 · 양쪽 사번이 같으면 매핑 없이 사번을 그대로 넘기는 방식도 고를 수 있다 (설계 때 확정) — 사번 동일 여부는 미확정 (D-517): 그동안 매핑은 필수 · 연결: DOC-010 · SYS-010 |
| F-SYS-011 | SYS | SYS-010 | 사용자 등록 | 등록 | sys_user | 전산 관리자 | `POST /sys/users` | 개발1 | 등록·비활성 · 사번 중복 422 · 부서는 역할 8 중 하나 · 비밀번호는 해시로만 저장 · 누락 422 · 없는 ID 404 |
| F-SYS-012 | SYS | SYS-010 | 사용자 수정 | 수정 | sys_user | 전산 관리자 | `POST /sys/users/{id}` | 개발1 | 등록·비활성 · 부서(역할) 변경은 다음 요청부터 반영(요청마다 DB 에서 읽는다) · 누락 422 · 없는 ID 404 |
| F-SYS-013 | SYS | SYS-010 | 사용자 비활성 | 삭제 | sys_user | 전산 관리자 | `POST /sys/users/{id}/delete` | 개발1 | 퇴사자는 삭제하지 않고 비활성으로 둔다 — 지우지 않고 비활성으로 바꾼다 · 비활성 사용자는 다음 요청부터 401 이고 SSO 토큰도 발급되지 않는다 · 누락 422 · 없는 ID 404 |
| F-SYS-014 | SYS | SYS-010 | 사용자 조회 | 조회 | - | R 이상 | `GET /sys/users` | 개발1 | 사용자 목록 |
| F-SYS-021 | SYS | SYS-020 | 역할·권한 저장 | 저장 | sys_role, sys_permission | 전산 관리자 | `POST /sys/roles` | 개발1 | 메뉴 × 역할 처리·조회 · 권한 매트릭스 보기의 W·R이 기본값이다 — 칸 값 W · R · 없음 · 저장하면 `rbac.invalidate()` · 다음 요청부터 반영 · 누락 422 · 없는 ID 404 |
| F-SYS-022 | SYS | SYS-020 | 역할·권한 조회 | 조회 | - | R 이상 | `GET /sys/roles` | 개발1 | 역할 목록 · 메뉴 × 역할 처리·조회 · 기본값은 `contracts/permission-matrix.md` |
| F-SYS-031 | SYS | SYS-030 | 공통코드 저장 | 저장 | sys_common_code | 전산 관리자 | `POST /sys/codes` | 개발1 | 코드 그룹 · 코드 값 · 설비·불량유형·수금수단 코드를 여기서 관리한다 — 참조가 있으면 지우지 않고 사용 중지로 바꾼다 · 누락 422 · 없는 ID 404 |
| F-SYS-032 | SYS | SYS-030 | 공통코드 조회 | 조회 | - | R 이상 | `GET /sys/codes` | 개발1 | 코드 그룹 · 코드 값 |
| F-SYS-041 | SYS | SYS-040 | 로그 조회 | 조회 | - | R 이상 | `GET /sys/logs` | 개발1 | 접속 로그 · 변경 감사 로그 · 업로드·AI 호출 로그 · 변경: ERP 업로드 회차·교체 이력을 남긴다 (수금리포트) · 변경: AI 호출 건수·실패·응답 시간을 남긴다 (AI 리포트) · 변경: 문서관리 SSO 호출의 사용자·시각·성공 여부를 남긴다 (문서관리) — `sys_access_log` · `sys_change_log` · `erp_upload_batch` 를 읽기만 · AI 호출 · 데이터 질의 로그는 대상이 없어 탭이 없다(D-529) |


## 3. 요약 (`uv run python tools/gen_function_list.py --summary`)

| 대메뉴 | 이름 | 화면 | 기능 | 쓰기 | 읽기 | 담당 |
|---|---|---|---|---|---|---|
| HOME | 내 업무 | 3 | 5 | 2 | 3 | 개발1 |
| BAS | 기준정보 | 3 | 12 | 9 | 3 | 개발1 |
| STD | 인쇄 기준 | 6 | 23 | 16 | 7 | 개발1 |
| WO | 작업지시 | 4 | 10 | 5 | 5 | 개발1 |
| MAT | 자재·입고 | 4 | 11 | 7 | 4 | 개발2 |
| PRD | 생산일보 | 4 | 6 | 2 | 4 | 개발2 |
| INS | 검사일보 | 4 | 6 | 2 | 4 | 개발2 |
| QC | 품질 검사 | 3 | 7 | 4 | 3 | 개발2 |
| INV | 재고 | 3 | 6 | 3 | 3 | 개발2 |
| SHP | 출하 | 3 | 7 | 4 | 3 | 개발3 |
| COL | 수금리포트 | 7 | 11 | 4 | 7 | 개발3 |
| TRK | 통합 조회 | 3 | 3 | 0 | 3 | 개발1 |
| LOT | LOT 추적 | 2 | 2 | 0 | 2 | 개발2 |
| PRP | 생산 보고서 | 3 | 3 | 0 | 3 | 개발3 |
| RPT | 대시보드 | 8 | 8 | 0 | 8 | 개발3 |
| MGT | 경영관리 | 4 | 15 | 11 | 4 | 아키텍트 |
| DOC | 문서관리 | 2 | 6 | 4 | 2 | 개발1 |
| SYS | 시스템 | 4 | 9 | 5 | 4 | 개발1 |
| **합계** | | **70** | **150** | **78** | **72** | |

유형별: 등록 29 · 수정 27 · 삭제 13 · 처리 5 · 저장 3 · 진입 1 · 조회 70 · 출력 2
