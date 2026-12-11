<!-- reason: implement 가 끝나 검사 결과를 실어 보낸 보고 -->
구현을 마쳤다. 바꾼 파일과 검사 결과는 아래와 같다.

STATUS: done
STAGE: implement
ARTIFACTS:
- workspace=/work/sample/W-0003/ws
- branch=feat/w-0003-login-copy
- changed=src/login.py, tests/test_login.py
CHECKS:
- python3 -m unittest — pass
- lint — n/a — 이 프로젝트에 lint 검사가 없다
WRITES: none
NOT_DONE: none
NEXT_INPUT: ship 단계 입력 — 위 브랜치
