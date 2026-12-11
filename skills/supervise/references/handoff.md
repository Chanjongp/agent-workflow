# 감독 인계 · 넘겨받음 · resume

인계 파일의 꼴 · 위치 · 연쇄 인계 가드는 [handoff/v1](../../../contracts/handoff/v1/README.md), 새 세션 띄우기 · 영수증 · 넘겨받음 확인 · 옛 세션 닫기는 [runtime/v1](../../../contracts/runtime/v1/README.md#넘겨받음-확인), 코디네이터 넘김은 [backend/v1](../../../contracts/backend/v1/README.md#규칙) 규칙 5 가 정한다. 이 문서는 감독이 그 계약을 쓰는 순서만 적는다.

감독은 새 감독 세션을 스스로 띄워 넘긴다. 사람이 세션을 닫고 새로 여는 단계는 없다.

## 감독 인계

### 재는 때

- 이벤트 하나를 다 처리한 뒤(러너를 띄우거나 게이트를 만든 직후), 턴을 끝내기 전에 잰다.
- `aw context-usage --target self` 가 `HANDOFF=yes` 면 인계한다. 기준은 `limits.handoff_context_pct`(기본 40)다. 근거: 컨텍스트가 길어지면 지시를 놓치는 일이 늘어난다.
- `HANDOFF=unknown`(측정 실패)이면 인계하지 않고 계속한다. 보고에 측정 실패를 한 줄 남긴다.
- 런타임 어댑터에 인계 훅이 있으면(어느 세션을 감독으로 알아보는지는 어댑터 README 에 있다) 훅이 도구 호출 몇 번마다 재고, 기준을 넘으면 `[aw-handoff]` 지시를 문맥에 넣는다. 그 지시는 `HANDOFF=yes` 와 같다. 지금 이벤트를 끝까지 처리한 뒤 절차 1번부터 한다. 훅이 있어도 턴을 끝내기 전 측정은 그대로 한다(훅은 빠뜨린 측정을 메우는 장치다).
- 막 뜬 세션이 기준을 넘었다고 나오면 측정을 의심한다. 인계하기 전에 사람에게 알린다.

### 절차

1. 새 러너를 더 띄우지 않는다. 이미 띄운 러너의 상태는 백엔드에 있다.
2. `aw handoff path <run> --scope supervisor --rotate` 로 인계 파일 경로를 받는다. 옛 `handoff.md` 는 시각을 붙인 이름으로 옮겨진다. 출력의 `CHAIN_GUARD` · `SESSION_AGE_MIN` 을 5번에서 쓴다(새 파일을 쓴 뒤 다시 부르지 않는다).
3. 인계 파일을 handoff/v1 감독 절로 쓴다. 백엔드에 없는 것만 적는다.
   - `in_progress`: 진행 중 항목(item · stage · task · exempt · spec_ref · memo). 판단 슬롯 계산용이다.
   - `align_queue`: 머지 대기열(order · item · change · state · security_passed_at).
   - `waiting`: 대기 Task 순서(Task ID · 요청 요약 · 받은 시각).
   - `user_said`: 이 세션에서 사람이 한 지시(모델 변경, 우선순위, 예외 지정). 게이트 판정은 뺀다.
   - `next`: 새 세션이 할 일.
4. `aw handoff check <파일>` 로 검사한다.
5. 세션 단위 가드 네 가지를 확인한다(handoff/v1 연쇄 인계 가드).
   1. 인계 파일이 있고 비어 있지 않다.
   2. 이 세션이 그 Run 의 코디네이터다(`aw run current`).
   3. 이 세션이 이미 다음 세션을 띄운 적이 없다(영수증이 없다).
   4. 이 세션이 인계로 뜬 지 `limits.handoff_chain_guard_minutes`(기본 20)가 지났다. 2번 출력이 `CHAIN_GUARD=no` 다.
6. 4 가 어긋나면(`CHAIN_GUARD=yes`) 띄우지 않는다. 사용률 · 창 크기 출처(`WINDOW_SOURCE`) · 뜬 지 몇 분인지(`SESSION_AGE_MIN`)를 사람에게 알리고 이 세션에서 계속한다. 근거: 측정이 틀리면(창을 작게 가정하면) 막 뜬 세션이 곧바로 다시 인계해 세션이 끝없이 뜬다. 사람이 명시로 가드를 무시하라고 할 때만 4 를 건너뛴다. 1~3 은 늘 확인한다.
7. `aw runtime launch_session --layer supervisor --workspace <메인 체크아웃> --prompt "<감독 재개 명령> resume <run>" --receipt <state_dir>/runs/<run>/launch-receipt.json --run <run> --op-key <run>-<인계 파일 시각> --name supervisor` 로 새 감독 세션을 띄운다. 이 인계에서 사용할 모델이나 effort 를 사람이 따로 지시했으면 명령 인자로 넘긴다. 세션 연산은 orca 면 orca 탭(채팅)으로, inline 이면 런타임 어댑터로 띄운다.
8. 응답을 잃었으면 새로 띄우지 않는다. 출력의 `RETRY` 명령만 쓴다. `LAUNCHED=no` · `SURFACE=manual` 이면 `MANUAL` 명령을 사람에게 보인다.
9. 넘겨받음을 확인하고(`aw runtime takeover --run <run> --receipt <영수증> --wait 240`), 결과를 사람에게 한 번 알린 뒤 턴을 끝낸다.

| `TAKEOVER` | 이 세션이 할 일 |
| --- | --- |
| `done` | 그 뒤 메시지를 처리하지 않는다. `aw runtime close_session --run <run> --receipt <영수증>` 으로 자기를 닫는다(조건이 맞을 때만, 턴이 끝난 뒤 닫히도록 예약된다). `CLOSED=manual` 이면 사람에게 탭을 닫으라고 한 줄 알린다 |
| `pending` | 턴을 끝낸다. 그 사이 메시지는 새 세션이 인박스로 읽는다 |
| `failed` | 사람에게 알리고 수동 절차를 안내한다. 사람이 다시 띄우라고 하면 영수증을 시각 붙인 이름으로 옮긴 뒤 다시 띄운다(영수증이 남아 있으면 `launch_session` 이 `already` 를 낸다). 여기서 계속하라고 하면 영수증을 시각 붙인 이름으로 옮기고 평소 흐름으로 돌아간다 |
| `not-launched` | 인계하지 않은 세션이다. 평소대로 시작한다 |

## 인계한 세션

- 인계한 세션은 그 뒤 메시지를 처리하지 않는다. 두 세션이 같은 메시지를 처리하면 러너가 두 번 뜬다.
- 깨어나면 넘겨받음 확인만 한다. `done` 인데 메시지로 깨어났으면 조용히 끝낸다. 사람 말로 깨어났으면 새 세션으로 가라고 한 줄 답한다.
- 이미 감독을 인계한 세션은 이벤트 처리표(완료 보고 처리 · 게이트 만들기)를 쓰지 않는다.
- 새 세션이 생존 감시를 띄우면 옛 세션의 감시는 `replaced` 로 끝난다. 옛 세션은 그 알림에 아무것도 하지 않는다.
- 옛 세션 닫기는 런타임 어댑터가 넘겨받음을 확인한 뒤에만 한다. 조건은 runtime/v1 이 정한다: 영수증의 `from_session` 이 닫을 세션이다, `TAKEOVER=done` 이다, 닫기 직전에 다시 본 영수증이 같다. 코디네이터 값이 비었다는 것만으로는 닫지 않는다. 다른 세션이 확인을 돌려도 그 세션은 자기를 닫지 않는다. 닫기는 이 세션의 마지막 답이 끝난 뒤에 한다.

## 코디네이터 넘기기

- 새 세션이 `aw run use <run>` 하면 옛 세션이 살아 있어도 코디네이터가 바뀌고 세대 번호가 1 오른다. 그 뒤 Run 으로 오는 메시지는 새 세션만 받는다.
- 바뀌기 전에 온 메시지는 옛 세션이 처리함으로 표시했을 수 있다. 새 세션은 처리함 표시를 믿지 않고 `aw msg inbox --all --json` 으로 다시 읽는다. 그 메시지 뒤에 같은 항목의 새 Task 나 게이트가 있으면 처리된 것으로 본다.
- inline 에서는 세대가 바뀌면 옛 세션이 돌리던 러너 워커가 `exited` 가 된다. 생존 감시가 멈춤으로 찾고, 감독은 러너 인계 파일로 다시 띄운다.

## resume

`resume [<run>]` 은 백엔드에서 상태를 다시 세운다.

1. profile 검사와 프리플라이트를 한다. `<run>` 이 있으면 `aw run use <run>` 뒤 `aw run current` 로 확인하고, 거부되면 멈춘다. 없으면 Run 고르기를 한다([intake.md](intake.md#run-고르기)). 이것으로 이 세션이 코디네이터가 된다.
2. 처리하지 않은 메시지부터 처리한다(`aw msg inbox --all --json`). 인계 뒤에 온 질문 · 완료 보고는 다음 Task 나 게이트 없이 남아 있다.
   - 질문: 같은 `qid` 의 게이트가 있는지 먼저 보고 질문 분류를 한다.
   - 완료 보고: 완료 보고 처리를 한다.
   - `DESIGN` 보고: analyze Task 가 `design-stop` 으로 닫혔고 설계 세션 영수증이 있으면 처리된 것이다. 영수증이 없으면 설계 세션을 띄운다.
3. resolved 인데 `answered_at` 이 없는 워커 게이트에 묶음 답을 보낸다.
4. 항목마다 가장 최근 Task 의 상태로 다음 일을 정한다.

| 가장 최근 Task | 할 일 |
| --- | --- |
| `dispatched` 인데 러너가 살아 있지 않다 | 멈춤 처리([health.md](health.md#처리표)) |
| pending 게이트가 걸려 있다 | 인박스에 둔다 |
| `ready` | 띄운다 |
| 워커 없는 Task 가 `blocked` | 사람 보류다. 다시 띄우지 않고 resume 보고에 한 줄씩 보인다. 단 `align-wait` 결과의 merge Task 는 대기 풀기를 한 번 한다 |

5. 인계 파일 `<state_dir>/runs/<run>/handoff.md` 가 있으면 읽는다. 대기 순서 · 예외 지정 · 사람 지시를 되살린다. 백엔드와 다르면 백엔드를 믿는다. ledger 는 참고만 한다.
6. 다 읽은 인계 파일을 `aw handoff path <run> --scope supervisor --rotate` 로 시각 붙인 이름으로 옮긴다. 다음 인계와 섞이지 않게 하기 위해서다.
7. 빈자리를 채우고, 생존 감시를 돌리고 감시를 띄운다.
8. 보고한다: Run, 진행 중 항목, 보류 항목, 대기 게이트 수.
