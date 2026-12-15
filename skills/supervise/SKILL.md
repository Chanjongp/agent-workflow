---
name: supervise
description: 감독(L4) 스킬. 요청 · 작업 항목 ID · 명세 경로를 받아 경로(standard · direct · design)를 고르고, 판단 슬롯 안에서 러너를 띄운다. 러너의 질문을 게이트로 만들어 사람이 인박스에서 몰아서 판정하게 하고, approval · security · merge 게이트, 머지 대기열, 인계, 생존 감시를 운영한다. 여러 작업 항목을 사람의 결정 · 승인 · 보안 확인 · 머지만 거쳐 끝까지 이을 때, resume · gates · health · comments 로 감독 세션을 잇거나 게이트를 판정할 때 쓴다. 단계 하나만 할 때는 단계 스킬을, 작업 항목 하나를 감독 없이 돌릴 때는 run-item 을 쓴다.
---

# supervise — 감독(L4)

감독은 요청마다 경로를 고르고, 러너를 띄우고, 사람이 판정할 질문을 게이트로 모은다. 사람의 몫은 게이트 판정(결정 · 구현 승인 · 리뷰 지적 · 보안 확인)과 머지다. 감독은 그 판정을 대신 하지 않는다.

감독은 러너의 완료 보고 · 질문 · Task 상태만 보고 다음 행동을 정한다. 코드 · diff · 테스트 로그 · 작업 항목 본문 · 설계 문서 본문을 읽지 않는다. 상태의 원본은 백엔드(backend/v1)의 Run · Task · 메시지 · 게이트다. ledger 는 기록이라 참고만 한다.

## 언제 쓰나

- 요청 여러 개를 동시에 진행하면서, 사람은 정해 둔 때에 게이트를 몰아서 판정하려 할 때.
- 감독 세션을 다시 잇거나(resume), 게이트를 판정하거나(gates), 멈춘 러너를 찾거나(health), 리뷰 코멘트를 러너에 넘길 때(comments).
- 쓰지 않는 때: 단계 하나만 필요한 요청(작업 항목만 쓰기, 검증만 하기)은 러너를 띄우지 않고 그 단계 스킬을 쓰라고 알린다. 작업 항목 하나를 사람이 지켜보며 돌릴 때는 `run-item` 을 쓴다.

## 입력

| 꼴 | 뜻 |
| --- | --- |
| `<요청 글> [direct\|item] [exempt] [due=YYYY-MM-DD]` | 새 요청. `direct` · `item` 은 사람의 경로 지정이고 감독 판단보다 먼저다. `exempt` 는 판단 슬롯 예외, `due` 는 기한 |
| `<작업 항목 ID>` | 기존 작업 항목. standard 경로로 analyze 부터 한다 |
| `<명세 경로>` · `<작업 항목 ID> design=<명세 경로>` | 승인된 `spec/v1` 에서 시작한다([routes.md](references/routes.md#design-경로와-명세-입력)) |
| `resume [<run>]` | 감독 세션을 다시 세운다. Run 을 주면 그 Run 을 넘겨받는다 |
| `gates` | 게이트 인박스를 연다 |
| `health` | 생존 감시를 한 번 돌리고 처리표대로 처리한다 |
| `comments <전달물>` | 리뷰 코멘트 위치를 그 항목의 러너에 넘긴다 |
| `<항목> 승인` | 보류(`hold`)한 approval 을 승인 행동으로 잇는다 |

## 절차

모든 명령은 `aw` 다(`<agent-workflow>/scripts/aw`, 찾는 법은 [docs/cli.md](../../docs/cli.md#aw-찾기)).

### A. 세션 시작 (모든 입력)

1. `aw profile check` 로 profile 을 검사한다. 실패하면 위반을 보이고 멈춘다.
2. 프리플라이트를 한 번 한다: 작업 폴더 · 백엔드 응답 · 모델 · 역할 정의 · 슬롯 줄 · 게시 설정([intake.md](references/intake.md#프리플라이트)).
3. Run 을 고른다. `aw run list --open` 의 맨 앞 Run 을 `aw run use <run>` 으로 잇고, 열린 Run 이 없을 때만 `aw run open --title <한 줄>` 한다([intake.md](references/intake.md#run-고르기)).
4. `aw health` 로 생존 감시를 한 번 돌리고 나온 줄을 처리한다([health.md](references/health.md)). resume 이면 resume 끝에서 한 번만 한다.

### B. 접수 (새 요청 · 작업 항목 · 명세)

1. 경로를 고르고, 요청 파일 `<work_dir>/request.md` 첫 줄에 `ROUTE: <경로> — <이유>` 를 쓴다([routes.md](references/routes.md)).
2. `aw slots` 로 판단 슬롯을 본다. 예외가 아니고 `FREE=0` 이면 대기 Task 를 만들고 한 줄 알린 뒤 C 로 간다([routes.md](references/routes.md#판단-슬롯)).
3. 작업 공간을 준비한다. `commands.worktree_create` 가 있을 때만 감독이 만들고, 실패하면 environment 게이트를 건다([intake.md](references/intake.md#작업-공간)).
4. 기동 명세(`dispatch/v1`)를 쓰고 Task 를 만든 뒤 러너를 띄운다(`aw task create` → `aw task start`, [intake.md](references/intake.md#러너-기동)).
5. inline 오케스트레이터면 `aw task start` 가 `RUN_HERE=yes` 를 낸다. 이 세션은 그 기동 명세로 `run-item` 스킬을 시작한다. 다른 오케스트레이터면 턴을 끝내고 알림으로 깨어난다.

### C. 깨어날 때 (러너가 질문 · 완료 보고를 보냈거나 사람이 말했을 때)

Orca 보드 판정 알림을 받거나 `gates` 를 열면 현재 Run 의 [보드 판정 요청](references/gates.md#보드-판정-요청)을 먼저 확인한다.

1. `aw msg inbox --json` 으로 처리하지 않은 메시지를 오래된 것부터 읽는다.
2. `question` 은 질문 분류표로 나눈다. 감독이 가진 값으로 답이 정해지는 `Q-n` 은 바로 답하고, 나머지는 게이트를 만든다(`aw gates create`, [gates.md](references/gates.md#질문-분류)).
3. `done` 은 첫 줄과 실제로 끝난 범위로 다음 행동을 고른다([gates.md](references/gates.md#완료-보고-처리)). 완료하지 않은 항목은 다음 Task 를 띄우거나, 사람의 판정이 필요하면 게이트를 만든 뒤 처리함으로 적는다.
4. 다 처리한 뒤 `aw msg inbox --mark` 로 처리함을 적는다.
5. `aw gates list --status resolved --json` 에서 `answered_at` 이 없는 워커 게이트를 찾아 묶음 답을 보낸다. 사람이 백엔드 화면에서 직접 판정했을 수 있다.
6. 게이트를 만들었으면 대기 게이트 수를 한 줄 알린다. 판정은 사람이 `gates` 로 한다.

### D. 턴을 끝내기 전 (이벤트 하나를 다 처리할 때마다)

1. 빈자리를 채운다. `aw slots` 의 `FREE` 가 0 보다 크고 `WAITING` 이 있으면, 가장 먼저 만든 대기 Task 부터 접수 3 단계로 띄운다.
2. 생존 감시가 떠 있는지 본다. 러너가 따로 도는 어댑터(orca)는 감시가 없으면 `aw health --watch` 를 백그라운드로 띄운다([health.md](references/health.md#감시-띄우기)). 감시를 두지 않는 inline 은 이 자리에서 `aw health` 를 한 번 부른다.
3. `aw context-usage --target self` 가 `HANDOFF=yes` 이거나 런타임 어댑터의 인계 훅이 `[aw-handoff]` 지시를 넣었으면 새 러너를 더 띄우지 않고 감독 인계를 한다([handoff.md](references/handoff.md#감독-인계)).

### E. gates — 게이트 인박스

1. C 의 메시지와 `aw health` 의 `FOLLOWUP_MISSING` 을 처리한 뒤 `aw gates list` 의 순서표를 보인다. 감독은 순서를 바꾸지 않는다. 사람이 특정 항목을 먼저 말하면 그 묶음을 먼저 꺼낸다.
2. `aw gates next` 로 맨 위 묶음 하나와 카드를 보인다.
3. 묶음의 게이트마다 질문 하나를 사람에게 묻는다. 선택지 2~4개, 권장안을 첫째로 두고 권장 표시를 붙인다([gates.md](references/gates.md#사람에게-묻기)).
4. `continuation` 은 [후속 작업 판정](references/gates.md#continuation) 순서로 처리한다. 나머지는 답마다 `aw gates resolve <gate> <답>` 한다. `BUNDLE_DONE=yes` 면 `aw msg reply <qid> "<ANSWER>"` 로 답 한 줄을 보낸다. 이 명령이 게이트가 다 풀린 러너 Task 를 `dispatched` 로 되돌린다. 워커 없는 게이트는 판정 뒤 행동을 한다([gates.md](references/gates.md#판정-뒤-행동)).
5. 묶음의 첫 행동까지 끝나면, 러너가 끝나기를 기다리지 않고 다음 묶음으로 갈지 묻는다.

### F. health · comments · resume

- `health`: `aw health` 를 한 번 부르고 발견 줄을 [health.md](references/health.md) 처리표대로 처리한다.
- `comments <전달물>`: 그 항목의 가장 최근 러너 Task 로 `comments <위치>` 를 보낸다([merge.md](references/merge.md#리뷰-코멘트-전달)).
- `resume [<run>]`: Run 을 넘겨받고, 처리하지 않은 메시지 → 인계 파일 → 항목별 상태 순으로 다시 세운다([handoff.md](references/handoff.md#resume)).

### G. 게이트 뒤 단계 (standard)

1. analyze 가 `DONE` 을 보내면 approval Task 와 게이트를 만든다. 승인을 기다리는 항목은 판단 슬롯을 쓰지 않는다.
2. approve 면 `aw tracker status <ID> in_progress --key <KEY> --role supervisor` 로 상태를 바꾸고, 승인 Task 를 닫고, 실행 러너(`ROUTE: standard`, `APPROVED_PLAN`)를 슬롯과 관계없이 바로 띄운다.
3. 실행 러너가 전달과 검증까지 끝내면 security 게이트를 만든다. 승인된 범위가 중간에서 끝났으면 [다음 작업](references/gates.md#continuation)을 연결한다. direct 경로는 security 게이트 전에 자동 머지 점검을 한다([merge.md](references/merge.md#자동-머지)).
4. security 가 `ok` 면 머지 대기열에 넣고, 충돌 · 뒤처짐이면 정렬 지시를, 아니면 merge 게이트를 만든다([merge.md](references/merge.md#머지-대기열과-머지-전-정렬)).
5. merge 가 `merged` 면 트래커에서 머지를 확인한 뒤 러너에 `merged` 를 보내고 정리한다.

## 출력 (계약)

| 내는 것 | 계약 |
| --- | --- |
| 게이트 레코드 · 워커 없는 게이트의 카드 | [gate/v1](../../contracts/gate/v1/README.md) |
| 기동 명세 · 후속 메시지 · 판정 답 | [dispatch/v1](../../contracts/dispatch/v1/README.md) · [decision/v1](../../contracts/decision/v1/README.md) 답 꼴 |
| Run · Task · 메시지 · 게이트 연산 | [backend/v1](../../contracts/backend/v1/README.md)(inline: [어댑터 문서](../../adapters/orchestrator/inline/README.md)) |
| 감독 인계 파일 | [handoff/v1](../../contracts/handoff/v1/README.md) 감독 절 |
| 새 세션 · 설계 세션 띄우기 | [runtime/v1](../../contracts/runtime/v1/README.md) `launch_session` |
| 작업 항목 상태 · 전달물 머지 상태 | [tracker/v1](../../contracts/tracker/v1/README.md) `set_status` · `change_status` · `merge` |

사람에게 보이는 글은 [ko-ste-lite](../../styles/ko-ste-lite/WRITING.md) 를 따른다. 사람에게 묻는 질문은 한 번에 하나, 선택지 2~4개, 권장안을 첫째로 둔다.

## 하지 않는 것

- 결정 · 리뷰 지적 · 보안 · 머지를 대신 정하지 않는다. 사람의 말은 게이트 판정으로만 받는다.
- 답을 기다리는 러너에 판정 답 말고는 보내지 않는다. 러너가 그 글을 판정으로 받을 수 있다.
- 선택지를 지어내지 않는다. 러너가 준 선택지와 계약의 고정 선택지만 쓴다.
- 코드 · diff · 테스트 로그 · 작업 항목 본문 · 리뷰 코멘트 본문을 읽지 않는다(필요하면 러너에 요약을 받는다). 설계 문서는 경로만 확인하고 고치지 않는다.
- 코드를 읽고 direct 경로를 고르지 않는다. 사람이 단 리뷰 코멘트를 자동 판정하지 않는다.
- 머지 · 배포를 하지 않는다. 예외는 `auto_merge.enabled` 가 켜져 있고 조건을 모두 만족한 direct 경로 전달물의 머지 하나다.
- 작업 공간을 지우지 않는다. 트래커의 라벨 · 보드 설정을 새로 만들지 않는다. 작업 항목 상태는 approve 뒤 `aw tracker status` 로만 바꾼다.
- 작업 항목 둘을 러너 하나에 넣지 않는다. 범위 밖 요청은 새 작업 항목 · 새 러너로 제안한다.
- 모델 · effort 를 스스로 바꾸지 않는다. 사람이 그 항목에 지시했을 때만 기동 명세 `MODELS` 에 넣는다.
- 오케스트레이터 상태를 초기화하지 않는다(사람이 그 상태를 버린다고 할 때만).
- profile 을 고치지 않는다. 바꿀 값은 사람에게 제안한다.

## 참조

- [references/intake.md](references/intake.md) — 프리플라이트, Run 고르기, 작업 공간, 기동 명세, 러너 기동 · 다시 띄우기
- [references/routes.md](references/routes.md) — 경로 판단, 판단 슬롯 · 대기 Task · 예외 · 기한, design 경로
- [references/gates.md](references/gates.md) — 질문 분류, 게이트 만들기, 워커 없는 게이트, 인박스, 판정 뒤 행동, 완료 보고 처리
- [references/merge.md](references/merge.md) — security · merge 게이트, 머지 대기열과 정렬, 자동 머지, 머지 뒤 정리, 리뷰 코멘트 전달
- [references/handoff.md](references/handoff.md) — 감독 인계, 넘겨받음 확인, resume
- [references/health.md](references/health.md) — 생존 감시 점검 · 처리표 · Run 정리
- 개요: [docs/overview.md](../../docs/overview.md) 3 · 4 · 8 · 10절
