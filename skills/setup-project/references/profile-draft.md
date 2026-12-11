# profile 초안 만들기

`setup-project` 3단계에서 쓴다. 키 · 기본값 · 허용 값의 원본은 [profile/v1](../../../contracts/profile/v1/README.md) 이다. 이 문서는 그중 무엇을 프로젝트에서 읽고 무엇을 사람에게 묻는지만 정한다.

## 원칙

1. 기본값과 같은 키는 초안에 쓰지 않는다. 쓰지 않은 키는 기본값을 쓴다. 초안이 짧을수록 사람이 확인하기 쉽고, 기본값이 바뀐 새 판을 그대로 받는다.
2. 프로젝트 파일에서 확인한 값만 쓴다. 추측한 값은 질문으로 바꾼다.
3. 질문은 한 번에 하나, 선택지 2~4개, 권장안을 첫째로 둔다. 읽은 근거(파일 이름)를 질문에 함께 쓴다.
4. 팀 값은 `profile.toml`, 사람마다 다른 값(모델 · 노력 수준 · 개인 경로)은 `profile.local.toml` 이다. 이 스킬은 `profile.toml` 만 만든다. 개인 값이 필요하면 [개인 덮어쓰기](../../../contracts/profile/v1/README.md#개인-덮어쓰기) 를 안내하고, 프로젝트 `.gitignore` 에 `.agent-workflow/profile.local.toml` 이 없으면 넣을지 묻는다.

## 프로젝트에서 읽는 값

| 키 | 읽는 곳 | 쓰는 조건 |
| --- | --- | --- |
| `project.name` | 저장소 루트 폴더 이름 | 폴더 이름이 허용 문자(소문자 · 숫자 · `.` · `_` · `-`) 밖일 때만 바꾼 이름을 쓰고 확인받는다 |
| `vcs.base_branch` | `git symbolic-ref refs/remotes/<remote>/HEAD`, 없으면 현재 기본 브랜치 | `main` 이 아닐 때 |
| `vcs.remote` | `git remote` | 원격이 하나이고 `origin` 이 아닐 때. 여럿이면 묻는다 |
| `[[checks]]` | 테스트 · 린트 명령이 있는 파일(아래 표) · AGENTS.md · CLAUDE.md · CI 설정 | 명령과 대상 glob 을 찾았을 때. 후보를 보이고 확인받는다 |
| `verify.kind` | 프로젝트 종류(웹 화면이 있으면 `browser`, HTTP 서버만 있으면 `api`, 그 밖은 `cli`) | `cli` 가 아닐 때. 확인받는다 |
| `time.zone` | 시스템 시간대 | 쓰지 않는다(기본 `local`). 팀원이 다른 시간대에 있으면 묻는다 |

검사 명령 후보를 찾는 곳:

| 파일 | 후보 |
| --- | --- |
| `pyproject.toml` · `setup.cfg` · `tests/` | `pytest` 설정이 있으면 `pytest`, 없으면 `python3 -m unittest discover -s tests` |
| `package.json` | `scripts.test` · `scripts.lint` · `scripts.typecheck` 가 있으면 잠금 파일에 맞는 실행기(`npm` · `pnpm` · `yarn`)로 `run <이름>` |
| `Makefile` | `test` · `check` · `lint` 대상 |
| `go.mod` · `Cargo.toml` | `go test ./...` · `cargo test` |
| CI 설정(`.github/workflows/` 등) | 이미 PR 마다 도는 명령. 위 후보보다 먼저 본다 |

- `when` 은 그 명령이 다루는 소스 · 테스트 glob 이다. 모르면 묻는다.
- 비밀 값이나 실환경 접속이 필요한 명령은 후보에 넣지 않는다.
- 단위 테스트처럼 빠르고 결정적인 검사만 `required = true` 를 권한다.

## 사람에게 묻는 값

아래 순서로 묻는다. 앞 답이 뒤 질문을 없앨 수 있다.

| 순서 | 키 | 선택지(권장 먼저) | 묻지 않는 때 |
| --- | --- | --- | --- |
| 1 | `runtime.targets` | `["claude-code"]` · `["claude-code", "codex"]` · `["codex"]` | 지금 세션의 런타임만 쓴다고 사람이 이미 말했을 때 |
| 2 | `tracker.kind` | `local` · `github` | 원격 저장소가 GitHub 가 아닐 때(`local` 만 남는다) |
| 3 | `tracker.repo` | `git remote get-url` 에서 읽은 `<owner>/<repo>` | `tracker.kind = "local"` |
| 4 | `orchestrator.kind` | `inline` · `orca` | Orca 를 쓰지 않을 때. `orca` 는 Orca 데스크톱 · CLI 가 있어야 한다 |
| 5 | `delivery.kind` | `pr` · `patch` · `push` | 원격이 없으면 `patch` 를 권한다 |
| 6 | `paths.*` | 기본값(저장소 밖 사용자 폴더) · 다른 폴더 | 사람이 위치를 따로 말하지 않았을 때. 기본값을 쓰고 펼친 경로를 결과에 보인다 |
| 7 | `routes.risk_areas` · `routes.risk_paths` | 기본 영역 · 프로젝트에서 찾은 경로를 더한 안 | 저장 구조 · 인증 · 개인정보 코드를 찾지 못했을 때 |
| 8 | `style.pack` | `ko-ste-lite` · `plain-en` | 프로젝트 문서의 언어가 한국어일 때(기본값) |

- `paths.*` 는 저장소 안을 가리키지 않게 한다. 상태 · 기록이 작업 공간과 섞이고 커밋에 들어간다.
- `auto_merge` · `guard` · `security` · `models` · `efforts` · `limits` 는 묻지 않는다. 기본값으로 시작하고, 사람이 바꾸자고 할 때 고친다.

## 초안 예시

가상의 할 일 앱, GitHub 트래커, Python 단위 테스트 하나:

```toml
# todo-app 의 agent-workflow 설정 (profile/v1)
version = 1

[tracker]
kind = "github"
repo = "example/todo-app"

[[checks]]
name = "unit"
when = "src/**/*.py"
run = "python3 -m unittest discover -s tests"
required = true
```

`project.name` 은 폴더 이름(`todo-app`)과 같아서 쓰지 않았다. 나머지 키는 기본값이다.
