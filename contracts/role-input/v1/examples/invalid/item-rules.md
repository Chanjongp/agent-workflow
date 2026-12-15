<!-- reason: 경로 배열이 필요하다 -->
ROLE: analyze
ITEM: new-login-error-copy
STATE: /state/sample/items/new-login-error-copy.json
WORK_DIR: /work/sample/new-login-error-copy
REPORT: stage-report/v1
INPUT: /work/sample/new-login-error-copy/request.md
TITLE: 로그인 실패 안내 문구
WORKSPACE: /work/sample/new-login-error-copy/ws
ITEM_RULES: team.md
MODE: analyze-first
CONTEXT_HANDOFF: pct=40 tokens=200000 file=/work/sample/new-login-error-copy/handoffs/analyze-1-h1.md

이 줄부터는 역할이 읽는 사람 글이다. 검증기는 첫 빈 줄 뒤를 보지 않는다.
