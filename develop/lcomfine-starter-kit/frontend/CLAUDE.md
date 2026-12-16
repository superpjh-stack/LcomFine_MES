# 엘컴화인 웹 화면 지침

참고용 지침이다. 실제 코드는 MES 루트 `src/lcomfine/app/templates`와 `static`에 있다.

- FastAPI + Jinja2 서버 렌더링과 기존 CSS·JavaScript를 사용한다.
- docs/ui-guide.md, nav.py, contracts/screen-map.md, permission-matrix.md를 먼저 읽는다.
- templating.render와 공용 매크로를 사용한다. 화면 ID·메뉴명·순서를 계약과 일치시킨다.
- 필터·입력 오류·빈 상태·미확정 상태를 명확히 표시한다. 예시를 실적으로 표현하지 않는다.
- 버튼 표시와 서버 권한을 함께 검증한다. RPT는 읽기 전용이며 목표·조치는 MGT에서 편집한다.
- 대시보드는 기존 CSS 토큰, SVG와 대응 표를 사용한다. 수치·단위·근거가 일치해야 한다.
- 1280px·390px에서 가로 넘침, 키보드 조작, 저장·조회·출력 동작을 확인한다.
- JavaScript는 static/app.js 패턴을 따르며 템플릿에 임의 스크립트를 추가하지 않는다.
- 관련 pytest와 실제 화면 확인 결과를 분리해 보고한다.
