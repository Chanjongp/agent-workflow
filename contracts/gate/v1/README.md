# gate/v1 — 사람이 판정할 질문 하나(레코드와 카드)

- 상태: v1 · 생산자: L4 감독(레코드), L3 러너(카드), 워커 없는 게이트는 L4 감독(카드) · 소비자: 사람(게이트 인박스), L4 감독, 오케스트레이터 어댑터
- 검증기: `scripts/awf/contracts/gate.py` — `validate(text)` 는 `{` 로 시작하면 레코드, 아니면 카드로 검사한다. 카드만 볼 때는 `validate_card(text)` 를 부른다.

## 목적

게이트는 사람이 판정해야 하는 질문 하나다. 이 계약이 없으면 감독마다 게이트를 다른 꼴로 만들고, 인박스가 순위를 매기지 못하고, 같은 질문이 두 번 올라온다. 카드가 없으면 사람은 작업 항목 · 전달물 · ledger 를 직접 열어야 판정할 수 있다.

## 형식

게이트는 레코드와 카드 두 부분으로 이루어진다.

1. 레코드: JSON 객체 하나. 감독이 만들고 오케스트레이터 어댑터(`backend/v1`)가 저장한다. 저장 위치는 어댑터가 정한다. inline 어댑터는 `state_dir` 아래 파일에 둔다.
2. 카드: 텍스트 몇 줄. 러너가 질문마다 쓰고 감독이 레코드의 `card` 칸에 고치지 않고 넣는다. 워커가 없는 게이트(environment · stall · approval · continuation · security · merge)는 감독이 카드를 쓴다.

레코드:

```json
{
  "id": "gate-0007",
  "kind": "decision",
  "source": "worker",
  "item": "W-0004",
  "stage": "analyze",
  "qid": "ask-0003",
  "question_id": "D-1",
  "question": "decision W-0004 D-1 잠긴 계정에도 같은 안내를 보일까 — 권장 2 — 잠김은 사용자가 할 행동이 다르다",
  "options": ["같은 안내", "잠김 안내 따로"],
  "recommend": 2,
  "outcomes": ["문구 1개", "문구 2개, 상태 조회 필요"],
  "card": "STAGE: analyze W-0004\nCARD done | …\nCARD why_ask | …\nCARD evidence | …\nCARD rollbacks | 0 · handoff 0",
  "due": "2026-12-11",
  "created_at": "2026-12-09T10:20:00+09:00",
  "status": "pending"
}
```

카드:

```text
STAGE: ship W-0012 할 일 목록이 비었을 때 안내
CARD done | 리뷰 2회차를 받았다. 지적 5개 중 3개는 자동 처리했다
CARD why_ask | 안이 둘이라 고를 근거가 작업 항목에 없다
CARD evidence | C-0004 · /work/sample/new-todo-empty-state/ledger.md
CARD rollbacks | review=1 · handoff 1
CARD auto_handled | R-1 applied, R-2 ignored, R-5 followup
R-3 | [design/Major] src/todo/list.py:88 — … | 1) 반영 / 2) 무시 | 2 | … | 1 → … / 2 → …
```

## 필드

### 레코드

시각은 시간대가 붙은 ISO 8601 꼴이다.

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `id` | 필수 | 게이트 ID | 어댑터가 정한다. inline 은 `gate-NNNN` |
| `kind` | 필수 | 게이트 종류 | 아래 게이트 종류 표. `ui-pick` · `ui-capture` 는 v2 예약이라 v1 검증기가 거부한다 |
| `source` | 필수 | `worker` · `supervisor` | kind 가 정한다. 다르면 위반이다 |
| `item` | 필수 | 작업 항목 키 | `state/v1` 의 `key` 와 같은 값 |
| `stage` | 필수 | `state/v1` 의 단계 값 | 질문이 나온 단계. approval · security · merge 게이트는 kind 와 같은 값이다 |
| `qid` | worker 필수 | 질문 묶음 ID | 역할 보고 하나(같은 질문 메시지)에서 나온 게이트는 같은 `qid` 를 쓴다. inline 은 `ask-NNNN` |
| `question_id` | worker 필수 | `D-n` · `Q-n` · `R-n` · `DESIGN` | `decision/v1` 의 ID. kind 와 맞아야 한다(아래 표) |
| `task` | 선택 | 백엔드 작업 ID | 게이트가 걸린 작업. `qid` 가 없는 게이트의 묶음 키로 쓴다 |
| `question` | 필수 | 질문문 | 아래 질문문 꼴. 첫 낱말들이 기계 머리다 |
| `options` | 필수 | 문자열 2~4개 | 순서가 번호다(첫째가 1). 고정 선택지 종류는 표와 똑같아야 한다. 워커 질문은 워커가 준 선택지를 그대로 쓴다 |
| `recommend` | worker 필수 | 1~선택지 수 | 권장 번호 |
| `outcomes` | 선택 | 문자열 목록 | 선택지별 결과. 선택지마다 하나 |
| `card` | continuation 필수 · 나머지 선택 | 카드 텍스트 또는 null | 없으면 인박스는 `card: missing` 으로 보이고 질문만으로 판정한다 |
| `due` | 선택 | `YYYY-MM-DD` 또는 null | 작업 항목의 기한을 이어 붙인다 |
| `round` | 선택 | 1 이상 정수 | 같은 항목의 approval · security 게이트를 다시 만든 회차 |
| `review_round` | 선택 | 1 이상 정수 | review 게이트에만 쓴다. 지적이 나온 리뷰 회차. 카드의 `CARD review` 줄에서 옮긴다([ADR 0035](../../../docs/adr/0035-review-gate-round-and-origin.md)) |
| `origin` | 선택 | `review` · `change-comment` | review 게이트에만 쓴다. 지적의 출처: ship 리뷰를 자동 판정하고 남은 지적(`review`), 전달물에 단 코멘트(`change-comment`). 카드의 `CARD review` 줄에서 옮긴다 |
| `context` | 선택 | `intake` · `stage` · `align-conflict` | environment 게이트에만 쓴다. 게이트가 생긴 자리다: 접수 때 작업 공간 준비 실패(`intake`), 단계 안의 환경 문제(`stage`, 없으면 이 값), 머지 전 정렬 충돌을 사람이 풀기로 함(`align-conflict`). 고정 선택지가 이 값으로 정해진다(아래) |
| `created_at` | 필수 | 시각 | |
| `status` | 필수 | `pending` · `resolved` | |
| `resolution` | resolved 필수 | 판정 | 아래 판정 꼴. pending 이면 쓰지 않는다 |
| `resolved_at` | resolved 필수 | 시각 | pending 이면 쓰지 않는다 |
| `answered_at` | 선택 | 시각 | worker 게이트만. 묶음 답을 워커에게 보낸 시각 |

항목의 예외 표지(`exempt`)는 게이트로 옮기지 않는다.

### 카드

| 줄 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `STAGE: <단어> <item>[ <제목>]` | 필수 | 첫 줄 | 단어는 `state/v1` 단계나 gate kind. 레코드에 들어가면 단어는 레코드의 `stage` 나 `kind`, item 은 레코드의 `item` 과 같아야 한다 |
| `CARD done \| …` | 필수 | 한 줄 | 이 단계에서 끝낸 것(보고의 `ARTIFACTS` · `CHECKS` 요약) |
| `CARD why_ask \| …` | 필수 | 한 줄 | 명세 · 작업 항목 · 설계 문서에서 답이 나오지 않는 이유 |
| `CARD evidence \| …` | 필수 | 위치 목록(` · ` 로 이음) 또는 `none` | 전달물 · 기록 · 캡처 · 로그의 위치 |
| `CARD rollbacks \| …` | 필수 | `0 · handoff <n>` 또는 `<키>=<회차>[, <키>=<회차>] · handoff <n>` | 0 이 아닌 키만 쓴다. 키는 상태의 `checks` · `review` · `verify` · `decision` 과 워커 없는 게이트용 `plan`(계획 수정 회차) · `retry`(다시 띄운 횟수). `n` 은 인계 파일 수 |
| `CARD auto_handled \| …` | 선택 | `R-n[ applied\|ignored\|followup]` 를 `, ` 로 이음 | R 질문 카드에만 쓴다. 러너가 묻지 않고 반영 · 무시하거나 후속 후보로 돌린 지적. 없으면 줄을 쓰지 않는다 |
| `CARD review \| …` | 선택 | `round=<회차> · origin=review\|change-comment` 또는 `unverified` | R 질문을 담은 카드에 쓴다(R · D 를 한 질문으로 묶어도 된다). review 게이트를 만들 때 레코드의 `review_round` · `origin` 으로 옮긴다. 없거나 `unverified` 면 두 칸은 비어 있다 |
| 결정 줄 | 선택 | `decision/v1` 질문 줄 | 이 카드가 붙은 질문. 카드 줄 뒤에 쓴다 |

- 칸을 비우지 않는다. 모르면 `unverified` 를 쓴다.
- 칸 순서는 위 표 순서다. 같은 칸을 두 번 쓰지 않는다. 표에 없는 칸은 위반이다.
- 선택지별 결과는 카드 칸이 아니라 결정 줄의 여섯째 칸(또는 레코드의 `outcomes`)에서 온다.
- `auto_handled` 에 있는 `R-n` 은 게이트 질문(결정 줄)에 다시 나오면 안 된다.

## 게이트 종류

| kind | source | `question_id` | 고정 선택지 | 순위 | 판단 슬롯 |
| --- | --- | --- | --- | --- | --- |
| `decision` | worker | `D-n` | 없음(워커가 준다) | 1 | 쓴다 |
| `input` | worker | `Q-n` | 없음 | 1 | 쓴다 |
| `review` | worker(러너가 자동 판정 뒤 올림) | `R-n` | 없음 | 1 | 쓴다 |
| `design` | worker(analyze 만, 혼자) | `DESIGN` | 없음 | 1 | 쓴다 |
| `verify-skip` | worker(러너) | `Q-n` | `skip` · `run` | 1 | 쓰지 않는다 |
| `rollback-limit` | worker(러너) | `Q-n` | `once-more` · `stop` | 1 | 쓴다 |
| `align-conflict` | worker(러너) | `Q-n` | 없음 | 1 | 쓴다 |
| `handoff-limit` | worker | `Q-n` | `continue` · `split-item` · `abort` | 1 | 쓴다 |
| `environment` | supervisor | — | `fix-myself` · `skip` · `abort`. `context` 가 `intake` · `align-conflict` 면 `fix-myself` · `abort` | 1 | 쓴다 |
| `stall` | supervisor | — | `relaunch` · `inspect` · `abort` | 1 | 쓴다 |
| `approval` | supervisor | — | `approve` · `revise-plan` · `hold` | 2 | 쓰지 않는다 |
| `continuation` | supervisor | — | `proceed` · `defer` | 2 | 쓰지 않는다 |
| `security` | supervisor | — | `ok` · `needs-fix` · `escalate` | 2 | 쓰지 않는다 |
| `merge` | supervisor | — | `merged` · `hold` · `apply-review` · `align` | 2 | 쓰지 않는다 |
| `ui-pick` · `ui-capture` | — | — | — | — | v2 예약 |

- 판단 슬롯 열: 이 게이트가 pending 이면 그 작업 항목이 `limits.judgment_slots` 한 칸을 차지하는지. 항목 단위로 센다.
- 예외(`exempt`) 항목은 슬롯을 쓰지 않는다. 다만 판단 게이트(`decision` · `input` · `review` · `design`)가 pending 인 동안은 쓴다. 사람이 새 맥락으로 판단해야 하기 때문이다. 예외 여부는 그 항목의 가장 최근 러너 Task 로 정한다.
- 러너 Task 로 세는 몫은 항목마다 가장 최근 러너 Task(`analyze` · `run` · `direct`) 하나만 본다. 인계 · 재시도로 대체된 옛 Task 는 세지 않는다. 구현: `aw slots`.
- `review` 게이트는 `[class/severity]` 머리를 지우거나 바꾸지 않는다. 머리가 없으면 `[unclassified]` 를 넣고 워커에게 되묻지 않는다.

### 고정 선택지와 판정 뒤 행동

| kind | 선택지 | 판정 뒤 행동 |
| --- | --- | --- |
| `approval` | `approve` | 감독이 트래커 상태를 진행 중으로 바꾸고 러너를 띄운다(판단 슬롯과 관계없이) |
| | `revise-plan` | 감독이 사람 글을 붙여 analyze 에 계획 수정을 보낸다. analyze 가 다시 끝나면 `round` + 1 로 approval 게이트를 다시 만든다 |
| | `hold` | 항목을 대기로 두고 사유를 남긴다. 작업 공간은 남긴다 |
| `continuation` | `proceed` | 카드에 적은 다음 작업을 잇는다. 필요한 입력이나 승인 범위를 먼저 확정한다. 후속 Task 또는 결과를 확인하고 게이트를 푼다 |
| | `defer` | 이번 인박스에서 넘긴다. 게이트를 pending 으로 두고 다음 호출 때 다시 보인다 |
| `security` | `ok` | 감독이 전달물의 머지 가능 상태를 본다. 충돌 · 뒤처짐이면 러너에 `align` 을, 아니면 merge 게이트를 만든다 |
| | `needs-fix` | 감독이 사람 글을 붙여 러너에 `security-fix` 를 보낸다. 러너가 끝나면 `round` + 1 로 security 게이트를 다시 만든다 |
| | `escalate` | 감독이 항목을 `blocked` 로 두고 `security.escalation` 안내만 사람에게 보인다. 감독은 외부 채널에 쓰지 않는다 |
| `merge` | `merged` | 감독이 트래커에서 머지를 확인한 뒤 러너에 `merged` 를 보낸다 |
| | `hold` | 항목을 대기로 두고 사유를 남긴다 |
| | `apply-review` | 감독이 러너에 `comments <위치>` 를 보낸다 |
| | `align` | 감독이 러너에 `align` 을 보낸다(머지 전 정렬) |
| `environment` | `fix-myself` | 사람이 푼 뒤 감독이 러너에 `env-resolved` 를 보낸다 |
| | `skip` | 감독이 러너에 `checks-skipped <이유>` 를 보낸다. 검사 게이트 · verify 의 환경 문제(`context` 가 `stage` 이거나 없음)에만 선택지로 나온다. 건너뛸 단계가 없는 접수(`intake`) · 정렬 충돌(`align-conflict`)에는 없다 |
| | `abort` | 항목을 닫는다(`state/v1` `closed`) |
| `stall` | `relaunch` | 감독이 같은 작업을 재시도로 한 번 더 띄운다. 새 러너는 상태 소유를 강제로 넘겨받는다 |
| | `inspect` | 감독이 작업을 `blocked` 로 두고 사람이 직접 본다고 적는다 |
| | `abort` | 항목을 닫는다 |
| `verify-skip` | `skip` · `run` | 감독이 `Q-1: 1`(생략) 또는 `Q-1: 2`(실행)로 답한다 |
| `rollback-limit` | `once-more` · `stop` | 1 → 같은 되돌림을 한 번 더 한다 / 2 → 러너가 `FAILED` 로 멈춘다 |
| `handoff-limit` | `continue` · `split-item` · `abort` | 1 → 한 번 더 인계한다 / 2 → 러너가 작업 항목을 나누자고 보고한다 / 3 → 멈춘다 |

감독이 러너에 보내는 메시지 꼴은 `dispatch/v1` 의 후속 메시지가 정한다.

## 질문문 꼴

질문문의 첫 낱말들은 ASCII 기계 머리다. 검증기는 이 머리를 본다. 나머지 글은 style pack 을 따른다.

| kind | 꼴 |
| --- | --- |
| 워커 게이트(공통) | `<kind> <item> <question_id> <질문 한 줄> — 권장 <n> — <근거>` |
| `review` | 질문 한 줄 = 결정 줄의 질문 칸 그대로(`[class/severity] <path>:<line> — <요약>`) |
| `design` | 근거 = 결정 줄의 근거 칸 그대로(`<근거> → <다음 명령>`) |
| `approval` | `approval <item> <제목> — 계획 <위치> 을 읽고 구현 착수를 판정해 주세요.` |
| `continuation` | `continuation <item> <다음 작업과 범위> — 이어갈지 판정해 주세요.`. `stage` 에는 다음 작업의 단계를 쓴다 |
| `security` | `security <item> <전달물> — 전달물 본문의 보안 분류와 변경 내용을 확인해 주세요. 점검 항목: <security.checklist>.` |
| `merge` | `merge <item> <전달물> — CI · 리뷰 · 보안 확인을 통과했습니다. <merge.method> 로 머지한 뒤 판정해 주세요.` |
| `environment` | `environment <item> <stage> — <막힌 이유 한 줄>. 사람이 풀어야 이어 갑니다.` |
| `stall` | `stall <item> <제목> — 다시 띄운 러너도 보고 없이 멈췄습니다.` |

- 기한 · 원 질문 연결을 질문 끝 꼬리로 적는 것은 어댑터의 직렬화다. 레코드에서는 `due` · `qid` · `task` 필드에 둔다.
- 질문 · 근거 · 선택지 · 카드 문장은 style pack 을 따른다. 워커가 준 문구는 팩이 금하는 기호만 빼고 그대로 옮긴다.

## 워커 없는 게이트의 카드 값 출처

감독은 워커 없는 게이트를 만들 때 카드를 직접 쓴다. 감독은 코드와 변경 내용을 읽지 않고, 이미 받은 보고와 전달물 정보만 쓴다.

| kind | `done` | `why_ask` | `evidence` | `rollbacks` |
| --- | --- | --- | --- | --- |
| `approval` | 항목 제목 · AC 개수 · 계획 한 줄 요약(analyze 보고의 `NEXT_INPUT`) | 구현 착수는 사람이 승인한다 | 작업 항목 위치 · 계획 기록 위치 | `plan=<계획 수정 회차>` · handoff n |
| `continuation` | 마지막 완료 보고에서 검증된 범위 | 카드의 다음 작업에 필요한 승인 또는 입력 | 완료 보고나 검증 기록 위치 | 러너 보고의 되돌림 회차 |
| `security` | 러너 완료 보고의 전달물 요약 | 사람만 판정한다 | 전달물 위치 · 검증 기록 위치 | 러너 보고의 되돌림 회차 |
| `merge` | 보안 확인 통과 + CI 상태 | 머지는 사람이 한다 | 전달물 위치 | security 게이트와 같다 |
| `environment` | 러너의 `BLOCKED` 보고 첫 두 줄 | 되돌려도 풀리지 않는다 | 보고의 `NEXT_INPUT` | `retry=<재시도 횟수>` |
| `stall` | 다시 띄운 러너도 보고 없이 멈췄다 + 원인 한 줄 | 되돌려도 풀리지 않는다 | 러너 출력 끝 3줄 | `retry=<재시도 횟수>` |

`auto_merge.enabled` 가 켜져 있고 자동 머지 조건을 모두 만족하면 감독은 security · merge 게이트를 만들지 않는다.

## 판정 꼴

- worker 게이트의 `resolution`: 선택지 번호(`2`). 사람이 선택지 밖 답을 주면 그 글을 그대로 쓴다.
- supervisor 게이트의 `resolution`: 선택지 값(`approve`). 사람 글이 붙는 선택지(`revise-plan` · `needs-fix` · `hold`)는 `<값>: <사람 글>` 로 쓴다. 선택지 밖 답은 글을 그대로 쓴다.
- 묶음 답: 감독은 같은 `qid` 의 게이트가 모두 resolved 가 된 뒤 `decision/v1` 답 꼴로 한 번만 돌려준다. 예: `D-1: 2 / D-2: 1`, `R-3: 2 / R-4: 1`, `Q-1: 1`, `DESIGN: 1`. 선택지 밖 답은 번호 자리에 글을 그대로 쓴다. 보낸 뒤 각 게이트에 `answered_at` 을 쓴다.
- 카드 `auto_handled` 의 `R-n` 은 답에 넣지 않는다.
- supervisor 게이트의 판정은 답이 아니라 위 표의 다음 행동(러너 메시지 · 작업 생성)으로 이어진다.

## 게이트 인박스

인박스는 사람이 정해 둔 때에 게이트를 몰아서 판정하는 입구다. 인박스는 게이트를 만든 순서가 아니라 순위로 꺼낸다. 사람이 한 번에 붙잡는 맥락을 묶음 하나로 줄이고, 다른 일을 많이 막는 묶음부터 풀기 위해서다.

### 순위

| 순위 | 이름 | 조건 |
| --- | --- | --- |
| 0 | `due_soon` | `due` 가 있고 `due ≤ 오늘 + gates.due_soon_days`(지난 기한 포함). 오늘은 `time.zone` 기준 |
| 1 | `worker_waiting` | `source` 가 worker 이거나 kind 가 `environment` · `stall` |
| 2 | `human_check` | kind 가 `approval` · `continuation` · `security` · `merge` |

- 위 표에서 처음 맞는 순위를 쓴다.
- 같은 순위 안에서는 `due` 가 이른 것(없으면 뒤), 다음은 `created_at` 이 이른 것이 앞이다.
- 오래 기다린 게이트(`created_at` 부터 `limits.gate_stale_days` 일 이상)에는 `stale` 표시를 붙인다. 표시는 순서를 바꾸지 않는다.

### 묶음

1. 묶음 키는 `qid` → `task` → `id` 순서로 처음 있는 값이다.
2. 묶음의 정렬 키는 (묶음 안 가장 높은 순위(작은 숫자), 가장 이른 `due`, 가장 이른 `created_at`)이다.
3. 묶음 안에서는 `created_at` 순서다. 다른 묶음 사이에 끼워 넣지 않는다.

### 보이는 꼴

1. 첫 줄: `SLOTS judgment=<k>/<N> waiting_tasks=<n>`. 판단 슬롯이 차서 대기 작업을 띄우지 못하면 그렇다고 한 줄 더 쓴다.
2. 표: 열 `seq` · `rank` · `item` · `gate`(`id` + `question_id`) · `kind` · `due` · `waiting` · `question`. `seq` · `rank` 는 묶음 첫 줄에만 쓴다. `waiting` 은 24시간 미만이면 시간(`5h`), 이상이면 일(`2d`)이고, 오래 기다렸으면 `stale` 을 붙인다.
3. 끝 줄: `NEXT: group=1 item=<item> questions=<question_id 목록>`.
4. 맨 위 묶음 하나만 카드를 보인다. 카드가 없으면 `card: missing` 으로 보이고 질문만으로 판정한다. 감독은 카드를 따로 받으러 가지 않는다.

### 사람에게 묻는 꼴

1. 묶음의 게이트마다 질문 하나를 묻는다.
2. 질문 끝에 카드의 `why_ask` 한 줄을 붙인다.
3. 선택지 설명은 선택지별 결과다. 결과가 없으면 근거를 쓴다.
4. 권장안을 첫 선택지로 두고 권장 표시를 붙인다.
5. `review` 묶음만 여러 개 고르기를 쓴다.

## 규칙

1. 감독은 질문 하나에 게이트 하나를 만든다. 한 보고에 `D-n` 이 여럿이면 게이트도 여럿이고 `qid` 는 같다.
2. 중복 방지: 감독은 만들기 전에 같은 게이트를 찾는다. 있으면 만들지 않는다. 인계 · 재개로 같은 메시지를 두 번 처리할 수 있기 때문이다.
   - worker 게이트: 같은 `qid` + `question_id` 의 pending 게이트.
   - supervisor 게이트: 같은 `item` + `kind` + `round` 의 pending 게이트.
3. 근거가 모자라면 러너는 게이트를 만들기 전에 역할에게 근거를 더 받는다. 감독은 선택지를 지어내지 않는다.
4. 감독은 답을 기다리는 워커에게 판정 답 말고는 메시지를 보내지 않는다. 워커가 그 글을 판정 답으로 받을 수 있기 때문이다.
5. 감독은 깨어날 때 resolved 인데 `answered_at` 이 없는 worker 게이트를 찾아 묶음 답 돌려주기를 이어 한다. 사람이 백엔드 화면에서 직접 판정했을 수 있다.
6. 질문 · 카드에 개인정보를 쓰지 않는다. 사람은 ID 나 가린 값으로 가리킨다.
7. 소비자(인박스 · 어댑터)는 검증에 실패한 레코드를 판정 대상으로 보이지 않고, 위반 내용을 감독에게 알린다. 카드만 틀렸으면 `card: missing` 으로 다루고 질문은 보인다.
8. 순위 · 묶음 규칙의 원본은 이 문서다. 규칙을 바꾸면 구현의 머리 주석과 이 문서를 함께 고친다.

## 버전

- v1 에서 선택 필드 · 선택 카드 칸을 더하는 것은 호환된다. kind 의 뜻, 고정 선택지, 순위 규칙, 카드 필수 칸을 바꾸면 v2 다.
- `ui-pick` · `ui-capture` 는 v2 의 UI 디자인 경로를 위해 이름만 예약한다.

## 예시

- 정상: `examples/valid/`
  - `decision-pending.json` — analyze 가 올린 `D-1` 게이트, 카드와 결정 줄 포함, 기한 있음
  - `approval-resolved.json` — 계획 수정 뒤 다시 만든 approval 게이트(`round` 2)를 승인했다
  - `card-review.md` — ship 리뷰 `R-n` 두 개를 묻는 카드, 자동 처리 목록 포함
  - `card-environment.md` — 감독이 쓴 environment 게이트 카드
  - `environment-intake.json` — 접수 때 작업 공간을 만들지 못한 environment 게이트(`context` intake, `skip` 없음)
  - `card-review-marker.md` — R 질문 카드에 리뷰 회차 · 출처 표지(`CARD review`)를 남겼다
  - `review-resolved.json` — 리뷰 회차 · 출처 칸(`review_round` · `origin`)이 있는 review 게이트를 판정했다
- 위반: `examples/invalid/`
  - `approval-bad-options.json` — approval 고정 선택지를 바꿨다(파일 이름이 이유)
  - `resolved-without-resolution.json` — resolved 인데 판정이 없다
  - `worker-without-qid.json` — 워커 게이트에 질문 묶음 ID 가 없다
  - `card-empty-why-ask.md` — `why_ask` 칸이 비어 있다
  - `card-bad-rollbacks.md` — rollbacks 칸에 계약 밖 키를 쓴다
  - `card-auto-handled-also-gated.md` — 자동 처리한 `R-n` 이 게이트 질문에도 있다
  - `environment-intake-skip.json` — 정렬 충돌(`context` align-conflict) environment 게이트에 `skip` 이 있다
  - `context-on-approval.json` — environment 가 아닌 게이트에 `context` 를 썼다
  - `review-round-on-decision.json` — review 가 아닌 게이트에 `review_round` · `origin` 을 썼다
  - `card-review-bad-marker.md` — `CARD review` 값의 꼴이 틀렸다
