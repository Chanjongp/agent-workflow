<!-- reason: 검사 게이트를 통과한 뒤 두 번째 리뷰 회차로 띄우는 ship 입력 -->
ROLE: ship
ITEM: W-0004
STATE: /state/sample/items/W-0004.json
WORK_DIR: /work/sample/W-0004
REPORT: stage-report/v1
WORKSPACE: /work/sample/W-0004/ws
BRANCH: feat/w-0004-login-copy
CHECKS_GATE: pass
- python3 -m unittest — pass
- lint — n/a — 이 프로젝트에 lint 검사가 없다
REVIEW_ROUND: 2
REVIEW_MODELS: first deep / delta standard
