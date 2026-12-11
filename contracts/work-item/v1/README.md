# work-item/v1 — 작업 항목 본문과 메타

- 상태: v1 · 생산자: L2 계획(`plan-decompose`), 역할 analyze · 소비자: L3 실행 러너, 역할 analyze · implement · ship · verify, L4 감독(approval 게이트)
- 검증기: `scripts/awf/contracts/work_item.py` — `validate`(local 파일) · `validate_body`(본문만) · `acceptance_ids`

## 목적

작업 항목은 결과 하나를 끝까지 잇는 데 필요한 내용을 자기완결로 담는다. 이 계약이 없으면 역할마다 문제 · 수용 기준 · 검증 방법을 다른 곳에서 찾는다. verify 는 무엇을 어떤 수단으로 확인할지 모르고, 러너는 막는 결정이 남았는지 판정할 수 없다.

## 형식

- local 트래커: 파일 하나 = 작업 항목 하나. 맨 앞에 frontmatter 를 두고 그 뒤에 본문을 둔다. 파일 위치는 tracker/v1 의 local 어댑터가 정한다.
- 다른 트래커: frontmatter 값은 트래커의 구조화 필드(라벨 · 관계 · 사용자 필드)에 두고, 본문만 트래커 본문에 쓴다. 대응은 `adapters/tracker/<이름>/README.md` 가 정한다.
- 본문 절은 `##` 제목으로 나눈다. 제목은 활성 style pack 의 표시 문자열(`[sections."work-item"]`)이나 ASCII 절 키를 쓴다. 절 안의 검증 시나리오는 `###` 제목이다.
- 에이전트가 고칠 수 있는 본문 영역은 표식 블록 `<!-- aw:begin:<name> -->` ~ `<!-- aw:end:<name> -->` 안이다.
- 빈 틀: [templates/work-item.md](../../../templates/work-item.md).

```markdown
---
id: W-0012
kind: task
title: 이번 달 주문을 CSV 로 내려받기
status: open
spec_ref: SPEC-0002
step: S1
---

## 문제와 기대 결과
## 예상 해결책
## 수용 기준

- [ ] AC-01 내보내기 파일의 첫 행은 주문 번호 · 주문일 · 상품 수 · 금액 열 이름이다.

## 검증 방법

- AC-01 → SC-01, test: tests/test_export.py::test_header_row

<!-- aw:begin:verify -->
### SC-01 / AC-01 — 이번 달 주문을 내려받는다

- 사전 조건: 이번 달 주문 3건이 있는 테스트 가게 계정으로 로그인했다.
- 절차: 주문 화면에서 내보내기 버튼을 누르고 파일을 연다.
- 기대 결과: 첫 행이 네 열 이름이다.
- 확인 수단: ui
- 판정: not_run
<!-- aw:end:verify -->

## 결정 필요

<!-- aw:begin:decisions -->
없음
<!-- aw:end:decisions -->
```

## 필드

### frontmatter (local 트래커)

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `id` | 예 | `W-NNNN` | local 트래커가 붙인다 |
| `kind` | 예 | 소문자 이름 | `tracker.hierarchy` 의 한 값(기본 `feature` · `task`), 또는 `fix` · `research` 같은 계층 밖 종류 |
| `title` | 예 | 글 | 사용자가 확인할 결과 한 줄 |
| `status` | 예 | `open` · `in_progress` · `done` · `closed` | |
| `parent` | 아니오 | 작업 항목 ID | 정식 상위 관계. 본문에 상위를 적어도 관계는 이 키가 원본이다 |
| `spec_ref` | 아니오 | `SPEC-NNNN` | 이 항목이 나온 명세. 경로를 쓰지 않는다 |
| `step` | 아니오 | `S<n>` | 명세 단계. `spec_ref` 와 함께 쓴다 |
| `labels` | 아니오 | 글 목록 | 트래커 실제 라벨 목록에서 고른다 |
| `depends_on` | 아니오 | 작업 항목 ID 목록 | 먼저 닫혀야 하는 항목. 자기 자신을 넣지 않는다 |
| `refs` | 아니오 | 작업 항목 ID 목록 | 참고 관계. 순서를 정하지 않는다 |
| `route` | 아니오 | `standard` · `direct` · `design` | 감독이 고른 경로 |

### 본문 절

| 절 키 | 필수 | ko-ste-lite 제목 | 내용 |
| --- | --- | --- | --- |
| `problem` | 예 | 문제와 기대 결과 | 지금의 문제와, 끝났을 때 사용자가 확인하는 결과 |
| `scope` | 아니오 | 범위 | 포함 · 제외 |
| `repro` | 아니오 | 재현 | 결함만: 현재 동작 · 기대 동작 · 재현 절차 · 재현 확인(재현 · 원인을 확인했는지 나눠 쓴다) |
| `solution` | 예 | 예상 해결책 | 고칠 위치(`경로:줄`), 새로 만들 것, 재사용할 것 |
| `acceptance` | 예 | 수용 기준 | `- [ ] AC-nn <결과>` 줄 |
| `verification` | 예 | 검증 방법 | 대응 줄과 검증 시나리오 |
| `decisions` | 예 | 결정 필요 | 표식 블록 `decisions` 안의 결정 필요 표 또는 `없음` |
| `evidence` | 아니오 | 근거 | 확인한 사실과 출처 |
| `done_scope` | 아니오 | 완료 범위 | 구현 · 필수 검증 · 머지까지 / 운영 제공까지 / 별도 합의 |
| `screen_draft` | 아니오 | 화면 초안 | 화면 · 모달 · 패널이 바뀌는 항목의 그림. 그림은 표식 블록 `screen-draft` 안에 둔다. analyze 가 쓰고, implement 는 이 그림을 기준으로 만들고, verify 는 화면과 대조한다 |

### 수용 기준 줄

- 꼴: `- [ ] AC-nn <관찰할 수 있는 결과>`. verify 가 확인하면 `- [x]` 로 바꾼다. ID 는 겹치지 않는다.
- 명세에서 나온 항목은 그 단계의 AC 를 같은 ID 로 옮긴다.
- 조사(`research`) 항목의 AC 는 확인한 사실 · 정한 결정 · 남은 불확실성 · 후속 항목일 수 있다.

### 검증 방법 대응 줄

- 꼴: `- AC-nn → <수단>[, <수단>]`. 수단 사이는 `,` 또는 `·` 로 나눈다.
- 수단: `SC-nn`(이 절의 검증 시나리오) · `test[: <테스트 위치>]` · `review[: <확인할 대상>]`.
- 모든 AC 는 수단 하나 이상으로 이어진다.

### 검증 시나리오

- 제목: `### SC-nn / AC-nn[, AC-nn] — <이름>`. 제목의 AC 는 수용 기준에 있어야 한다. 대응 줄의 `AC → SC` 는 그 SC 제목에도 있어야 한다.
- 칸: `- <칸 이름>: <값>` 줄. 값이 여러 줄이면 다음 줄부터 들여 쓴다.

| 칸 키 | 필수 | ko-ste-lite 이름 | 값 |
| --- | --- | --- | --- |
| `precondition` | 예 | 사전 조건 | 데이터 · 계정 · 환경 |
| `procedure` | 예 | 절차 | 번호 목록 또는 한 줄 |
| `expected` | 예 | 기대 결과 | 관찰할 값 |
| `check_by` | 예 | 확인 수단 | `ui` · `store` · `both` |
| `verdict` | 예 | 판정 | `pass` · `fail` · `not_run` · `n/a`. 뒤에 ` — <run · 커밋>` 를 붙일 수 있다 |
| `actual` | 아니오 | 실제 결과 | verify 가 쓴다 |
| `basis` | 아니오 | 근거 | 캡처 · 저장소 값의 위치 |

### 결정 필요 표

- decision/v1 기록 꼴: 열 `id` · `question` · `options` · `recommend` · `rationale` · `outcomes` · `decision`. 선택 열 `owner`(정할 사람의 역할).
- `decision` 칸 꼴: `<답> — <출처>`(예: `2 — 게이트 gate-0003`). 아직 정하지 않았으면 비운다.
- 질문이 없으면 표 대신 `없음`(또는 `none`) 한 줄을 쓴다.

## 규칙

1. 작업 항목 하나는 사람이 확인할 결과 하나다. 기술 단위 · 에이전트 수 · 전달물 수로 나누지 않는다.
2. 본문은 자기완결이다. 본문에 지식 저장소 경로(`specs/` 로 시작하는 경로, `SPEC-NNNN-<slug>.md` · `ADR-NNNN-<slug>.md` 같은 파일 경로)와 명세 ID 를 쓰지 않는다. 명세 연결은 frontmatter `spec_ref` · `step` 으로만 한다.
3. 명세에서 나온 항목은 그 단계 몫만 옮긴다: 목표 → 문제와 기대 결과, 경계 → 범위의 제외, 수용 기준 → AC. 명세가 정한 결정은 결정 필요 표에 다시 넣지 않고 사실로 쓴다. 상위 항목에 있는 결정도 다시 넣지 않는다.
4. 결정 필요 표는 표식 블록 `decisions` 안에만 둔다. 에이전트는 비어 있던 `decision` 칸을 채우고 `D-n` 행을 더할 수 있다. 결정과 어긋나는 AC · 검증 방법은 같은 수정에서 맞춘다.
5. 막는 결정의 `decision` 칸이 모두 채워져야 analyze 가 `done` 을 보고한다. 원인 · 정책 · 우선순위를 지어내지 않고 결정 필요로 묻는다.
6. verify 가 판정을 고치려면 검증 시나리오를 표식 블록 `verify` 안에 둔다. 표식 블록은 begin · end 가 짝을 이루고, 겹치지 않고, 이름마다 한 번만 나온다.
7. 화면 초안 절을 쓰면 그림은 그 절의 표식 블록 `screen-draft` 안에만 둔다. analyze 는 결정이 화면을 바꾸면 이 블록만 고쳐 다시 올린다. 화면 초안을 쓰지 않는 프로젝트는 이 절을 두지 않는다.
8. 기계 표지(`AC-nn`, `SC-nn`, `check_by` · `verdict` 값, `D-n`)는 ASCII 로 쓴다. 칸 이름과 절 제목은 팩 표시 문자열로 써도 된다.
9. 개인정보를 쓰지 않는다. 테스트 계정 이메일은 `example.com` 을 쓴다.
10. 소비자가 위반을 만나면: 러너 · 역할은 그 항목으로 단계를 시작하지 않고, analyze 에게 본문을 고치게 한다. 분해(L2)가 만든 항목이면 L2 로 돌려준다.

검증기가 보는 것: frontmatter 필수 키 · 값 꼴(`validate` 만), 필수 절과 빈 절, AC 줄 꼴과 ID 중복, 대응 줄의 AC · 수단 꼴, 모든 AC 의 검증 수단, SC 제목 · 필수 칸 · `check_by` · `verdict` 값, SC 참조 일치, 표식 블록 짝, 결정 필요 표(decision/v1 `validate_table(require_decision=True)`)가 블록 안에 있는지, 화면 초안 절과 표식 블록 `screen-draft` 의 위치, 지식 저장소 경로 · 명세 ID, 개인정보 꼴. 파일 앞의 HTML 주석 줄은 frontmatter 를 찾기 전에 무시한다.

## 버전

- v1 에서 선택 필드 · 선택 절 · 선택 칸을 더하는 것은 호환된다. 소비자는 모르는 선택 필드 · 절을 무시한다.
- 필수 필드 · 필수 절 · 값의 뜻을 바꾸거나 지우면 v2 다.

## 예시

- 정상: `examples/valid/`
  - `task-from-spec.md` — 명세 단계 S1 에서 나온 항목. 시나리오 2개를 표식 블록 `verify` 안에 두고 `test` · `review` 수단도 쓴다.
  - `fix-defect.md` — 결함 수정 항목. 재현 절이 있고, 결정 칸 하나가 아직 비어 있다.
  - `research-plain-en.md` — plain-en 팩 제목으로 쓴 조사 항목. 모든 AC 를 `review` 로 확인하고, 결정 필요 블록에 `none` 을 쓴다.
  - `screen-draft.md` — 화면이 바뀌는 결함 수정 항목. 선택 절 화면 초안의 표식 블록 `screen-draft` 에 그림을 붙였다.
- 위반: `examples/invalid/`
  - `ac-without-verification.md` — AC-02 에 이어진 검증 수단이 없다.
  - `decisions-outside-block.md` — 결정 필요 표가 표식 블록 밖에 있다.
  - `knowledge-path-in-body.md` — 본문에 명세 파일 경로와 명세 ID 가 있다.
  - `ac-not-checkbox.md` — 수용 기준 줄이 체크박스 꼴이 아니다.
  - `scenario-missing.md` — 대응 줄이 가리키는 SC-02 시나리오가 없다.
  - `step-without-spec-ref.md` — `step` 이 있는데 `spec_ref` 가 없다.
  - `verdict-not-ascii.md` — 판정 값이 기계 표지가 아니다.
  - `screen-draft-outside.md` — 표식 블록 `screen-draft` 가 화면 초안 절 밖에 있다.
