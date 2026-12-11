<!-- reason: 구현 중 정한 결정을 작업 항목 결정 표에 적게 하는 새 analyze 입력 -->
ROLE: analyze
ITEM: W-0012
STATE: /state/sample/items/W-0012.json
WORK_DIR: /work/sample/W-0012
REPORT: stage-report/v1
INPUT: W-0012
DECISION_ADD:
- D-3 | 주문이 0건일 때 내보내기 버튼을 숨길까 | 1) 숨긴다 / 2) 누를 수 없게 둔다 | 2 | 버튼 위치가 바뀌면 사용자가 찾지 못한다 | 1 → 버튼 없음 / 2 → 회색 버튼과 안내 한 줄
- answer: D-3: 2 — gate-0009
