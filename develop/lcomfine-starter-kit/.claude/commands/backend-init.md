---
description: 기존 FastAPI 백엔드 기반 점검
argument-hint: "<작업 스펙 경로 또는 요청 내용>"
---

대상: $ARGUMENTS

MES 저장소 루트에서 수행한다. 먼저 루트 CLAUDE.md·goal.md와 관련 contracts/·decisions.md를 읽는다.
이 킷만 있고 앱 소스·계약이 없으면 필요한 자료를 알려 주고 구현 완료를 주장하지 않는다.
킷 경로는 `develop/lcomfine-starter-kit/`이며 외부 설치 시 실제 킷 경로를 확인한다.
변경 범위·근거 ID·완료 조건을 정리하고 승인된 범위 안에서 진행한다. 미확정 업무 규칙은 질문으로 남긴다.

1. 킷 backend/CLAUDE.md, pyproject.toml, src/lcomfine와 tests를 읽는다.
2. 공용 DB·권한·채번·알림·감사·추적·집계·SSO 모듈과 환경의 누락만 확인한다.
3. 필요한 변경이 있으면 담당 경계 안에서 최소 수정한다. 기존 앱을 새로 생성하지 않는다.
4. DB 초기화·시드·패키지 추가를 점검에 섞지 않는다. 관련 테스트와 결과를 보고한다.
