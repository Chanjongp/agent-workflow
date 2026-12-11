<!-- reason: ship 리뷰 지적 중 사람이 판정할 R 두 개와 자동 처리한 R 목록을 담은 카드 -->
STAGE: ship W-0012 할 일 목록이 비었을 때 안내
CARD done | 리뷰 2회차를 받았다. 지적 5개 중 3개는 자동 처리했다
CARD why_ask | 안이 둘이라 고를 근거가 작업 항목에 없고, R-3 은 권장이 무시인 Major 다
CARD evidence | C-0004 · /work/sample/new-todo-empty-state/ledger.md
CARD rollbacks | review=1 · handoff 1
CARD auto_handled | R-1 applied, R-2 ignored, R-5 followup
R-3 | [design/Major] src/todo/list.py:88 — 빈 상태 판정이 화면 쪽에 있다 | 1) 반영 / 2) 무시 | 2 | 판정을 옮기면 다른 화면 두 곳이 바뀐다 | 1 → 판정 함수 이동, 화면 2곳 수정 / 2 → 그대로
R-4 | [test/Minor] tests/test_list.py:14 — 빈 목록 경계 테스트가 하나뿐이다 | 1) 경계 테스트 추가 / 2) 기존 테스트 확장 / 3) 무시 | 1 | 경계가 두 개다(0개, 필터 뒤 0개) | 1 → 테스트 1개 추가 / 2 → 기존 테스트 수정 / 3 → 그대로
