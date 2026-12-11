---
name: run-item
description: 작업 항목 하나의 단계(analyze → 작업 공간 → implement → 검사 게이트 → ship → verify)를 끝까지 잇는 L3 실행 러너. 감독의 기동 명세(dispatch/v1)나 사람이 준 작업 항목 · 요청으로 시작해 상태(state/v1)를 만들거나 재개 재판정을 하고, 단계 역할을 띄워 보고(stage-report/v1)로 다음 행동을 정한다. 검사 게이트, 되돌림 회차와 상한, 리뷰 지적 자동 판정, 결정 질문과 카드, ledger, 감독 후속 메시지(판정 답 · 리뷰 코멘트 · 보안 수정 · 환경 해결 · 검사 건너뜀 · 머지 전 정렬 · 머지 · 닫힘 · 계획 수정), 완료 보고, 러너 인계를 맡는다. 코드와 트래커 본문은 직접 고치지 않고 역할이 고친다.
---

# run-item — L3 실행 러너

러너는 작업 항목 하나를 단계마다 새 컨텍스트의 역할(L3a)로 끝까지 잇는다. 역할 사이의 인계는 대화가 아니라 상태 · ledger · 트래커 기록 · 인계 파일로 한다. 사람은 결정 · 리뷰 지적 판단 · 보안 확인 · 머지에서만 개입한다.

## 언제 쓰나

- 감독(L4)이 기동 명세(첫 줄 `ROUTE:`, 앞쪽 한 줄 주석은 세지 않는다)로 러너를 띄웠다: standard 의 analyze, 승인 뒤 실행(workspace → verify), direct 전체(analyze → verify).
- 러너가 끝난 뒤 감독이 후속 메시지를 보냈다.
- 감독 없이 사람이 작업 항목 하나를 직접 돌린다(overview 5절 최소 구성). 아래 감독 없이 돌릴 때 절을 본다.
- 쓰지 않는다: 경로 고르기 · 게이트 만들기 · 머지(`supervise`), 한 단계의 일(`stage-analyze` · `stage-implement` · `stage-ship` · `stage-verify`), 설계 · 분해(`design-intake` · `plan-decompose`).

## 원칙

1. 실행 러너 하나가 implement → ship → verify 와 되돌림을 안에서 잇는다. 근거: 단계마다 감독 작업을 새로 만들면 작업 수가 늘고 리뷰 반영 · 검증 실패 처리가 러너 밖으로 나간다.
2. 러너는 코드를 읽거나 고치지 않는다. diff · 테스트 로그 · 작업 항목 본문 전문도 읽지 않는다. 역할 보고와 ledger 로 다음 단계를 정하고, 더 알아야 하면 역할에게 요약을 더 받는다.
3. 러너가 역할 없이 직접 하는 단계는 작업 공간 준비와 검사 게이트 둘이다. verify 재실행 범위 계산은 러너가 VCS 명령으로 한다. 머지 전 정렬의 rebase · patch-id 비교는 ship 이 하고, 러너는 `aw report apply --mode align` 의 `NEXT` 로 다음 걸음을 고른다.
4. 사람에게 묻는 일은 러너만 한다. 감독 아래에서는 감독을 거쳐 묻는다.
5. 단계를 시작하기 전에 그 단계의 계약을 읽는다: [role-input/v1 단계 계약](../../contracts/role-input/v1/README.md#단계-계약)(입력 · 출력 · 완료 조건 · STATUS 기준).
6. 한 실행에 작업 항목을 둘 이상 넣지 않는다. 범위 밖 요청은 새 실행 · 새 작업 공간이다.
7. 사람에게 보이는 글(질문 · 카드 · 보고 설명)은 `style.pack` 의 문체 팩을 따른다. 기계 표지(`STATUS:` · `D-1` · `[class/severity]`)는 바꾸지 않는다.

## 입력

| 입력 | 꼴 | 출처 |
| --- | --- | --- |
| 기동 명세 | `ROUTE` · `KEY` · `TASK` + 선택 키([dispatch/v1 기동 명세](../../contracts/dispatch/v1/README.md#1-기동-명세)) | 감독 |
| 후속 메시지 | 첫 줄 `<종류> [값]`(dispatch/v1 9종) | 감독 |
| profile | `aw profile show --json` | 프로젝트 |
| 상태 · ledger | `<state_dir>/items/<key>.json` · `<work_dir>/ledger.md` | 이 러너 |
| 감독 없이 | 작업 항목 ID 또는 요청 원문 | 사람 |

모든 `aw` 쓰기 명령에 `--run-key <TASK>` 를 준다(또는 환경 변수 `AW_RUN_KEY`). 감독 없이 돌리면 `manual` 이다.

## 절차

1. `aw profile check` 로 profile 을 검사하고, 사전 점검을 한 번 한다 → [start-resume.md](references/start-resume.md#사전-점검).
2. 상태를 만들거나(`aw state init`) 되살린다(`aw state resume`) → [start-resume.md](references/start-resume.md#상태).
3. 시작 단계를 고른다.
   - `RESUME_FROM` 이 있으면 인계 파일의 `first_action` 부터 한다.
   - 상태가 있으면 재개 재판정 표로 정한다 → [start-resume.md](references/start-resume.md#재개-재판정).
   - 상태가 비었으면: standard 이고 `APPROVED_PLAN` 이 있으면 workspace, standard 는 analyze, direct 는 analyze(`MODE: direct`).
4. 단계를 시작할 때마다 `aw state set <key> stage=<단계>` 와 `aw ledger add <key> --stage <단계> --status start --summary "<한 줄>"` 을 쓴다.
5. 역할 단계(analyze · implement · ship · verify)는 역할을 띄운다 → [roles.md](references/roles.md).
   1. `aw role-input <key> <역할> [KEY=VALUE…]` 로 입력 블록을 만든다.
   2. runtime/v1 `spawn_role` 로 `<stage>-<item>-<round>` 인스턴스를 띄우고 `aw state set <key> roles.<stage>=<이름>` 을 쓴다.
   3. 포그라운드로 기다린 뒤 마지막 메시지를 보고 파일로 저장한다.
6. 보고를 처리한다: `aw report apply <key> <보고 파일> --stage <역할>`. 출력 `NEXT` 로 다음 행동을 고른다(아래 표).
7. 러너 단계를 직접 한다.
   - workspace → [start-resume.md](references/start-resume.md#작업-공간-준비-workspace)
   - checks: `aw checks gate <key> <implement 보고>` → [rollback.md](references/rollback.md#검사-게이트-checks)
   - direct 경로는 analyze 뒤와 implement 뒤에 바뀔 곳을 `routes.risk_paths` 와 대조한다 → [decisions.md](references/decisions.md#경로-전환-direct)
8. ship 이 리뷰 지적을 올리면 `aw triage` 로 자동 판정한다 → [review-triage.md](references/review-triage.md).
9. verify 는 도구 확인 · 기대 HEAD 기록 · 재실행 범위 · 생략 질문을 거친다 → [verify.md](references/verify.md).
10. 질문은 카드(`aw card`)와 함께 backend `msg.ask` 로 올리고 턴을 끝낸다 → [decisions.md](references/decisions.md).
11. 역할 보고를 처리할 때마다 자기 컨텍스트를 잰다(`aw context-usage --target self`). 런타임 어댑터의 인계 훅이 `[aw-handoff]` 지시를 넣으면 그때도 잰 것과 같다. 기준을 넘으면 러너 인계 → [finish.md](references/finish.md#러너-인계).
12. 끝나면 실행 환경을 내리고 완료 보고를 backend `msg.worker_done` 으로 보낸다. 상태는 닫지 않는다 → [finish.md](references/finish.md).
13. 후속 메시지가 오면 종류별로 처리한다 → [followups.md](references/followups.md). 머지 전 정렬 → [align.md](references/align.md).

`aw report apply` 의 `NEXT`:

| `NEXT` | 러너 행동 |
| --- | --- |
| `workspace` · `implement` · `checks` · `verify` | 그 단계로 간다. `RESUME_FROM` 이 있으면 같은 단계 역할을 인계 파일로 새로 띄운다. `ROLLBACK_INPUT_FILE` 이 있으면 되돌림이다 |
| `approval` · `security` | 감독 게이트를 기다린다. 완료 보고를 보내고 끝낸다 |
| `gate` | `KIND` · `QUESTION` 으로 카드와 함께 묻는다 |
| `triage` | 리뷰 지적 자동 판정 |
| `stop` | 러너 인계 파일을 쓰고(`BLOCKED` 일 때) `DISPATCH` 값으로 완료 보고 |
| `reask` | 같은 인스턴스에서 빠진 줄(`MISSING`)만 다시 받는다. 값을 지어 넣지 않는다 |
| `align` · `ship` · `review` · `done` | 머지 전 정렬(`--mode align`)에서만 나온다. [align.md](references/align.md#6-다시-할-것-next) 표대로 간다. `done` 이면 `DISPATCH=DONE rebase` 로 끝낸다 |

## 출력

| 출력 | 계약 | 받는 쪽 |
| --- | --- | --- |
| 완료 보고(`DONE …` · `BLOCKED` · `FAILED` · `DESIGN` · `HANDOFF`) | [dispatch/v1](../../contracts/dispatch/v1/README.md) | 감독 |
| 질문 줄 + 카드 | [decision/v1](../../contracts/decision/v1/README.md) · [gate/v1](../../contracts/gate/v1/README.md) | 감독 → 사람 |
| 역할 입력 | [role-input/v1](../../contracts/role-input/v1/README.md) | 역할 |
| 상태 | [state/v1](../../contracts/state/v1/README.md) | 러너 · 역할(읽기) · 감독 |
| 단계 기록 | [ledger/v1](../../contracts/ledger/v1/README.md) | 러너 · 감독 · L5 |
| 러너 인계 파일 | [handoff/v1](../../contracts/handoff/v1/README.md) | 다음 러너 |

## 감독 없이 돌릴 때

러너 모델과 effort 를 적용할 새 세션은 [계층별 세션 열기](../../docs/cli.md#계층별-세션-열기)의 `--layer runner` 로 시작한다.

절차는 같고 셋만 다르다.

- 질문 경로: `msg.ask` 대신 사람에게 질문 줄과 카드를 그대로 보이고 답을 기다린다.
- 끝 신호: 완료 보고 대신 사람에게 끝 보고를 한 번 보인다 → [finish.md](references/finish.md#감독-없이-돌릴-때의-끝).
- 소유 키: `run_key` 는 `manual` 이다. approval · security · merge 판정과 후속 지시는 사람이 같은 꼴로 준다.

## 하지 않는 것

러너의 금지는 [guard-policy/v1](../../contracts/guard-policy/v1/README.md) 과 [overview 2절 책임 경계](../../docs/overview.md#책임-경계)에 맞춘다.

- 감독 아래에서 사람에게 직접 묻지 않는다. 질문 뒤 폴링하지 않고 턴을 끝낸다.
- 답이 늦거나 무응답 알림이 와도 결정 · 리뷰 지적 · 입력 부족 · 설계 판정을 스스로 정하지 않고, 권장안으로 진행하지 않는다.
- 답을 기다리는 동안 인계하지 않는다.
- 코드를 고치지 않는다. 트래커 본문 · 기록을 쓰지 않는다(쓰기 래퍼를 쓰는 역할이 쓴다).
- 작업 공간 준비 밖에서 브랜치를 만들지 않는다. 역할에게 브랜치 전환을 시키지 않는다.
- 강제 push 를 하지 않는다(ship 의 lease 확인 push 만). 머지하지 않는다.
- 다른 작업 항목의 상태 파일 · 작업 공간을 건드리지 않는다.
- 명세 · profile 을 고치지 않는다. 명세와 다른 결정은 `[needs-spec-update]` 꼬리를 그대로 올린다.
- 머지 · 닫힘 처리 밖에서 환경을 반납(`commands.env_down`)하지 않는다. 공용 데이터 교체를 하지 않는다.
- 고객 데이터 원문 파일은 받은 경로만 연다. 상태 · ledger · 질문 · 인계 파일에 개인정보를 쓰지 않는다.
- 역할 정의 파일과 역할 규칙을 프롬프트에 다시 쓰지 않는다.

## 참조

- [references/start-resume.md](references/start-resume.md) — 사전 점검, 상태 만들기 · 소유, 재개 재판정, 설계 문서 단계, 작업 공간 준비
- [references/roles.md](references/roles.md) — 입력 줄, 인스턴스 이름, 띄우기 · 이어 보내기, 보고 처리 표
- [references/rollback.md](references/rollback.md) — 검사 게이트, 되돌림 표, 상한
- [references/review-triage.md](references/review-triage.md) — 리뷰 지적 자동 판정, 묻기, 반영, 후속 후보
- [references/verify.md](references/verify.md) — verify 띄우기, 재실행 범위, 생략
- [references/decisions.md](references/decisions.md) — 질문 묶기, 카드, 답 처리, sink, 구현 중 결정, DESIGN, 경로 전환
- [references/align.md](references/align.md) — 머지 전 정렬(rebase · 파생 다시 만들기 · patch-id)
- [references/followups.md](references/followups.md) — 감독 후속 메시지 9종
- [references/finish.md](references/finish.md) — 완료 보고, 실행 러너의 끝, 환경 내리기, 러너 인계
- CLI: [docs/cli.md](../../docs/cli.md) · 개요: [docs/overview.md](../../docs/overview.md)
