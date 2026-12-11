# runtime/v1 — 러너 · 감독과 런타임 어댑터 사이의 연산

- 상태: v1 · 생산자: 런타임 어댑터(`claude-code` 구현, `codex` 문서만), 세션 연산(`launch_session` · `session_state` · `close_session`)은 세션을 여는 오케스트레이터 어댑터(`orca` 구현)도 낸다 · 소비자: L3 러너, L4 감독, 오케스트레이터 어댑터(`worker.start`)
- 검증기: 문서만. 연산 목록 계약이라 예시 파일과 검증기를 두지 않는다
- 근거: 0단계 런타임 기능표(조사 기록 원본은 저장소에 담지 않는다)

## 목적

러너는 역할을 띄우고 답을 돌려주고, 감독은 새 세션을 띄워 인계한다. 런타임(에이전트를 돌리는 CLI 도구)마다 이 일을 하는 방법이 다르다. 역할 정의 꼴, 세션 재개 방법, 모델 이름, 컨텍스트 사용량을 얻는 곳, 도구 호출을 막는 훅이 모두 다르다. 이 계약이 없으면 러너 · 감독 스킬이 한 런타임의 도구 이름과 파일 위치에 묶인다. 이 계약은 러너와 감독이 부르는 연산과 그 출력 키를 정한다. 어댑터는 연산을 자기 런타임의 CLI 명령이나 세션 도구로 바꾼다.

## 용어

| 용어 | 뜻 |
| --- | --- |
| 런타임 | 에이전트 세션을 돌리는 CLI 도구. profile `runtime.targets` 의 값(`claude-code` · `codex`) |
| 세션 | 런타임의 대화 하나. 세션 ID 로 다시 이어 갈 수 있다 |
| headless | 사람이 보는 대화 화면 없이 프롬프트 하나를 끝까지 돌리고 끝나는 실행 |
| 역할 인스턴스 | 역할(analyze · implement · ship · verify, 리뷰 같은 하위 역할) 하나를 띄운 것. 이름으로 부른다 |
| 등급(tier) | 역할이 요구하는 모델 수준. profile `models` 의 키(`deep` · `standard`) |
| 영수증 | `launch_session` 이 남기는 JSON 파일. 누가 언제 어떤 세션을 띄웠는지 적는다 |
| 넘겨받음 | 인계로 띄운 새 세션이 Run 의 코디네이터가 된 것. backend/v1 세대 번호로 확인한다 |

## 형식

### 호출 꼴

연산은 두 꼴 중 하나로 낸다. 어떤 꼴인지는 어댑터가 정하고 어댑터 문서에 적는다.

| 꼴 | 부르는 방법 |
| --- | --- |
| `cli` | `python3 scripts/aw.py runtime <연산> [--<입력> <값>]…`. 지금 구현된 연산은 `launch_session` · `session_state` · `close_session` 과 넘겨받음 확인 `takeover` 다([docs/cli.md](../../../docs/cli.md#런타임-세션-runtimev1)). `context_usage` 는 `aw context-usage` 다. 세션 연산은 profile `orchestrator.kind` 의 어댑터가 세션 연산을 내면 그것으로, 아니면 `runtime.targets` 의 첫 런타임 어댑터로 고른다 |
| `tool` | 세션이 런타임의 도구를 직접 부른다. 어댑터 문서가 도구 이름 · 인자 · 결과를 읽는 방법을 정한다. 결과 키는 이 계약의 출력 키와 같은 뜻으로 읽는다 |

- 입력 이름의 `_` 는 CLI 에서 `-` 로 쓴다. 여러 줄 입력(`prompt` · `input` · `message`)은 값 대신 `@<파일 경로>` 를 받는다.
- 출력은 `KEY=value` 줄이다. 역할의 마지막 메시지처럼 글을 돌려주는 연산은 글을 파일에 쓰고 `OUTPUT=<경로>` 를 낸다.
- 종료 코드는 [backend/v1](../../backend/v1/README.md#종료-코드)의 표와 같다. 측정 · 조회 연산이 값을 얻지 못한 것은 실패가 아니다. `0` 으로 끝내고 `unknown` 값과 `REASON` 을 낸다.

### 예

```text
$ python3 scripts/aw.py runtime context_usage --target self --threshold-pct 40
CONTEXT_TOKENS=312000
CONTEXT_WINDOW=1000000
WINDOW_SOURCE=known
CONTEXT_PCT=31
MODEL=<런타임 모델 이름>
HANDOFF_AT=400000
HANDOFF=no
```

## 연산

필수 열: ○ 필수 · △ 선택. 선택 연산이 없는 어댑터에서 호출자가 하는 일은 실패 때 열에 적는다.

### 필수

| 연산 | 꼴 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- |
| `headless_run` | `cli` | `prompt` · `workspace`, 선택 `tier` · `model` · `effort` · `max_turns` · `resume`(세션 ID) · `name` · `schema`(출력 JSON 스키마 파일) | `SESSION` · `OUTPUT`(마지막 메시지 파일) · `EXIT`(런타임 종료 코드) · 선택 `TOKENS` | 사람 화면 없이 세션 하나를 끝까지 돌린다. `resume` 이 있으면 그 세션을 이어 간다 | 런타임이 0 이 아닌 코드로 끝나면 `1` · `ERROR=runtime` 을 내고 `OUTPUT` 이 있으면 남긴다. 이어 가기는 세션 ID 로만 한다. 근거: 폴더의 최근 대화를 잇는 기능은 headless 세션을 건너뛸 수 있다 |
| `spawn_role` | `tool` 또는 `cli` | `role` · `instance` · `input`(role-input/v1 줄이 맨 앞), 선택 `tier` · `model` · `effort` · `workspace` | `INSTANCE` · `OUTPUT`(역할의 마지막 메시지) · 선택 `SESSION`(역할이 따로 세션이면) | 역할 정의를 적재한 새 컨텍스트로 역할 인스턴스를 띄운다. 마지막 메시지에는 stage-report/v1 블록이 있다 | `2 no-role`: 역할 정의가 설치되지 않았다. 러너는 멈추고 `install_guard` 를 안내한다. 보고 블록이 없거나 잘렸으면 러너가 `resume_role` 로 빠진 줄만 다시 받는다 |
| `resume_role` | `tool` 또는 `cli` | `instance` · `message` | `RESUMED`(`yes` · `no`) · `OUTPUT` | 같은 인스턴스가 지금까지의 기록을 가진 채 이어 간다. 결정 답 · 빠진 보고 줄 요청 · 리뷰 판정 전달에 쓴다 | `RESUMED=no`(다른 세션의 인스턴스, 기록 없음): 러너는 이름 규칙의 `-h<m>` 을 붙인 새 인스턴스를 `spawn_role` 로 띄우고 `RESUME_FROM`(인계 파일) · `DECISIONS_ANSWERED` 를 입력에 넣는다 |
| `launch_session` | `cli` | `workspace` · `prompt` · `receipt`(영수증 경로), 선택 `surface` · `tier` · `model` · `effort` · `name` · `op_key` · `run` · `task` · `dry_run` | `LAUNCHED`(`yes` · `no` · `already` · `dry-run`) · `NEW_SESSION` · `NEW_SESSION_NAME` · `SURFACE` · `PROMPT_OUTCOME`(`delivered` · `unknown`) · `RECEIPT` · 선택 `MANUAL` · `RETRY` · `ERROR` · `ERROR_FILE` · `WARN` | 새 대화 세션을 띄워 프롬프트를 넘긴다. 감독 인계와 설계 세션에 쓴다 | 응답을 잃었으면 새로 띄우지 않는다. `RETRY`(같은 `op_key` 로 다시 부르는 명령)만 쓴다. `already`: 이 세션이 이미 띄웠다. 다시 띄우지 않고 넘겨받음을 확인한다. 어댑터가 화면을 열 수 없으면 `LAUNCHED=no` · `SURFACE=manual` · `MANUAL=<사람이 실행할 명령>` 을 낸다 |
| `model_for` | `cli` | `tier`, 선택 `override`(사람이 세션 중 정한 모델) | `MODEL`(비면 런타임 기본) · `EFFORT` · `MODEL_SOURCE`(`argument` · `profile` · `default`) | 등급을 이 런타임의 모델 이름으로 바꾼다. 값은 profile `models.<tier>.<런타임>` 이다. `override` 가 있으면 그 값이 이긴다 | `2`: 모르는 등급. 모델 이름이 런타임이 받지 않는 꼴이면 `WARN` 을 내고 `MODEL` 을 비운다(런타임 기본) |

`launch_session` 의 `surface`:

| 값 | 뜻 |
| --- | --- |
| `interactive` | 사람이 볼 수 있는 대화 화면으로 띄운다(기본) |
| `background` | 사람 화면 없이 돌고, 사람이 나중에 붙을 수 있는 세션으로 띄운다 |
| `manual` | 어댑터가 띄울 수 없다. `MANUAL` 명령을 사람이 실행한다 |

`aw runtime launch_session --layer <계층>` 은 profile 의 계층별 모델과 effort 를 위 연산의 `model` · `effort` 로 넘긴다. `--runtime` 으로 지정한 설치 대상의 값을 읽으며, 생략하면 `runtime.targets` 의 첫 값을 쓴다. 명령에 준 모델과 effort 가 profile 에서 읽은 값에 우선한다. [계층별 세션 열기](../../../docs/cli.md#계층별-세션-열기).

### 선택

| 연산 | 꼴 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- |
| `context_usage` | `cli` | `target`(`self` · `instance:<이름>` · `session:<ID>`), 선택 `threshold_pct`(기본 `limits.handoff_context_pct`) · `subagent_tokens`(기본 `limits.subagent_handoff_tokens`) · `unknown_window_tokens` | `CONTEXT_TOKENS` · `CONTEXT_WINDOW` · `WINDOW_SOURCE`(`known` · `observed` · `assumed`) · `CONTEXT_PCT` · `MODEL` · `HANDOFF_AT` · `HANDOFF`(`yes` · `no` · `unknown`) · 선택 `REASON` | 컨텍스트 사용량을 재고 인계할지 판정한다(아래 측정 규칙) | 측정 대상을 못 찾으면 `0` · `HANDOFF=unknown` · `REASON`. 호출자는 계속 일하고 보고에 남긴다. 연산이 없으면 인계는 사람이 정한다 |
| `session_state` | `cli` | 선택 `session`(없으면 이 세션) | `SESSION` · `STATE`(`working` · `idle` · `closed` · `unknown`) | 세션이 일하는지, 턴을 끝내고 입력을 기다리는지, 닫혔는지. 인자 없이 부르면 이 세션의 ID 를 얻는다 | `STATE=unknown`. 넘겨받음 확인은 `pending` 으로 둔다 |
| `close_session` | `cli` | `session` · `receipt`, 선택 `wait_idle`(`true` 기본) | `CLOSED`(`yes` · `scheduled` · `manual` · `skipped` · `no`) · 선택 `REASON` · `LOG` | 넘겨받음이 확인된 옛 세션을 닫는다. `wait_idle` 이면 그 세션의 턴이 끝난 뒤 닫도록 예약한다(`scheduled`) | `skipped`: 닫을 조건(아래 넘겨받음 확인)이 맞지 않는다. `manual` · `no`: 사람이 닫는다. 연산이 없으면 사람이 닫는다 |
| `tool_available` | `tool` 또는 `cli` | `tool`(논리 이름: `browser` · `tracker-cli` · 프로젝트가 정한 이름) | `AVAILABLE`(`yes` · `no` · `unknown`) · 선택 `HINT`(연결 방법) | 역할이 쓸 도구가 이 세션에 연결되어 있는가 | `no`: 역할은 `blocked`(환경)로 보고하고 `HINT` 를 해결 방법에 적는다 |
| `install_guard` | `cli` | `roles_dir`(런타임 중립 역할 정의 폴더), 선택 `scope`(`project` 기본 · `user`) | `ROLE_FILES`(`<만든 수>/<역할 수>`) · `GUARD`(`attached` · `unsupported`) · `RESTART`(`yes` · `no`) | 역할 정의를 런타임 꼴로 만든다. 그리고 역할의 셸 · 파일 쓰기 도구 호출마다 guard-policy/v1 판정을 부르게 건다 | `GUARD=unsupported`: 가드 없이 돈다. 러너는 역할 프롬프트로 쓰기 범위를 묶고 ledger 에 가드 없음을 남긴다. `RESTART=yes`: 세션을 다시 시작해야 역할이 보인다 |
| `usage_limits` | `cli` | 없음 | `QUOTA_USED_PCT` · `QUOTA_WINDOW` · `QUOTA_AGE_S` | 런타임 사용 한도의 사용률. 참고값이다 | 값을 얻지 못하면 빈 값. 판단에 쓰지 않고 사람에게 보이기만 한다 |
| `takeover` | `cli` | `run` · `receipt`, 선택 `wait`(초, 기본 0) | `TAKEOVER` · `TAKEOVER_WAIT_S` · 선택 `CURRENT_RUN` · `GENERATION` · `GENERATION_AT_LAUNCH` · `NEW_SESSION_STATE` · `REASON` | 아래 넘겨받음 확인을 한다. 백엔드의 `run.current` · `run.generation` 과 `session_state` 만 읽으므로 어댑터와 무관하게 코어가 구현한다 | 세대를 읽지 못하면 `done` 으로 보지 않는다(`REASON`) |

## 역할 인스턴스 이름 규칙

```text
<stage>-<item>-<round>[-h<m>]
```

| 칸 | 값 |
| --- | --- |
| `<stage>` | `analyze` · `implement` · `ship` · `verify`. 하위 역할은 그 이름(예: `review`) |
| `<item>` | state/v1 키를 소문자로 바꾼 것(`w-0012`, `new-fix-login-copy`) |
| `<round>` | [handoff/v1](../../handoff/v1/README.md) 역할 `<round>` 표와 같은 값(analyze = `rollbacks.decision` + 1, implement = `rollbacks.checks` + `rollbacks.review` + `rollbacks.verify` + 1, ship = 1, verify = verify run 번호). 하위 역할은 부모의 값. 되돌림으로 세지 않는 재실행은 [후속 회차](../../handoff/v1/README.md#후속-회차) 접미사를 붙인다: 코멘트 반영 `<k>c<j>` · 보안 수정 `<k>s<j>` · 파생 재생성 `<k>g<j>` · rebase delta `<k>r<j>` |
| `-h<m>` | 인계로 이어받은 `m` 번째 인스턴스. 처음 인스턴스에는 붙이지 않는다 |

- 예: `implement-w-0012-2`, `implement-w-0012-2-h1`, `implement-w-0012-2s1`(보안 수정), `implement-w-0012-2g1`(파생 재생성), `verify-new-fix-login-copy-1`.
- 하위 역할이 나눠 돌면 `-p<j>` 를 회차 뒤에 붙인다(예: `review-w-0012-1-p2`).
- 러너는 단계마다 가장 최근 인스턴스 이름을 state/v1 `roles.<stage>` 에 적는다. `resume_role` 과 답은 언제나 그 이름으로 보낸다.
- 역할 인계 파일 이름(`<work_dir>/handoffs/<stage>-<round>-h<m>.md`, handoff/v1)의 `<round>` · `<m>` 은 인스턴스 이름과 같은 값이다. 그래서 인계 파일에서 이어받을 인스턴스 이름을 바로 만든다.

## 영수증

`launch_session` 은 띄우기 직전에 영수증을 `receipt` 경로에 원자적으로 쓰고, 결과를 받은 뒤 갱신한다.

| 키 | 값 |
| --- | --- |
| `run` · `task` | 입력으로 받은 값(없으면 비움) |
| `from_session` | 띄운 세션의 ID(`session_state` 로 얻는다) |
| `new_session` · `new_session_name` | 새 세션 ID · 이름 |
| `surface` | 실제로 띄운 화면 |
| `workspace` · `prompt` | 입력 |
| `prompt_outcome` | `delivered` · `unknown` |
| `op_key` | 멱등 키 |
| `generation_at_launch` | 띄우기 전 backend/v1 `run.generation`. Run 이 없으면 비움 |
| `model` · `effort` · `launched_at` | |
| `runtime` | 세션을 띄운 런타임. Orca가 응답을 잃었을 때 같은 런타임으로 재시도하는 데 쓴다(선택) |

기본 위치: 감독 인계 `<state_dir>/runs/<run>/launch-receipt.json`, 설계 세션 `<work_dir>/design-session.json`. 영수증에 개인정보를 쓰지 않는다.

## 넘겨받음 확인

감독 인계는 옛 세션과 새 세션이 같은 Run 의 메시지를 둘 다 처리하지 않게 해야 한다. 두 세션이 같은 메시지를 처리하면 워커가 두 번 뜬다.

1. 옛 세션은 띄우기 전에 handoff/v1 세션 단위 가드의 네 가지를 확인한다: 인계 파일이 있고 비어 있지 않다, 이 세션이 그 Run 의 코디네이터다, 이 세션의 영수증이 없다, 이 세션이 인계로 뜬 지 `limits.handoff_chain_guard_minutes` 가 지났다. 하나라도 어긋나면 띄우지 않고 `2` 로 끝낸다. 넷째가 어긋나면 측정값(사용률 · 창 크기 출처 · 뜬 지 몇 분)을 함께 낸다.
2. 옛 세션은 `launch_session` 을 부른다. 새 세션의 프롬프트는 감독 재개 명령과 Run ID 다.
3. 새 세션은 `run.use` 로 코디네이터가 된다. 세대 번호가 1 오른다.
4. 옛 세션은 5초 간격으로 확인하고 `TAKEOVER` 를 낸다.

| `TAKEOVER` | 조건 | 옛 세션이 할 일 |
| --- | --- | --- |
| `done` | `run.current` 가 그 Run 이 아니고, `run.generation` 이 `generation_at_launch` 보다 크다 | 그 뒤 메시지를 처리하지 않는다. 사람 말로 깨면 새 세션으로 가라고 한 줄 답한다. `close_session` 으로 자기를 닫는다 |
| `pending` | 대기 상한이 지났고 새 세션이 `working` 이다 | 턴을 끝낸다. 그 사이 메시지는 새 세션이 인박스로 읽는다 |
| `failed` | 띄운 뒤 30초가 지났고 새 세션이 두 번 연달아 `idle` 인데 Run 이 그대로다. 또는 대기 상한(어댑터 기본값)이 지났고 새 세션이 `idle` · `unknown` 이다 | 사람에게 알리고 수동 절차를 안내한다. 사람이 여기서 계속하라고 하면 영수증을 시각 붙인 이름으로 옮기고 평소 흐름으로 돌아간다 |
| `not-launched` | 이 세션의 영수증이 없다 | 인계하지 않은 세션이다. 처음부터 한다 |

- `close_session` 은 세 조건이 모두 맞을 때만 닫는다: 영수증의 `from_session` 이 닫을 세션이다, `TAKEOVER=done` 이다, 닫기 직전에 다시 본 영수증이 같다. 코디네이터 값이 비었다는 것만으로는 닫지 않는다.
- 다른 세션이 확인을 돌려도 그 세션은 자기를 닫지 않는다(`skipped`).
- 연쇄 인계 가드를 사람이 명시로 무시하라고 하면, 호출자는 넷째 확인만 건너뛴다. 나머지 셋은 늘 확인한다.

## 컨텍스트 측정 규칙

1. 사용량은 마지막 모델 응답의 입력 토큰(캐시 포함)이다. 그 뒤의 도구 결과는 아직 세지 않으므로 실제보다 조금 작다.
2. 창 크기를 런타임 기록으로 알면 `WINDOW_SOURCE=known` 이다. 같은 모델이 작은 창 가까이 쓴 것을 본 적이 있으면 `observed`, 둘 다 없으면 큰 창을 가정하고 `assumed` 다.
3. `HANDOFF_AT` 은 인계 기준을 토큰 수로 바꾼 값이다. `WINDOW_SOURCE` 가 `known` · `observed` 면 창 × `threshold_pct`, `assumed` 면 `unknown_window_tokens` 다. `unknown_window_tokens` 의 기본값은 어댑터가 정한다(창 크기를 읽는 방법이 런타임마다 달라서다). 역할 인스턴스는 이 값과 `subagent_tokens` 중 작은 값이다. 근거: 역할의 사용량은 호출 수 × 컨텍스트 크기로 늘어난다.
4. 방금 뜬 세션이 기준을 넘었다고 나오면 호출자는 측정을 의심하고 인계하지 않고 알린다.
5. 결정 질문이 열려 있으면 `HANDOFF=yes` 여도 인계하지 않고 `needs_decision` 으로 끝낸다(handoff/v1).

## 어댑터 대응

`claude-code` 는 구현할 어댑터, `codex` 는 문서만이다. 오케스트레이터가 `orca` 면 `launch_session` · `session_state` · `close_session` 은 orca 어댑터가 낸다(orca 탭으로 띄우고 닫는다, [orca](../../../adapters/orchestrator/orca/README.md#orca-가-대신-내는-runtimev1-연산)). 근거 칸은 runtime-matrix 의 근거 표기(문서 · 색인 · 소스 · 실측 · 미확인)다. 세부: [claude-code](../../../adapters/runtime/claude-code/README.md) · [codex](../../../adapters/runtime/codex/README.md).

| 연산 | claude-code | 근거 | codex | 근거 |
| --- | --- | --- | --- | --- |
| `headless_run` | `cli` · 대응 | 문서 · 실측 | `cli` · 대응 | 실측(도움말) · 색인. 모델 요청 실행은 미확인 |
| `spawn_role` | `tool` · 같은 세션의 서브에이전트 | 문서 · 실측 | `cli` · headless 실행에 역할 지시를 붙인다 | 소스(역할 파일 꼴). 세션 안 서브에이전트 호출은 미확인 |
| `resume_role` | `tool`(같은 세션) · `cli`(따로 세션) | 문서 | `cli` · 세션 ID 로 재개 | 실측(도움말). 시작 이벤트의 ID 와 재개 ID 가 같은지는 미확인 |
| `launch_session` | `cli` · `background` 또는 `manual` | 문서 · 실측(도움말) | `cli` · `manual` | 실측(도움말) |
| `model_for` | `cli` · 별칭 또는 전체 모델 ID | 문서 | `cli` | 실측(도움말) · 색인 |
| `context_usage` | `cli` · 대화 기록의 사용량 | 문서 | `cli` · headless 이벤트의 사용량, 비율 계산식은 미확인 | 색인 · 실측 |
| `session_state` | `cli` · `background` 세션만, 그 밖은 `unknown` | 실측(도움말) | 없음 | 미확인 |
| `close_session` | `cli` · `background` 세션만, 그 밖은 `manual` | 실측(도움말) | 없음(`manual`) | 미확인 |
| `tool_available` | `tool` | 문서 | 미확인 | 미확인 |
| `install_guard` | `cli` · 역할 정의 파일 + 도구 호출 전 훅 | 문서 | `cli` · 역할 파일 + 훅. 역할별 도구 제한은 미확인 | 색인 · 소스 |
| `usage_limits` | `cli` · 상태 줄 입력을 캐시해 읽는다 | 문서 | 없음 | 미확인 |

## 규칙

1. **필수 연산은 늘 구현할 수 있다**: 런타임이 서브에이전트를 지원하지 않으면 `spawn_role` 은 `headless_run` 에 역할 지시를 붙여 구현하고, `resume_role` 은 세션 ID 재개로 구현한다. 화면을 열 수 없으면 `launch_session` 은 `manual` 로 구현한다.
2. **사람 질문 도구는 역할에 주지 않는다**: 역할은 사람에게 직접 묻지 않고 stage-report/v1 `DECISIONS` 로 올린다. 답은 `resume_role` 로 돌려준다.
3. **같은 입력 · 같은 모델로 다시 띄움**: 인계 · 재시도로 다시 띄우는 역할 · 세션은 처음과 같은 `tier` · `model` · `effort` 를 쓴다. 사람이 세션 중 모델을 정했으면 `override` 로 넘긴다.
4. **작업 공간 경로는 절대 경로**: 런타임이 하위 역할의 현재 폴더를 명령마다 되돌릴 수 있다. 역할 입력의 경로는 절대 경로로 주고, 셸 명령은 작업 공간으로 이동한 뒤 실행하라고 지시한다.
5. **가드 판정**: `install_guard` 가 건 훅은 guard-policy/v1 판정기를 역할 이름과 함께 부른다. 판정기는 허용이면 아무것도 내지 않고, 거부면 이유 한 줄을 낸다. 어댑터는 거부를 런타임의 차단 꼴로 바꾼다.
6. **개인정보 금지**: 프롬프트 · 영수증 · 출력 파일 경로에 사람 이름 · 연락처 · 식별번호 · 계좌를 쓰지 않는다.
7. **모르는 출력 키**: 소비자는 모르는 출력 키를 무시한다.

## 버전

- v1 에서 선택 연산 · 선택 입력 · 출력 키 · `surface` 값을 더하는 것은 호환된다.
- 필수 연산을 바꾸거나, `HANDOFF` · `TAKEOVER` · `STATE` 값의 뜻을 바꾸면 v2 다.

## 예시

연산 목록 계약이라 `examples/` 를 두지 않는다. 호출 예는 형식 절에 있다. 런타임별 명령은 어댑터 문서에 있다.
