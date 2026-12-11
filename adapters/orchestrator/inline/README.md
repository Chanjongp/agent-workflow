# inline 오케스트레이터 어댑터 — 설계

- 상태: 구현. 기본 오케스트레이터다([ADR 0001](../../../docs/adr/0001-scope-one-executable-path.md)). 러너를 따로 세션으로 띄우려면 `orca` 를 쓴다([ADR 0013](../../../docs/adr/0013-orca-orchestrator.md))
- 계약: [backend/v1](../../../contracts/backend/v1/README.md)
- 구현 위치: `scripts/awf/backend_inline.py`(연산), `scripts/awf/backend_base.py`(어댑터 고르기, 저장 방식과 무관한 공통 로직: 게이트 만들기 · 묶음 답 · 인박스 순위 · 판단 슬롯), `scripts/awf/fsutil.py`(원자적 쓰기 · 잠금 · ID 할당), `scripts/awf/health.py`(생존 감시), `scripts/awf/cli/run.py` · `task.py` · `msg.py` · `gates.py` · `slots.py` · `health.py`(CLI), 테스트 `tests/test_backend_inline.py` · `tests/test_backend_base.py` · `tests/test_health.py`

## 무엇을 하는가

inline 은 따로 도는 오케스트레이터 없이, 감독 세션 하나가 감독과 러너를 함께 한다. 단계 역할은 그 세션의 서브에이전트다(runtime/v1 `spawn_role`). Run · Task · 워커 · 메시지 · 게이트는 `<state_dir>/runs/<run>/` 아래 JSON 파일이다. 파일로 남기므로 세션이 인계 · 재시작해도 새 세션이 같은 상태에서 이어 간다.

```text
감독 세션 ──(task.create · worker.start: RUN_HERE=yes)──▶ 같은 세션이 러너가 된다
   ▲                                                      │ spawn_role
   │ msg.inbox · gate.list                                 ▼
   └──(msg.ask · msg.worker_done: 파일 큐)◀───────── 역할 서브에이전트
```

- 한 번에 러너 하나만 실제로 돈다. 다른 Task 는 게이트를 기다리거나(`blocked`) 대기한다(`pending` · `ready`).
- 러너가 질문하면(`msg.ask`) 같은 세션이 감독으로 돌아가 게이트를 만들고 사람에게 묻는다. 판정을 `msg.reply` 로 쓴 뒤 다시 러너로 이어 간다.
- 판단 슬롯 · 인박스 순위 · 경로 판단은 감독 스킬이 하고, 이 어댑터는 저장만 한다.

## 파일 배치

```text
<state_dir>/runs/
├── .seq/                        # 종류별 마지막 번호(글 한 줄). task · gate · ask · msg · wrk
│   └── task
└── run-20261209-1030/
    ├── run.json                 # Run 레코드
    ├── tasks/task-0007.json     # Task 레코드
    ├── workers/wrk-0003.json    # 워커 레코드
    ├── messages/ask-0002.json   # 질문(msg.ask)
    ├── messages/msg-0011.json   # 답 · 후속 · 완료
    ├── gates/gate-0004.json     # 게이트 레코드
    ├── handoff.md               # handoff/v1 감독 인계 파일(이 어댑터가 쓰지 않는다)
    └── launch-receipt.json      # runtime/v1 영수증(이 어댑터가 쓰지 않는다)
```

- `state_dir` 는 profile `paths.state_dir` 를 펼친 값이다. 프로젝트마다 다르므로 이 폴더의 Run 은 모두 이 프로젝트의 Run 이다.
- Run ID: `run-<YYYYMMDD-HHMM>`(로컬 시각). 같은 이름의 폴더가 있으면 `-2` · `-3` 을 붙인다.
- Task · 게이트 · 질문 · 메시지 · 워커 번호는 `state_dir` 전체에서 하나씩 오른다. 그래서 ID 하나로 Run 을 몰라도 파일을 찾는다. 찾을 때는 `runs/*/<종류>/<ID>.json` 을 본다.
- 모든 JSON 파일은 첫 키로 `"version": 1` 을 둔다. 읽을 때 모르는 키는 무시한다.

## 레코드 꼴

`run.json`:

```json
{"version": 1, "id": "run-20261209-1030", "objective": "todo-app 12월 둘째 주",
 "created_at": "2026-12-09T10:30:00+09:00",
 "coordinator": {"session": "<세션 ID>", "since": "2026-12-09T10:30:00+09:00"},
 "generation": 1}
```

`tasks/task-NNNN.json` 은 backend/v1 Task 레코드에 `version` · `op_key` 를 더한 것이다. `workers/wrk-NNNN.json`:

```json
{"version": 1, "id": "wrk-0003", "task": "task-0007", "run": "run-20261209-1030",
 "session": "<세션 ID>", "generation_at_start": 1, "started_at": "…",
 "state": "running", "ended_at": null, "outcome": null, "released": false, "op_key": null}
```

- 워커 `state` 는 `running` · `done` 둘이다. backend/v1 `liveness` 는 저장하지 않고 읽을 때 판정한다(아래).

`messages/<ID>.json` 은 backend/v1 메시지 레코드에 `version` · `handled_at` 을 더한 것이다. inline 은 스스로 알림을 보내지 않으므로 `auto` 는 늘 `false` 다.

`gates/gate-NNNN.json` 은 backend/v1 게이트 레코드(gate/v1 필드 + `run` · `task`)에 `version` 을 더한 것이다. 옮긴 게이트는 `moved_from`(옛 게이트 ID)을 더 갖는다.

## 원자적 쓰기 · 잠금 · ID 할당

`scripts/awf/fsutil.py` 에 둔다. 세 어댑터(inline · local · claude-code)가 같이 쓴다.

1. **원자적 쓰기** `atomic_write(path, text)`: 같은 폴더에 `.<이름>.tmp-<pid>-<임의 8자>` 를 만들어 쓰고, flush · `os.fsync` 뒤 `os.replace(tmp, path)` 한다. 읽는 쪽은 잠그지 않는다. 파일이 통째로 바뀌므로 반쯤 쓴 파일을 읽지 않는다.
2. **잠금** `file_lock(path)`(컨텍스트 관리자): `path + ".lock"` 파일을 열어 `fcntl.flock(LOCK_EX | LOCK_NB)` 를 50ms 간격으로 10초까지 다시 해 본다. 10초가 지나면 backend/v1 종료 코드 `1` · `ERROR=lock-timeout`. 프로세스가 죽으면 운영체제가 잠금을 푼다. 그래서 오래된 잠금 파일을 지우는 절차가 없다. 잠금 파일은 지우지 않는다(지우면 다른 프로세스가 다른 파일을 잠근다).
3. **ID 할당** `next_id(state_dir, kind)`: `runs/.seq/<kind>` 를 잠그고, 숫자를 읽어 1 더해 원자적으로 쓰고, `<접두>-<4자리>` 를 돌려준다(`task-0007`). 파일이 없으면 `runs/*/` 의 기존 파일에서 가장 큰 번호로 시작한다.
4. **잠금 순서**: 파일 여럿을 바꾸는 연산은 Run 잠금(`runs/<run>/run.json.lock`)을 먼저 잡는다. Run 둘을 잡을 때(`gate.move`)는 Run ID 의 사전 순으로 잡는다. 교착을 막기 위해서다.

## 이 세션 찾기

연산 대부분은 부르는 세션의 ID 가 필요하다(코디네이터 판정). 찾는 순서:

1. CLI 입력 `--session`
2. 환경 변수 `AW_SESSION`
3. 런타임 어댑터의 이 세션 ID(runtime/v1 `session_state` 를 인자 없이 부른 값). 구현은 profile `runtime.targets` 의 어댑터 모듈에 `session_id()` 가 있으면 부른다

셋 다 없으면 종료 코드 `2` · `ERROR=no-session`.

## 연산별 동작

### Run

| 연산 | 동작 |
| --- | --- |
| `run.open` | `limits.one_orchestrator_per_repo` 가 참이고, 열린 일이 있는 다른 Run 의 코디네이터가 이 세션이 아니면 `3 other-run`(`--force` 로 넘긴다). 아니면 Run 폴더와 `run.json` 을 만든다. `coordinator` 는 이 세션, `generation` 은 1 |
| `run.use` | Run 잠금 → `PREVIOUS` = 지금 `coordinator.session` → `coordinator` 를 이 세션 · 지금 시각으로 바꾸고 `generation` + 1 → 원자적 쓰기 |
| `run.current` | `runs/*/run.json` 중 `coordinator.session` 이 이 세션인 것 가운데 `since` 가 가장 늦은 Run. 없으면 `RUN=none`. `state_dir` 를 읽지 못하면 `1` |
| `run.open_counts` | Run 마다 Task 파일에서 열린 Task 수(`pending` · `ready` · `dispatched` · `blocked`) · `dispatched` 수 · 가장 늦은 `created_at`, 게이트 파일에서 pending 수 · `source: worker` 인 pending 수를 센다 |
| `run.list_open` | `run.open_counts` 중 열린 Task + pending 게이트 > 0 인 것. (`dispatched` + `ask_gates` > 0) 먼저, 그다음 `latest_task` 늦은 순 |
| `run.generation` | `run.json` 의 `generation` · `coordinator.session` |

### Task

| 연산 | 동작 |
| --- | --- |
| `task.create` | `op_key` 가 있고 같은 키의 Task 가 있으면 그 ID 를 돌려준다. `spec` 이 기동 명세(첫 줄 `ROUTE:`)면 `TASK: task-0000` 을 넣어 dispatch/v1 로 먼저 검증하고, 위반이면 `2 invalid-spec`(ID 를 받지 않는다). 아니면 `next_id` 로 ID 를 받아 `TASK:` 줄(`KEY:` 줄 뒤, 있으면 값만 바꿈)을 그 ID 로 넣고 Task 파일을 새로 쓴다(`O_EXCL` 로 만들어 같은 ID 를 덮지 않는다). CLI 는 `--spec` 파일에도 같은 글을 다시 쓰고 `SPEC=` 를 낸다 |
| `task.update` | Task 파일 잠금 → `completed` · `failed` 인데 다른 `status` 를 주면 `3 final` → `status` · `result` · `updated_at` 만 바꾼다. 다른 입력이 오면 `2` |
| `task.list` | `runs/<run>/tasks/*.json` 을 읽어 거른다. `run` 이 없으면 `run.current` |

### 워커

같은 세션이 러너가 되므로, inline 은 워커를 띄우지 않고 기록만 만든다.

| 연산 | 동작 |
| --- | --- |
| `worker.start` | Task 잠금 → Task 가 `dispatched` 이고 가장 최근 워커가 `alive` 면 `3 busy` → `op_key` 가 같은 워커가 있으면 그것을 돌려준다 → 워커 파일을 쓰고(`session` = 이 세션, `generation_at_start` = 지금 `generation`) Task 를 `dispatched` 로 바꾼다. 출력에 `RUN_HERE=yes` 를 더한다. 호출한 세션은 Task `spec` 을 기동 명세로 러너 스킬을 바로 시작한다 |
| `worker.release` | `released` 를 참으로 바꾼다. 이미 참이면 `RELEASED=already`. 놓을 자원은 없다 |
| `worker.list` | `runs/<run>/workers/*.json` 에 `liveness` 를 붙여 돌려준다 |
| `worker.show` | 워커 파일에 `liveness` 를 붙인다. `task` 로 부르면 그 Task 의 워커 중 `started_at` 이 가장 늦은 것. 없으면 `liveness: missing` |
| `worker.read` | 워커 출력 파일이 없다. Task `spec` 의 `WORK_DIR` 줄이 가리키는 `ledger.md` 의 끝 `lines` 줄을 돌려준다. `WORK_DIR` 이 없으면 빈 글 |

`liveness` 판정:

| 조건 | 값 |
| --- | --- |
| 워커 `state` 가 `done` | `exited` |
| `running` 이고, Run 의 `coordinator.session` 이 워커 `session` 과 같고, `generation` 이 `generation_at_start` 와 같다 | `alive` |
| `running` 인데 위 조건이 아니다(러너를 돌리던 세션이 인계 · 재시작으로 코디네이터가 아니게 됐다) | `exited` |
| 워커 파일을 읽지 못했다 | `unknown` |

- 마지막 활동 `last_activity` 는 `started_at` 과, 그 워커에게 온 `reply` · `message` 와 그 워커가 보낸 `question` 의 `created_at` 중 가장 늦은 것이다.
- 생존 감시(`aw health`, `scripts/awf/health.py`)는 backend/v1 읽기 연산(`run.open_counts` · `task.list` · `gate.list` · `worker.list` · `msg.inbox`)으로 이 파일들을 읽기만 한다. inline 은 같은 세션이 감독과 러너를 하므로 `liveness` 가 아니라 마지막 활동으로 멈춤을 찾는다([supervise health](../../../skills/supervise/references/health.md)).

### 메시지

| 연산 | 동작 |
| --- | --- |
| `msg.ask` | `from` 이 없으면 `--task` 의 `running` 워커를 쓴다. 둘 다 없으면 `2`. `ask-NNNN` 파일을 쓴다(`type: question` · `to: coordinator` · `thread` = 자기 ID) |
| `msg.reply` | `thread` 의 질문 파일을 찾는다. 그 `from` 워커가 `alive` 가 아니면 `3 inactive`. `msg-NNNN` 을 쓴다(`type: reply` · `from: coordinator` · `to` = 워커). `qid` 가 `thread` 인 풀린 게이트마다 `answered_at` 을 쓴다(pending 게이트에는 쓰지 않는다, gate/v1). 그 워커의 Task 가 `blocked` 이고 `task` 가 그 Task 인 pending 게이트가 없으면 `dispatched` 로 되돌린다. `result` 가 `hold` · `inspect` · `align-wait` 인 Task 는 그대로 둔다. 출력 `TASK=` · `TASK_STATUS=` |
| `msg.send` | `to` 워커가 `alive` 가 아니면 `3 inactive`. 그 워커가 보낸 질문 중 답(`reply`)이 없는 것이 있으면 `3 waiting-reply`. 아니면 `msg-NNNN` 을 쓴다(`type: message`) |
| `msg.inbox` | `to` 로 거른 메시지를 `created_at` · ID 순으로 돌려준다. `include_handled=false` 면 `handled: false` 만. `mark_handled=true` 면 돌려준 메시지를 `handled: true` · `handled_at` 으로 바꾼다(메시지마다 잠금 + 원자적 쓰기) |
| `msg.worker_done` | 워커를 `done` · `ended_at` · `outcome` 으로 바꾸고 `type: done` 메시지를 쓴다. 그리고 Task 를 바꾼다: 본문 첫 줄이 `DONE` 이면 `completed` · `done`, `HANDOFF` 면 `completed` · `handoff`, `DESIGN` 이면 `completed` · `design-stop`, `BLOCKED` · `FAILED` 면 `failed` · `failed — <첫 줄>` |

### 게이트

| 연산 | 동작 |
| --- | --- |
| `gate.create` | Run 잠금 → 중복 검사 → gate/v1 검증기(`scripts/awf/contracts/gate.py` 가 있으면)로 레코드를 검사해 위반이면 `2` 와 위반 목록 → `gate-NNNN` 파일을 쓴다(`status: pending` · `created_at`). `task` 가 있으면 그 Task 를 `blocked` 로 바꾼다(`msg.reply` 가 되돌린다). environment 게이트의 고정 선택지는 `context` 로 정한다 |
| `gate.list` | `runs/<run>/gates/*.json` 을 거른다. `run` 이 없으면 `run.current` |
| `gate.resolve` | 게이트 파일 잠금 → 이미 `resolved` 면 `3 already-resolved` 와 `RESOLUTION` → `status` · `resolution` · `resolved_at` 을 쓴다 |
| `gate.move` | 아래 절차 |

중복 검사:

- `qid` 가 있으면: 같은 `qid` 이고 `question_id` 가 같은 pending 게이트.
- `qid` 가 없으면(감독 게이트): 같은 `kind` · `item` · `round` 의 pending 게이트(gate/v1 규칙 2). `moved_from` 이 가리키는 옛 게이트는 세지 않는다(옮기는 중에는 두 Run 에 같은 질문이 잠시 있다).
- 찾으면 새로 쓰지 않고 그 ID 와 `EXISTING=yes` 를 돌려준다.

`gate.move` 절차(두 Run 잠금 안에서):

1. 옛 게이트가 `source: worker` 거나 `kind` 가 워커 없는 종류(`approval` · `security` · `merge` · `stall` · `environment`)가 아니면 `4 worker-gate`.
2. 새 Run 에 `moved_from` 이 옛 게이트 ID 인 pending 게이트가 이미 있으면 5 로 건너뛴다(앞선 시도가 4 뒤에 끊긴 경우).
3. 새 Run 에 `moved_from` 이 옛 Task ID 인 Task 가 있으면 그것을 쓴다. 없으면 옛 Task 의 `title` · `item` · `stage` · `spec` · `due` 를 그대로 옮기고 `moved_from` 을 단 Task 를 `blocked` 로 만든다.
4. 새 Run 에 옛 게이트의 gate/v1 필드를 옮긴 게이트를 만든다. `created_at` 은 옛 값을 유지한다(인박스 순서가 바뀌지 않게). `task` 는 새 Task, `moved_from` 은 옛 게이트 ID.
5. 옛 게이트를 `resolved` · `moved -> <새 게이트 ID>` 로 푼다.
6. 옛 Task 를 `completed` · `moved` 로 닫는다.

## CLI

명령 이름 · 인자 · 출력 키의 원본은 [docs/cli.md](../../../docs/cli.md) 의 감독 · inline 오케스트레이터 절이다. 연산과 명령의 대응:

| 연산 | 명령 |
| --- | --- |
| `run.open` · `run.use` · `run.current` | `aw run open` · `aw run use <run>` · `aw run current` |
| `run.open_counts` · `run.list_open` | `aw run counts` · `aw run list --open` |
| `task.create` · `task.update` · `task.list` | `aw task create` · `aw task update <task> status=… result=…` · `aw task list` |
| `worker.start` · `worker.show` · `worker.release` · `worker.read` | `aw task start <task>` · `aw task show <task>` · `aw task release <worker>` · `aw task read <worker>` |
| `msg.ask` · `msg.reply` · `msg.send` · `msg.inbox` · `msg.worker_done` | `aw msg ask` · `aw msg reply` · `aw msg send` · `aw msg inbox` · `aw msg done` |
| `gate.create` · `gate.list` · `gate.resolve` · `gate.move` | `aw gates create` · `aw gates list` · `aw gates resolve` · `aw gates move --from <run>` |
| (감독 도구) 판단 슬롯 · 인박스 맨 위 묶음 · 생존 감시 | `aw slots` · `aw gates next` · `aw health` |

- `gates create` 는 질문 파일의 decision/v1 질문 줄마다 게이트를 하나씩 만든다(같은 `qid`). 감독 게이트는 질문문 하나에 고정 선택지를 넣는다.
- 출력과 종료 코드는 backend/v1 형식 절을 따른다. 실패하면 `ERROR=` · `REASON=` 줄을 낸다.

## 구현 때 확인할 것

1. backend/v1 종료 코드 `0` ~ `4` 가 각 연산의 실패 때 열과 맞는지 테스트로 고정한다.
2. 두 프로세스가 동시에 `next_id` 를 부를 때 번호가 겹치지 않는지 테스트한다(`multiprocessing` 으로 각 50번).
3. `worker.start` → `run.use`(다른 세션) 뒤 `worker.show` 가 `exited` 인지 테스트한다.
4. `msg.send` 가 답 없는 질문이 있을 때 `3 waiting-reply` 인지 테스트한다.
5. `gate.move` 를 3단계 뒤에 끊고 다시 불러도 게이트가 둘 생기지 않는지 테스트한다.
6. 표준 라이브러리만 쓴다(ADR 0006). 잠금은 `fcntl.flock` 이다(POSIX 전용).
