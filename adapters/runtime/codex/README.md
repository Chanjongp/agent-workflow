# Codex 런타임 어댑터

Codex CLI로 [runtime/v1](../../../contracts/runtime/v1/README.md) 역할을 실행한다. 러너와 별개의 세션에서 역할 지시를 읽고 마지막 메시지를 파일로 돌려준다. 설치와 실행은 Codex CLI 0.177.3에서 확인했다.

## 설치와 업데이트

1. 프로젝트 profile의 `runtime.targets` 에 `codex` 를 넣는다. Orca의 자동 워커를 Codex로 열려면 `runtime.layers.runner = "codex"`로 정한다. 단계 역할은 `runtime.layers.role`로 고른다.
2. `setup-project` 또는 `aw agents gen --runtime codex --target <프로젝트>` 를 실행한다. 단계 역할 다섯 개를 `.codex/agents/aw-*.toml` 에 만들고 `.codex/hooks.json` 에 쓰기 가드를 등록한다. `--scope user` 를 명시하면 Codex 사용자 설정 폴더에 생성한다.
3. 대상 프로젝트에서 Codex 세션을 열고 `/hooks` 에서 `agent-workflow guard` 를 검토하고 신뢰한다. `GUARD=attached` 는 설정 파일에 등록했다는 뜻이다. `WARN=codex-hook-review-required` 는 신규 또는 변경된 훅을 검토해야 한다는 뜻이다. 사용자 설정에 기록되는 훅 신뢰와 프로젝트 신뢰는 Codex에서 관리한다. [Codex Hooks](https://learn.chatgpt.com/docs/hooks).

역할 정의는 설치된 스킬의 파일 경로를 가리킨다. 설치 위치 또는 단계별 모델 · effort를 바꾸면 `setup-project update` 또는 `setup-project models` 로 다시 생성한다. 생성 표시가 없는 역할 파일과 다른 훅 설정은 보존한다.

## 역할 실행과 재개

```sh
aw runtime spawn_role --runtime codex --role implement \
  --instance implement-w-0001-1 --workspace "$workspace" --tier deep --input "@$input_file"
aw runtime resume_role --runtime codex --instance implement-w-0001-1 --message "@$reply_file"
```

- `check_role`과 `spawn_role`은 실행 작업 공간, 그 메인 체크아웃, 프로필의 프로젝트와 그 메인 체크아웃, 사용자 설정 순서로 정의를 찾는다. 첫 정의가 잘못됐으면 멈춘다. 실행할 작업 공간은 `--workspace` 로 넘긴다. 역할의 `aw` 호출과 훅에는 같은 프로젝트 profile 경로를 넘긴다.
- 새 역할은 `codex exec --json` 으로 띄운다. `thread.started.thread_id` 를 인스턴스 이름에 연결하고 `--output-last-message` 의 파일 경로를 `OUTPUT` 으로 돌려준다. `aw report apply` 에 넘길 것은 이 파일이다. 프롬프트는 파일에서 읽어 stdin으로 전달한다. [Codex 비대화형 실행](https://learn.chatgpt.com/docs/non-interactive-mode).
- 인스턴스 기록은 `<state_dir>/runtime/codex/instances/` 에 있다. 같은 이름과 작업 공간으로 다시 요청하면 이전 시작 결과를 돌려준다. 시작 결과가 확인되지 않거나 다른 작업 공간에서 같은 이름을 쓰면 `ERROR=instance-conflict` 를 낸다. 기록이 없으면 `RESUMED=no` 다. 이때 러너가 계약의 인계 이름 규칙으로 이어 간다.
- 재개는 기록된 UUID로 `codex exec resume` 을 호출한다. 모델 · effort · 작업 공간은 시작할 때 고른 값을 쓴다. 별도 하위 역할도 같은 CLI로 띄운다.
- `--model` 은 명시한 값을 쓴다. 생략하면 `--tier` 에 해당하는 profile 모델을 읽으며, 등급도 생략하면 생성된 역할 정의의 모델을 쓴다. `--effort` 는 인자, 생성된 역할 정의 순서로 고른다. 값이 비어 있으면 Codex 기본값이 적용된다.
- 셸과 파일 편집 권한은 Codex 설정을 따른다. 역할에 필요한 작업 공간과 작업 기록 경로의 쓰기 권한을 실행 전 확인한다. 신뢰된 가드는 셸과 `apply_patch` 의 쓰기 경로를 guard-policy/v1로 판정한다. 가드의 판정 범위와 Codex 권한은 별도로 적용된다. [Codex 도구 훅 범위](https://learn.chatgpt.com/docs/hooks#tool-coverage).

## 사용량

`STATE`를 받은 역할 기동과 재개는 종료 이벤트의 토큰과 실행 시간을 집계한다. 세션을 따로 실행한 경우 `aw usage <key> --capture L3 --runtime codex`로 전용 세션의 누적치를 읽는다. [측정 구간](../../../docs/cli.md#계층별-실행-비용)을 지정할 수도 있다.

## 연산

| 연산 | 동작 |
| --- | --- |
| `headless_run` | `aw runtime headless_run --runtime codex`. 세션 UUID로 재개할 수 있다. `--schema` 는 Codex 출력 스키마에 넘긴다. `--max-turns` 는 Codex에서 지원하지 않아 입력 오류를 낸다 |
| `model_for` | `aw runtime model_for --runtime codex --tier <등급>`. 모델만 등급으로 조회한다. 역할 effort는 역할 설정에서 읽는다 |
| `launch_session` | Orca에서는 기존 Orca 세션 연산을 쓴다. 자체 터미널에서는 `SURFACE=manual` 과 실행 명령을 낸다 |
| `session_state` · `close_session` | 현재 터미널의 Codex 세션은 `working` 으로 표시한다. 다른 세션은 `unknown` 이다. 자체 터미널을 닫는 일은 수동이다 |
| `context_usage` | `aw context-usage --runtime codex`. `self` · `session:<UUID>` · `instance:<이름>` 의 저장된 대화 기록에서 마지막 모델 요청의 입력 토큰과 컨텍스트 창을 잰다. 측정 자료가 없으면 `HANDOFF=unknown` 이다. 역할 스킬은 작업 단위를 마칠 때 이 명령으로 잰다 |
| `tool_available` · `usage_limits` | 도구 연결은 `AVAILABLE=unknown` 을 낸다. 사용 한도 조회는 지원하지 않는다 |

## 스킬 폴더와 플러그인

- Codex 플러그인은 사용자 단위로 설치되며, `agent-workflow:<스킬>` 이름으로 표시된다. 스킬과 `aw` 는 플러그인 캐시의 같은 버전을 사용한다. [설치](../../../README.md#런타임-플러그인) · [aw 찾기](../../../docs/cli.md#aw-찾기).
- 체크아웃으로 설치하면 `.agents/skills` 에 프로젝트 링크를 둔다. `codex debug prompt-input` 에서 스킬 목록과 프로젝트 지시가 들어왔는지 확인할 수 있다. [배포 방식](../../../docs/adr/0019-distribution-and-core-boundary.md).
