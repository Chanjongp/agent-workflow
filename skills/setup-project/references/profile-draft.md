# profile 초안 만들기

`setup-project` 3단계에서 쓴다. 키 · 기본값 · 허용 값의 원본은 [profile/v1](../../../contracts/profile/v1/README.md) 이다. 이 문서는 그중 무엇을 프로젝트에서 읽고 무엇을 사람에게 묻는지만 정한다.

## 원칙

1. 기본값과 같은 키는 초안에 쓰지 않는다. 쓰지 않은 키는 기본값을 쓴다. 초안이 짧을수록 사람이 확인하기 쉽고, 기본값이 바뀐 새 판을 그대로 받는다.
2. 프로젝트 파일에서 확인한 값만 쓴다. 추측한 값은 질문으로 바꾼다.
3. 질문은 한 번에 하나, 선택지 2~4개, 권장안을 첫째로 둔다. 읽은 근거(파일 이름)를 질문에 함께 쓴다.
4. 팀 값은 `profile.toml`, 사람마다 다른 값(모델 · 노력 수준 · 개인 경로)은 `profile.local.toml` 에 둔다. 개인 파일은 [개인 덮어쓰기](../../../contracts/profile/v1/README.md#개인-덮어쓰기) 규칙을 따른다.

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
| 6 | `paths.knowledge_dir` | 기본 경로 사용 · 다른 경로 지정. 기존 기록 폴더가 확인되면 그 폴더 사용을 첫째로 제안한다 | 사람이 기록 경로를 이미 지정했거나 기본 경로를 쓰기로 했을 때 |
| 7 | 그 밖의 `paths.*` | 기본값 · 다른 폴더 | 사람이 위치를 따로 말하지 않았을 때. 기본값을 쓴다 |
| 8 | `routes.risk_areas` · `routes.risk_paths` | 기본 영역 · 프로젝트에서 찾은 경로를 더한 안 | 저장 구조 · 인증 · 개인정보 코드를 찾지 못했을 때 |
| 9 | `style.pack` | `ko-ste-lite` · `plain-en` | 프로젝트 문서의 언어가 한국어일 때(기본값) |

- 기록 경로를 물을 때 기본 경로 `~/notes/{project}` 에 프로젝트 이름을 넣고, 그 아래 `specs` · `adr` · `cir` 경로를 보여 준다.
- 다른 폴더를 고르면 확인받은 경로를 `paths.knowledge_dir` 에 쓴다. 같은 폴더 아래의 기본 하위 경로를 쓰면 상위 경로만 설정한다. 기존 기록의 하위 경로가 다르면 필요한 `paths.specs_dir` · `paths.adr_dir` · `paths.cir_dir` 값도 함께 확인받는다.
- `paths.*` 는 대상 저장소 밖에 둔다. 기록 경로를 설정할 때 기존 파일은 옮기지 않는다.
- `auto_merge` · `guard` · `security` · `limits` 는 기본값으로 시작하고, 사람이 바꾸자고 할 때 고친다.

## 계층별 모델과 effort 선택

런타임과 오케스트레이터가 정해지면 `현재 설정 사용`(새 설치는 런타임 기본값) · `계층별 지정` 중 하나를 묻는다. 계층별 지정이면 아래 표를 보여 주고, 바꾸려는 계층의 기본 런타임과 런타임별 모델, effort를 받는다. 원하는 계층만 골라도 된다. 기본값은 새 키를 쓰지 않는다는 뜻이다. 기존 값을 기본으로 되돌릴 때는 사용자가 고른 저장 위치의 키만 지우고, 상위 우선순위 파일에서 적용되는 값이 있는지 확인한다.

| 계층 | 모델 키 | effort 키 | 적용 시점 |
| --- | --- | --- | --- |
| L1 설계 | `models.design` | `efforts.design` | 새 설계 세션 |
| L2 계획 | `models.plan` | `efforts.plan` | 별도 계획 세션 |
| L3 러너 | `models.runner` | `efforts.runner` | Orca 워커 또는 단독 러너 세션. `inline` 으로 감독에서 실행하면 감독 세션을 공유한다 |
| L3a 단계 역할 | `models.deep` · `models.standard` | `efforts.analyze` · `efforts.implement` · `efforts.review` · `efforts.ship` · `efforts.verify` | 런타임별 역할 정의. `analyze` · `implement` · 첫 리뷰는 `deep`, `ship` · `verify` · 재리뷰는 `standard` |
| L3a 전달물 리뷰 | `models.change-review` | `efforts.change-review` | ship 이 전달물을 만든 뒤 돌리는 Claude 리뷰. 기본 `claude-opus-5-5` · `medium`(키 `claude-code`). 역할 정의를 다시 만들지 않아도 다음 전달물부터 쓴다. 끄려면 팀 profile `change_review.enabled = false` |
| L4 감독 | `models.supervisor` | `efforts.supervisor` | 새 감독 세션 또는 감독 인계 |
| L5 기록 | `models.record` | `efforts.record` | 별도 기록 세션, drift 대조 |

- 키마다 `claude-code` 또는 `codex` 값을 넣는다. 런타임에서 고를 수 있는 모델 이름과 effort 를 사용자에게 받아 쓴다. Orca에서 새 세션이나 워커의 effort 를 지정할 때는 같은 런타임의 모델 이름도 받는다.
- `runtime.targets = ["claude-code", "codex"]` 로 두 런타임을 연결할 수 있다. 각 런타임의 단계 역할 정의를 생성한다. `runtime.layers`의 `design` · `plan` · `runner` · `role` · `supervisor` · `record`에 설치 목록의 값 하나씩을 고른다. 생략한 계층은 첫 값을 쓴다. 전달물 리뷰는 `change_review.runtime`을 따른다. [세션 열기](../../../docs/cli.md#계층별-세션-열기).
- 개인 선택은 `profile.local.toml` 에 저장한다. 사람이 팀 공통값을 원하면 `profile.toml` 에 둔다. `aw profile show --json` 에 나온 개인 파일 중 다른 곳에서 같은 키가 우선하면 그 값까지 보이고, 적용하려는 파일을 확인한다.
- 기본 런타임과 모델, effort는 한 계층씩 받는다. 사용자가 이미 여러 값을 지정했다면 받은 값은 다시 묻지 않는다. 선택한 키와 기존 값에서 바뀌는 부분만 초안에 넣고, 토큰이나 계정 정보는 받지 않는다.
- Orca 보드를 쓰면 계층 상세에서 같은 개인 파일의 기본 런타임과 모델, effort를 고를 수 있다. 보드는 역할 정의를 다시 만들지 않으므로 L3a 단계 역할의 모델이나 effort를 바꾼 뒤에는 연결 절차 6단계를 따른다. [보드 안내](../../../.orca-plugin/README.md#계층별-모델과-effort).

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
