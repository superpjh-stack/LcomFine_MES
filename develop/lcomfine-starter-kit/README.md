# 엘컴화인 MES 스타터 킷

엘컴화인 MES v2를 이어 개발하기 위한 가이드·명령·스펙 템플릿입니다. 기준일 2026-10-31.
실행 코드와 DB는 포함하지 않습니다. 기존 MES 저장소 루트에서 사용하세요.

## 시작

1. [가이드](docs/guide.md)와 저장소 루트의 `CLAUDE.md`, `goal.md`, `contracts/`, `decisions.md`, `progress.md`를 읽습니다.
2. `.claude/commands/`의 필요한 명령을 저장소 루트에 검토·병합합니다. 기존 파일을 덮어쓰지 않습니다.
3. [입력 자료](docs/input/README.md)를 준비하고 `/ingest`로 작업 단위를 정합니다.
4. `/feature <스펙>`으로 계약 → 구현 → 검증을 진행합니다. LOT 흐름은 `/lot-scenario`로 확인합니다.
5. `/docgen`으로 검증 근거를 정리합니다.

기술 기준: Python 3.12 · uv · FastAPI · Jinja2 · PostgreSQL 17, 패키지 `lcomfine`, 포트 8020.
명령은 앱 루트에서 실행합니다. `make db-schema`·`make db-reset`은 데이터 삭제 명령입니다.

## 구성

- `CLAUDE.md`: 공통 업무·작업 규칙
- `backend/CLAUDE.md`, `frontend/CLAUDE.md`: 역할별 참고 지침(소스 폴더가 아님)
- `.claude/commands/`: ingest, backlog, backend-init, frontend-init, crud, screen, feature, lot-scenario, docgen
- `.claude/settings.json`: 검토·병합할 권한 설정 예시. 보안 경계를 대신하지 않음
- `docs/guide.md`: develop의 엘컴화인 가이드와 동일한 전문
- `docs/asis-to-tobe.md`, `docs/backlog.md`, `docs/glossary.md`: 화면·작업 순서·업무 용어
- `docs/spec/`: 작업 스펙 템플릿과 미결 질문
- `docs/adr/`: 현행 결정 요약과 새 결정 템플릿
- `docs/wireframe/`: 화면 참고 자료 안내
- `tools/docgen/`: 산출물 스크립트용 예약 폴더. 생성기는 아직 포함되지 않음

기존 QR 스캔 중심 템플릿을 생산·품질·LOT·출하·수금 및 경영관리 흐름으로 교체했습니다.
독립 실행이 필요하면 기존 MES 소스와 계약을 별도로 준비해야 합니다.
