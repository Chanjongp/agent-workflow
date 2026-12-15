# spec/v1 — 승인된 설계 명세

- 상태: v1 · 생산자: L1 설계(`design-intake`) · 소비자: L2 계획(`plan-decompose`), L3 실행 러너, 역할 analyze · implement(`DESIGN_DOC` 로 받음), L5 기록(drift)
- 검증기: `scripts/awf/contracts/spec.py`

## 목적

명세는 사람이 승인한 설계를 작업 항목으로 나누기 전에 한곳에 고정한다. 이 계약이 없으면 L2 는 어떤 결과를 몇 개의 작업 항목으로 나눌지 알 수 없다. L5 는 코드와 무엇을 비교할지 알 수 없다. 단계 표는 단계 · 수용 기준 · 작업 항목 대응의 원본이다.

## 형식

- 마크다운 파일 하나다. 맨 앞에 frontmatter(`---` 두 줄 사이, `scripts/awf/frontmatter.py` 가 읽는 부분집합)를 두고 그 뒤에 본문을 둔다.
- 본문 절은 `##` 제목으로 나눈다. 제목은 활성 style pack 의 표시 문자열(`[sections.spec]`)이나 ASCII 절 키를 쓴다. 제목 앞 번호(`1.`)는 무시한다. 절 안에서는 `###` 이하 제목을 써도 된다.
- 위치: 승인 전 초안은 `<work_dir>` 에만 둔다. 승인본은 L1 이 번호를 붙여 `<specs_dir>/[<domain>/]SPEC-NNNN-<slug>.md` 로 옮긴다.
- 빈 틀: [templates/knowledge/spec.md](../../../templates/knowledge/spec.md). 색인 틀: [templates/knowledge/specs-index.md](../../../templates/knowledge/specs-index.md).

```markdown
---
id: SPEC-0002
title: 주문 목록 CSV 내보내기
status: approved
approved: 2026-11-04
revisions:
  - 2026-11-02 처음 승인 — 설계 리뷰를 통과했다
  - 2026-11-04 S2 의 기간 기준을 주문일로 고침 — 결제일 기준은 결제 전 주문을 빠뜨린다
items:
  - W-0012
---

## 문제
## 목표
## 목표 아님
## 단계

| 단계 | 확인할 결과 | AC | 선행 | 작업 항목 |
| --- | --- | --- | --- | --- |
| S1 | 운영자가 이번 달 주문을 CSV 로 내려받는다 | AC-01, AC-02 | - | W-0012 |
| S2 | 운영자가 기간을 골라 내려받는다 | AC-03 | S1 | |

## 수용 기준

- AC-01: 내보내기 파일의 첫 행은 주문 번호 · 주문일 · 상품 수 · 금액 열 이름이다.

## 경계
## 결정 필요

없음

## 검토한 대안
```

## 필드

### frontmatter

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `id` | 예 | `SPEC-NNNN` | L1 이 색인의 `next_spec` 으로 붙인다. 한 번 쓴 번호는 다시 쓰지 않는다 |
| `title` | 예 | 글 | 사용자가 얻는 결과로 쓴다 |
| `status` | 예 | `draft` · `approved` · `superseded` · `withdrawn` | |
| `revisions` | 예 | 목록, 항목 꼴 `YYYY-MM-DD <무엇을> — <왜>` | 날짜 순서로 덧붙인다. 고친 내용과 이유를 함께 쓴다 |
| `approved` | 조건 | `YYYY-MM-DD` | `status` 가 `approved` 면 필수다. `draft` 면 쓰지 않는다. 승인본을 고치면 새 날짜로 바꾼다 |
| `domain` | 아니오 | 소문자 이름 | 저장 하위 폴더 이름 |
| `source` | 아니오 | `egm` · `markdown-prd` · `manual` | 변환한 설계 원본의 종류 |
| `source_ref` | 아니오 | 글 | 설계 원본 산출물의 이름(작업 폴더 기준) |
| `work_dir` | 아니오 | 경로 | 초안 · 리뷰 기록이 남은 작업 폴더 |
| `local_aliases` | 아니오 | 글 목록 | 각 줄에 `약칭=공개할 뜻`을 쓴다. 약칭을 중복하거나 뜻에 절대 경로를 넣지 않는다 |
| `local_id_patterns` | 아니오 | 정규식 목록 | 예를 들어 `지적 K[0-9]+`처럼 로컬 ID 전체를 찾는다. 쉼표가 들어가면 여러 줄 목록을 쓴다 |
| `tags` | 아니오 | 글 목록 | 찾기용 |
| `parent` | 아니오 | 작업 항목 ID | 이 명세의 작업 항목들을 묶는 상위 작업 항목 |
| `items` | 아니오 | 작업 항목 ID 목록 | 단계 표 `item` 칸과 같은 집합이다 |
| `followups` | 아니오 | 작업 항목 ID 목록 | 명세 범위 밖으로 나온 후속 작업 항목 |
| `adr` · `cir` | 아니오 | `ADR-NNNN` · `CIR-NNNN` 목록 | 이 명세에서 나온 결정 기록 · 변경 의도 기록. `cir` 는 구현이 끝난 뒤 `record-cir` 가 알려 채운다 |
| `supersedes` | 아니오 | `SPEC-NNNN` 또는 그 목록 | 이 명세가 대체하는 명세 |
| `superseded_by` | 조건 | `SPEC-NNNN` | `status` 가 `superseded` 면 필수다. 다른 상태에서는 쓰지 않는다 |
| `code_sync` · `code_checked` · `code_ref` · `code_note` · `code_anchors` · `code_live` | 아니오 | drift 칸 | L5 만 쓴다. 값 꼴과 필수 조건은 [ledger/v1](../../ledger/v1/README.md) 이 정한다(`code_sync` 가 있으면 `code_checked` · `code_ref` 필수 등) |

작업 항목 ID 는 트래커마다 꼴이 다르다(local 은 `W-NNNN`). 검증기는 경로 · URL 이 아닌지만 본다.

### 본문 절

| 절 키 | 필수 | ko-ste-lite 제목 | 내용 |
| --- | --- | --- | --- |
| `overview` | 아니오 | 개요 | 이 명세가 다루는 것 |
| `problem` | 예 | 문제 | 누가 무엇 때문에 무엇을 못 하는가 |
| `terms` | 아니오 | 용어 | 낯선 용어의 정의 |
| `goals` | 예 | 목표 | 사용자가 얻는 결과 |
| `non_goals` | 예 | 목표 아님 | 이번에 하지 않는 것 |
| `flows` | 아니오 | 핵심 사용자 흐름 | 번호 목록 |
| `tech_plan` | 아니오 | 기술 계획 | 저장 구조 · 모듈 경계 · 외부 호출의 방향 |
| `steps` | 예 | 단계 | 단계 표 |
| `alternatives` | 예 | 검토한 대안 | 대안과 고르지 않은 이유 |
| `nfr` | 아니오 | 비기능 요구사항 | 성능 · 접근성 · 보안 조건과 수치 |
| `risks` | 아니오 | 위험과 대응 | |
| `acceptance` | 예 | 수용 기준 | `AC-nn` 줄 |
| `boundaries` | 예 | 경계 | 다루지 않는 것과 맡는 곳(표 또는 목록) |
| `decided` | 아니오 | 정해진 결정 | 표: `id` · `decision`(결정) · `date`(정한 날) |
| `decisions` | 예 | 결정 필요 | 결정 필요 표 또는 `없음` 한 줄 |

### 수용 기준 줄

- 꼴: `- AC-nn: <관찰할 수 있는 결과>`. ID 는 겹치지 않는다.
- 결과는 화면 · 저장소 값처럼 사람이 관찰할 수 있게 쓴다.

### 단계 표 (`steps`)

| 열 키 | ko-ste-lite 머리 | 값 |
| --- | --- | --- |
| `step` | 단계 | `S<n>`, 겹치지 않는다 |
| `outcome` | 확인할 결과 | 사람이 확인할 결과 한 줄 |
| `ac` | AC | `acceptance` 에 있는 AC ID 목록, 하나 이상 |
| `depends` | 선행 | 표에 있는 단계 ID 목록 또는 `-`. 순환하지 않는다 |
| `item` | 작업 항목 | 작업 항목 ID 하나 또는 비움 |

### 결정 필요 표 (`decisions`)

- decision/v1 기록 표 꼴의 열 `id` · `question` · `options` · `recommend` · `rationale` · `outcomes` 를 쓴다.
- 선택 열 `owner`(정할 사람): 사람 이름이 아니라 역할을 쓴다(예: 운영 담당).
- 질문이 없으면 표 대신 `없음`(또는 `none`) 한 줄을 쓴다.

## 규칙

1. 명세에는 진행 상태를 쓰지 않는다. 체크박스(`- [ ]` · `- [x]`)와 상태 열(`status` · `state`)을 쓰지 않는다. 진행 상태는 작업 항목과 상태 파일이 가진다.
2. 명세에는 파일 단위 구현 상세를 쓰지 않는다. 고칠 파일은 작업 항목과 계획이 정한다.
3. 연결 필드(`parent` · `items` · `followups` · `adr` · `cir` · `supersedes` · `superseded_by`)에는 ID 만 쓴다. 경로 · URL 을 쓰지 않는다.
4. 단계 하나는 사람이 확인할 결과 하나이고, 작업 항목 하나다. 모든 AC 는 적어도 한 단계에 속한다.
5. `draft` 명세에는 작업 항목을 연결하지 않는다. `items` 와 단계 표 `item` 칸을 비운다.
6. 단계 표 `item` 칸과 frontmatter `items` 는 같은 작업 항목 집합이다. 한 작업 항목을 두 단계에 걸지 않는다.
7. 명세의 본문은 L1 만 고친다. 예외: L2 는 연결 필드와 단계 표 `item` 칸을 채운다. L5 는 `code_*` 칸만 쓴다. 다른 층이 명세와 다르게 정하면 그 `D-n` 질문 끝에 `[needs-spec-update]` 표지를 붙여 사람에게 알린다.
8. 승인본을 고칠 때 L1 은 본문을 고치고, `approved` 를 새 날짜로 바꾸고, `revisions` 에 한 줄 더한다. 처음부터 다시 설계하면 새 명세를 만들고 `supersedes` · `superseded_by` 로 잇는다.
9. 같은 결정 ID 를 `decided` 와 `decisions` 에 함께 쓰지 않는다. 명세 안 결정이 ADR 조건을 채우면 따로 기록하고 번호만 `adr` 에 쓴다. 사용자가 겪는 규칙은 명세의 결정 절에 두고, 구현이 끝난 뒤 CIR 로 남기면 번호를 `cir` 에 쓴다.
10. 저장과 이동: L1 은 승인본만 `specs_dir` 로 옮긴다(복사하지 않는다). 작업 폴더의 원래 자리에는 `MOVED.md` 를 남긴다. 꼴은 `KEY: value` 세 줄이다: `MOVED: <새 경로>` · `DATE: YYYY-MM-DD` · `REASON: <한 줄>`.
11. 색인 `<specs_dir>/_index.md`: frontmatter `next_spec`(네 자리 번호)과 표(ID · 제목 · 상태 · 도메인 · 승인일 · 파일)를 둔다. `next_spec` 과 저장된 파일의 가장 큰 번호 + 1 이 다르면 파일 쪽을 따른다.
12. 소비자 L2 는 분해하기 전에 `status: approved`, `approved` 날짜, 단계 절, 결정 필요 절을 확인한다. 하나라도 없으면 분해하지 않고 L1 에 돌려준다. 단계가 하나뿐이면 분해하지 않고 감독에게 바로 넘긴다.
13. 개인정보를 쓰지 않는다. 이메일이 필요하면 `example.com` 을 쓴다.

검증기가 보는 것: frontmatter 필수 키 · 값 꼴, `status` 와 `approved` · `superseded_by` 의 일관성, `revisions` 꼴과 날짜 순서, 연결 필드의 ID 꼴, drift 칸(ledger/v1 `validate_drift_fields`), 필수 절과 빈 절, AC ID 중복, 단계 표 열 · 값, AC 참조와 모든 AC 의 단계 소속, `depends` 참조와 순환, `item` 칸과 `items` 의 일치, 결정 필요 표(decision/v1 `validate_table`), `decided` 와 `decisions` 의 ID 중복, 체크박스 · 상태 열, 개인정보 꼴. 파일 앞의 HTML 주석 줄은 frontmatter 를 찾기 전에 무시한다.

## 버전

- v1 에서 선택 필드 · 선택 절을 더하는 것은 호환된다. 소비자는 모르는 선택 필드 · 절을 무시한다.
- 필수 필드 · 필수 절 · 값의 뜻을 바꾸거나 지우면 v2 다.

## 예시

- 정상: `examples/valid/`
  - `approved-order-export.md` — 승인본. 단계 2개 중 S1 만 작업 항목이 있다. 정해진 결정 표와 정할 사람 열이 있는 결정 필요 표가 있다.
  - `draft-plain-en.md` — plain-en 팩 제목 · 열 머리로 쓴 초안. 결정 필요는 `none` 이다.
  - `superseded-with-drift.md` — 대체된 명세. `superseded_by` 와 L5 의 drift 칸이 있다.
- 위반: `examples/invalid/`
  - `approved-without-date.md` — `status: approved` 인데 `approved` 가 없다.
  - `ac-without-step.md` — AC-03 이 어느 단계에도 속하지 않는다.
  - `depends-unknown-step.md` — S2 의 선행 S3 이 표에 없다.
  - `progress-checkbox.md` — 위험과 대응 절에 체크박스가 있다.
  - `step-item-not-in-items.md` — 단계 표의 W-0013 이 `items` 에 없다.
  - `decision-row-bad.md` — 결정 필요 표의 선택지별 결과가 선택지 2 를 빠뜨렸다.
  - `link-is-path.md` — `items` 와 단계 표에 ID 대신 파일 경로를 썼다.
