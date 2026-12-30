# orca 오케스트레이터 어댑터 — backend/v1 대응표

- 상태: backend/v1 구현 · 시험 Run 확인(2026-12-11, "시험 Run 결과" 절). runtime/v1 세션 연산(아래 "orca 가 대신 내는 runtime/v1 연산" 절)도 구현했다. 결정: [ADR 0013](../../../docs/adr/0013-orca-orchestrator.md)
- 구현 위치: `adapters/orchestrator/orca/adapter.py`(`OrcaBackend`), `session.py`(세션 연산) · `chat-close.js`(채팅 탭 닫기), 테스트 `adapters/orchestrator/orca/tests/`(가짜 CLI `fake_orca.py` 를 `ORCA_CLI_COMMAND` 로 가리킨다) · `tests/test_orchestrator_orca.py`(discover 연결). 공통 로직은 `scripts/awf/backend_base.py`
- 계약: [backend/v1](../../../contracts/backend/v1/README.md). runtime/v1 연산 일부(`launch_session` · `session_state` · `close_session`)도 orca 가 대신 낸다(아래 절)
- 확인한 판: 이 문서를 쓸 때 `orca orchestration <명령> --help` 로 명령과 플래그를 확인했다. orca 판이 바뀌면 시험 Run 에서 이 표부터 다시 확인한다

## 부르는 방법

- CLI 는 `orca orchestration <명령> … --json` 이다. 실행 파일 경로는 환경 변수 `ORCA_CLI_COMMAND` 로 바꿀 수 있다(기본 `orca`).
- 로컬 orca 에 붙을 때는 `--environment local` 을 붙인다.
- 응답은 봉투 `{ok, result, error}` 다. JSON 이 아니거나 `ok` 가 거짓이면 backend/v1 종료 코드 `1`(원천 오류)로 바꾸고, 명령과 오류 원문을 남긴다.
- 시각은 UTC `YYYY-MM-DD HH:MM:SS` 다. 시간대를 붙인 ISO 8601 로 바꾼다. 파싱에 실패하면 값을 비운다.
- 바꾸기 명령은 `--retry-request <id>` 를 받는다. backend/v1 `op_key` 는 이 값으로 옮긴다. 응답을 잃으면 `request-show --request <id>` 로 먼저 반영 여부를 본다(`completed` · `pending` · `absent`). `absent` 는 아무 일도 없었다는 증거가 아니다.
- Run 을 하나만 지우는 명령이 없다. 시험 Run 은 남는다. 그래서 감독은 Run `objective` 의 첫 낱말(profile `project.name`)로 자기 프로젝트의 Run 만 고른다.

## 연산 대응표

| backend/v1 연산 | orca 명령 | 메모 |
| --- | --- | --- |
| `run.open` | `run-create --objective "<project.name> <목표>" --json` | 만든 Run 이 이 세션에 묶인다. 세대 번호는 `run-show` 로 읽는다 |
| `run.use` | `run-use --id <run> --json` | 코디네이터를 이 세션으로 바꾼다. `run:<run>` 메일은 그 뒤 이 세션만 깨운다 |
| `run.current` | `run-current --environment local --json` | 응답의 `runId` · `run_id` · `id` · `run.id` 중 있는 값. 묶인 Run 이 없으면 `RUN=none`, 명령이 실패하면 종료 코드 `1` 로 둘을 가른다 |
| `run.open_counts` | `run-list --json` + Run 마다 `task-list --run <run> --json --full` · `gate-list --run <run> --json` | 열린 Task 는 상태 `pending` · `ready` · `dispatched` · `blocked`. `ask_gates` 는 질문에 `[ask:<msg>]` 꼬리가 있는 pending 게이트 |
| `run.list_open` | 위 결과를 걸러 정렬 | 워커가 남은 Run 먼저, 그 안에서 최근 Task 순 |
| `run.generation` | `run-show --id <run> --full --json` 의 `run.consumer_generation` | 새 세션이 `run-use` 할 때마다 1 오른다. `--full` 이 없으면 세대가 없다 |
| `task.create` | `task-create --run <run> --spec-file <파일> --task-title "<직렬화한 제목>" --json` | 제목 꼬리 직렬화는 아래 절. 스펙은 만든 뒤 고칠 수 없다 |
| `task.update` | `task-update --id <task> --status <status> [--result "<코드> — <글>"] --json` | 상태 값은 orca 와 같다(`pending` · `ready` · `dispatched` · `completed` · `failed` · `blocked`). 제목 · 스펙은 바꿀 수 없다 |
| `task.list` | `task-list [--run <run>] [--status <status>] --json --full` | `--full` 이 있어야 스펙과 결과가 나온다. 구조화 필드는 제목에서 다시 읽는다 |
| `worker.start` | `worker-start --task <task> --environment local --worktree path:<작업 공간> --agent <claude 또는 codex> --model <모델> --effort <effort> [--retry-request <op_key>] --json` | Task 를 따로 만들지 않고 스펙으로 바로 띄우려면 `--spec-file <파일> --task-title "<제목>"`. 응답의 Dispatch ID 가 backend/v1 워커 ID 다 |
| `worker.release` | `worker-release --dispatch <worker> --json` | 그 워커가 띄운 터미널만 닫는다. `release_unknown` 만 종료 코드 1 이다. `RELEASED=unknown` 으로 바꿔 보고에 남긴다 |
| `worker.list` | `worker-list --run <run> --json` | 최대 100행. `nextCursor` 로 이어 읽는다 |
| `worker.show` | `worker-show --dispatch <worker> --json` 또는 `dispatch-show --task <task> --json` | 끝난 liveness 값의 대응은 아래 절 |
| `worker.read` | `worker-read --dispatch <worker> --limit <n> --json` | 릴리스 뒤에도 읽을 수 있다 |
| `msg.ask` | `ask --question "<본문>" --json` | 워커는 턴을 끝내고, orca 가 답 메일로 깨운다 |
| `msg.reply` | `reply --id <질문 메시지 ID> --body-file <파일> --json` | 끝난 Dispatch 에 답하면 거부된다 → `ERROR=inactive` |
| `msg.send` | `send --to dispatch:<worker> --subject <종류> --body-file <파일> --json` | |
| `msg.inbox` | `inbox --terminal run:<run> --limit <n> --full --json` | 코디네이터 메일함만. 워커 메일함은 `--terminal dispatch:<worker>` |
| `msg.worker_done` | `send --type worker_done --task-id <task> --dispatch-id <worker> --outcome succeeded\|failed --body-file <파일> --subject done --json` | |
| `gate.create` | `task-create`(게이트를 담는 Task) 뒤 `gate-create --task <task> --question "<직렬화한 질문>" --options '<JSON 배열>' --json` | 질문 직렬화는 아래 절 |
| `gate.list` | `gate-list [--run <run>] [--status pending\|resolved] --json` + `task-list --json --full` | 게이트와 게이트를 담는 Task 스펙을 맞춰 gate/v1 레코드를 다시 만든다 |
| `gate.resolve` | `gate-resolve --id <gate> --resolution "<답>" --json` | 이미 풀린 게이트면 `ERROR=already-resolved` 로 바꾼다 |
| `gate.move` | 명령 없음 | 어댑터가 네 단계로 한다: 새 Task · 새 게이트(`task-create` → `gate-create`) → 옛 Task 닫기(`task-update`) → 옛 게이트 풀기(`gate-resolve`) → 옛 담는 Task 닫기. 다시 부르면 남은 단계부터 한다 |

## 구조화 필드 직렬화

orca Task 는 제목 · 스펙 · 상태 · 결과만 갖는다. 원본 워크플로는 구조화 필드를 Task 제목 꼬리에 직렬화했다. 이 어댑터도 같은 방식을 쓰되, 꼬리는 ASCII 로 쓴다.

### Task 제목

```text
<stage> <item> <사람 제목>[ <꼬리>]…
```

| backend/v1 필드 | 꼬리 | 예 |
| --- | --- | --- |
| `stage` | 첫 낱말 | `run W-0012 할 일 앱 완료 버튼 문구` |
| `item` | 둘째 낱말 | |
| `exempt` | `[exempt]` | |
| `due` | `[due:YYYY-MM-DD]` | `[due:2026-12-20]` |
| `handoff_n` | `[handoff:<m>]` | `[handoff:2]` |
| `retry_of` | `[retry:<task>]` | `[retry:a1b2c3]` |
| `plan_round` | `[plan:<k>]` | `[plan:2]` |
| `change` | `[change:<참조>]` | `[change:57]` |

읽는 정규식: `\[(exempt|due:\d{4}-\d{2}-\d{2}|handoff:\d+|retry:[A-Za-z0-9_-]+|plan:\d+|change:[^\]\s]+)\]`. 제목에 없는 필드는 기본값이다.

### 결과

`task-update --result` 에 `<코드> — <글>` 을 그대로 쓴다. 코드는 backend/v1 `result` 코드다. 첫 낱말이 코드가 아니면 옛 표기로 보고, 코드 없이 글만 사람에게 보인다.

### 게이트

orca 게이트는 Task · 질문 · 선택지 · 상태 · 판정만 갖는다. gate/v1 의 나머지 필드는 두 곳에 나눠 담는다.

1. 질문 문자열(`gate-create --question`)은 한 줄 요약과 꼬리다.

   ```text
   <kind> <item> <stage> [<question_id> ]<한 줄 요약>[ <꼬리>]…
   ```

   | gate/v1 필드 | 꼬리 |
   | --- | --- |
   | `qid`(워커 질문) | `[ask:<질문 메시지 ID>]`. 이 꼬리가 있으면 `source: worker` |
   | 워커 없는 게이트의 Task | `[task:<task>]`. 이 꼬리가 있으면 `source: supervisor` |
   | `due` | `[due:YYYY-MM-DD]` |
   | `recommend` | `[rec:<n>]` |

2. 게이트를 담는 Task 의 스펙에 질문 전문(`question`)과 카드(`card`)를 넣는다. 스펙은 만든 뒤 고칠 수 없으므로 카드는 게이트를 만들 때 완성해서 넣는다.

- 질문 하나에 게이트를 담는 Task 하나를 만든다. 같은 질문 묶음의 `D-n` 이 여럿이면 게이트도 여럿이고 `[ask:…]` 꼬리가 같다.
- 워커 질문 게이트의 `question_id` 는 질문 문자열의 넷째 낱말이다. 감독 게이트에는 없다. `outcomes` · `round` 처럼 질문 문자열에 꼬리가 없는 gate/v1 필드는 게이트를 담는 Task 의 스펙에 JSON 한 줄(`<!-- aw:gate {…} -->`)로 넣는다. `answered_at` 은 게이트를 만든 뒤에 생기는 값인데 스펙은 고칠 수 없으므로, orca 에서는 저장하지 않는다. 생존 감시는 그 대신 inbox 의 답 메일 시각을 쓴다.
- 중복 검사는 `gate-list --json` 에서 같은 `[ask:<msg>]` 꼬리와 같은 `question_id` 의 pending 게이트를 찾는다.
- 선택지는 `--options` 에 JSON 배열로 준다. 워커 질문은 워커가 준 선택지를 그대로 쓴다.

## liveness 대응

| orca 값(`worker-show` · `worker-list`) | backend/v1 `liveness` |
| --- | --- |
| 일하는 중, 사람 입력 대기(`observation.agentWait` 가 있음) | `alive` |
| `exited` · `lost` · `stopped` · `dead` · `missing` · `gone` | `exited` |
| `dispatch-show --task` 에 Dispatch 가 없음 | `missing` |
| 필드가 없거나 읽지 못함 | `unknown` |

- 터미널 회수 상태(`active` · `reclaimable` · `retained` · `release_pending` · `release_unknown` · `released`)는 프로세스 회계다. Task 상태와 따로 본다. 끝난 Task 도 살아 있는 터미널을 가질 수 있다.
- `observation.agentWait` 가 비어 있지 않으면 워커는 사람만 답할 수 있는 프롬프트에 멈춰 있다. 기다리는 워커는 정상이다.

## 메시지 대응

| orca 메일 | backend/v1 `type` · `auto` |
| --- | --- |
| `question`(워커 `ask`) | `question` · `false` |
| `reply` 로 보낸 답 | `reply` · `false` |
| `send` 로 보낸 후속 메시지 | `message` · `false` |
| `worker_done` | `done` · `false`, `outcome` 은 `--outcome` 값 |
| `escalation`(워커 종료 · 유실 알림) | `notice` · `true` |
| ask 뒤 턴을 끝낸 워커에게 orca 가 보내는 자동 안내(코디네이터가 답하지 않았다는 안내) | `notice` · `true`. 답으로 치지 않는다 |

- `inbox` 의 `handled` 표시는 읽은 세션이 정한다. `run-use` 전에 옛 세션에 배달된 메일은 `handled` 로 보인다.
- `check`(소비형 읽기)는 읽은 묶음을 처리됨으로 표시한다. 감시 스크립트처럼 지켜보기만 하는 쪽은 `check --peek` 이나 `inbox` 만 쓴다. 소비형 읽기를 쓰면 에이전트가 보지 못한 메일을 가져간다.

## orca 가 대신 내는 runtime/v1 연산

orca 위에서는 새 세션을 orca 탭으로 띄운다. 런타임 어댑터(claude-code · codex) 대신 `session.py` 가 아래 명령을 쓴다. 고르는 곳은 `scripts/awf/session.py` 이고, CLI 는 `aw runtime <연산>`([docs/cli.md](../../../docs/cli.md#런타임-세션-runtimev1))이다.

| runtime/v1 연산 | orca 명령 | 메모 |
| --- | --- | --- |
| `launch_session` | `orca agent launch --agent <claude 또는 codex> --worktree path:<작업 공간> --surface chat\|terminal [--model <모델> [--effort <effort>]] --prompt "<프롬프트>" --json` | `surface` 대응: `interactive` → `chat`, `background` → `terminal`, `manual` → 띄우지 않고 `MANUAL` 에 명령을 낸다. orca 는 `--effort` 에 `--model` 을 요구한다. 모델 없이 effort 만 오면 effort 를 넘기지 않고 `WARN` 을 낸다. 채팅을 청했는데 `outcome.kind` 가 `structured` 가 아니면 `WARN=chat-fallback` |
| (응답을 잃음) | `--retry-launch <operationId>` | 오류에 든 operationId 를 영수증에 적고 `RETRY` 줄(`aw runtime launch_session … --retry-op <operationId>`)을 낸다. 같은 `op_key` 로 다시 부르면(CLI 는 이 세션의 영수증이면 `op_key` 와 상관없이) 새로 띄우지 않고 `ERROR=unconfirmed-launch` 와 그 값을 낸다. 다시 보내도 영수증의 띄우기 전 세대 · 시각은 그대로 둔다 |
| (새 세션 ID) | 결과 `outcome` 의 `sessionId` · `orcaSessionId` · `handle` 중 있는 값 | |
| (이름 바꾸기) | 채팅이면 `orca chat rename --session <id> --name <이름>`, 터미널 핸들(`term_`)이면 `orca terminal rename --terminal <핸들> --title <이름>` | 실패해도 띄우기는 성공이다(`WARN=rename-failed`) |
| (프롬프트 전달) | 결과 `prompt.outcome` 이 `journaled` · `handed-to-terminal` 이면 `delivered` | 아니면 `unknown` 과 `WARN=prompt-unconfirmed` |
| `session_state` | `orca agent show <orca_session_id> --json` 의 `places[0].state` | `places` 가 빈 목록이면 `closed`. orca `working` · `waiting` → `working`, `done` → `idle`, 그 밖 · 못 읽음 → `unknown` |
| `close_session` | 채팅: 앱 런타임 RPC `agentSession.close`(`chat-close.js` 를 Orca.app 안의 node 로 실행). 터미널: `orca terminal close --terminal <핸들> --tab` | 공개 명령이 없어 판이 바뀌면 깨질 수 있다. node · CLI 모듈을 찾지 못하면 `CLOSED=manual` |

- 이 세션 ID 는 `ORCA_AGENT_SESSION_ID` → `ORCA_TERMINAL_HANDLE` → 런타임 세션 ID 순서로 찾는다(`backend_base.find_session`).
- 영수증 `from_session` 은 이 orca 세션 ID 다. `generation_at_launch` 는 띄우기 전 `run.generation` 이다(`--run` 을 줄 때).
- 넘겨받음 확인(`aw runtime takeover`)은 runtime/v1 규칙대로 `run-current` 가 그 Run 이 아니고 `consumer_generation` 이 `generation_at_launch` 보다 클 때만 `done` 이다. 세대를 읽지 못하면 `done` 으로 보지 않는다.
- 닫기 조건: 이 세션만 닫는다. 영수증 `from_session` 이 이 세션이고, `TAKEOVER=done` 이다. 닫기는 분리된 프로세스(`session.py --close`, 채팅 · 터미널 둘 다)가 그 세션의 턴이 끝나기를(`agent show` 상태가 두 번 연달아 `done`, 최대 15분) 기다린 뒤 한다. 닫기 직전에 영수증을 다시 읽어 예약 때의 값(`from_session` · `new_session` · `op_key` · `launched_at`)과 같을 때만 닫는다. 한 영수증 · 세션에 한 번만 예약한다(영수증 옆 `close-<세션>-<영수증 해시>.json` 표지, 로그 `close-<세션>-<영수증 해시>.log` 끝 줄 `RESULT closed=yes|no`).
- 넘겨받음 확인에서 사람 입력을 기다리는 세션(`waiting`)은 `working` 으로 본다. 턴이 끝난 것이 아니어서다.
- 닫기 프로세스는 `ORCA_*`(런타임을 찾는 변수만 남김) · `CLAUDE*` 변수를 빼고 띄운다. 닫히는 채팅의 신원 변수를 가진 프로세스가 그 채팅을 닫으면 orca 가 그 프로세스까지 끝내 결과를 기록하지 못했다(orca 1.4.284).

## 알려진 함정

1. **스펙은 고칠 수 없다**: `task-update` 는 상태 · 결과 · 메모만 바꾼다. 그래서 카드와 구조화 필드는 만들 때 완성한다. 바꿔야 하면 새 Task 를 만든다.
2. **응답을 잃어도 새로 만들지 않는다**: `--retry-request` · `--retry-launch` 로 같은 요청을 다시 보낸다. 새로 띄우면 워커 · 세션이 둘 생긴다.
3. **터미널을 몰아 닫지 않는다**: `orca terminal close --all` 은 사용자 터미널까지 닫는다. `worker-release --dispatch` 만 쓴다. orca 는 `worker_done` 을 받은 약 2분 뒤 스스로 릴리스할 수 있다(`autoReleaseAt`).
4. **보고 없이 멈춘 워커는 코디네이터를 깨우지 않는다**: 워커가 오류로 멈추면 메일이 오지 않을 수 있다. 그래서 감독은 생존 감시(`aw health --watch`)를 백그라운드로 따로 돌린다.
5. **escalation 메일은 ask 뒤에도 온다**: 턴을 끝내고 답을 기다리는 워커에 대해서도 종료 · 유실 알림이 온다. 질문 게이트가 pending 이면 멈춤이 아니다.
6. **작업 공간 지정이 거부될 때**: `--worktree path:<경로>` 가 거부되면 `orca worktree list` 로 등록 여부를 보고, 한 번만 `--worktree current` 로 띄운 뒤 사람에게 알린다.
7. **취소**: Task 를 취소하려면 워커를 멈추거나(`worker-stop`) 버린 뒤(`worker-abandon`) `task-update --status failed --result cancelled` 를 한다. 나중 `worker-start --retry-of` 가 그 Task 를 다시 연다. backend/v1 은 다시 하기를 새 Task 로 하므로 이 경로를 쓰지 않는다.
8. **목록 범위**: `worker-list` 를 `--run` 없이 부르면 이 세션에 묶인 Run 만 본다. 생존 감시는 옛 Run 의 워커도 보려고 Run 마다 `--run` 을 준다. 어댑터는 Run과 워커 목록을 한 쪽에 최대 100행씩 읽는다. 첫 쪽에 해당 프로젝트가 없어도 `nextCursor`가 있으면 다음 쪽을 읽는다. 커서가 반복되거나 50쪽을 읽어도 목록이 이어지면 `1 source`로 멈춘다. 이때는 일부 행만 보고 열린 작업 수를 판단하지 않는다.
9. **옛 대기 Task 는 `completed` 로 닫는다**: 대기 Task 를 `ready` 로 두면 재개할 때 감독이 워커를 띄운다.

## 구현 메모 (2026-12-11, orca 1.4.288 읽기 명령 실측)

위 대응표와 다르게 구현한 곳과 그 이유다. 읽기 명령의 키는 실제 출력으로, 바꾸기 명령의 결과 모양은 시험 Run 으로 확인했다. ID 는 알려진 키(`taskId` · `id` …)와 접두어(`run_` · `task_` · `gate_` · `ctx_` · `msg_`)로 찾는다(`find_id`). 판이 바뀌어 키가 달라져도 접두어로 찾게 하려고다.

| 무엇 | 실측 | 구현 |
| --- | --- | --- |
| Run 표지 | 같은 orca 에 다른 도구의 Run(`<project> <날짜>`)이 있다 | objective 첫 낱말을 `aw:<project.name>` 으로 쓴다. 이 접두어의 Run 만 이 프로젝트의 Run 이다 |
| 세대 번호 | `run-show` 결과는 `runId` · `objective` · `removedWork` 뿐이다. `run-show --full` 의 `run` 에 `consumer_generation` · `coordinator_handle` 이 있다 | Run 은 `run-show --full` 로 읽는다. `run.generation` 은 매번 다시 읽는다(넘겨받음 확인) |
| 시각 | Task · 게이트는 `YYYY-MM-DD HH:MM:SS`(UTC), 메일은 `…Z` | 둘 다 profile `time.zone` 의 ISO 8601 로 바꾼다 |
| 워커 시작 시각 | `worker-list` 행에 시각이 없다 | `dispatch-show --task` 의 `dispatched_at`. 그 Task 의 최근 Dispatch 가 아니면 Task 의 `created_at` |
| 답 메일 | `reply` 는 `type: status`, `run:<run>` → `dispatch:<ctx>`, `thread_id` = 질문 ID | `reply` 로 바꾼다. `thread_id` 없는 코디네이터 메일은 `message` |
| 완료 · 알림 메일 | `worker_done` · `escalation` 의 보낸 쪽은 터미널 핸들이다. Dispatch 는 `payload.dispatchId` | `from` 을 `payload.dispatchId` 로 읽는다. `escalation` 과 시스템 핸들(`orca_…`)이 보낸 메일은 `notice` · `auto: true` |
| 처리함 · 답 보낸 시각 | 메일 `read` 는 배달 표시라 감독 처리와 다르다. 게이트에 `answered_at` 칸이 없다 | `<state_dir>/orca-ledger.json` 의 `handled` · `answered` 에 둔다 |
| 감독 세션 | `run-show` 의 `coordinator_handle` 이 비어 있다 | `run open` · `run use` 가 성공하면 그 세션 ID 와 시각을 `orca-ledger.json` 의 `coordinators.<run>` 에 둔다. 보드의 감독 현황이 읽는다 |
| 게이트 필드 | 게이트는 `id` · `task_id` · `status` · `question` · `options`(JSON 글) · `resolution` · `resolved_at` · `created_at` 뿐이다 | 게이트마다 stage `gate` 인 담는 Task 를 만들고, spec 끝 `<!-- aw:gate {…} -->` 에 gate/v1 필드를 둔다. 판정하면 담는 Task 를 `completed` 로 닫는다 |
| 워커 Task 상태 | orca 가 워커 Task 를 관리한다 | 질문 게이트를 만들어도 워커 Task 를 `blocked` 로 바꾸지 않는다. 감독 게이트(approval · security · merge …)의 Task 만 `blocked` 로 둔다 |
| 기동 명세의 `TASK` 줄 | 스펙은 만든 뒤 고칠 수 없다 | `TASK` 줄 없이 만들고, 읽을 때 Task ID 로 넣는다. `aw task create --spec <파일>` 은 그 글을 파일에 다시 쓴다 |
| 워커 띄우기 | | `runtime.layers.runner`를 `--agent`로 바꾼다. 값이 없으면 `runtime.targets`의 첫 값을 쓴다(`claude-code` → `claude`). `WORKSPACE` 는 `--worktree path:<경로>` 로 넘긴다. 모델은 `MODELS` 의 `runner=<등급>` 에 매핑된 값 또는 `models.runner.<런타임>` 을 쓴다. `efforts.runner.<런타임>` 은 `--effort` 로 넘긴다. effort 에 연결할 모델이 없으면 워커 기동 전에 사용 오류를 낸다 |
| `run-create` · `run-current` · `run-use` · `worker-start` | | `--environment local` 을 붙인다 |
| 멱등 키(op_key) | `--retry-request` 는 orca 가 기록한 요청을 다시 보내는 플래그다 | op_key 를 넘기지 않는다. 기록 파일 `ops` 에 op_key → 만든 ID 를 두고, 같은 키면 `EXISTING=yes` 로 그 ID 를 돌려준다 |
| 메일 보낸 쪽 | 코디네이터가 채팅에서 워커에게 보내면 보낸 쪽이 세션 핸들(`orca_…`)이다. 워커 터미널 핸들이 진행 안내(`status`, payload `lastSeen` · `modelWait`)를 보낸다 | 워커에게 간 세션 핸들 메일은 코디네이터가 보낸 것으로 읽는다. 터미널 핸들은 `worker-list` 의 `terminal` 로 워커를 찾는다. 진행 안내는 `notice` · `auto: true` |
| 끝난 워커에게 보내기 | 거부되는지 모른다 | `reply` · `send` 전에 워커 state 가 끝난 값이면 `3 inactive` 를 낸다. 질문 뒤 턴을 끝낸 워커는 state 가 그대로라 막지 않는다 |
| 완료 보고의 result | 워커는 `task-update` 를 못 한다(`run_required`). orca 가 result 에 보고 JSON 을 남긴다 | 읽을 때 보고 JSON 의 본문 첫 줄로 result 코드를 만든다(`result_code`). result 가 비어 있으면 감독이 `aw msg inbox --mark` 로 완료 보고를 처리할 때 채운다 |
| orca 화면에서 한 판정 | 워커 게이트의 resolution 이 선택지 글 그대로 온다 | 읽을 때 워커 게이트는 번호, 감독 게이트는 선택지 글로 맞춘다 |
| 생존 감시 | 워커가 메일 없이 오래 일할 수 있다 | `liveness_marks_stall = True`: liveness 가 alive 면 STALLED 가 아니다. 도는 워커의 마지막 활동에 `dispatch-show` 의 `last_heartbeat_at` · `progress_updated_at` 를 넣는다 |
| 워커 출력 | `worker-read` 는 `transcript.messages[].blocks[].text` 를 오래된 것부터 쪽(`nextCursor`)으로 준다 | 끝까지(최대 30쪽) 읽고 끝 줄을 자른다 |
| 워커 시작 시각 | `dispatch-show` 는 한 번에 약 0.25초다 | `worker-start` 때 기록 파일 `started` 에 둔다. 목록은 기록 파일, 없으면 Task `created_at`. `dispatch-show` 는 도는 워커의 활동을 볼 때만 부른다 |

## 시험 Run 결과 (2026-12-11, orca 1.4.288)

시험 profile(`project.name = "awtest"`, Run `aw:awtest orca 어댑터 시험`)로 워커 하나를 띄워 질문 → 게이트 → 판정 → 답 → 완료 → 터미널 놓기까지 돌렸다. 워커 작업 공간은 orca 에 등록된 저장소의 detached 워크트리였고, 워커는 파일을 고치지 않았다. orca 에는 Run 하나만 지우는 명령이 없어 이 Run 은 남는다(열린 일 없음).

| 확인한 것 | 결과 |
| --- | --- |
| 바꾸기 명령 결과 모양 | `run-create` → `{runId, objective}`, `task-create` → `{taskId, status: ready}`, `worker-start` → `{dispatchId, taskId, runId, state, agent, model, terminal, workspace}`, `ask` → `{messageId, pending}`, `reply` · `send` → `{messageId}`, `gate-create` · `gate-resolve` → `{gateId, taskId, status}`, `worker-release` → `{dispatchId, state: released \| already_released, processAction}`. `find_id` 가 모두 찾았다 |
| 세대 번호 | `run-use` 결과도 `{runId, objective}` 뿐이다. `run.use` 의 세대는 빈 값이다. `run.generation` 은 `run-show --full` 로 읽는다(4단계에서 확인, 시험 Run 의 값 1) |
| `--worktree path:` | orca 에 등록된 작업 공간만 받는다(`selector_not_found`). 등록된 저장소에 `git worktree add` 로 만든 워크트리는 바로 잡힌다 |
| `--model` | `sonnet` 같은 별칭을 받는다 |
| 워커 쪽 `ask` · `send --type worker_done` | 완료 보고에는 Dispatch ID를 명시한다 |
| 워커의 `task-update` | 못 한다(`run_required`). orca 가 `worker_done` 으로 Task 를 끝내고 result 에 `{"provenance":"worker_report", …, "body": …}` JSON 을 남긴다. 어댑터는 읽을 때 본문 첫 줄로 result 코드(`done` …)를 만든다. 워커 쪽 `task-update` 는 부르지 않는다 |
| 끝난 워커 | `state: succeeded` 인데 터미널이 열려 있으면 `liveness: live` 다. `worker-show` 의 `waitingOnHuman` 은 `"unknown"` 같은 글이다. 어댑터는 끝난 state 면 `exited`, `waitingOnHuman` 은 `yes` · `true` · `waiting` 일 때만 대기로 본다 |
| 오류 | 실패하면 종료 코드 1 과 `{ok: false, error: {code, message, data}}`. 풀린 게이트 다시 풀기는 `answer_conflict`(→ `3 already-resolved`), 묶인 Run 없음은 `run_required`(→ `2 no-run`) |
| 워커 서문 | 서문은 Task ID · Dispatch ID · orca 명령을 주고, "Task 가 요청하지 않으면 서브에이전트를 쓰지 말라"고 한다. 그래서 어댑터는 기동 명세 앞에 한 줄 주석 `RUNNER_HEADER`(스킬 도구로 run-item 시작 · 서브에이전트 요청 · aw 명령)를 붙인다. 스킬 도구로 부르라고 하는 것은 런타임 인계 훅이 그 호출로 러너 세션을 알아보기 때문이다(claude-code 어댑터 README 인계 훅). dispatch/v1 은 `ROUTE` 앞 한 줄 주석을 건너뛴다 |

남은 확인:

1. `RUNNER_HEADER` 를 붙인 실제 기동 명세로 워커가 `run-item` 을 시작하고 단계 역할을 서브에이전트로 띄우는지. 첫 실제 작업 항목에서 본다.
2. 끝난 워커에게 `send` 하면 orca 가 후속 워커를 새로 띄울 수 있다(`send --help`: 끝난 Dispatch 에 `--item` 을 주면 후속을 시작). 어댑터는 끝난 워커에게 보내기 전에 `3 inactive` 로 막는다. 거부 코드는 보지 않았다.
3. 생존 감시의 heartbeat · progress 시각: 시험 워커는 둘 다 비어 있었다(`null`).
4. 세션 연산의 실제 띄우기 · 닫기: 4단계에서는 읽기(`agent show` · `run-show --full`)와 dry-run 만 실제 orca 로 확인했다. 실제 `agent launch` · 채팅 닫기 결과 모양은 앞서 실측한 값(orca 1.4.284)을 따랐다. 첫 실제 감독 인계에서 확인한다.

## 완료 보고 복구

`worker-start` 응답의 Dispatch와 Task · Run을 `orca-ledger.json`에 연결한다. Task에 기동 기록이 여럿이면 `aw msg done <task> <파일> --from <worker>`로 해당 실행을 지정한다. 다른 Task의 워커는 거부한다.

워커별 잠금 안에서 본문 해시와 결과를 `orca-done/`에 먼저 저장한다. 같은 보고를 다시 주면 메시지 ID를 돌려준다. 응답을 잃었으면 받은 편지함의 워커 · Task · 본문 · 결과를 모두 대조한다. 일치하는 기록이 없으면 `done-unknown`으로 멈춘다. 감독이 기존 Run을 확인할 때까지 새 워커를 띄우지 않는다.
