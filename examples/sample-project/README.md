# sample-project — 종단 확인용 작은 프로젝트

할 일 목록을 JSON 파일에 저장하는 작은 Python 패키지다. agent-workflow 의 실행 경로(inline 오케스트레이터 · local 트래커 · Claude Code)를 끝까지 돌려 보는 데 쓴다.

- 코드: `src/todo/store.py` — 할 일 추가 · 목록 · 완료 · 내보내기
- 테스트: `python3 -m unittest discover -s tests`
- 설정: `.agent-workflow/profile.toml`
- 시나리오 입력: `inputs/` — S1 설계 산출물(design.md), S2 PRD, S3 결정이 필요한 요청 등

시나리오는 이 폴더를 복사한 임시 Git 저장소에서 실행한다. [워크플로 예제 실행 순서](../../docs/verification/README.md#워크플로-예제)를 따른다.
