# backend/v1 — 감독 · 러너와 오케스트레이터 어댑터 사이의 연산

- 상태: v1 · 생산자: 오케스트레이터 어댑터(`inline` · `orca` 구현) · 소비자: L4 감독, L3 러너(워커로 돌 때), 생존 감시
- 검증기: 문서만. 연산 목록 계약이라 예시 파일과 검증기를 두지 않는다

## 목적

감독은 Run · Task · 워커 · 메시지 · 게이트로 여러 작업 항목을 동시에 돌린다. 오케스트레이터마다 이 다섯 가지를 저장하고 부르는 방법이 다르다. 이 계약이 없으면 감독 스킬이 한 오케스트레이터의 명령과 제목 표기에 묶이고, 다른 오케스트레이터로 옮길 때 감독 규칙을 다시 써야 한다. 이 계약은 감독과 러너가 부르는 연산, 연산이 주고받는 구조화 필드, 실패했을 때 호출자가 할 일을 정한다. 어댑터는 연산을 자기 오케스트레이터의 명령이나 파일로 바꾼다.

## 용어

| 용어 | 뜻 |
| --- | --- |
| Run | 감독 세션 하나가 맡는 일 묶음이자 메시지 주소. Task · 게이트 · 메시지는 Run 하나에 속한다 |
| 코디네이터 | Run 을 지금 맡은 감독 세션. Run 으로 오는 메시지는 코디네이터만 받는다 |
| 세대 번호 | 코디네이터가 바뀔 때마다 1 오르는 정수. 인계한 세션은 이 값으로 새 세션이 Run 을 넘겨받았는지 확인한다 |
| Task | Run 안의 일 하나. 워커가 맡는 Task(`analyze` · `run` · `direct`)와 게이트를 담는 Task(워커 없음)가 있다 |
| 워커 | Task 하나를 맡아 도는 러너 세션. 워커 ID 는 띄울 때마다 새로 받는다 |
| 게이트 | 사람 판정을 기다리는 질문 하나. 레코드 꼴은 [gate/v1](../../gate/v1/README.md) |
| 질문 묶음(`qid`) | 워커가 한 번에 올린 질문들. `msg.ask` 가 돌려준 ID 다 |
| 멱등 키(`op_key`) | 호출자가 정하는 문자열. 같은 키로 다시 부르면 백엔드는 새로 만들지 않고 처음 결과를 돌려준다 |

## 형식

### 호출 꼴

- 어댑터는 연산을 CLI 로 낸다. inline 은 `aw run` · `aw task` · `aw msg` · `aw gates` · `aw slots` 묶음이다(연산 ↔ 명령 대응은 [docs/cli.md](../../../docs/cli.md) 와 [inline 어댑터 문서](../../../adapters/orchestrator/inline/README.md#cli)). profile 의 `orchestrator.kind` 가 어댑터를 고른다.
- 입력 이름의 `_` 는 CLI 에서 `-` 로 쓴다(`op_key` → `--op-key`).
- 여러 줄 입력(`spec` · `body` · `card` · `question`)은 값 대신 `@<파일 경로>` 를 받는다.
- 목록 입력(`options`)은 JSON 배열 문자열로 받는다.
- 레코드를 통째로 받는 연산(`gate.create`)은 필드를 하나씩 받는 대신 `--record @<JSON 파일>` 도 받는다.

### 출력

| 연산 종류 | 출력 꼴 |
| --- | --- |
| 만들기 · 바꾸기(`run.open` · `task.create` · `gate.resolve` …) | `KEY=value` 줄. 키는 대문자다 |
| 레코드 · 목록(`task.list` · `gate.list` · `worker.show` · `msg.inbox` …) | 표준 출력에 JSON 하나(객체 또는 배열) |
| 워커 출력 읽기(`worker.read`) | 글 그대로 |

- 시각은 ISO 8601 에 시간대를 붙여 쓴다(`2026-12-09T10:30:00+09:00`). 날짜는 `YYYY-MM-DD` 다.
- 실패하면 `ERROR=<코드>` 줄을 쓰고, 이유가 있으면 `REASON=<한 줄>` 을 더한다.

### 종료 코드

backend · runtime · tracker 세 계약이 같은 표를 쓴다. tracker 의 `3` · `4` · `5` 는 [guard-policy/v1](../../guard-policy/v1/README.md) 본문 수정 규칙의 종료 코드와 같은 뜻이다.

| 코드 | 뜻 | 예 |
| --- | --- | --- |
| `0` | 성공. 결과가 없음인 것도 성공이다 | `RUN=none` |
| `1` | 원천 오류: 백엔드를 읽거나 쓰지 못했다. 결과가 없음과 구분한다 | 오케스트레이터가 응답하지 않음 |
| `2` | 사용 오류: 입력이 빠졌거나 꼴이 틀렸거나 없는 ID 다 | `ERROR=not-found` |
| `3` | 충돌: 대상의 지금 상태가 호출자가 기대한 것과 다르다 | `ERROR=already-resolved` · `inactive` · `final` |
| `4` | 범위 위반: 이 연산으로 바꿀 수 없는 대상이나 값이다 | `ERROR=worker-gate` |
| `5` | 일부 실패: 주 변경은 됐고 부가 작업 일부가 실패했다 | tracker 첨부 일부 실패 |

### 예

```text
$ aw task create --run run-20261209-1030 --item W-0012 --stage run \
    --title "할 일 앱 완료 버튼 문구" --spec /home/u/work/todo/w-0012/dispatch.txt --due 2026-12-20
TASK=task-0007
$ aw gates resolve gate-0004 2
GATE=gate-0004
RESOLVED_AT=2026-12-09T11:02:00+09:00
RESOLUTION=2
BUNDLE_DONE=yes
ANSWER=D-1: 2
$ aw gates resolve gate-0004 1
ERROR=already-resolved
REASON=이미 풀렸다
RESOLUTION=2
```

## 필드

### Run 레코드

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `id` | ○ | 문자열 | inline 은 `run-<YYYYMMDD-HHMM>` |
| `objective` | ○ | 한 줄 | 첫 낱말은 이 프로젝트의 표지다. inline 은 profile `project.name`, orca 는 `aw:<project.name>` 이다(같은 orca 를 쓰는 다른 도구의 Run 과 가르려고). 감독은 이 접두어로 자기 프로젝트의 Run 만 고른다(`owns_objective`) |
| `created_at` | ○ | 시각 | |
| `coordinator` | 선택 | 세션 ID 또는 비움 | 백엔드가 모르면 비운다 |
| `generation` | 선택 | 정수 ≥ 1 | 세대 번호. 백엔드가 세대를 세지 않으면 비운다 |

### Task 레코드

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `id` | ○ | 문자열 | inline 은 `task-NNNN` |
| `run` | ○ | Run ID | |
| `title` | ○ | 한 줄 | 사람에게 보이는 이름. 작업 항목 제목을 쓴다 |
| `item` | ○ | 작업 항목 키 | state/v1 의 키(`W-0012`, `new-<slug>`) |
| `stage` | ○ | 아래 표 | |
| `status` | ○ | 아래 표 | |
| `result` | 선택 | `<코드>[ — <한 줄>]` | 코드는 아래 표. 끝난 Task 와 막힌 Task 에 쓴다 |
| `exempt` | 선택 | `true` · `false`(기본) | 판단 슬롯 계산에서 뺀다(간단한 작업, 배치 작업). 다만 판단 게이트(`decision` · `input` · `review` · `design`)가 pending 인 동안은 센다(gate/v1). 게이트를 담는 Task 에는 옮기지 않는다 |
| `due` | 선택 | `YYYY-MM-DD` | 기한. 이 Task 에서 만든 게이트도 같은 기한을 받는다 |
| `handoff_n` | 선택 | 정수 ≥ 0(기본 0) | 인계로 다시 띄운 회차. 앞 Task 의 값 + 1 |
| `retry_of` | 선택 | Task ID | 멈춘 Task 를 다시 하려고 만든 Task 면 앞 Task 의 ID |
| `plan_round` | 선택 | 정수 ≥ 1 | `approval` Task 의 계획 회차. 계획을 고칠 때마다 1 오른다 |
| `change` | 선택 | 전달물 참조 | `security` · `merge` Task 가 다루는 전달물 |
| `spec` | ○ | 여러 줄 글 | 워커 Task 는 [dispatch/v1](../../dispatch/v1/README.md) 기동 명세. 게이트를 담는 Task 는 질문 전문과 카드 |
| `created_at` · `updated_at` | ○ | 시각 | |

Task `stage`:

| 값 | 워커 | 뜻 |
| --- | --- | --- |
| `analyze` | 있음 | standard 경로의 analyze 단계. 작업 항목 게시와 계획까지 |
| `run` | 있음 | 구현 승인 뒤 러너. workspace → implement → checks → ship → verify 와 후속 메시지 |
| `direct` | 있음 | direct 경로 러너 하나. analyze 부터 verify 까지 |
| `approval` · `security` · `merge` · `stall` · `environment` | 없음 | 감독 게이트를 담는다. 값은 gate/v1 의 `kind` 와 같다 |
| `gate` | 없음 | 워커 질문 게이트를 담는다. 백엔드가 게이트마다 Task 를 요구할 때만 만든다 |

Task `status`:

| 값 | 열린 일 | 뜻 |
| --- | --- | --- |
| `pending` | ○ | 기다림. 판단 슬롯이 차서 띄우지 않았다 |
| `ready` | ○ | 띄울 수 있다 |
| `dispatched` | ○ | 워커가 맡았다 |
| `blocked` | ○ | 막힘. 게이트 대기 · 사람 보류 · 정렬 대기 · 두 번째 멈춤. 다시 띄우지 않는다 |
| `completed` | ✗ | 끝남 |
| `failed` | ✗ | 실패하거나 취소함 |

Task `result` 코드:

| 코드 | 함께 쓰는 status | 뜻 |
| --- | --- | --- |
| `done` | `completed` | 정상 완료 |
| `handoff` | `completed` | 워커가 인계로 끝났다. `handoff_n` + 1 인 새 Task 가 잇는다 |
| `retried` | `completed` | 멈춘 Task 를 새 Task(`retry_of`)로 다시 띄웠다 |
| `released` | `completed` | 기다리던 Task 를 새 Task 로 띄웠다 |
| `moved` | `completed` | 게이트를 다른 Run 으로 옮겼다 |
| `merged` | `completed` | 전달물이 이미 머지되어 게이트 없이 정리했다 |
| `design-stop` | `completed` | analyze 가 설계 먼저로 판정해 멈췄다 |
| `route-switch` | `completed` | 경로를 바꿔 새 Task 로 넘겼다 |
| `auto-pass` | `completed` | 보안 확인을 자동 통과 조건으로 넘겼다(`auto_merge.enabled` 일 때만) |
| `hold` | `blocked` | 사람이 보류했다. 뒤 글에 이유 |
| `align-wait` | `blocked` | 머지 전 정렬 차례를 기다린다. 뒤 글에 앞선 전달물과 겹친 파일 수 |
| `inspect` | `blocked` | 사람이 직접 보겠다고 했다 |
| `failed` | `failed` | 실패. 뒤 글에 이유 |
| `cancelled` | `failed` | 취소 |

### 워커 레코드

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `id` | ○ | 문자열 | 백엔드가 준다. inline 은 `wrk-NNNN` |
| `task` | ○ | Task ID | |
| `run` | ○ | Run ID | |
| `started_at` | ○ | 시각 | 배정 시각 |
| `liveness` | ○ | 아래 표 | 읽을 때마다 백엔드가 다시 판정한다 |
| `ended_at` | 선택 | 시각 | `msg.worker_done` 을 받은 시각 |
| `outcome` | 선택 | `succeeded` · `failed` | `msg.worker_done` 의 값 |
| `last_activity` | 선택 | 시각 | 백엔드가 알면 채운다. 비면 생존 감시가 메시지 시각으로 계산한다 |
| `op_key` | 선택 | 문자열 | `worker.start` 의 멱등 키 |

워커 `liveness`:

| 값 | 뜻 | 생존 감시가 하는 일 |
| --- | --- | --- |
| `alive` | 워커가 돌고 있다. 일하는 중이거나 답을 기다리는 중이다 | 건너뛴다 |
| `exited` | 워커 세션이 끝났다. 정상 종료도 포함한다 | 완료 보고가 없으면 멈춤 후보로 본다 |
| `missing` | Task 는 `dispatched` 인데 워커 기록이 없다 | Task 를 만든 지 멈춤 유예가 지났으면 멈춤 후보로 본다 |
| `unknown` | 백엔드가 판정하지 못했다 | `alive` 로 다루고 보고에 남긴다. 잘못 다시 띄우지 않기 위해서다 |

### 메시지 레코드

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `id` | ○ | 문자열 | inline 은 질문 `ask-NNNN`, 그 밖 `msg-NNNN` |
| `type` | ○ | `question` · `reply` · `message` · `done` · `notice` | 각각 `msg.ask` · `msg.reply` · `msg.send` · `msg.worker_done` · 백엔드 알림 |
| `from` · `to` | ○ | 워커 ID 또는 `coordinator` | |
| `thread` | 선택 | 질문 ID | `question` 과 그 `reply` 가 같은 값을 갖는다 |
| `subject` | 선택 | 한 낱말 | `message` 는 dispatch/v1 후속 메시지 종류(`decision` · `comments` · `align` …) |
| `created_at` | ○ | 시각 | |
| `handled` | ○ | `true` · `false` | 받는 세션이 읽었다고 표시했는가. 코디네이터가 바뀌기 전에 도착한 메시지는 `true` 일 수 있다 |
| `auto` | ○ | `true` · `false` | 백엔드가 스스로 보낸 안내다. 답이나 보고로 치지 않는다 |
| `outcome` | 선택 | `succeeded` · `failed` | `done` 만 |
| `body` | ○ | 여러 줄 글 | 질문은 decision/v1 질문 줄과 카드, 완료는 dispatch/v1 완료 보고 |

### 게이트 레코드

gate/v1 레코드 전체에 백엔드 연결 필드 `run` 하나를 더한다.

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| gate/v1 필드 | | | gate/v1 이 정한 필드 전부. 백엔드는 모르는 필드도 지우지 않고 저장한다 |
| `run` | ○ | Run ID | |
| `task` | 선택 | Task ID | gate/v1 필드다. 게이트를 담는 Task. 백엔드가 게이트마다 Task 를 요구하면 늘 채운다 |
| `answered_at` | 선택 | 시각 | gate/v1 필드다. `msg.reply` 가 같은 `qid` 의 게이트에 채운다 |

## 연산

필수 열: ○ 필수 · △ 선택. 선택 연산이 없는 백엔드에서 호출자가 하는 일은 실패 때 열에 적는다.

### Run

| 연산 | 필수 | 호출자 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- | --- |
| `run.open` | ○ | L4 | `objective`, 선택 `op_key` | `RUN` · `GENERATION` | 새 Run 을 만들고 이 세션을 코디네이터로 묶는다 | `3 other-run`: 다른 세션이 맡은 열린 Run 이 있다. 감독은 그 Run 을 `run.use` 로 이어 쓸지 사람에게 묻는다 |
| `run.use` | ○ | L4 | `run` | `RUN` · `GENERATION` · `PREVIOUS` | 코디네이터를 이 세션으로 바꾼다. 세대 번호가 1 오른다. 바꾸기 전에 도착한 메시지는 옛 세션 것으로 `handled` 일 수 있다 | `2 not-found`. `1` 이면 넘겨받지 못한 것으로 보고 다시 부른다 |
| `run.current` | ○ | L4 · 생존 감시 | 없음 | `RUN`(ID 또는 `none`) · `GENERATION` | 이 세션이 코디네이터인 Run | `1` 이면 열린 Run 을 모르는 상태다. 새 Run 을 만들지 않고 사람에게 알린다 |
| `run.open_counts` | ○ | L4 · 생존 감시 · 프리플라이트 | 선택 `run`(없으면 이 프로젝트의 모든 Run) | JSON 배열: `run` · `objective` · `open_tasks` · `dispatched` · `pending_gates` · `ask_gates` · `latest_task` | Run 마다 열린 일을 센다. 열린 Task 는 status 가 `pending` · `ready` · `dispatched` · `blocked` 다. `ask_gates` 는 `source: worker` 인 pending 게이트 수다 | `1`: 세지 못했다. 새 Run 을 만들지 않는다 |
| `run.list_open` | ○ | L4 | 없음 | `run.open_counts` 와 같은 배열 | 열린 Task 나 pending 게이트가 있는 Run 만, 고를 순서로 돌려준다. 워커가 남은 Run(`dispatched` + `ask_gates` > 0)이 먼저, 그 안에서 `latest_task` 가 최근인 순 | `1`: 위와 같다 |
| `run.generation` | △ | L4(인계) | `run` | `GENERATION` · `COORDINATOR` | 세대 번호를 읽는다 | 없거나 `1` 이면 넘겨받음을 자동으로 확인하지 못한다. `TAKEOVER=pending` 으로 두고 사람에게 확인을 맡긴다(runtime/v1) |

### Task

| 연산 | 필수 | 호출자 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- | --- |
| `task.create` | ○ | L4 | `run` · `title` · `item` · `stage` · `spec`, 선택 `status`(`ready` 기본 · `pending` · `blocked`) · `exempt` · `due` · `handoff_n` · `retry_of` · `plan_round` · `change` · `op_key` | `TASK` | Task 를 만든다. 만든 뒤에는 `status` · `result` 말고는 바꿀 수 없다. `spec` 이 기동 명세(첫 줄 `ROUTE:`)면 만든 ID 를 `TASK:` 줄로 넣고(있으면 바꾸고) dispatch/v1 로 검증한 뒤 저장한다 | `2 invalid-spec`: 기동 명세가 dispatch/v1 을 어겼다. Task 는 생기지 않는다. 응답을 잃으면 같은 `op_key` 로 다시 부른다. `op_key` 없이 다시 부르지 않는다(같은 Task 가 둘 생긴다) |
| `task.update` | ○ | L4 | `task` · `status`, 선택 `result` | `TASK` · `STATUS` | 상태와 결과를 바꾼다 | `3 final`: 끝난 Task(`completed` · `failed`)의 status 를 바꾸려 했다. 다시 하려면 새 Task 를 만든다. 끝난 Task 의 `result` 만 고치는 것은 된다. `2`: 다른 필드를 바꾸려 했다 |
| `task.list` | ○ | L4 · 생존 감시 | 선택 `run` · `status`(쉼표 목록) · `item` · `stage` | JSON 배열(Task 레코드, `spec` 포함) | Task 를 찾는다. `run` 이 없으면 지금 Run | `1`: 읽지 못했다. 이 결과로 슬롯을 계산하지 않는다 |

### 워커

| 연산 | 필수 | 호출자 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- | --- |
| `worker.start` | ○ | L4 | `task`, 선택 `workspace` · `runtime`(profile `runtime.targets` 의 값) · `tier` · `model` · `effort` · `op_key` | `WORKER` · `TASK` · `STARTED_AT` | Task 의 `spec` 을 프롬프트로 워커를 띄운다. Task 는 `dispatched` 가 된다. 모델은 runtime/v1 `model_for` 로 정한다 | 응답을 잃으면 새로 띄우지 않고 같은 `op_key` 로만 다시 부른다. `3 busy`: 그 Task 에 살아 있는 워커가 있다 |
| `worker.release` | △ | L4 | `worker` | `RELEASED`(`yes` · `already` · `unknown`) | 끝난 워커가 잡은 자원(화면 · 프로세스)을 놓는다. 그 워커가 만든 것만 닫는다 | `unknown` 은 보고에 남기고 넘어간다. 연산이 없으면 할 일이 없다 |
| `worker.list` | △ | L4 · 생존 감시 | 선택 `run` | JSON 배열(워커 레코드) | Run 의 워커 | 없으면 `task.list` 의 `dispatched` Task 마다 `worker.show` 를 부른다 |
| `worker.show` | ○ | 생존 감시 · L4 | `worker` 또는 `task` | JSON 객체(워커 레코드) | 워커 하나의 상태. `task` 로 부르면 그 Task 의 가장 최근 워커다. 워커 기록이 없으면 `{"task": …, "worker": null, "liveness": "missing"}` | `1`: 판정하지 못했다. 생존 감시는 그 Task 를 이번 점검에서 건너뛴다 |
| `worker.read` | △ | L4 | `worker`, 선택 `lines`(기본 80) | 워커 출력 끝부분(글) | 멈춘 원인을 한 줄로 적으려고 읽는다 | 없거나 `1` 이면 원인을 미확인으로 적는다 |

### 메시지

| 연산 | 필수 | 호출자 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- | --- |
| `msg.ask` | ○ | 워커(러너) | `body`, 선택 `from`(백엔드가 호출자를 알면 생략) | `ASK`(질문 ID = `qid`) | 질문을 코디네이터에게 올린다. 워커는 턴을 끝내고 답을 기다린다 | `1`: 질문을 올리지 못했다. 워커는 같은 본문으로 한 번 다시 부르고, 그래도 실패하면 `BLOCKED` 로 끝낸다 |
| `msg.reply` | ○ | L4 | `thread`(질문 ID) · `body` | `MSG`, 선택 `TASK` · `TASK_STATUS` | 질문에 답한다. 답 본문은 decision/v1 답 줄(`D-1: 2 / D-2: 1`)이다. 백엔드가 게이트에 `answered_at` 을 저장할 수 있으면 `qid` 가 `thread` 인 게이트 모두에 채운다. 게이트로 `blocked` 가 된 워커 Task 의 pending 게이트가 모두 풀렸으면 Task 를 `dispatched` 로 되돌린다. 백엔드가 하지 못하면 감독이 `task.update` 로 되돌린다 | `3 inactive`: 워커가 끝났다. 감독은 멈춤과 같이 다시 띄우고, 판정을 되돌림 입력으로 넣는다 |
| `msg.send` | ○ | L4 | `to`(워커 ID) · `subject` · `body` | `MSG` | 후속 메시지를 보낸다(dispatch/v1 후속 메시지) | `3 waiting-reply`: 그 워커가 답을 기다린다. 판정 답 말고는 보내지 않는다. `3 inactive`: 워커가 끝났다. 감독은 같은 항목 · `stage` 의 새 Task 를 옛 `spec` 으로 만들고 `worker.start` 한 뒤 새 워커로 보낸다. 러너는 시작할 때 자기 앞 메시지를 먼저 읽는다 |
| `msg.inbox` | ○ | L4 · 생존 감시 | 선택 `run` · `to`(`coordinator` 기본 · 워커 ID) · `include_handled`(`true` 기본) · `mark_handled`(`false` 기본) · `since` · `limit` | JSON 배열(메시지 레코드), 오래된 것부터 | 메시지를 읽는다 | `1`: 읽지 못했다. 이 결과로 질문이 없다고 판단하지 않는다 |
| `msg.worker_done` | ○ | 워커(러너) | `outcome` · `body`, 선택 `from` | `MSG` | 끝 보고를 보내고 워커를 끝낸다. `outcome` 은 본문 첫 줄이 `DONE` · `DESIGN` · `HANDOFF` 면 `succeeded`, `BLOCKED` · `FAILED` 면 `failed` 다. 백엔드는 Task 를 `completed` · `failed` 로 바꿀 수 있다 | `1`: 같은 워커와 본문으로 다시 부른다. `done-unknown`이면 기존 수신 기록을 대조한다. 백엔드가 `result` 를 채우지 못하면 감독이 `task.update` 로 채운다 |

### 게이트

| 연산 | 필수 | 호출자 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- | --- |
| `gate.create` | ○ | L4 | gate/v1 필드 중 `id` · `created_at` · `status` · `resolution` · `resolved_at` · `answered_at` 을 뺀 것(필수는 gate/v1 이 정한다), 선택 `op_key` | `GATE` · `EXISTING`(`yes` · `no`) | 게이트를 만든다. 같은 `qid` 와 같은 `question_id` 의 pending 게이트가 있으면 새로 만들지 않고 그 ID 와 `EXISTING=yes` 를 돌려줄 수 있다 | `1`: 게이트가 없으니 워커에 답을 보내지 않는다. 같은 `op_key` 로 다시 부른다 |
| `gate.list` | ○ | L4 · 생존 감시 | 선택 `run` · `status`(`pending` 기본 · `resolved` · `all`) · `item` · `qid` · `kind` | JSON 배열(게이트 레코드) | 게이트를 찾는다. 인박스 순위는 감독이 gate/v1 규칙으로 매긴다 | `1`: 읽지 못했다. 이 결과로 슬롯을 계산하지 않는다 |
| `gate.resolve` | ○ | L4 | `gate` · `resolution` | `GATE` · `RESOLVED_AT` | 판정을 기록한다 | `3 already-resolved` 와 `RESOLUTION=<기존 값>`: 다른 곳(백엔드 화면)에서 먼저 풀렸다. 감독은 기존 값을 판정으로 받아 이어 간다 |
| `gate.move` | △ | L4 | `gate` · `to_run` | `GATE`(새 ID) · `TASK`(새 ID) · `FROM` | 워커 없는 게이트를 다른 Run 으로 옮긴다. 새 Run 에 같은 `title` · `spec` 의 Task 를 만들고, 같은 질문 · 선택지 · 카드로 게이트를 만들고, 옛 게이트를 `moved -> <새 게이트 ID>` 로 풀고, 옛 Task 를 `completed` · `moved` 로 닫는다 | `4 worker-gate`: `source: worker` 인 게이트다. 워커 메시지는 그 Run 으로만 가므로 옮기지 않는다. 연산이 없으면 감독이 `task.create` · `gate.create` · `gate.resolve` · `task.update` 를 이 순서로 부른다. 중간에 실패하면 새 Run 에 같은 질문의 pending 게이트가 있는지 보고 남은 단계부터 한다 |

## 어댑터 대응

어댑터별 세부는 각 어댑터 문서에 있다: [inline](../../../adapters/orchestrator/inline/README.md) · [orca](../../../adapters/orchestrator/orca/README.md).

| 연산 | inline(구현) | orca(구현) |
| --- | --- | --- |
| `run.open` · `run.use` · `run.current` | `runs/<run>/run.json` 의 `coordinator` · `generation` | 대응 |
| `run.open_counts` · `run.list_open` | `runs/*/` 의 Task · 게이트 파일을 센다 | 목록 명령 셋을 합쳐 센다 |
| `run.generation` | `run.json` 의 `generation` | 넘겨받기 결과에 세대가 있을 때만. 없으면 비운다(어댑터 문서 구현 메모) |
| `task.create` · `task.update` · `task.list` | `runs/<run>/tasks/task-NNNN.json` | 대응. 구조화 필드는 Task 제목 꼬리로 직렬화한다 |
| `worker.start` | `runs/<run>/workers/wrk-NNNN.json` 을 쓰고 같은 세션이 러너가 된다 | 대응 |
| `worker.release` | 기록만 바꾼다(놓을 자원이 없다) | 대응 |
| `worker.list` · `worker.show` · `worker.read` | `workers/` 의 JSON 과 `wrk-NNNN.log` | 대응. liveness 값을 이 계약의 값으로 바꾼다 |
| `msg.*` | `runs/<run>/messages/` 의 파일 큐 | 대응. 자동 안내 메시지는 `auto: true` |
| `gate.create` · `gate.list` · `gate.resolve` | `runs/<run>/gates/gate-NNNN.json` | 대응. gate/v1 필드는 질문 꼬리와 게이트를 담는 Task 의 spec 으로 직렬화한다 |
| `gate.move` | 파일 넷을 한 잠금 안에서 쓴다 | 오케스트레이터에 명령이 없어 어댑터가 네 단계로 한다. 중간에 끊긴 뒤 다시 부르면 남은 단계부터 한다 |

## 규칙

1. **만든 뒤 바꾸지 않음**: Task 의 구조화 필드는 만들 때 정한다. `task.update` 는 `status` · `result` 만 바꾼다. 기한 · 예외 · 인계 회차를 바꿔야 하면 새 Task 를 만들고 옛 Task 를 닫는다. 근거: 제목 꼬리로 필드를 직렬화하는 백엔드는 만든 Task 의 스펙과 제목을 고칠 수 없다.
2. **다시 띄우기는 새 Task**: 인계로 다시 띄우면 `handoff_n` 을 1 올린 Task 를, 멈춤 뒤 다시 하면 `retry_of` 를 채운 Task 를 만든다. 옛 Task 는 `handoff` · `retried` 로 닫는다. 새 Task 의 `spec` 은 옛 Task 와 같고, 인계 파일이 있으면 기동 명세의 `RESUME_FROM` 만 더한다.
3. **멱등 키**: 만들기 연산(`run.open` · `task.create` · `worker.start` · `gate.create`)의 응답을 잃으면, 호출자는 같은 `op_key` 로만 다시 부른다. 백엔드가 멱등 키를 지원하지 않으면, 호출자는 다시 부르기 전에 `task.list` · `worker.show` · `gate.list` 로 이미 만들어졌는지 본다.
4. **Run 고르기(L4)**: 열린 Run 이 있으면 새 Run 을 만들지 않고 `run.list_open` 의 맨 앞 Run 을 `run.use` 로 이어 쓴다. 근거: 새 Run 으로 옮기면 옛 Run 의 게이트를 아무도 보지 않는다. 열린 Run 이 없을 때만 `run.open` 을 부른다. `run.list_open` 이 `1` 로 실패하면 사람이 정할 때까지 새 Run 을 만들지 않는다.
5. **코디네이터 넘김**: `run.use` 뒤에 Run 으로 오는 메시지는 새 세션만 받는다. 새 세션은 `msg.inbox`(`include_handled=true`)로 넘김 전 메시지까지 다시 읽는다. 처리됨 표시는 믿지 않는다. 그 메시지 뒤에 같은 항목의 새 Task 나 게이트가 있으면 처리된 것으로 본다.
6. **기다리는 워커에 보내지 않음**: 답을 기다리는 워커에는 `msg.reply` 말고는 보내지 않는다. 같은 질문 묶음(`qid`)의 게이트가 모두 풀린 뒤 답을 한 번에 보낸다.
7. **가장 최근 워커로 보냄**: 후속 메시지와 답은 그 항목의 같은 `stage` Task 중 가장 최근 Task 의 가장 최근 워커로 보낸다. 근거: 인계로 워커가 바뀌었을 수 있다.
8. **게이트 중복 방지**: 감독은 `gate.create` 전에 `gate.list`(`qid`, `status=pending`)로 같은 `question_id` 의 게이트를 찾는다. 있으면 만들지 않는다.
9. **게이트 이동 조건(L4)**: 옛 Run 에 워커(`dispatched` Task)나 워커 질문 게이트가 남아 있으면 옮기지 않고 사람에게 알린다. 워커 없는 게이트(`approval` · `continuation` · `security` · `merge` · `stall` · `environment`)만 남았으면 `gate.move` 로 지금 Run 에 옮긴다. 옮기기 전에, 전달물이 이미 머지된 `security` · `merge` 게이트는 `merged` 로 먼저 정리한다.
10. **생존 감시는 읽기만**: 생존 감시는 `run.list_open` · `run.open_counts` · `task.list` · `worker.show`(또는 `worker.list`) · `msg.inbox` · `gate.list` 와 tracker/v1 `change_status` 를 부른다. `state/v1` 작업 항목 실행 상태를 읽어 후속 작업 누락도 확인한다. 마지막 활동 시각은 `started_at` 과, 워커가 받은 `reply` · `message` 와 워커가 보낸 `question` 의 시각 중 가장 늦은 것이다. `auto: true` 메시지는 활동으로 치지 않는다.
11. **게이트를 담는 Task 는 `blocked` 로 만든다**: 워커 없는 Task(`approval` · `security` · `merge` · `stall` · `environment` · `gate`)는 게이트가 풀릴 때까지 `blocked` 다. 감독은 게이트를 풀고 다음 일을 만든 뒤 그 Task 를 `completed` 로 닫는다. `ready` 로 두면 재개한 감독이 워커를 띄울 수 있다.
12. **개인정보 금지**: `spec` · `body` · `question` · `card` · `result` 에 사람 이름 · 연락처 · 식별번호 · 계좌를 쓰지 않는다.
13. **모르는 필드**: 소비자는 모르는 선택 필드와 모르는 `result` 코드를 무시하고, 모르는 `result` 코드는 뒤 글을 사람에게 그대로 보인다.

## 버전

- v1 에서 선택 연산 · 선택 입력 · 선택 출력 키 · `result` 코드를 더하는 것은 호환된다.
- 필수 연산을 더하거나 빼는 것, `status` · `liveness` 값의 뜻을 바꾸는 것은 v2 다.

## 예시

연산 목록 계약이라 `examples/` 를 두지 않는다. 호출 예는 형식 절에 있다. 오케스트레이터별 직렬화 예는 [orca 어댑터 문서](../../../adapters/orchestrator/orca/README.md)에 있다.
