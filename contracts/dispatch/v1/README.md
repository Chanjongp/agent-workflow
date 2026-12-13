# dispatch/v1 — 감독과 러너가 주고받는 기동 명세 · 후속 메시지 · 완료 보고

- 상태: v1 · 생산자 → 소비자: L4 감독 → L3 실행 러너(기동 명세 · 후속 메시지), L3 실행 러너 → L4 감독(완료 보고)
- 검증기: `scripts/awf/contracts/dispatch.py`

## 목적

감독은 러너를 띄우고, 러너가 끝난 뒤에도 후속 작업(리뷰 코멘트 반영 · 보안 수정 · 정렬 · 머지 정리)을 메시지로 보낸다. 러너는 끝날 때 완료 보고를 보낸다.
이 메시지 꼴이 정해지지 않으면 감독은 완료 보고를 해석하다 게이트를 잘못 만들고, 러너는 후속 메시지를 판정 답으로 잘못 받는다.
이 계약은 세 메시지의 꼴과, 게이트 판정 · 완료 보고마다 상대가 할 행동을 정한다. 메시지를 나르는 연산(`start` · `send` · `worker_done` 등)은 backend/v1 이 정한다.

## 형식

파일 하나는 아래 세 꼴 중 하나다. 첫 줄(빈 줄 · 한 줄 주석 제외)로 꼴을 가른다.

| 첫 줄 | 꼴 | 방향 |
| --- | --- | --- |
| `ROUTE:` 로 시작 | 기동 명세 | 감독 → 러너 |
| 후속 종류 낱말(`decision` · `comments` · …)로 시작 | 후속 메시지 | 감독 → 러너 |
| `DONE` · `BLOCKED` · `FAILED` · `DESIGN` · `HANDOFF` 로 시작 | 완료 보고 | 러너 → 감독 |

### 1. 기동 명세

`KEY: value` 줄 묶음이다. 첫 줄은 `ROUTE:` 다. 키 하나는 한 줄이고 이어지는 줄을 받지 않는다.

```text
ROUTE: standard
KEY: new-order-export
ITEM: W-0012
TASK: task-0007
WORKSPACE: /work/sample/new-order-export/ws
BRANCH: feat/w-0012-order-export
WORK_DIR: /work/sample/new-order-export
APPROVED_PLAN: /work/sample/new-order-export/plan.md
MODELS: runner=standard implement=deep verify=standard
```

### 2. 후속 메시지

첫 줄은 `<종류> [값]` 이다. 둘째 줄부터는 사람 글(상세 설명)을 둘 수 있다.

```text
security-fix 내보내기 파일 이름에 주문 ID 대신 내부 키가 들어간다
내보내기 파일 이름은 화면에 보이는 주문 번호로 만든다.
```

### 3. 완료 보고

첫 줄은 상태어다. 다음 줄부터 `KEY=value` 줄이 오고, 그 뒤에 마지막 역할 보고 블록(stage-report/v1, `STATUS:` 줄부터)을 실을 수 있다.

```text
DONE rebase
HEAD=4be7d02
RANGE_DIFF=same
CONFLICTS=docs/api/schema.json
```

## 필드

### 기동 명세

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `ROUTE` | 필수 | `standard` · `direct` · `design` [`— <이유>`] | 첫 줄이다(앞쪽 빈 줄 · 한 줄 주석은 세지 않는다. 오케스트레이터 어댑터가 러너 지시를 한 줄 주석으로 붙일 수 있다). `ui-design` 은 v2 예약이라 거부한다 |
| `KEY` | 필수 | 상태 키: 작업 항목 ID 또는 `new-<slug>` | state/v1 의 `key`. 항목이 나중에 생겨도 바꾸지 않는다. direct 는 `new-<slug>` 만 |
| `TASK` | 필수 | 백엔드 작업 ID | inline 백엔드는 `task-NNNN`. Task ID 는 Task 를 만들어야 생기므로 감독은 이 줄 없이 쓴다. Task 를 만드는 연산이 ID 를 넣고 검증한다(inline: `aw task create --spec`) |
| `ITEM` | 선택 | 작업 항목 ID | direct 에는 쓰지 않는다 |
| `TITLE` | 선택 | 작업 제목 한 줄 | |
| `REQUEST_FILE` | 선택 | 요청 원문 파일 경로 | 요청 파일 첫 줄에는 감독이 고른 `ROUTE:` 줄이 있다 |
| `WORKSPACE` | 선택 | 작업 공간 경로 | 감독이 접수 때 만들었으면 넣는다. 없으면 러너의 작업 공간 준비 단계가 만든다 |
| `BRANCH` | 선택 | 브랜치 이름 | |
| `WORK_DIR` | 선택 | 작업 폴더 경로 | 없으면 러너가 profile `paths.work_dir` 로 정한다 |
| `DESIGN_DOC` | 선택 | `<경로> [(step S<n>)]` | 명세에서 시작한 작업 항목이면 넣는다 |
| `DESIGN_JUDGMENT` | 선택 | `yes` | analyze 에 설계 판정을 시킨다 |
| `DESIGN_BASIS` | design 필수 | `<근거> → <다음 명령>` | `DESIGN` 완료 보고의 `REASON` 그대로. L1 설계 세션이 받는다 |
| `APPROVED_PLAN` | 선택 | 계획 파일 경로 또는 계획 기록 위치 | standard 에만 쓴다. 있으면 러너는 analyze 를 건너뛰고 실행을 시작한다 |
| `ANALYSIS` | 선택 | 분석 문서 경로 | direct 에만 쓴다. direct 러너를 다시 띄울 때 analyze 가 이미 쓴 분석 문서를 넘긴다. 없으면 러너는 `<work_dir>/analysis.md` 를 쓴다 |
| `ANSWERS` | 선택 | decision/v1 답 꼴 `D-1: 2 / Q-1: 1` | 앞 러너가 받지 못한 판정. 러너는 다시 묻지 않는다 |
| `FOLLOWUP` | 선택 | 후속 메시지 첫 줄 `<종류> [값]` | 앞 러너가 처리하지 못한 후속 작업. 러너는 재개 위치를 정한 뒤 이 후속을 처리한다 |
| `RESUME_FROM` | 선택 | 러너 인계 파일 경로 | handoff/v1 이어받기 규칙 |
| `EXEMPT` | 선택 | `yes` · `no` | 판단 슬롯 예외 표지(간단한 작업 · 배치 작업). 러너는 쓰지 않고 감독이 슬롯을 셀 때 쓴다 |
| `MODELS` | 선택 | `<역할>=<등급>` 을 공백으로 잇는다 | 역할: `runner` · `analyze` · `implement` · `ship` · `review` · `verify`. 등급은 profile `models` 키 |

- `ITEM` · `REQUEST_FILE` · `RESUME_FROM` 중 하나는 꼭 있어야 한다. 러너가 시작할 원천이 없으면 거부한다.
- `ROUTE: design` 은 러너가 아니라 L1 설계 세션을 띄우는 명세다. `DESIGN_BASIS` · `REQUEST_FILE` · `WORK_DIR` · `WORKSPACE` 를 넣는다.

러너가 시작 단계를 고르는 규칙:

1. `RESUME_FROM` 이 있으면 인계 파일의 `first_action` 부터 한다.
2. 그 밖이면 상태 파일로 재개 위치를 다시 판정한다(작업 항목 → 작업 공간 · 브랜치 → 전달물 → 검증한 HEAD → 커밋하지 않은 변경).
3. 상태가 비었으면: standard 에 `APPROVED_PLAN` 이 있으면 작업 공간 준비부터, 없으면 analyze 부터 한다. direct 는 analyze(`MODE: direct`)부터 verify 까지 한 러너가 잇는다.

### 후속 메시지 종류

| 종류 | 값 | 러너가 하는 일 | 러너의 완료 보고 |
| --- | --- | --- | --- |
| `decision` | 필수: decision/v1 답 `D-1: 2 / R-3: 1` | 답을 질문한 역할 인스턴스(가장 최근 이름)에 넘기고 이어 간다 | 단계가 끝날 때의 보고 |
| `comments` | 필수: 리뷰 코멘트 위치 | 코멘트를 읽어 `R-n` 으로 분류해 묻는다(모두 게이트). 반영할 것은 새 implement(`ROLLBACK_INPUT: comments`) → 검사 게이트 → ship 재리뷰(`<k>c<j>`) | `DONE comments` + `HEAD=` |
| `security-fix` | 필수: 수정 내용 | 새 implement(`ROLLBACK_INPUT: security-fix`) → 검사 게이트 → ship 추가 커밋 · push(재리뷰 `<k>s<j>`) → 화면이 바뀌었으면 verify 다음 run | `DONE fix` + `HEAD=` |
| `env-resolved` | 선택: 사람이 한 일 | 인계 파일의 `remaining`(막힌 단계 · 역할)부터 다시 하고 끝까지 간다. 막힌 곳이 머지 전 정렬이면 그 절차를 이어 간다 | `DONE`(정렬이면 `DONE rebase`) |
| `checks-skipped` | 필수: 건너뛰는 이유 | 막힌 검증(검사 게이트 또는 verify)을 건너뛴다. ledger 에 `checks skipped — <이유>` 또는 `verify n/a — <이유>` 를 적고 다음 단계로 간다 | `DONE`(`VERIFIED=skipped — <이유>`) |
| `align` | 없음 | 머지 전 정렬(overview 10절): `pre_rebase_sha` 기록 → rebase → 파생 경로 다시 만들기 → push → patch-id 비교 | `DONE rebase` + `HEAD=` · `RANGE_DIFF=` · `CONFLICTS=` |
| `merged` | 선택 | 실행 환경을 내리고 작업 공간을 비운 뒤 상태를 닫는다 | `DONE merged` + `WORKTREE_CLEAN=` |
| `closed` | 선택: 닫는 이유 | 전달물이 닫혔거나 사람이 중단했다. `merged` 와 같이 정리한다 | `DONE closed` + `WORKTREE_CLEAN=` |
| `plan-revision` | 필수: 수정 내용 | analyze 인스턴스에 계획 수정을 넘긴다(인스턴스가 없으면 `PLAN_REVISION` 으로 새로 띄운다) | `DONE plan` |

### 완료 보고 첫 줄

| 첫 줄 | 뜻 | backend `worker_done` 결과 |
| --- | --- | --- |
| `DONE` | 맡은 단계를 끝냈다(analyze 러너는 계획까지, 실행 러너는 verify 까지 또는 생략 확정까지) | 성공 |
| `DONE plan` · `comments` · `fix` · `rebase` · `merged` · `closed` | 후속 메시지를 끝냈다 | 성공 |
| `DESIGN` | analyze 의 `DESIGN` 질문에 설계 먼저로 답을 받아 멈췄다. 작업 항목은 게시하지 않았다 | 성공 |
| `HANDOFF <경로>` | 러너 자신이 컨텍스트 기준에 이르러 인계했다 | 성공 |
| `BLOCKED <종류> — <설명>` | 사람이 풀어야 이어 갈 수 있다. 종류는 아래 표 | 실패 |
| `FAILED <이유>` | 되돌릴 수 없거나 사람이 중단을 골랐다 | 실패 |

`BLOCKED` 종류:

| 종류 | 언제 | 감독 행동 |
| --- | --- | --- |
| `environment` | 환경 · 권한 · 도구 문제(검증 도구 없음, 작업 공간이 상태와 다름 등) | `environment` 게이트(fix-myself / skip / abort) |
| `align-conflict` | 머지 전 정렬의 코드 충돌을 사람이 직접 풀기로 했다 | `environment` 게이트(gate/v1 `context: align-conflict`). 고정 선택지에 `skip` 이 없다 |
| `route-switch` | direct 경로가 위험 영역에 닿아 standard 로 바꾸기로 했다 | 같은 작업 공간 · 요청으로 `ROUTE: standard` 러너를 띄운다 |

### 완료 보고 뒤 줄 (`KEY=value`)

| 키 | 값 | 꼭 있어야 하는 때 |
| --- | --- | --- |
| `HEAD` | 커밋 해시(16진수 7~40자) | `DONE rebase` · `DONE comments` · `DONE fix`, ship · verify 까지 끝난 `DONE` |
| `CHANGE` | 전달물 ID | ship · verify 까지 끝난 `DONE` |
| `VERIFIED` | verify 가 끝난 HEAD 또는 `skipped — <이유>` | ship · verify 까지 끝난 `DONE`. `skipped` 면 감독은 자동 머지하지 않는다 |
| `RANGE_DIFF` | `same` · `changed` | `DONE rebase` |
| `CONFLICTS` | 기준 쪽을 받은 파일 목록(`, ` 로 잇는다) 또는 `none` | `DONE rebase` |
| `WORKTREE_CLEAN` | `yes` 또는 `no [— <남은 변경 줄 수>]` | `DONE merged` · `DONE closed` |
| `DETACHED` | 작업 공간을 기준 커밋으로 옮긴 해시 또는 `no — <이유>` | 선택. VCS 가 지원할 때 |
| `CHANGE_REVIEW` | `<기록 ID> major=<0 이상 정수>` 또는 `n/a — <이유>` | 실행 DONE(ship · verify) 선택. 생략과 누락은 Major 0건을 뜻하지 않는다 |
| `FOLLOWUPS` | `<개수> [— <기록 위치>]` | 선택. 후속 후보로 넘긴 리뷰 지적이 있을 때 |
| `LEDGER` | ledger 파일 경로 | 선택 |
| `REASON` | 한 줄 | `DESIGN` 에서 필수(`<근거> → <다음 명령>`) |
| `CONTEXT_PCT` | 숫자 또는 `unknown` | 선택. `HANDOFF` 에 쓴다 |

- 평범한 `DONE` 과 `DONE plan` 은 마지막 역할 보고 블록을 싣는다. 감독은 이 블록으로 approval · security 게이트 카드를 만든다(예: analyze 의 점검표 `CHECKS` 줄을 approval 카드로 옮긴다).
- 실은 블록이 `STAGE: ship` 또는 `verify` 인 `DONE` 은 `HEAD` · `CHANGE` · `VERIFIED` 가 있어야 한다.
- 모르는 키는 거부한다. 키를 더하려면 이 표를 먼저 고친다.

## 게이트 판정 → 감독이 보내는 것

| 게이트(gate/v1) · 판정 | 감독이 보내는 것 |
| --- | --- |
| `decision` · `input` · `review` · `design` · `verify-skip` · `rollback-limit` · `align-conflict` · `handoff-limit` 판정 | 같은 `qid` 의 게이트가 모두 풀린 뒤 후속 `decision <답>` 한 번 |
| `approval` · approve | 기동 명세(`ROUTE: standard`, `APPROVED_PLAN`). 판단 슬롯과 관계없이 띄운다 |
| `approval` · revise-plan | 후속 `plan-revision <내용>`(analyze 러너에게) |
| `approval` · hold | 보내지 않는다 |
| `environment` · fix-myself | 사람이 고쳤다고 하면 후속 `env-resolved` |
| `environment` · skip | 후속 `checks-skipped <이유>` |
| `environment` · abort | 후속 `closed <이유>` |
| `stall` · relaunch | 기동 명세(`RESUME_FROM` = 러너 인계 파일, 받지 못한 판정은 `ANSWERS`, 남은 후속은 `FOLLOWUP`) |
| `stall` · inspect · abort | 보내지 않는다 · 후속 `closed <이유>` |
| `security` · ok | 전달물이 충돌 · 뒤처짐이면 후속 `align`, 아니면 `merge` 게이트를 만든다 |
| `security` · needs-fix | 후속 `security-fix <내용>` |
| `security` · escalate | 보내지 않는다(사람이 상위 검토로 넘긴다) |
| `merge` · merged | 트래커에서 머지됨을 확인한 뒤 후속 `merged` |
| `merge` · hold | 보내지 않는다 |
| `merge` · apply-review | 후속 `comments <위치>` |
| `merge` · align | 후속 `align` |

## 완료 보고 → 감독 행동

| 완료 보고 | 감독 행동 |
| --- | --- |
| `DONE`(analyze 러너의 첫 완료) · `DONE plan`(계획 수정 뒤 완료) | `approval` 게이트를 만든다(계획 수정이면 다시 만든다) |
| `DONE`(실행 러너) · `DONE comments` · `DONE fix` | `security` 게이트를 만든다 |
| `DONE rebase` | `RANGE_DIFF=same` 이면 `merge` 게이트, `changed` 이면 `security` 게이트부터 다시 |
| `DONE merged` · `DONE closed` | 작업을 닫고 정렬 대기열에서 뺀다. `WORKTREE_CLEAN=no` 면 사람에게 알린다 |
| `DESIGN` | `ROUTE: design` 기동 명세로 L1 설계 세션을 띄운다(`DESIGN_BASIS` = `REASON`) |
| `HANDOFF <경로>` | 같은 단계 러너를 `RESUME_FROM` 으로 새로 띄운다(연쇄 인계 가드는 handoff/v1) |
| `BLOCKED <종류>` | 위 `BLOCKED` 종류 표 |
| `FAILED <이유>` | 작업을 실패로 두고 사람에게 알린다 |

## 규칙

1. 감독은 답을 기다리는 러너에 판정(`decision`) 말고는 메시지를 보내지 않는다. 러너가 다른 글을 판정 답으로 넘길 수 있기 때문이다.
2. 러너는 질문을 보낸 뒤 턴을 끝낸다. 답이 늦게 와도 결정 · 리뷰 지적 · 설계 판정을 스스로 정하지 않고, 권장안으로 진행하지도 않는다.
3. 러너는 완료 보고를 턴의 마지막 행동으로 보낸다. 본문은 파일로 넘긴다.
4. 러너는 사람에게 직접 묻지 않는다. 모든 질문은 감독을 거친다.
5. 실행 러너는 `DONE` 뒤에도 상태를 닫지 않는다. 후속 메시지가 같은 상태를 쓰기 때문이다. 상태는 `merged` · `closed` 처리에서 닫는다.
6. 기동 명세에 `ANSWERS` 가 있으면 러너는 그 판정을 받은 것으로 보고 같은 질문을 다시 묻지 않는다.
7. 메시지에 개인정보(사람 이름 · 연락처 · 식별번호 · 계좌)를 쓰지 않는다. 검증기는 이메일 · 휴대폰 번호 · 식별번호 꼴을 거부한다.

## 버전

- v1 에서 기동 명세의 선택 키, 후속 종류, `DONE` 하위 종류, 완료 보고 키를 더하는 것은 호환된다. 소비자는 모르는 기동 명세 키를 무시한다.
- 필수 키, 첫 줄로 꼴을 가르는 규칙, 상태어의 뜻을 바꾸면 v2 다.

## 예시

- 정상: `examples/valid/`
  - `launch-standard-analyze.md` — standard 첫 기동. 러너는 analyze 부터 한다.
  - `launch-standard-execute.md` — 구현 승인 뒤 실행 러너 기동(승인된 계획 · 설계 단계 · 예외 표지 · 모델).
  - `launch-relaunch-answers.md` — 멈춘 direct 러너를 인계 파일 · 분석 문서 경로 · 받지 못한 판정 · 남은 후속과 함께 다시 띄운다.
  - `followup-decision.md` — 판정 답 후속.
  - `followup-security-fix.md` — 보안 수정 후속(뒤 줄 사람 글).
  - `report-done-execute.md` — verify 까지 끝난 완료 보고와 마지막 역할 보고 블록.
  - `report-done-rebase.md` — 정렬 완료 보고.
  - `report-blocked-env.md` — 환경 문제 완료 보고.
  - `report-design.md` — 설계 먼저로 멈춘 완료 보고.
- 위반: `examples/invalid/`
  - `unknown-first-line.md` — 첫 줄로 꼴을 알 수 없다.
  - `launch-missing-task.md` — 기동 명세에 `TASK` 가 없다.
  - `direct-with-item.md` — direct 인데 `KEY` 가 `new-<slug>` 가 아니고 `ITEM` · `APPROVED_PLAN` 이 있다.
  - `analysis-on-standard.md` — standard 기동 명세에 direct 전용 `ANALYSIS` 가 있다.
  - `followup-no-value.md` — `security-fix` 에 내용이 없다.
  - `followup-bad-decision.md` — `decision` 답 꼴이 틀렸다.
  - `rebase-missing-keys.md` — `DONE rebase` 에 `RANGE_DIFF` · `CONFLICTS` 가 없다.
  - `blocked-unknown-kind.md` — `BLOCKED` 종류가 정해진 셋 밖이다.
  - `design-without-reason.md` — `DESIGN` 에 `REASON` 이 없다.
  - `done-without-block.md` — `DONE` 이 마지막 역할 보고 블록을 싣지 않았다.
