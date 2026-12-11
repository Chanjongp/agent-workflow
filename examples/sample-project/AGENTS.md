# AGENTS.md — sample-project

할 일 목록 패키지다. 이 프로젝트는 agent-workflow 로 작업한다.

- 설정: `.agent-workflow/profile.toml`
- 감독 진입: `supervise` 스킬. 작업 항목 하나만 돌릴 때는 `run-item` 스킬.
- CLI: `python3 $AW_HOME/scripts/aw.py <묶음> <연산>` (`AW_HOME` = agent-workflow 저장소 경로)
- 검사: `python3 -m unittest discover -s tests`
- 코드 규칙: 표준 라이브러리만 쓴다. 공개 함수에는 테스트를 붙인다.
