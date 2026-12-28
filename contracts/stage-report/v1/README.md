# stage-report/v1 — 역할이 러너에게 돌려주는 마지막 보고 블록

- 상태: v1 · 생산자: L3a 단계 역할 · 소비자: L3 실행 러너(다음 행동을 고르고 ledger 로 옮긴다)
- 검증기: `scripts/awf/contracts/stage_report.py`

## 목적

러너는 코드 · diff · 로그 전문을 읽지 않고 이 보고만으로 다음 단계를 정한다.
보고 꼴이 정해지지 않으면 러너는 글을 해석하느라 컨텍스트를 쓰고, 부분 완료를 완료로 잘못 읽는다.
이 계약은 보고의 키 · 순서 · 값 꼴과 STATUS 의 뜻을 정한다.

## 형식

- 역할 최종 메시지의 마지막 블록이다. 블록 앞에 사람 글을 둘 수 있다. 검증기는 마지막 `STATUS:` 줄부터 끝까지를 블록으로 본다.
- 블록은 `limits.report_max_lines` 줄 이내다. 검증기는 기본값 40 으로 센다.
- 키 순서는 `STATUS` · `STAGE` · `ARTIFACTS` · `CHECKS` · `WRITES` · `NOT_DONE` · `DECISIONS` · `NEXT_INPUT` 이다.
- 키 줄 아래의 `- ` 줄 또는 두 칸 들여쓴 줄은 그 키의 값이다. 값이 없으면 `none` 을 쓴다.

```text
STATUS: done
STAGE: implement
ARTIFACTS:
- workspace=/work/sample/W-0003/ws
- branch=feat/w-0003-login-copy
CHECKS:
- python3 -m unittest — pass
WRITES: none
NOT_DONE: none
NEXT_INPUT: ship 단계 입력 — 위 브랜치
```

인계로 끝날 때는 블록 대신 아래 두 줄만 쓴다. 결정 질문이 있으면 인계로 끝내지 않고 `needs_decision` 으로 보고한다.

```text
HANDOFF /work/sample/W-0003/handoffs/implement-1-h1.md
CONTEXT_PCT=41.5
```

`CONTEXT_PCT` 는 숫자 또는 `unknown` 이다.

## 필드

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `STATUS` | 필수 | `done` · `needs_decision` · `blocked` · `failed` | 아래 STATUS 판단 기준 |
| `STAGE` | 필수 | `analyze` · `implement` · `ship` · `verify` | 사람에게 보이는 단계 이름은 style pack 이 바꾼다 |
| `ARTIFACTS` | 필수 | `<key>=<value>` 를 ` · ` 로 잇거나 한 줄에 하나. 없으면 `none` | 이 단계에서 만들거나 확인한 것만 쓴다. 다음 역할은 이 값으로 시작한다. key 는 소문자 ASCII |
| `CHECKS` | 필수 | 한 줄에 하나 `<검사 이름 또는 명령> — pass\|fail\|n/a [— 이유]`. 없으면 `none` | 실행한 것만 쓴다. `n/a` 는 이유를 붙인다 |
| `WRITES` | 필수 | 한 줄에 하나 `<대상> · <body\|record\|change> · <위치>`. 없으면 `none` | 트래커에 쓴 것을 모두 쓴다. 러너가 ledger `writes` 칸으로 옮긴다 |
| `NOT_DONE` | 필수 | 못 한 것과 이유. 없으면 `none` | `blocked` · `failed` 면 이유가 있어야 한다. `done` 이면 다른 단계 몫으로 남긴 것만 쓴다 |
| `DECISIONS` | `needs_decision` 일 때만 | decision/v1 질문 줄, 한 줄에 하나 | `DESIGN` 은 다른 줄 없이 혼자 쓰고 analyze 만 쓴다 |
| `NEXT_INPUT` | 필수 | 다음 단계가 받을 입력 또는 사람이 할 행동 | `blocked`: 해결 주체 · 다음 행동. `failed`: 재현 · 원인 또는 오류 출력 |

`WRITES` 의 종류: `body` 는 작업 항목 · 전달물 본문 수정, `record` 는 기록(댓글) 추가 · 수정, `change` 는 전달물 생성 · 상태 변경이다.

`DECISIONS`의 첫 질문은 키 옆이나 다음 줄에 쓴다. 질문 줄은 `ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과` 순서로 쓴다. 한 보고에서 같은 ID를 두 번 쓰거나 기록 표의 행을 넣으면 러너가 다시 묻는다.

### STATUS 판단 기준

| STATUS | 언제 쓰는가 |
| --- | --- |
| `done` | 이 역할의 완료 조건(role-input/v1 단계 계약 표)을 모두 채웠다. 부분 완료는 `done` 이 아니다 |
| `needs_decision` | 사람 답이 있어야 이어 갈 수 있다. `DECISIONS` 에 질문을 모두 모아 한 번에 쓴다 |
| `blocked` | 환경 · 권한 · 도구 문제다. 되돌려도 풀리지 않는다 |
| `failed` | 제품 결함 · 검사 실패다. 되돌림(새 implement)으로 고칠 수 있다 |

## STATUS → 러너 행동

| 보고 | 러너 행동 | 되돌림 회차 | 감독에게 가는 것(dispatch/v1) |
| --- | --- | --- | --- |
| `done` | ledger 한 줄을 더하고 다음 단계로 간다. ship 의 `NEXT_INPUT` 이 `verify n/a — <이유>` 면 verify 생략 질문을 올린다. 머지 전 정렬 중이면 `range_diff` 로 다음 걸음을 정한다(docs/cli.md `report apply --mode align`) | 그대로 | 마지막 단계면 `DONE`, 정렬이 끝나면 `DONE rebase` |
| `needs_decision` | `R-n` 을 자동 판정으로 거른다. 남은 `D` · `Q` · `R` 을 카드와 함께 한 번에 묻고 턴을 끝낸다. 답은 같은 역할 인스턴스에 돌려준다 | 그대로 | 질문(decision/v1 + 카드) |
| `blocked` | 되돌리지 않는다. ledger 와 러너 인계 파일을 쓰고 멈춘다 | 그대로 | `BLOCKED environment — <이유>` |
| `failed` | 되돌림 표대로 새 implement 를 띄운다(`ROLLBACK_INPUT`). 상한(`limits.rollback_max`)을 넘으면 되돌리지 않고 `rollback-limit` 질문을 올린다. analyze 의 실패는 되돌리지 않는다 | 해당 키 +1 | 되돌릴 수 없거나 사람이 중단을 고르면 `FAILED <이유>` |
| `HANDOFF` 두 줄 | 인계 파일이 있는지 본다(없으면 같은 역할에 한 번 쓰게 한다). 연쇄 인계 가드를 확인하고 같은 단계 역할을 새 이름으로 띄운다(`RESUME_FROM`) | 그대로 | 상한이면 `handoff-limit` 질문 |
| 꼴이 틀림 · 잘림 | 같은 역할 인스턴스에서 빠진 줄만 다시 받는다 | 그대로 | — |

되돌림 표: 검사 게이트 실패 · CI 실패 → `checks`, 리뷰 지적 반영 → `review`, verify 제품 결함 → `verify`, 구현 중 결정 → `decision`(새 analyze 로 결정 표에 적은 뒤 원래 implement 에 답을 넘긴다). 환경 문제는 되돌리지 않는다.

## 역할별로 실어야 할 것

러너는 `done` 보고에 아래 항목이 빠졌으면 같은 인스턴스에서 빠진 줄만 다시 받는다. 검증기는 항목 이름을 검사하지 않고 꼴만 검사한다.

| 역할 | `ARTIFACTS` | `CHECKS` | `NEXT_INPUT` |
| --- | --- | --- | --- |
| analyze | `item=` · `title=` · `kind=` · `labels=`, `plan=<계획 파일>` · `plan_record=<계획 기록 위치>`. direct 면 `item=` 대신 `analysis=`. 설계 문서로 시작했으면 `design_doc=` · `step=` | `design-judgment — pass — none: <이유>`(설계 판정을 했을 때), `external-source — pass\|n/a — <외부 원본과 대조한 결과>`, `production-scale — pass\|n/a — <운영 규모 · 증상>`, 설계 문서로 시작했으면 `readiness — pass — Blocker b · Major m · Nit k` 또는 `readiness — n/a — <건너뛴 이유>` | `approval — <계획 한 줄 요약> · 위험 <k>건`. 계획 수정이면 `approval — 계획 수정 반영` |
| implement | `workspace=` · `branch=` · `changed=<파일 목록>` · `ui_change=yes\|no` | 바뀐 범위에 맞는 profile `[[checks]]` 명령마다 한 줄, `blocker-patterns — pass\|fail` | `ship — <브랜치>`. 커밋하지 않은 생성 파일이 있으면 경로 |
| ship | `change=` · `head=` · `commits=<k>` · `ci=pass\|fail\|pending\|none` · `link=close\|ref`. `ci=none` 은 이 전달물에 도는 CI 가 없다는 뜻이다(돌지 않은 CI 를 `pass` 로 쓰지 않는다). 후속 후보가 있으면 `followups=<k> — <기록 위치>`. 머지 전 정렬(role-input `MODE: align`)이면 rebase 뒤 `old=<PRE_REBASE_SHA>` · `conflicts=<기준 쪽을 받은 파일 또는 none>`, 커밋 · push 뒤 `range_diff=same\|changed`(파생 경로를 뺀 patch-id 비교) | `review — pass — round <k>: Major m · Minor n`, `ci — pass\|fail — <작업 이름>`(CI 가 없으면 `ci — n/a — CI 없음`), `security-class — n/a — <분류와 이유>` | `verify — expected_head=<sha>`. 화면 변경이 없으면 `verify n/a — <이유>`. 정렬 중 충돌이면(blocked) `code conflict: <파일 목록>` |
| verify | `change=` · `head=` · `run=<n>` · `record=<검증 기록 위치>` · `checked=<AC 목록>` · `tasks=<T 목록>` · `verified=<sha>` | SC 마다 `SC-nn/AC-nn — pass\|fail\|n/a — <ui\|store\|both>` | `done`: `security 게이트`. `failed`: `실패 SC-nn · 재현: … · 원인 추정: …` |

## 규칙

1. 역할은 최종 메시지를 이 블록 하나로 끝낸다. 블록 뒤에 다른 글을 쓰지 않는다.
2. 역할은 사람에게 직접 묻지 않는다. 물을 것은 `needs_decision` 과 `DECISIONS` 로 돌려준다.
3. 역할은 `CHECKS` 에 실행하지 않은 검사를 쓰지 않는다. implement 는 검사 명령을 사람에게 넘기지 않고 직접 돌린다.
4. 보고에 개인정보(사람 이름 · 연락처 · 식별번호 · 계좌)를 쓰지 않는다. 검증기는 이메일 · 휴대폰 번호 · 식별번호 꼴을 거부한다.
5. 러너는 보고가 꼴에 맞지 않거나 잘렸으면 같은 인스턴스에서 빠진 줄만 다시 받는다. 러너는 빠진 값을 지어 넣지 않는다.
6. 러너는 `WRITES` 를 그대로 ledger 의 `writes` 칸에 옮긴다.

## 버전

- v1 에서 선택 키를 더하거나 `ARTIFACTS` key 를 더하는 것은 호환된다. 러너는 모르는 `ARTIFACTS` key 를 무시한다.
- 키 순서 · STATUS 값 · 필수 키를 바꾸면 v2 다.

## 예시

- 정상: `examples/valid/`
  - `analyze-needs-decision.md` — analyze 가 막는 결정 두 개를 물은 보고.
  - `implement-done.md` — 블록 앞에 사람 글이 있는 implement 완료 보고.
  - `verify-failed.md` — verify 가 제품 결함을 찾은 보고.
  - `handoff-end.md` — 컨텍스트 인계로 끝난 두 줄.
- 위반: `examples/invalid/`
  - `bad-artifacts.md` — `ARTIFACTS` 항목이 `key=value` 꼴이 아니다.
  - `bad-check-line.md` — `CHECKS` 줄에 결과가 없다.
  - `bad-status.md` — `STATUS` 값이 계약 밖이다.
  - `bad-writes.md` — `WRITES` 줄에 종류와 위치가 없다.
  - `decision-without-needs.md` — `done` 인데 `DECISIONS` 가 있다.
  - `repeated-question.md` — 한 보고에서 같은 질문 ID를 두 번 썼다.
  - `record-row.md` — 질문 줄 자리에 기록 표의 행을 썼다.
  - `design-mixed.md` — `DESIGN` 이 다른 결정 줄과 섞였다.
  - `missing-keys.md` — 필수 키가 빠졌다.
  - `pii.md` — 이메일 주소가 있다.
