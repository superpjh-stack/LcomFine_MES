---
description: 계약과 캡처로 Jinja2 화면 수정
argument-hint: "<작업 스펙 경로 또는 요청 내용>"
---

대상: $ARGUMENTS

MES 저장소 루트에서 수행한다. 먼저 루트 CLAUDE.md·goal.md와 관련 contracts/·decisions.md를 읽는다.
이 킷만 있고 앱 소스·계약이 없으면 필요한 자료를 알려 주고 구현 완료를 주장하지 않는다.
킷 경로는 `develop/lcomfine-starter-kit/`이며 외부 설치 시 실제 킷 경로를 확인한다.
변경 범위·근거 ID·완료 조건을 정리하고 승인된 범위 안에서 진행한다. 미확정 업무 규칙은 질문으로 남긴다.

1. 스펙·선택 캡처, 킷 frontend/CLAUDE.md, 실제 화면 경로를 확인한다.
2. 유지·추가·삭제 요소와 근거를 정리한다. AS-IS 추정 기능을 자동 이식하지 않는다.
3. 기존 templating.render·공용 매크로로 구현하고 필터·오류·권한·빈 상태를 처리한다.
4. 관련 pytest, 1280/390 화면·주요 동작을 확인하고 실제 확인 여부를 보고한다.
