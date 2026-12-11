<!-- reason: 보안 확인 뒤 기준 브랜치가 앞서 머지 전 정렬로 띄우는 ship 입력. 정렬은 검사 게이트를 다시 거치지 않는다 -->
ROLE: ship
ITEM: W-0004
STATE: /state/sample/items/W-0004.json
WORK_DIR: /work/sample/W-0004
REPORT: stage-report/v1
MODE: align
PRE_REBASE_SHA: 3f2a91c
WORKSPACE: /work/sample/W-0004/ws
BRANCH: feat/w-0004-login-copy
REVIEW_ROUND: 2
REVIEW_MODELS: first deep / delta standard
CONTEXT_HANDOFF: pct=40 tokens=200000 file=/work/sample/W-0004/handoffs/ship-1-h1.md

ALIGN: rebase onto origin/main
DERIVED_PATHS: docs/api/schema.json
