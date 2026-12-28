# state/v1 — 작업 항목 하나의 실행 상태

- 상태: v1 · 생산자: L3 러너(쓰기) · 소비자: L3 러너, L3a 단계 역할(읽기), L4 감독(읽기), 쓰기 가드
- 검증기: `scripts/awf/contracts/state.py` (`schema.json` + 필드 사이 규칙)

## 목적

러너는 단계를 이어 가며 어디까지 했는지, 몇 번 되돌렸는지, 누가 이 항목을 쥐고 있는지를 기억해야 한다. 이 계약이 없으면 인계 · 재개 · 다른 런타임에서 새로 뜬 세션이 상태를 찾지 못하고, 되돌림 회차가 초기화되어 상한이 동작하지 않는다. 두 세션이 같은 항목을 동시에 돌리는 일도 막지 못한다.

## 형식

- 파일: `<state_dir>/items/<key>.json`. JSON 객체 하나.
- `key` 는 작업 항목 ID 다. 작업 항목 없이 시작하는 경로는 `new-<slug>` 를 쓴다. 나중에 항목이 생겨도 키를 바꾸지 않고 `item_id` 에 적는다([ADR 0008](../../../docs/adr/0008-state-keyed-by-work-item.md)).
- 런타임 세션 ID 는 키가 아니다. `sessions` 에 기록으로만 남긴다.

```json
{
  "version": 1,
  "key": "W-0004",
  "route": "standard",
  "stage": "implement",
  "status": "active",
  "created_at": "2026-12-09T09:40:00+09:00",
  "updated_at": "2026-12-09T11:05:12+09:00",
  "rollbacks": {"checks": 1, "review": 0, "verify": 0, "decision": 0},
  "owner": {"run_key": "task-0007", "since": "2026-12-09T10:02:00+09:00"},
  "workspace": "/work/sample/_worktrees/w-0004",
  "branch": "task/w-0004-login-copy",
  "work_dir": "/work/sample/w-0004-login-copy"
}
```

## 필드

시각은 모두 시간대가 붙은 ISO 8601 꼴(`2026-12-09T10:02:00+09:00`, `…Z`)이다. SHA 는 소문자 16진수 7~40자다.

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `version` | 필수 | `1` | |
| `key` | 필수 | 작업 항목 ID 또는 `new-<slug>` | 파일 이름으로 쓰므로 `[A-Za-z0-9._-]` 만 쓴다. 128자 이하 |
| `route` | 필수 | `standard` · `direct` · `design` | 감독이 고른 경로. `ui-design` 은 v2 예약이라 쓰지 않는다 |
| `stage` | 필수 | 아래 단계 표의 값 | 지금 진행 중이거나 기다리는 단계 |
| `status` | 필수 | 아래 상태 표의 값 | |
| `created_at` | 필수 | 시각 | 상태를 처음 만든 시각 |
| `updated_at` | 필수 | 시각 | 마지막으로 쓴 시각. `created_at` 보다 이르면 안 된다 |
| `rollbacks` | 필수 | 객체 `checks` · `review` · `verify` · `decision` | 네 키 모두 0 이상 정수. 아래 되돌림 표 |
| `finished_at` | 조건 | 시각 또는 null | `status` 가 `done` · `closed` 면 필수. `active` · `waiting` 이면 쓰지 않는다 |
| `owner` | 조건 | `{run_key, since}` 또는 null | 소유 잠금. `status` 가 `active` 면 필수, `done` · `closed` 면 null |
| `item_id` | 선택 | 작업 항목 ID 또는 null | `key` 가 `new-` 로 시작하지 않으면 `key` 와 같아야 한다 |
| `item_title` | 선택 | 문자열 | 작업 항목 제목 |
| `request_file` | 선택 | 경로 | 요청 원문 파일 |
| `spec_ref` · `step` | 선택 | `SPEC-NNNN` · `S<n>` | 이 항목이 맡은 명세와 단계 |
| `workspace` · `branch` | 선택 | 경로 · 브랜치 이름 | 작업 공간 준비가 채운다 |
| `work_dir` | 선택 | 경로 | 작업 항목별 산출물 폴더 |
| `change_ref` | 선택 | 전달물 ID 또는 null | ship 이 전달물을 만든 뒤 채운다. 비어 있으면 쓰기 래퍼가 전달물 쓰기를 거부한다 |
| `link_relation` | 선택 | `closes` · `refs` | 전달물이 작업 항목을 닫는지, 참조만 하는지 |
| `record_ids` | 선택 | `{item: [...], change: [...]}` | 이 항목의 실행이 트래커에 단 기록 ID. 쓰기 가드는 여기에 있는 기록만 고치게 한다 |
| `plan_ref` | 선택 | 위치 | 트래커에 게시한 계획 기록 |
| `review_round` | 선택 | 1 이상 정수 | 마지막 ship 리뷰 회차. 본 흐름에서는 `rollbacks.review + 1` 이다 |
| `followups` | 선택 | 문자열 목록 | 후속 후보로 돌린 `R-n` 의 질문 칸 |
| `followups_count` | 선택 | `{comment, security, regenerate, rebase}` 정수 | 되돌림으로 세지 않는 재실행 회차(리뷰 코멘트 · 보안 수정 · 파생 재생성 · 머지 전 정렬). handoff/v1 후속 회차의 `j` 다. `aw state incr` 가 없는 키를 0 에서 만든다 |
| `reasks` | 선택 | `{analyze, implement, ship, verify, triage}` 정수 | 역할 보고를 다시 받은 횟수. 러너가 보고 꼴 · 산출물 키 · 인계 파일 오류로 `NEXT=reask` 를 낼 때 그 역할 단계의 값을 1 올린다. `triage` 는 분류 머리가 없는 리뷰 지적을 다시 받은 횟수다. 되돌림으로 세지 않고 상한이 없다. 측정(`aw metrics`)에만 쓴다 |
| `verify_run` | 선택 | 0 이상 정수 | verify 실행 번호 |
| `verify_last_sha` | 선택 | SHA 또는 null | 마지막 verify 실행 직전의 기대 HEAD. 재실행 범위의 기준점 |
| `verified_sha` | 선택 | SHA 또는 null | verify 가 끝난 HEAD. verify 를 생략했으면 비운다 |
| `pre_rebase_sha` | 선택 | SHA 또는 null | 머지 전 정렬에서 rebase 직전 HEAD |
| `ui_change` | 선택 | `true` · `false` | implement 보고 `ui_change` 를 옮긴다. 한 번이라도 yes 면 true 를 유지한다(정렬 중 implement 는 바꾸지 않는다). 정렬 뒤 verify 를 다시 할지 정할 때 쓴다 |
| `roles` | 선택 | 단계 → 인스턴스 이름 | 키는 `analyze` · `implement` · `ship` · `verify`. 같은 인스턴스에 이어 보낼 때 쓴다 |
| `handoffs` | 선택 | 경로 목록 | 이 항목에서 쓴 인계 파일. 카드의 `handoff <n>` 은 이 목록의 길이다 |
| `sessions` | 선택 | `{id, runtime, scope, started_at}` 목록 | 런타임 세션 기록. `id` 만 필수. `scope` 는 `runner` 또는 `role:<stage>` |
| `ledger` | 선택 | 경로 | `ledger/v1` 단계 기록 파일 |

### 단계 (`stage`)

| 값 | 뜻 | 하는 쪽 |
| --- | --- | --- |
| `intake` | 요청을 받고 경로를 고르는 중 | L4 |
| `analyze` | 작업 항목 · 결정 · 계획 | analyze 역할 |
| `approval` | 계획 승인을 기다린다 | 사람(approval 게이트) |
| `workspace` | 작업 공간 · 브랜치 준비 | 러너 |
| `implement` | 코드 수정 | implement 역할 |
| `checks` | 검사 게이트 판정 | 러너 |
| `ship` | 리뷰 · 커밋 · 전달물 | ship 역할 |
| `verify` | 수용 기준 검증 | verify 역할 |
| `security` | 보안 확인을 기다린다 | 사람(security 게이트) |
| `align` | 머지 전 정렬 | 러너 · ship |
| `merge` | 머지를 기다린다 | 사람(merge 게이트) |
| `done` | 끝 | — |

### 상태 (`status`)

| 값 | 뜻 |
| --- | --- |
| `active` | 러너가 이 항목을 돌리고 있다. `owner` 필수 |
| `waiting` | 게이트 판정이나 대기열을 기다린다. 러너는 `owner` 를 남길 수 있다 |
| `blocked` | 환경 · 권한 문제로 멈췄다. 사람이 풀면 이어 간다 |
| `failed` | 되돌림 상한에서 멈췄다. 사람이 판정하면 이어 갈 수 있다 |
| `done` | 끝났다. `stage` 도 `done` 이고 `finished_at` 필수 |
| `closed` | 사람이 중단했거나 전달물이 머지 없이 닫혔다. `finished_at` 필수 |

### 되돌림 (`rollbacks`)

러너만 센다. 감독은 회차를 세지 않는다.

| 키 | 올리는 신호 | 되돌아가는 곳 |
| --- | --- | --- |
| `checks` | 검사 게이트 실패(줄 없음 · 오류) | implement → 검사 게이트 |
| `review` | 리뷰 지적 반영(자동 판정 또는 사람 판정) | implement → 같은 ship |
| `verify` | verify `failed`(제품 결함) | implement → 검사 게이트 → ship(추가 커밋) → verify 다음 run |
| `decision` | implement · verify 중 정책 미결정 | analyze 에 `D-n` 추가 → 결정 → implement |

- 러너는 회차를 올린 결과가 `limits.rollback_max + 1` 이면 되돌리지 않고 멈춘 뒤 `rollback-limit` 게이트(`Q-1`)를 올린다.
- `review` 는 상한 질문 대신 `limits.review_followup_round` 로 거른다. 그 회차부터 Minor · Nit 지적은 후속 후보가 되고 Major 만 게이트로 간다(overview 9절).
- 환경 문제는 되돌리지 않는다. `status` 를 `blocked` 로 둔다.

## 규칙

### 쓰기

1. 러너만 상태 파일을 쓴다. 역할(L3a)은 읽기만 한다. 쓰기 가드는 역할의 상태 쓰기를 막는다(`guard-policy/v1` 의 `state.write`).
2. 러너는 원자적으로 쓴다. 같은 폴더의 임시 파일에 전체를 쓴 뒤 이름 교체로 바꾼다. 쓸 때마다 `updated_at` 을 고친다.
3. 러너는 쓰기 전에 파일을 다시 읽어 `owner.run_key` 가 자기 것인지 확인한다. 다르면 쓰지 않고 멈춘다.
4. 상태에 개인정보를 쓰지 않는다. 사람은 ID 로만 가리킨다. 검증기는 `verify_last_sha` · `verified_sha` · `pre_rebase_sha`의 소문자 16진수 40자리 전체를 커밋 ID로 읽는다. 제목이나 다른 글에 같은 문자열을 쓰면 연락처 검사를 그대로 적용한다.

### 소유 잠금 (`owner`)

1. `run_key` 는 러너 실행의 식별자다(백엔드 작업 ID 등). 런타임 세션 ID 가 아니다. 같은 작업을 인계로 새 세션이 이어 가면 `run_key` 는 그대로다.
2. 러너는 시작할 때 소유를 잡는다.
   - `owner` 가 없거나 null 이면 자기 `run_key` 와 현재 시각을 쓴다.
   - `owner.run_key` 가 자기 것이면 그대로 쓴다.
   - 다른 실행이 쥐고 있으면 시작하지 않는다. 명시적 강제 인수(force)일 때만 덮어쓴다. 감독이 stall 게이트에서 `relaunch` 판정으로 다시 띄운 러너가 강제 인수를 쓴다.
3. 러너는 `status` 를 `done` · `closed` 로 바꿀 때 `owner` 를 null 로 푼다.
4. 한 저장소에서 오케스트레이터 하나만 돌리는 잠금(`limits.one_orchestrator_per_repo`)은 이 잠금과 다르다. 그 잠금은 감독 단위이고, `owner` 는 작업 항목 단위다.

### 재개 재판정 순서

러너가 기존 상태로 다시 뜨면(인계 · 재시도 · 다른 런타임), 상태 파일의 `stage` 를 그대로 믿지 않고 아래 순서로 실제 상태를 확인해 이어 갈 단계를 정한다. 처음 맞는 줄에서 멈춘다.

1. 소유: 다른 실행이 `owner` 를 쥐고 있으면 강제 인수가 아닌 한 멈춘다.
2. 작업 항목: 항목이 닫혔으면 `status` 를 `closed` 로 끝낸다. 비어 있는 결정 칸이 있으면 결정 묻기부터 한다.
3. 작업 공간 · 브랜치: 없으면 `workspace` 단계부터 한다.
4. 전달물: `change_ref` 가 비어 있으면 `ledger` 의 마지막 줄로 implement · checks · ship 중 이을 곳을 정한다. 있으면 트래커의 전달물 상태와 대조한다. 머지됐으면 `done`, 닫혔으면 `closed` 다.
5. 검증: `verified_sha` 가 전달물 head 와 같으면 verify 를 다시 하지 않는다. 다르면 verify 다음 run 을 한다.
6. 미커밋 변경: 작업 공간에 커밋하지 않은 변경이 있으면 ship 앞으로 돌아간다.

상태 파일과 실제 상태(트래커 · 작업 공간)가 다르면 러너는 실제 상태를 믿고, 다른 점을 ledger 와 보고에 남긴다.

### 소비자

- 검증기는 꼴과 필드 사이 규칙을 본다. 위반 파일을 만나면 러너는 그 파일을 고치지 않고 멈춘 뒤 사람에게 알린다.
- 소비자는 모르는 선택 필드를 무시한다(검증기는 v1 에 없는 키를 거부한다).

## 버전

- v1 에서 선택 필드를 더하는 것은 호환된다. 필수 필드 · 단계 값 · 되돌림 키의 뜻을 바꾸면 v2 다.

## 예시

- 정상: `examples/valid/`
  - `standard-implement-active.json` — standard 경로, implement 중, 검사 게이트 되돌림 1회, 다시 받기 1회, 소유 잡음
  - `direct-new-slug-waiting.json` — `new-<slug>` 키, 나중에 생긴 `item_id`, ship 리뷰 2회차에서 게이트 대기
  - `done-released.json` — design 경로에서 온 항목이 끝나 소유를 풀었다
- 위반: `examples/invalid/` (파일 이름이 거부 이유)
  - `missing-rollbacks.json` — 필수 키 `rollbacks` 가 없다
  - `rollbacks-unknown-key.json` — 되돌림 키 `e2e` 는 v1 에 없다
  - `reasks-unknown-key.json` — 다시 받기 키 `checks` 는 v1 에 없다(역할 단계와 `triage` 만 쓴다)
  - `bad-stage.json` — 단계 값 `decisions` 는 v1 에 없다
  - `active-without-owner.json` — `active` 인데 소유가 없다
  - `done-keeps-owner.json` — 끝났는데 소유를 풀지 않았다
  - `item-id-mismatch.json` — 작업 항목 키와 `item_id` 가 다르다
