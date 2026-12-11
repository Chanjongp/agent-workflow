# handoff/v1 — 컨텍스트 기준에 이른 세션이 다음 세션에 넘기는 인계 파일

- 상태: v1 · 생산자: L4 감독 · L3 실행 러너 · L3a 단계 역할 · 소비자: 같은 층의 새 세션(이어받는 쪽)
- 검증기: `scripts/awf/contracts/handoff.py`

## 목적

컨텍스트를 많이 쓴 세션은 앞에서 정한 결정과 제약을 놓친다. 자동 압축은 무엇이 빠졌는지 알 수 없게 만든다.
그래서 감독 · 러너 · 역할 세 층은 인계 기준에 이르면 끊기 좋은 지점에서 일을 정리하고 인계 파일을 쓴다. 새 세션은 대화를 다시 읽지 않고 이 파일만 읽고 이어 간다.
이 계약은 인계 시점, 파일 위치와 이름, 절, 이어받기 규칙, 연쇄 인계를 막는 가드를 정한다.

## 형식

마크다운 파일 하나다. 첫 줄이 제목이고, 그 아래 `##` 절이 온다. 절 제목은 절 키나 style pack 의 표시 문자열을 쓴다.

```text
# handoff — <scope> <key> (context <pct>%)
```

| scope | 누가 쓰는가 | `<key>` | 절 묶음 |
| --- | --- | --- | --- |
| `role:<stage>` | 단계 역할. `<stage>` 는 `analyze` · `implement` · `ship` · `verify`, ship 이 띄운 리뷰 역할은 `review` | 상태 키(작업 항목 ID 또는 `new-<slug>`) | 역할 · 러너 절 |
| `runner` | 실행 러너 | 상태 키 | 역할 · 러너 절 |
| `supervisor` | 감독 | Run ID | 감독 절 |

`<pct>` 는 잰 컨텍스트 사용률(숫자)이다. 사람이 인계를 시켜 측정값이 없으면 `(context unknown)` 을 쓴다.

```text
# handoff — role:implement W-0012 (context 41%)

## 목표
AC-01 · AC-02 를 만족하고 python3 -m unittest 가 통과한다.
## 끝난 것
- src/export/csv.py:12-58 에 build_rows() 를 만들었다.
## 남은 것
1. src/export/button.py 에 0건 비활성 분기를 더한다.
## 바꾼 파일
| 파일 | 상태 | 메모 |
| --- | --- | --- |
| src/export/button.py | in_progress | 비활성 분기만 남았다 |
## 정해진 결정과 제약
- D-3: 0건이면 버튼을 누를 수 없게 둔다(gate-0009).
## 막힌 것과 미확인
없음
## 첫 행동
src/export/button.py 의 render() 를 연다.
```

## 필드

### 역할 · 러너 절

| 절 키 | 표시 문자열(ko-ste-lite) | 필수 | 값 | 규칙 |
| --- | --- | --- | --- | --- |
| `goal` | 목표 | 필수 | 이 단계가 끝났다고 말할 조건 | 관찰할 수 있는 조건으로 쓴다 |
| `done` | 끝난 것 | 필수 | 끝낸 일과 증거(파일:줄, 커밋 해시, 명령 결과) | 이어받는 쪽은 여기 적힌 일을 다시 하지 않는다 |
| `remaining` | 남은 것 | 필수 | 번호 목록(`1.` `2.` …). 없으면 `없음` | 순서대로, 구체 파일 · 함수 · 명령으로 쓴다 |
| `changed_files` | 바꾼 파일 | 필수 | 표 `file` · `state` · `note`. 없으면 `없음` | `state` 는 `done` · `in_progress` · `revert` |
| `constraints` | 정해진 결정과 제약 | 필수 | 판정 · 사용자 지시 · 고른 방식과 이유 | 결정은 ID 와 출처를 함께 쓴다 |
| `blocked` | 막힌 것과 미확인 | 필수 | 막힌 것, 확인하지 못한 것. 없으면 `없음` | 추정과 확인을 구분한다 |
| `first_action` | 첫 행동 | 필수 | 이어받는 쪽이 처음 할 행동 하나(명령 한 줄 또는 파일 한 곳) | `없음` 을 받지 않는다 |

러너 인계의 `remaining` 에는 아래를 꼭 적는다. 되돌림 회차는 상태 파일에 있으므로 옮기지 않는다.

- 지금 단계와 회차, 떠 있는 역할 인스턴스 이름과 그 역할의 인계 파일 경로.
- 전달물 ID 와 HEAD, verify run 번호.
- 머지 전 정렬 중이면 다시 시작할 단계 번호와 `pre_rebase_sha`.
- 끝나지 않은 후속 메시지(dispatch/v1)의 종류와 값.

리뷰 역할(`role:review`)은 `done` 에 끝까지 본 파일과 지금까지 찾은 지적(`경로:줄 — 요약 · 근거`)을, `remaining` 에 아직 보지 않은 파일을 적는다.

### 감독 절

감독 인계에는 백엔드(backend/v1)에 없는 것만 적는다. 작업 목록 · 게이트 목록의 원본은 백엔드다.

| 절 키 | 표시 문자열(ko-ste-lite) | 필수 | 값 | 규칙 |
| --- | --- | --- | --- | --- |
| `in_progress` | 진행 중 | 필수 | 표 `item` · `stage` · `task` · `exempt` · `spec_ref` · `memo`. 없으면 `없음` | 판단 슬롯 계산용. `exempt` 는 `yes` · `no`. `memo` 에는 지금 역할 · 러너 상태를 쓴다 |
| `align_queue` | 정렬 대기열 | 필수 | 표 `order` · `item` · `change` · `state` [· `security_passed_at`]. 없으면 `없음` | `state` 는 `aligning` · `merge_gate` · `align_wait <앞선 전달물>`. 순서는 보안 확인을 처음 통과한 시각이다 |
| `waiting` | 대기 작업 | 필수 | 대기 작업 ID · 요청 요약 · 받은 시각, 순서대로. 없으면 `없음` | |
| `user_said` | 사용자가 한 말 | 필수 | 이 세션에서 사람이 한 지시. 없으면 `없음` | 게이트 판정은 빼고 모델 변경 · 우선순위 · 예외 지정만 쓴다 |
| `next` | 다음 행동 | 필수 | 새 세션이 할 일 | |

두 절 묶음을 섞지 않는다. 감독 인계에 역할 절을 쓰거나, 역할 · 러너 인계에 감독 절을 쓰면 검증기가 거부한다.

표 열 중 `task` · `exempt` · `spec_ref` · `memo` · `order` · `change` · `security_passed_at` 은 style pack 에 표시 문자열이 없어 ASCII 열 키를 머리로 쓴다.

## 인계 시점

세션은 매번 재지 않고, 작업 단위 하나를 끝낼 때마다 컨텍스트를 잰다.

| 층 | 재는 때 | 기준 |
| --- | --- | --- |
| 감독 | 이벤트 하나를 다 처리한 뒤(워커를 띄우거나 게이트를 만든 직후), 턴을 끝내기 전 | `limits.handoff_context_pct` |
| 러너 | 역할 보고를 읽은 직후, 질문이나 완료 보고를 보내기 전 | `limits.handoff_context_pct` |
| 역할 | 파일 묶음 수정 · 검사 실행 · 큰 조사를 끝낸 뒤, 새 큰 단계를 시작하기 전 | `limits.handoff_context_pct` 와 `limits.subagent_handoff_tokens` 중 먼저 닿는 것 |

- 토큰 상한은 역할에만 둔다. 역할은 호출할 때마다 컨텍스트 전체를 다시 읽으므로 사용량이 호출 수 × 컨텍스트 크기로 늘기 때문이다.
- 런타임 어댑터는 인계 훅을 둘 수 있다. 인계 훅은 위 시점과 상관없이 도구 호출 몇 번마다(`limits.handoff_check_every`) 재고, 기준을 넘으면 세션 문맥에 인계 지시를 넣는다. 넘은 뒤에는 `limits.handoff_remind_every` 호출 뒤 다시 넣고, 넣을 때마다 간격을 두 배로 늘린다. 세션은 그 지시를 스스로 잰 결과와 같이 다루고, 지금 작업 단위를 끝낸 뒤 아래 층별 꼴로 인계한다. 열린 질문 규칙과 연쇄 인계 가드는 그대로다. 근거: 문서 규칙만으로는 세션이 재지 않는 일이 생겼다([ADR 0016](../../../docs/adr/0016-handoff-hook.md)).
- 측정에 실패하면 인계하지 않고 계속한다. 보고에 측정 실패를 한 줄 남긴다.
- 막 뜬 세션이 기준을 넘었다고 나오면 측정을 의심한다. 인계하기 전에 사람에게 알린다.
- 기준을 넘으면 새 작업을 시작하지 않는다. 지금 작업 단위를 끊기 좋은 지점까지만 마친 뒤 인계 파일을 쓴다.

층마다 인계를 끝내는 꼴:

| 층 | 열린 질문이 있을 때 | 끝내는 꼴 |
| --- | --- | --- |
| 역할 | 인계하지 않고 `needs_decision` 으로 보고한다 | stage-report/v1 인계 두 줄 `HANDOFF <경로>` · `CONTEXT_PCT=<값>` |
| 러너 | 답을 받을 때까지 인계하지 않는다. 일을 남긴 채 멈춘 역할이 있으면 그 역할에 먼저 인계 파일을 쓰게 한다(새 러너는 옛 러너의 역할에 메시지를 보낼 수 없다) | dispatch/v1 완료 보고 첫 줄 `HANDOFF <경로>` |
| 감독 | 새 워커를 더 띄우지 않는다(이미 띄운 워커의 상태는 백엔드에 있다) | runtime/v1 `launch_session` 으로 새 감독 세션을 띄우고, 결과를 사람에게 한 번 알린 뒤 턴을 끝낸다 |

## 파일 이름 · 위치 · 회차

| 층 | 경로 | 회차 |
| --- | --- | --- |
| 역할 | `<work_dir>/handoffs/<stage>-<round>-h<m>.md` | `<round>` 는 아래 표, `m` 은 그 폴더에 이미 있는 같은 `<stage>-<round>-` 파일 수 + 1 |
| 리뷰 역할 | `<work_dir>/handoffs/review-<회차>-h<m>.md` | `<회차>` 는 role-input/v1 `REVIEW_ROUND`(`2`, `2c1` 등) |
| 러너 | `<state_dir>/handoffs/<key>/runner-w<m>.md` | `m` 은 그 폴더의 `runner-w` 파일 수 + 1 |
| 감독 | `<state_dir>/runs/<run>/handoff.md` | 하나를 덮어쓴다. 덮기 전 옛 파일은 `handoff-<시각>.md` 로 옮긴다 |

역할의 `<round>`:

| 역할 | `<round>` |
| --- | --- |
| analyze | `rollbacks.decision + 1` |
| implement | `rollbacks.checks + rollbacks.review + rollbacks.verify + 1`(되돌림마다 새 implement 를 띄운다) |
| ship | 1(같은 ship 인스턴스가 되돌림 뒤에도 이어 간다) |
| verify | verify run 번호(`RUN`) |

### 후속 회차

되돌림으로 세지 않는 재실행은 회차가 오르지 않는다. 그래서 앞 회차와 이름이 겹치지 않게 `<k>` 뒤에 접미사를 붙인다.

| 재실행 | 접미사 | `j` |
| --- | --- | --- |
| 코멘트 반영(후속 `comments`) | `c<j>` | 상태 `followups_count.comment` |
| 보안 수정(후속 `security-fix`) | `s<j>` | `followups_count.security` |
| 파생 경로 다시 만들기(머지 전 정렬) | `g<j>` | `followups_count.regenerate` |
| 사람이 충돌을 합친 정렬 뒤 rebase delta | `r<j>` | `followups_count.rebase` |

- `k` 는 implement 면 위 표의 implement 회차, ship · 리뷰 역할이면 리뷰 회차(`rollbacks.review + 1`)다. 예: `implement-2s1-h1.md`, `review-2c1-h1.md`.
- 러너는 재실행마다 `aw state incr <key> followups_count.<종류>` 로 `j` 를 올린 뒤 `aw handoff path … --followup <종류>` · `aw role-input … --followup <종류>` 로 회차를 받는다.

- 역할 인계 파일은 `work_dir` 에 둔다. 역할의 쓰기 가드가 `state_dir` 를 막기 때문이다(guard-policy/v1 의 `write_roots` 에 `work_dir` 가 있어야 한다).
- `m` 을 폴더의 파일 수로 세므로, 러너가 바뀌어도 번호가 이어진다.
- 작업 항목이 아직 없는 경로는 `<key>` 에 `new-<slug>` 를 쓴다. 나중에 항목이 생겨도 키를 바꾸지 않는다.
- `work_dir` · `state_dir` 는 작업 공간 밖에 있다. 인계 파일은 사용자 PC 에만 둔다.

## 이어받기 규칙

1. 이어받는 쪽은 인계 파일을 먼저 읽는다. 역할은 role-input/v1 `RESUME_FROM`, 러너는 dispatch/v1 기동 명세 `RESUME_FROM` 으로 경로를 받는다.
2. `done` 에 적힌 일을 다시 하지 않는다. 이미 게시한 작업 항목을 다시 만들거나, 이미 있는 변경 위에서 처음부터 구현하지 않는다.
3. `first_action` 부터 시작하고 `remaining` 순서대로 간다.
4. 실제 상태(작업 공간의 변경 · 커밋 기록, 상태 파일, 백엔드)가 인계 파일과 다르면 실제 상태를 믿는다. 차이는 보고에 적는다.
5. 러너는 역할이 `HANDOFF` 로 끝나면 같은 단계 역할을 새 이름(원래 이름 + `-h<m>`)으로 띄운다. 그 뒤 결정 답 · 반영 지시 · 후속 메시지는 가장 최근 이름으로 보낸다.
6. 새 감독 세션은 다음 순서로 이어받는다: 처리하지 않은 메시지 → 인계 파일(대기 순서 · 사람 지시 · 예외 지정) → 생존 감시. 인계 파일과 백엔드가 다르면 백엔드를 믿는다.

## 연쇄 인계 가드

인계가 인계를 부르는 고리를 두 단위에서 끊는다.

### 역할 단위

- 러너는 역할을 새로 띄우기 전에 같은 `<stage>-<round>-` 인계 파일 수를 센다.
- 수가 `limits.handoff_max_per_stage_round`(기본 3)에 이르면 새로 띄우지 않고 `handoff-limit` 질문을 올린다(decision/v1 표준 Q 줄: 계속 / 작업 항목을 나눈다 / 중단, 권장 나눈다). 근거 칸에 인계 파일 경로를 쓴다.
- 파일 수로 세므로 러너가 바뀌어도 수가 초기화되지 않는다.

### 세션 단위

- 감독 · 러너는 새 세션을 띄우기 전에 네 가지를 확인한다.
  1. 인계 파일이 있다.
  2. 이 세션이 그 Run 의 코디네이터다(러너면 상태 `owner` 다).
  3. 이 세션이 이미 다음 세션을 띄운 적이 없다.
  4. 이 세션이 인계로 뜬 지 `limits.handoff_chain_guard_minutes`(기본 20분)가 지났다. 뜬 시각은 이 세션을 띄운 인계 파일(그 층에서 가장 최근 인계 파일)의 수정 시각이다. `aw handoff path … --scope runner|supervisor` 가 새 인계 파일을 쓰기 전에 `CHAIN_GUARD=yes|no` 와 `SESSION_AGE_MIN` 으로 알려 준다.
- 4번을 어기면 측정 오류일 가능성이 크다. 다시 띄우지 않고, 사용률 · 창 크기 출처 · 뜬 지 몇 분인지를 사람에게 알린 뒤 이 세션에서 계속한다. 사람이 명시적으로 가드를 무시하라고 할 때만 띄운다.
- 인계한 세션은 그 뒤 메시지를 처리하지 않는다. 두 세션이 같은 메시지를 처리하면 워커가 두 번 뜬다. 깨어나면 새 세션이 넘겨받았는지만 확인한다.
- 옛 세션 정리는 runtime 어댑터가 넘겨받음을 확인한 뒤에만 한다.

## 개인정보

- 인계 파일에 사람 이름 · 연락처 · 식별번호 · 계좌를 쓰지 않는다. 필요하면 저장소의 ID 나 가린 값을 쓴다.
- 고객 데이터 원문을 인계 파일에 옮기지 않는다. 받은 경로만 적는다.
- 검증기는 이메일 · 휴대폰 번호 · 식별번호 꼴을 거부한다.

## 규칙

1. 생산자는 기준에 이르면 위 시점에서만 인계한다. 열린 결정 질문이 있으면 인계하지 않는다.
2. 생산자는 이어받는 쪽이 대화를 읽을 수 없다는 전제로 쓴다. 증거는 위치(파일:줄, 커밋 해시)로 남긴다.
3. 소비자는 이어받기 규칙대로 시작한다. 인계 파일이 꼴에 맞지 않으면 그 파일을 쓴 층에 한 번 다시 쓰게 한다. 쓴 세션이 없으면 실제 상태로 재개 위치를 다시 정한다.

## 버전

- v1 에서 선택 절이나 표의 선택 열을 더하는 것은 호환된다. 소비자는 모르는 절을 무시한다.
- 필수 절, 첫 줄 꼴, 파일 이름 규칙을 바꾸면 v2 다.

## 예시

- 정상: `examples/valid/`
  - `role-implement.md` — implement 역할 인계(한국어 절 제목, 바꾼 파일 표).
  - `runner.md` — 실행 러너 인계(ASCII 절 키 제목, 바꾼 파일 없음).
  - `supervisor.md` — 감독 인계(진행 중 · 정렬 대기열 표).
- 위반: `examples/invalid/`
  - `bad-title.md` — 첫 줄 scope 가 계약 밖이고 context 값이 없다.
  - `missing-first-action.md` — 역할 인계에 `first_action` 절이 없다.
  - `bad-file-state.md` — `changed_files` 의 `state` 가 계약 밖이고 `remaining` 이 번호 목록이 아니다.
  - `supervisor-mixed.md` — 감독 인계에 역할 절을 섞었고 필수 절이 빠졌다.
  - `pii.md` — 이메일 주소가 있다.
