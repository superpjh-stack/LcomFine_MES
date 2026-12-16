# 엘컴화인 백엔드 지침

참고용 지침이다. 실제 코드는 MES 루트 `src/lcomfine/app`과 `src/lcomfine/db`에 있다.

1. 루트 CLAUDE.md와 contracts/interfaces.md·api-contract.md·db-schema.md·function-list.md를 먼저 읽는다.
2. 기존 FastAPI 라우터의 APIRouter를 사용한다. main.py의 자동 등록 방식을 유지한다.
3. nav.path_of, rbac.require_screen/require_fn, conn.q/q1/x/tx를 기존 시그니처로 사용한다.
4. 공용 채번·알림·감사·집계·추적·SSO 모듈을 중복 구현하지 않는다.
5. 테이블 쓰기 경계와 재고 불변조건을 지킨다. 재판정·업로드 교체의 과거 이력을 보존한다.
6. 스키마 변경은 담당 경계를 따른다. 데이터가 있는 DB는 ALTER와 schema.sql의 정합성을 유지하며 초기화하지 않는다.
7. 정상·입력 오류·권한 거부·동시성 등 해당 기능 위험에 맞는 pytest를 실행한다. 기능 ID 표식을 유지한다.
8. 구현 파일·계약 근거·테스트 결과를 보고한다. 명령은 MES 루트에서 uv run으로 실행한다.
