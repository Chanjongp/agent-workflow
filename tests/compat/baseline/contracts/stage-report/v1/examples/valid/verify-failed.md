<!-- reason: verify 가 제품 결함을 찾은 보고 -->
STATUS: failed
STAGE: verify
ARTIFACTS: change=C-0002 · head=3f2a91c · run=1
CHECKS:
- SC-01/AC-01 — pass
- SC-02/AC-02 — fail — 빈 비밀번호에서 안내가 나오지 않는다
WRITES: W-0004 · record · local:items/W-0004.records/0003.md
NOT_DONE: SC-02 실패
NEXT_INPUT: 실패 SC-02 · 재현: 비밀번호 칸을 비우고 로그인 · 원인 추정: 빈 값 검사 분기 누락
