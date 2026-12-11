<!-- reason: verify 실패로 되돌아온 implement 입력(설계 문서 단계 몫 · 되돌림 입력 · 화면 문구 규칙) -->
ROLE: implement
ITEM: W-0004
STATE: /state/sample/items/W-0004.json
WORK_DIR: /work/sample/W-0004
REPORT: stage-report/v1
WORKSPACE: /work/sample/W-0004/ws
BRANCH: feat/w-0004-login-copy
APPROVED_PLAN: /work/sample/W-0004/plan.md
DESIGN_DOC: /notes/sample/specs/SPEC-0003-login-copy.md (step S2)
ROLLBACK_INPUT: verify — SC-02 실패
- 실패: SC-02 / AC-02 빈 비밀번호에서 안내가 나오지 않는다
- 재현: 비밀번호 칸을 비우고 로그인 버튼을 누른다
- 원인 추정: 빈 값 검사 분기가 없다
COPY_RULES: ko-ste-lite
