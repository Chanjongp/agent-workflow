<!-- reason: analyze 가 막는 결정 두 개를 물은 보고 -->
STATUS: needs_decision
STAGE: analyze
ARTIFACTS: item=W-0004 · title=로그인 실패 안내 문구
CHECKS: none
WRITES: W-0004 · body · local:items/W-0004.md
NOT_DONE: 결정 전이라 계획을 쓰지 않았다
DECISIONS:
D-1 | 잠긴 계정에도 같은 안내를 보일까 | 1) 같은 안내 / 2) 잠김 안내 따로 | 2 | 잠김은 사용자가 할 행동이 다르다 | 1 → 문구 1개 / 2 → 문구 2개, 상태 조회 필요
D-2 | 안내에 고객센터 링크를 넣을까 | 1) 넣는다 / 2) 넣지 않는다 | 1 | 잠김을 풀 다른 경로가 없다 | outcome: unstated
NEXT_INPUT: 결정 답 → 같은 analyze 인스턴스
