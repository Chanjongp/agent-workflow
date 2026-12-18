# 0036 Orca 보드에 감독 현황 보기를 더한다

- 상태: 승인 · 2026-12-18 · [0014](0014-orca-board-plugin.md) 결정 3 의 허용 목록에 읽기 명령 하나를 더한다

## 맥락

러너 여러 개를 함께 돌리면 사람은 두 가지를 찾지 못한다.

- 어느 채팅이 감독(L4) 세션인지. Run 보기는 인계 영수증과 채팅 제목으로만 감독을 찾는다. 영수증 없이 감독을 다시 연 세션은 찾지 못한다.
- 러너(L3, 작업 항목마다 하나)가 지금 무엇을 하고 감독과 어떤 메시지를 주고받았는지. 계층별 현황은 단계와 게이트를 보이고, Run 보기는 워커 상태를 보인다. 단계 기록(ledger)과 메시지는 어느 보기에도 없다.

## 결정

1. 보드에 셋째 보기 감독 현황을 더한다. 보드 파일의 `view` 값은 `supervision` 이다. 맨 위에 감독 세션 한 줄을, 그 아래에 러너마다 섹션 하나를 둔다. 러너는 Run 보기의 워커 카드와 같은 dispatched Task 다.
2. 섹션에는 작업 항목 ID · 제목, state/v1 `stage` · `status`, ledger/v1 단계 기록 표의 최근 5줄, 감독과 주고받은 최근 메시지 8개, 그 작업 항목의 pending 게이트, 러너 터미널 열기를 둔다.
3. 섹션 보기(한 페이지에 모든 러너)와 탭 보기(러너마다 탭 하나)를 화면에서 바꾼다. 처음 배치는 보드 파일의 `supervisionLayout`(`sections` · `tabs`, 기본 `sections`)이 정한다. 화면에서 바꾼 배치는 파일에 쓰지 않는다. 다른 보기 상태와 같은 규칙이다.
4. 보드는 이 보기에서 아무것도 쓰지 않는다. 게이트 판정은 계층별 현황의 판정 대기 목록에서 한다([0026](0026-board-gate-decisions.md)).
5. Orca CLI 허용 목록에 `orchestration inbox` 를 더한다. `inbox` 는 메일을 읽기만 하고 처리됨으로 바꾸지 않는다. 메일을 가져가는 `check` 와 보내는 `ask` · `reply` 는 허용하지 않는다.
6. 원본은 아래 표대로 읽는다. 원본이 없는 칸은 지어내지 않고 원본 없음과 이유를 보인다.

| 보이는 것 | orca | inline |
| --- | --- | --- |
| 러너 목록 · 상태 · 터미널 | `task-list` 의 dispatched Task, `worker-list` · `worker-show`(Run 보기와 같다) | `runs/<run>/tasks` 의 dispatched Task, `workers/wrk-*.json`. 터미널은 원본이 없다 |
| 현재 단계 | `<state_dir>/items/<작업 항목 ID>.json` | 같다 |
| ledger | 상태 파일의 `ledger`, 없으면 `<work_dir>/ledger.md` | 같다 |
| 메시지 | `inbox --run <run> --limit 300 --full` | `runs/<run>/messages/{ask,msg}-*.json` |
| 감독이 처리했는지 | `<state_dir>/orca-ledger.json` 의 `handled` · `answered`, 답 메일의 `thread_id` | 메시지 파일의 `handled`, 답 메시지의 `thread` |
| 게이트 | `gate-list --status pending` | `runs/<run>/gates` 의 pending 게이트 |
| 감독 세션 | Run 을 열거나 이은 세션의 기록(`orca-ledger.json` 의 `coordinators`) → 인계 영수증 → 채팅 제목 → 러너에게 메시지를 보낸 채팅 | `run.json` 의 `coordinator.session`. 상태와 화면 위치는 원본이 없다 |

7. 메일은 어댑터와 같은 규칙으로 읽는다([orca 어댑터의 메시지 대응](../../adapters/orchestrator/orca/README.md#메시지-대응)). 자동 안내(`escalation`, 진행 안내)는 보이지 않는다. 같은 작업 항목의 앞선 Task 와 워커가 주고받은 메시지도 그 섹션에 넣는다. 워커와 Task 의 연결은 `orca-ledger.json` 의 `dispatches` 와 메일 payload 의 `taskId` · `dispatchId` 로 찾는다.
8. 감독이 채팅에서 러너에게 바로 보낸 메일은 보낸 쪽이 `orca_session_id:<세션 ID>` 다. 영수증과 제목으로 감독을 찾지 못했거나 인계 뒤에 다른 채팅이 러너에게 메시지를 보냈으면, 그 채팅을 `agent show` 로 확인해 감독으로 보인다.
9. ledger 의 `writes` 열과 파일 경로는 화면에 넘기지 않는다. 메시지 본문은 600자까지 보인다.
10. orca 어댑터는 `run open` · `run use` 가 성공하면 그 세션 ID 를 `<state_dir>/orca-ledger.json` 의 `coordinators.<run>`(`session` · `since`)에 남긴다. orca 는 Run 에 감독 세션을 남기지 않기 때문이다(`coordinator_handle` 이 비어 있다). 같은 세션이 다시 이으면 `since` 를 바꾸지 않는다. 세션 ID 를 모르면 쓰지 않고, 기록에 실패해도 Run 열기 · 잇기는 그대로 끝낸다. 보드는 이 세션이 열려 있으면(`agent show`) 감독으로 보이고, 닫혔으면 8번의 순서로 찾는다. 이 파일은 어댑터 기록 파일이라 계약(backend/v1)은 바뀌지 않는다.

## 결과

- 한 페이지에서 감독 세션과 러너별 단계 · 기록 · 메시지 · 게이트를 본다. 탭 보기에서는 러너 하나에 집중한다.
- 감독이 `reply` · `send` 로 보낸 메일은 보낸 쪽이 `run:<run>` 이라 세션을 알 수 없다. 기록된 세션과 영수증의 세션이 닫혔고 감독이 채팅에서 바로 보낸 메일도 없으면 감독 세션을 찾지 못한다. 이때 화면은 원본 없음을 보인다.
- 이 결정 전에 연 Run 은 감독이 `run use` 를 한 번 더 부를 때까지 기록이 없다. 감독을 다시 열면(`supervise resume`) 기록이 생긴다.
- inbox 는 최근 메일 300개까지 읽는다. 오래 돈 Run 에서는 앞선 메시지가 섹션에 보이지 않는다.
- inbox JSON 의 키(`from_handle` · `to_handle` · `thread_id` · `payload`)가 바뀌면 보드와 어댑터를 함께 바꾼다. 확인한 판은 orca 1.4.312 다.
- 메시지 본문이 보드 탭에 보인다. 본문에 민감한 값을 쓰지 않는 규칙은 그대로다.

## 검토한 대안

- Run 보기의 워커 카드에 ledger 와 메시지를 더하기: 카드가 길어져 워커 상태를 한눈에 보는 용도를 잃는다. 상태 표시줄과 같은 수를 세는 Run 보기는 그대로 둔다.
- `orca-ledger.json` 만 읽기: 메시지 ID 와 시각만 있어 본문과 방향을 알 수 없다.
- `aw msg inbox` 를 보드가 부르기: 보드가 Python 구현을 부르면 [0014](0014-orca-board-plugin.md) 결정 1 의 경계를 넘고, 허용 목록 밖 프로세스를 띄운다.
- 워커마다 `inbox --terminal dispatch:<worker>` 부르기: 러너 수만큼 CLI 를 띄운다. Run 하나의 메일을 한 번에 읽고 보드가 나눈다.
