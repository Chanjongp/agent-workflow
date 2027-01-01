<!-- reason: standard 경로에서 요청 파일로 시작하는 analyze 입력(분석 먼저 · 인계 기준 포함) -->
ROLE: analyze
ITEM: new-login-error-copy
STATE: /state/sample/items/new-login-error-copy.json
WORK_DIR: /work/sample/new-login-error-copy
REPORT: stage-report/v1
INPUT: /work/sample/new-login-error-copy/request.md
TITLE: 로그인 실패 안내 문구
WORKSPACE: /work/sample/new-login-error-copy/ws
ITEM_RULES: ["/rules/team.md", "/rules/personal notes.md"]
MODE: analyze-first
CONTEXT_HANDOFF: pct=40 tokens=200000 file=/work/sample/new-login-error-copy/handoffs/analyze-1-h1.md

이 줄부터는 역할이 읽는 사람 글이다. 검증기는 첫 빈 줄 뒤를 보지 않는다.
