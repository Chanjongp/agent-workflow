# 생존 감시

감독은 러너를 띄운 뒤 오케스트레이터 알림으로 깨어난다. 생존 감시는 보고 없이 멈춘 러너, 다음 일이 잡히지 않은 항목, 머지 뒤 옛 Run 에 남은 게이트를 찾는다.

생존 감시는 백엔드 · 로컬 실행 상태 · 트래커를 읽는다(backend/v1 규칙 10). 처리는 감독이 아래 처리표대로 한다.

## 점검

`aw health` 를 부른다(`--json` 이면 JSON). 이 프로젝트의 Run · Task · 워커 · 메시지 · 게이트와 작업 항목 실행 상태, Task 가 다루는 전달물 상태를 대조한다. 발견 줄을 내고 끝 줄에 `HEALTH=ok` 또는 `HEALTH=findings <n>` 을 쓴다. 발견이 있어도 종료 코드는 0 이다.

| 발견 줄 | 조건 |
| --- | --- |
| `CHANGE_UNCHECKED <change>` | 트래커가 상태를 확인하지 못했다. 접근과 전달물 ID를 확인한 뒤 다시 조회한다 |
| `BOARD_DECISION <request>` | 이 프로젝트의 Run 에 Orca 보드 판정 요청이 접수됐다 |
| `STALLED <task>` | 러너 Task 가 `dispatched` 이고, 답을 기다리는 질문이 없고, 마지막 활동이 `limits.stall_grace_min` 보다 오래됐다. `retry_of=` 가 `-` 가 아니면 두 번째 멈춤이다. 워커 기록이 없으면 `liveness=missing` 이고 Task 를 만든 시각을 쓴다 |
| `UNGATED_ASK <qid>` | 러너 질문에 게이트도 답도 없이 `limits.ask_grace_min` 이 지났다 |
| `ANSWER_UNSENT <gate>` | 질문 묶음(`qid=`)의 게이트가 모두 풀렸는데 답을 보내지 않았다. ID 는 묶음의 첫 게이트다 |
| `MERGED_OPEN <task>` | Task 가 다루는 전달물이 머지됐는데 Task 가 열려 있다 |
| `CLOSED_OPEN <task>` | Task 가 다루는 전달물이 머지 없이 닫혔는데 Task 가 열려 있다 |
| `FOLLOWUP_MISSING <task>` | 항목은 진행 중으로 저장됐고 마지막 러너 Task 는 끝났는데 이어갈 러너 Task, pending 게이트, 명시적 보류가 없다. 게이트용 Task 만 만들었으면 게이트를 복구한다 |

- 줄 꼴: `<발견> <ID> key=value …`. 키는 `item` · `run` 과 발견마다 `worker` · `liveness` · `last` · `retry_of` · `task` · `since` · `qid` · `gates` · `change` · `gate` · `merged_at` · `stage` · `status` 다. 값이 없으면 `-` 다.
- 마지막 활동은 워커 배정 시각과, 워커가 받은 답 · 후속 메시지와 워커가 보낸 질문의 시각 중 가장 늦은 것이다. 백엔드가 스스로 보낸 안내(`auto: true`)는 넣지 않는다. inline 은 같은 세션이 감독과 러너를 하므로 `liveness` 로 멈춤을 가르지 않고 마지막 활동만 본다.
- 전달물은 Task 의 `change` 필드, 없으면 그 Task 의 pending security · merge 게이트 질문 머리에서 찾는다. 결정 질문이나 기동 명세 속의 다른 전달물 번호는 보지 않는다. 트래커를 읽지 못한 전달물은 `UNCHECKED=` 줄에 모으고 발견으로 센다. 실행과 판정이 다르게 보이면 `aw status <key> --run <Run>`과 `aw gates history <key> --run <Run>`을 확인한다.
- 다른 Run 에 열린 일이 남았는지는 `aw run list --open` 으로 따로 본다(아래 Run 정리).

단일 작업 전용 감독이고 세션 집계를 지원하면 판정이 끝날 때 `aw usage <key> --capture L4`로 현재까지의 사용량을 확인한다. 여러 작업을 맡은 세션 전체를 한 작업에 더하지 않는다.

### 유예와 주기

| profile 키 | 기본값 | 뜻 |
| --- | --- | --- |
| `limits.stall_grace_min` | 20 | 멈춤 유예(분) |
| `limits.ask_grace_min` | 10 | 질문 유예(분) |
| `limits.watch_interval_s` | 300 | 감시 프로세스의 점검 간격(초) |
| `limits.watch_max_min` | 115 | 감시 한 번의 최대 시간(분) |

- 같은 발견은 처리할 때까지 매번 다시 나온다. 감독은 이미 알린 `CLOSED_OPEN` 처럼 사람 판단을 기다리는 줄을 다시 알리지 않는다. 알린 줄은 감독 인계 파일에 적는다.

## 처리표

| 발견 | 감독 행동 |
| --- | --- |
| `BOARD_DECISION` | 해당 Run 의 [보드 판정 요청](gates.md#보드-판정-요청)을 읽고 처리한다 |
| `STALLED`(`retry_of=-`) | 1) `aw task read <worker>` 의 끝 3줄로 원인을 한 줄 적는다. 2) 같은 기동 명세 · 모델로 재시도한다(`--retry-task`, 가장 최근 러너 인계 파일을 `RESUME_FROM` 으로, [intake.md](intake.md#다시-띄우기)). 다시 뜬 러너는 지금 위치를 다시 정한다 |
| `STALLED`(재시도 Task) | 다시 띄우지 않는다. 원래 Task 를 `blocked` 로 두고, stall Task 와 게이트를 만든 뒤 알린다. 카드 `done` = 다시 띄운 러너도 보고 없이 멈췄다 + 원인 한 줄, `evidence` = 러너 출력 끝 3줄, `rollbacks` = `retry=<횟수>`. 원래 Task 가 `blocked` 라 같은 멈춤을 다시 알리지 않는다 |
| `UNGATED_ASK` | 질문 처리를 지금 한다([gates.md](gates.md#질문-분류)). 같은 `qid` 의 게이트가 이미 있는지 먼저 본다 |
| `ANSWER_UNSENT` | 러너를 다시 띄우지 않는다. 게이트 판정으로 묶음 답을 보낸다. `inactive` 로 거부되면 멈춤처럼 다시 띄우고 판정을 `ANSWERS` 로 넣는다 |
| `MERGED_OPEN` | 사람이 게이트를 거치지 않고 머지했다. 워커 없는 security · merge 게이트만 다룬다. 결정 · 리뷰 게이트는 건드리지 않는다. 게이트를 `aw gates resolve <gate> "merged — 게이트 밖에서 머지됨"` 으로 풀고, Task 를 `completed` · `merged` 로 닫고, 머지 확인 뒤 행동을 한다([merge.md](merge.md#merge-게이트)). 판정이 아니라 일어난 일의 기록이다 |
| `CLOSED_OPEN` | 판단이 필요하다. 게이트를 그대로 두고 알린다 |
| `FOLLOWUP_MISSING` | 같은 항목의 Task 와 게이트를 다시 확인한다. `aw msg inbox --run <run> --all --json` 에서 마지막 보고를 찾아 완료 범위를 대조한다. 기존 승인 안의 후속 단계는 바로 잇고, 판단이 남으면 해당 게이트를 복구한다. 단계 일부만 끝나 별도 승인이나 입력이 필요하면 [continuation](gates.md#continuation)을 인박스에 넣는다 |
| 다른 Run 에 열린 일(`aw run list --open`) | Run 정리를 한다(아래). 이상이 없으면 할 일이 없다 |

후속 일이 빠졌으면 가장 최근에 받은 보고와 그 뒤의 판정을 본다. 아직 처리하지 않은 원래 메시지가 있으면 그 메시지를 먼저 처리한다. 구현 승인이 이미 기록된 경우 기존 기동 명세와 승인 범위로 다음 러너를 한 번 띄운다. 전달과 검증이 끝난 보고는 보안 게이트로 잇는다. 판정 뒤 새 Task 를 만들 때 완료 메시지나 기존 판정 ID 로 고정한 `--op-key` 를 쓴다.

### stall 게이트 판정

| 판정 | 감독 행동 |
| --- | --- |
| `relaunch` | 원래 Task 를 `--retry-task` 로 한 번 더 띄운다(`RESUME_FROM` · `ANSWERS` · `FOLLOWUP`). 새 러너는 상태 소유를 강제로 넘겨받는다 |
| `inspect` | 원래 Task 를 `blocked` · `inspect` 로 두고, 사람이 직접 본다고 적는다 |
| `abort` | 원래 Task 를 `failed` · `cancelled` 로 둔다. 항목을 닫는다 |

어느 판정이든 stall Task 는 `completed` 로 닫는다.

## Run 정리

다른 Run 에 열린 일이 있으면 그 Run 마다 아래를 한다.

1. 그 Run 의 `MERGED_OPEN` 을 먼저 처리한다.
2. 러너(`dispatched` Task)나 워커 질문 게이트가 남았으면 옮기지 않는다. 러너의 메시지는 그 Run 으로만 가기 때문이다. 사람에게 알린다. 지금 Run 이 비어 있으면 그 Run 으로 옮겨(`aw run use <run>`) 이어 쓴다.
3. 워커 없는 게이트(approval · continuation · security · merge · stall · environment)만 남았으면 `aw gates move --from <run>` 으로 지금 Run 에 옮긴다. 같은 제목 · spec 의 Task 와 같은 질문 · 선택지 · 카드의 게이트가 생기고, 옛 게이트는 옮김으로 풀리고, 옛 Task 는 닫힌다. 중간에 끊겨도 다시 부르면 게이트가 둘 생기지 않는다.

## 감시 띄우기

감독은 토큰을 쓰지 않는 감시 프로세스 하나를 백그라운드로 둔다. 감독이 `aw health --watch` 를 런타임의 백그라운드 명령으로 띄우고 턴을 끝낸다. 감시가 끝나면(끝 줄 `HEALTH_WATCH=<값>`) 런타임이 감독 세션을 깨운다.

- 감시는 `limits.watch_interval_s` 마다 `aw health` 와 같은 점검을 한다. 처음 보는 발견이 나오면 그 줄과 `found` 를 내고 끝나 감독 세션을 깨운다. 문제가 없으면 `limits.watch_max_min` 뒤 `timeout` 으로 끝난다.
- 감시는 프로젝트마다 하나다(`aw health` 가 이 프로젝트의 모든 Run 을 보기 때문이다). 이미 알린 발견은 `<state_dir>/health/seen.json` 에 적어 다시 알리지 않는다. 새 감시는 옛 감시를 끝내고, 옛 감시는 `replaced` 로 끝난다. 옛 감시의 pid 가 실제 감시 프로세스일 때만 종료 신호를 보낸다. 잠금 파일에는 자기 pid 를 먼저 쓰고, 자기 pid 일 때만 지운다.
- 다른 이유의 종료 신호면 `terminated`, 인계로 코디네이터가 바뀌면 `not-coordinator` 로 끝난다. 코디네이터 확인은 감시를 시작할 때 이 세션이 그 Run 의 코디네이터였을 때만 켠다.
- 원천 오류가 연달아 3번 나면 `error` 로 끝난다. 어떤 예외든 `error` 줄을 남기고 끝낸다.

감독이 감시 종료를 받으면:

| 끝난 이유 | 감독 행동 |
| --- | --- |
| `found` | 줄마다 처리표대로 처리한 뒤 감시를 다시 띄운다 |
| `timeout` · `terminated` | 감시를 다시 띄운다 |
| `error` | 사람에게 알리고 감시를 다시 띄운다 |
| `replaced` · `not-coordinator` | 다시 띄우지 않는다 |

- 감시는 프리플라이트 끝과 resume 끝에 띄운다. 감독은 턴을 끝내기 전에 감시가 떠 있는지 본다.
- inline 어댑터에서는 감시를 띄우지 않는다. 같은 세션이 감독과 러너를 하므로 감독 턴이 끝나 있는 동안 러너도 돌지 않는다. 그래서 감독은 이벤트를 처리할 때마다 턴을 끝내기 전에 `aw health` 를 한 번 부르고, `health` 입력으로도 부른다.
