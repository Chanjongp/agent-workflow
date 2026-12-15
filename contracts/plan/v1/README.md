# plan/v1 — 구현 계획과 작업 목록

- 상태: v1 · 생산자: 역할 analyze · 소비자: L4 감독(approval 게이트), 역할 implement · verify, L3 실행 러너
- 검증기: `scripts/awf/contracts/plan.py` — `validate`(계획 하나) · `validate_against`(계획 ↔ 작업 항목 AC 대응)

## 목적

계획은 사람이 구현을 승인하기 전에 무엇을 어떻게 고칠지 보여 준다. 이 계약이 없으면 approval 게이트는 판단할 근거가 없다. implement 는 작업 단위를 모르고, verify 는 어느 작업을 체크할지 모른다. 작업 목록의 `T-nn` ↔ `AC-nn` 대응이 수용 기준을 빠뜨리지 않았다는 증거다.

## 형식

- 마크다운. analyze 가 `<work_dir>/plan.md` 하나에 쓴다.
- 트래커에는 첫 줄이 `<!-- aw:plan -->` 인 기록(댓글) 하나로 게시한다. 계획을 고치면 그 기록을 고친다. 새 기록을 더하지 않는다.
- 절은 `##` 제목으로 나눈다. 제목은 활성 style pack 의 표시 문자열(`[sections.plan]`)이나 ASCII 절 키를 쓴다.

```markdown
<!-- aw:plan -->
## 구현 계획

- 고칠 위치: `src/auth/messages.py:12`
- 재사용할 것: 실패 문구 표의 키 구조
- 접근: 실패 이유별로 문구 키를 나눈다.
- 위험과 대안: 문구가 계정 유무를 드러낼 수 있다. 두 문구의 첫 문장을 같게 둔다.
- 테스트 계획: 문구 단위 테스트 1개, SC-01 화면 확인.

## 작업 목록

- [ ] T-01: 비밀번호 실패 문구에 다시 입력과 재설정 안내를 넣는다 (AC-01)
- [ ] T-02: 실패 문구가 계정 유무를 드러내지 않는지 확인하는 테스트를 더한다 (AC-02)

## 변경 기록

- change 2026-11-12: D-1 답(잠김 안내 따로)을 접근에 넣음
- verify run-1 2026-11-13: T-01, T-02 — local:items/W-0004.md#SC-01
```

## 필드

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| 표식 `<!-- aw:plan -->` | 트래커 기록만 | 고정 문자열 | 내용 줄보다 먼저 둔다. 한 번만 쓴다 |
| 절 `plan` (구현 계획) | 예 | 목록 | 비어 있지 않다. 아래 다섯 항목을 쓴다 |
| 절 `tasks` (작업 목록) | 예 | 작업 줄 | 작업 줄이 하나 이상 있다 |
| 절 `changes` (변경 기록) | 아니오 | 변경 줄 · verify 줄 | 덧붙이기만 한다 |

`plan` 절 항목(라벨 줄, 검증기는 내용을 보지 않는다):

| 항목 | 내용 |
| --- | --- |
| 고칠 위치 | `경로:줄` 목록 |
| 새로 만들 것 · 재사용할 것 | 새 파일 · 함수와 재사용할 기존 자산 |
| 접근 | 바꾸는 방법 |
| 위험과 대안 | 위험과, 위험이 생기면 바꿀 방법 |
| 테스트 계획 | 단위 테스트와 검증 시나리오(SC-nn) |

줄 꼴:

| 줄 | 꼴 | 규칙 |
| --- | --- | --- |
| 작업 | `- [ ] T-nn: <행동> (AC-nn[, AC-nn])` | `T-nn` 은 겹치지 않는다. 괄호 안 AC 가 하나 이상이다. verify 가 확인하면 `- [x]` |
| 계획 수정 | `- change YYYY-MM-DD: <한 줄>` | 계획을 고칠 때마다 한 줄 |
| 검증 기록 | `- verify run-<n> YYYY-MM-DD: <T 목록> — <기록 위치>` | T 목록의 작업은 작업 목록에 있다 |

## 규칙

1. 모든 작업 항목 AC 는 적어도 한 `T-nn` 에 걸린다. `T-nn` 은 작업 항목에 없는 AC 를 가리키지 않는다. 파일 하나로는 작업 항목의 AC 를 모르므로 이 검사는 `validate_against(plan_text, work_item_text)` 가 한다.
2. 작업 하나에는 주된 행동 하나를 둔다. 작업은 검증할 수 있는 단위로 나눈다.
3. 계획에 명세 경로를 쓰지 않는다. implement 는 명세를 `role-input` 의 `DESIGN_DOC` 로 받는다. 로컬 계획에는 명세 ID를 쓸 수 있다. 원격 게시본은 명세 ID 줄을 빼고 [공개 글 검사](../../tracker/v1/README.md#원격-게시)를 거친다. 로컬 계획과 구형 기록은 그대로 읽는다.
4. approval 게이트에서 사람이 `revise-plan` 을 고르면 analyze 가 계획을 고치고 `change` 줄을 더한다. 구현 중 결정이 계획을 바꿀 때도 같다.
5. verify 는 확인을 마친 작업을 `- [x]` 로 바꾸고 `verify run-<n>` 줄을 맨 아래에 더한다. verify 는 계획의 다른 줄을 고치지 않는다.
6. 개인정보를 쓰지 않는다.
7. 소비자가 위반을 만나면: 감독은 approval 게이트를 만들지 않고 러너를 거쳐 analyze 에게 계획을 다시 받는다.

검증기가 보는 것: 표식 위치, 필수 절과 빈 절, 작업 줄 꼴 · ID 중복 · AC 참조, 변경 줄 꼴과 verify 줄의 T 참조, 명세 경로, 개인정보 꼴. `validate_against` 는 T ↔ AC 대응을 본다.

## 버전

- v1 에서 선택 절 · 줄 종류를 더하는 것은 호환된다. 소비자는 모르는 선택 절을 무시한다.
- 필수 절 · 줄 꼴 · 값의 뜻을 바꾸거나 지우면 v2 다.

## 예시

- 정상: `examples/valid/`
  - `plan-file.md` — `<work_dir>/plan.md` 꼴. 작업 3개가 AC-01 · AC-02 를 맡고 `change` 줄이 있다.
  - `tracker-record.md` — 트래커 기록 꼴. 첫 줄 표식, 체크한 작업, `verify run-1` 줄이 있다.
  - `plain-en.md` — plain-en 팩 제목. 작업 하나가 AC 두 개를 맡고 변경 기록 절이 없다.
- 위반: `examples/invalid/`
  - `task-without-ac.md` — T-02 가 가리키는 AC 가 없다.
  - `duplicate-task-id.md` — T-01 이 두 번 나온다.
  - `spec-path.md` — 계획에 명세 파일 경로를 썼다.
  - `missing-tasks-section.md` — 작업 목록 절이 없다.
  - `verify-unknown-task.md` — verify 줄이 작업 목록에 없는 T-03 을 가리킨다.
  - `marker-not-first.md` — 계획 표식이 본문 중간에 있다.
- 짝 검사: `tests/test_plan_against_item.py` 가 정상 계획 예시와 정상 작업 항목 예시를 짝지어 `validate_against` 를 확인한다.
