# 엘컴화인 MES 리팩토링 통합 검증 결과

기준일: 2026-10-31. 대상은 현재 작업 트리의 리팩토링 코드와 통합 검증 중 반영한 수정사항이다.

## 최종 판정

**통합 검증 통과.** 전체 테스트 **507개 통과·실패 0개**, 수용 게이트 **22개 PASS·실패 0개·제외 2개**, 브라우저 **64건 통과·실패 0건**이다.
제외된 G-16·G-17은 D-529로 제거한 AI 데이터 질의 기능의 게이트다. 제외를 통과 건수에 포함하지 않았다.

| 검증 | 최종 결과 | 근거 |
|---|---|---|
| 전체 pytest | 507 passed · 0 failed | [gate-full.log](gate-full.log) 빌드 전제 |
| 전체 수용 게이트 | PASS 22 · 제외 2 · FAIL/WARN/BLOCKED/미검증 0 · 종료코드 0 | [gate-full.log](gate-full.log) |
| 업무 브라우저 | 1280px·390px, 52/52 PASS | [결과 JSON](browser/result.json), [실행 로그](browser.log) |
| Docker 경영관리·대시보드 | 6개 화면 × 2개 해상도, 12/12 PASS · JavaScript 페이지 오류 0 | [결과 JSON](docker-browser/result.json) |
| 모바일 경영 요약 | 문서 폭 390px · 공정 영역 내부 스크롤로 마지막 단계 접근 | [실측](mobile-flow-scroll.json) |
| 시드 멱등 | 재실행 행 수 diff 0 · 측정 대상 52개 테이블·4,141행 | G-21 |
| 백업·복구 | 54개 테이블·313,261행 복구 후 테이블별 행 수 일치 | G-23 |
| Docker 소스 확인 | 핵심 코드·CSS 8개 파일 SHA-256 일치 · /health 200 · 화면 70·미구현 0 | [해시·health](docker-verification.json) |
| 공용 모듈 경계 | 신규 공용 모듈 5개의 업무 쓰기·라우터 import 0 | [경계 검사](module-boundaries.log) |
| 검증 자원 정리 | 임시 DB·검증 컨테이너·검증 볼륨 잔여 0 | [정리 결과](cleanup.json) |

시드 검사의 52개 테이블·4,141행은 시드 도구의 측정 집합이다. 백업 검사는 로그·이력을 포함한 54개 테이블 전체를 대상으로 하므로 수치가 다르다.

## 검증 환경과 실행 범위

- Python 3.12.13, 로컬 PostgreSQL 17.10, Docker Server 29.8.0. [환경 기록](environment.json)
- 기존 `lcomfine_db`를 일관된 스냅샷으로 백업하고 별도 `lcf_verify_*` DB에 복구했다. 테스트·시드 재실행·업무 시나리오는 복제 DB에서 실행했다.
- 원본 DB에 스키마 초기화나 시드 재실행을 하지 않았다. 검증용 복제 DB는 실행 후 제거했다.
- Docker는 별도 프로젝트 `lcf-refactor-verify`, 포트 18020을 사용해 현재 소스를 빌드·기동했다. 기존 8020 서비스는 교체하지 않았다.
- 업무 브라우저 검사는 검증용 앱 18021에서 실행했다. 정상 종료 후 테스트 회차·거래처 매핑 잔여 0건을 확인했다.
- Git 기준 커밋과 미커밋 작업 트리를 대상으로 검증했다. 배포·push는 수행하지 않았다.

## 리팩토링 검증 범위

1. 입력 검증 함수 21개를 `app.util.forms`로 분리한 변경: 필수값·수량 상한·ID·날짜·오류 계약.
2. 공통 조회 10개와 출하 조회·잠금 8개를 분리한 변경: 상태 검증·호출자 커서·잠금 순서·분할 LOT 판정.
3. 경영 계산·대시보드 모델 분리: 목표 방향·경보 임계치·0/미수집·반올림·전기 증감·경영 요약 반환값.
4. 기존 업무: 생산의뢰→생산지시→불출→생산·검사→제품 입고·판정→출하, LOT 정·역추적, 재고 가용·차단, 알림, ERP 회차·오류·미매핑, SSO·권한·세션·감사 로그.

전체 게이트에는 `check_trace`, `check_routes`, `check_schema`, `check_data`, `check_security`, `check_screens`, 시드 멱등, 백업/복구, 전체 pytest가 포함된다.

## 게이트 판정표

| 게이트 | 항목 | 최종 판정 |
|---|---|---|
| G-01 | 정본(ia.json + overrides) ↔ nav.py | PASS |
| G-02 | 기능 목록 ↔ 라우트 ↔ 테스트 표식 · 고아 0 | PASS |
| G-03 | 화면 70개·부서별 접근·미구현 화면 | PASS |
| G-04 | 스키마 계약 ↔ 실제 DB | PASS |
| G-05 | 쓰기 경계 | PASS |
| G-06 | E2E 흐름 1건 | PASS |
| G-07 | 역추적 | PASS |
| G-08 | 정방향 추적 | PASS |
| G-09 | 차단 규칙 | PASS |
| G-10 | 가용 재계산 | PASS |
| G-11 | 알림 9종 | PASS |
| G-12 | 회차 교체 | PASS |
| G-13 | 오류 행 · 미매핑 | PASS |
| G-14 | 출하 대비 수금 | PASS |
| G-15 | 대시보드 8 수치 | PASS |
| G-16 | 데이터 질의 검증 | 제외 |
| G-17 | 키 없음 | 제외 |
| G-18 | SSO 토큰 | PASS |
| G-19 | 권한 403 전수 | PASS |
| G-20 | 세션 상태 | PASS |
| G-21 | 비밀 · 시드 멱등 | PASS |
| G-22 | 변경 감사 로그 | PASS |
| G-23 | 백업 · 복구 | PASS |
| G-24 | Docker · health | PASS |

## 발견한 문제와 조치

### 1. 경영 요약 모바일 가로 넘침 — 수정 완료

390px 화면에서 경영 요약의 문서 폭이 1166px까지 늘어났다. 7단계 공정 그리드의 자동 최소 폭이 상위 그리드를 밀어내는 것이 원인이었다.
`style.css`의 `.executive-cockpit`에 `minmax(0, 1fr)` 열과 최소 폭 0을 적용하고, 직계 자식도 최소 폭 0으로 제한했다.
수치·차트 데이터·순서는 그대로이며 공정 흐름은 해당 영역 안에서 스크롤한다.

- 수정 전: scrollWidth 1166 / viewport 390. [캡처](docker-browser-before-fix/390-rpt-summary.png)
- 수정 후: scrollWidth 390 / viewport 390. [캡처](docker-browser/390-rpt-summary.png)
- 마지막 수금 단계까지 내부 스크롤로 접근함을 별도 확인했다.

### 2. ERP 매핑 브라우저 검사 중단 — 검사 도구 수정 완료

기존 E2E 스크립트가 접힌 매핑 등록 폼에 바로 입력하여 타임아웃이 발생했다.
`tools/check_security.py`가 폼이 숨겨졌을 때 상위 `details`의 제목을 클릭해 펼친 다음 입력하도록 수정했다.
강제 입력·검사 생략 없이 실제 사용자 조작 순서로 수정했고, 업로드·매핑·회차 교체 시나리오를 다시 통과했다.

최초 검사 로그와 캡처는 `*-before-fix` 파일·폴더에 보존했다. **최종 판정은 수정 후 다시 실행한 gate-full 및 브라우저 결과를 기준으로 한다.**

## 브라우저 확인 범위

업무 브라우저 52건은 내 업무·생산의뢰·출하·LOT·IA, 수금 업로드/이력/매핑/조회, 대시보드, 문서관리 안내를 부서별로 확인했다.
ERP 예시 엑셀을 실제 폼에 업로드하고 반영 메시지, 거래처 매핑, 재업로드 회차 교체를 확인했다.
각 화면에서 로그인 유지·HTTP 응답·가로 넘침·해당 동작의 결과 메시지를 검사하고 캡처했다.

Docker 추가 검사는 경영목표·경보기준·위험/조치·재무자료 업로드·경영 요약·수주 리포트를 1280px와 390px에서 확인했다.
실제 외부 ERP 서버나 문서관리 공급자와의 운영 연동은 이번 검증 대상이 아니다. SSO는 로컬 토큰·권한·미설정 상태를 검사했다.

## 재현 자료

- [격리 DB 통합 검사 스크립트](run-isolated-verification.py): 별도 Docker 검증 환경을 18020에 준비한 뒤, 저장소 루트에서 `PYTHONPATH=src:. uv run python outputs/refactor-integration-2026-10-31/run-isolated-verification.py` 실행.
- [Docker 브라우저 검사](docker-browser-check.py): 위 검증용 Docker 앱 기동 중 `PYTHONPATH=src:. uv run --offline --with playwright python outputs/refactor-integration-2026-10-31/docker-browser-check.py` 실행.
- [모바일 내부 스크롤 검사](mobile-flow-check.py): 같은 앱에서 실행하는 보충 검사.
- 브라우저 검사는 Playwright와 Chromium이 필요하다. 이번 실행에서는 누락된 Chromium을 준비한 뒤 검증했다.
- 위 스크립트는 같은 결과 경로를 사용하므로 재실행할 때 기존 결과를 별도 보존한다.
- [실행 메타데이터](execution.json), [Docker 빌드](docker-build.log), [수정 후 재빌드](docker-rebuild.log), [정리 로그](docker-cleanup.log).

백업 파일은 기존 `backups/` 정책대로 로컬에 보존했다. 원본 백업 경로는 실행 메타데이터에 기록되어 있다.
