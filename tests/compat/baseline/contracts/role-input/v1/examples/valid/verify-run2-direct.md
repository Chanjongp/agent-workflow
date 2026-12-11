<!-- reason: direct 경로(작업 항목 없음)의 verify 2회차 입력. 재실행 범위와 앞 run 결과를 받는다 -->
ROLE: verify
ITEM: new-export-empty-state
STATE: /state/sample/items/new-export-empty-state.json
WORK_DIR: /work/sample/new-export-empty-state
REPORT: stage-report/v1
ANALYSIS: /work/sample/new-export-empty-state/analysis.md
WORKSPACE: /work/sample/new-export-empty-state/ws
CHANGE: C-0007
EXPECTED_HEAD: 9c41e0a
RUN: 2
RERUN_SCOPE: AC-02 — 앞 run 뒤 바뀐 파일은 src/export/button.py 하나다
PREVIOUS_RUN: /work/sample/new-export-empty-state/verify/run-1.md
RESUME_FROM: /work/sample/new-export-empty-state/handoffs/verify-2-h1.md
