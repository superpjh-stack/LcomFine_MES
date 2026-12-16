---
description: Jinja2 화면 공통 기반 점검
argument-hint: "<작업 스펙 경로 또는 요청 내용>"
---

대상: $ARGUMENTS

MES 저장소 루트에서 수행한다. 먼저 루트 CLAUDE.md·goal.md와 관련 contracts/·decisions.md를 읽는다.
이 킷만 있고 앱 소스·계약이 없으면 필요한 자료를 알려 주고 구현 완료를 주장하지 않는다.
킷 경로는 `develop/lcomfine-starter-kit/`이며 외부 설치 시 실제 킷 경로를 확인한다.
변경 범위·근거 ID·완료 조건을 정리하고 승인된 범위 안에서 진행한다. 미확정 업무 규칙은 질문으로 남긴다.

1. 킷 frontend/CLAUDE.md, docs/ui-guide.md, nav.py와 기존 템플릿·static을 읽는다.
2. IA·권한·메뉴와 공용 레이아웃·매크로·CSS 토큰을 대조한다.
3. 현재 스택에서 누락된 부분만 보완한다. 별도 프런트 앱을 만들지 않는다.
4. 관련 테스트 및 1280/390 화면 확인 결과를 보고한다.
