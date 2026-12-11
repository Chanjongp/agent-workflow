# egm 설계 원본 어댑터

- 상태: 구현. 변환기 [convert.py](convert.py), 공통 부분 `scripts/awf/specdraft.py`
- 계약: [spec/v1](../../../contracts/spec/v1/README.md)(결과), [decision/v1](../../../contracts/decision/v1/README.md)(`Q-n` 질문 줄)
- 부르는 곳: `aw design convert --from egm <원본> -o <spec 초안>`([docs/cli.md](../../../docs/cli.md)). 스킬은 L1 `design-intake`
- 견본: [examples/complete.md](examples/complete.md)(변환하면 spec/v1 검증 통과) · [examples/missing-sections.md](examples/missing-sections.md)(필수 절이 빠져 `Q-n` 이 나온다)

## 무엇을 하는가

egm 은 공개 도구 [Elephant-Goldfish Model](https://github.com/google/elephant-goldfish-model) 이다. 이 어댑터는 egm 설계 문서 하나를 `spec/v1` 초안 하나로 바꾼다. 결과는 언제나 `status: draft` 다. 승인 · 번호 · 이동은 사람과 L1 이 `aw spec intake` 로 한다.

```text
egm 설계 문서 ──convert(text)──▶ (spec 초안, [Q-n 줄])
                                     │ 질문 없음 → spec/v1 검증 통과
                                     │ 질문 있음 → 사람에게 묻고 원본이나 초안을 고친다
```

## 원본 꼴

egm 설계 문서는 아래 차례다. 이 워크플로는 egm 기본 양식에 명세 필수 절 네 개(수용 기준 · 단계 · 경계 · 결정 필요)를 더해 쓴다. 더한 절의 제목은 한국어 · 영어 둘 다 받는다.

1. `# <제목>` 한 줄
2. 머리 줄: `**Author:**` · `**Status:**` · `**Date:**`, 승인 전 연결 줄
3. 기본 절: Overview · The Problem · Goals · Non-Goals · Open Questions · Critical User Journeys (CUJs) · Technical Plan (Architecture) · Alternatives Considered · Non-Functional Requirements(아래 `###` Additional Resources · Future Improvements)
4. 구현 절: Detailed Implementation Plan(아래 `###` Target Files to Create/Modify · Verification Plan)
5. 더한 절: 수용 기준 · 단계 · 경계 · 결정 필요(실무 확인). 선택으로 정해진 결정 · 용어 · 위험과 대응
6. 꼬리: 가로줄과 `*Drafted with EGM*` 줄, 절마다 안내용 HTML 주석

## 절 대응표

제목은 앞 번호 · 꾸밈 · 대소문자 · 괄호 꼬리(`(Architecture)` · `(CUJs)` · `(실무 확인)`)를 떼고 비교한다. spec 절 키와 style pack 표시 문자열(예: `수용 기준`, `Acceptance`)도 그대로 받는다.

| 원본 절 | spec/v1 절 키 | 필수 | 옮길 때 하는 일 |
| --- | --- | --- | --- |
| Overview | `overview` | 아니오 | 그대로 |
| The Problem · Problem Statement | `problem` | 예 | 그대로 |
| Goals | `goals` | 예 | 그대로 |
| Non-Goals | `non_goals` | 예 | 그대로 |
| Critical User Journeys (CUJs) | `flows` | 아니오 | 그대로(`###` CUJ 묶음 유지) |
| Technical Plan (Architecture) | `tech_plan` | 아니오 | 그대로(코드 펜스 그림 유지) |
| Alternatives Considered | `alternatives` | 예 | 그대로(`###` Alternative 묶음 유지) |
| Non-Functional Requirements | `nfr` | 아니오 | Additional Resources · Future Improvements 하위 절은 뺀다 |
| 수용 기준 · Acceptance Criteria | `acceptance` | 예 | 아래 정리 규칙 1 |
| 단계 · Steps | `steps` | 예 | 아래 정리 규칙 2 |
| 경계 · Boundaries | `boundaries` | 예 | 그대로 |
| 결정 필요(실무 확인) · Decisions Needed | `decisions` | 예 | 아래 정리 규칙 3 |
| Open Questions | `decisions` 또는 `Q-n` | — | 결정 필요 절이 없으면 그 자리가 된다. 결정 필요 절이 있으면 남은 질문마다 `Q-n` |
| 정해진 결정 · Decided | `decided` | 아니오 | 그대로 |
| 용어 · Glossary | `terms` | 아니오 | 그대로 |
| 위험과 대응 · Risks | `risks` | 아니오 | 그대로 |

### 옮기지 않는 것

| 원본 | 이유 |
| --- | --- |
| 머리 줄(작성자 · 상태 · 날짜), 승인 전 연결 줄 | 작성자는 사람 이름이다. 상태는 초안에서 언제나 `draft` 이고, 연결은 승인 뒤 L2 가 채운다 |
| Detailed Implementation Plan · Target Files · Verification Plan | 명세에 파일 단위 구현 상세를 쓰지 않는다(spec/v1 규칙 2). 고칠 파일 · 검증은 작업 항목과 계획이 정한다 |
| Additional Resources · Future Improvements | 참고 자료와 후속 아이디어다. 후속은 명세 밖 작업 항목으로 만든다 |
| HTML 주석 · 가로줄 · `[…]` 자리표시 줄 · 꼬리 표기 줄 | 양식 안내라 내용이 아니다 |

## 정리 규칙

1. **수용 기준**: `- [ ] AC-1 …` · `**AC-01**: …` 같은 줄을 `- AC-01: …` 로 바꾼다. 체크박스(진행 상태)를 지우고 번호를 두 자리로 맞춘다. ID 가 없는 목록 줄에는 비어 있는 다음 번호를 붙인다.
2. **단계**: 단계 표의 열 머리 `사용자가 확인할 결과` · `확인할 AC` · `작업` 을 `확인할 결과` · `AC` · `작업 항목` 으로 바꾼다. 단계 ID 가 `S<n>` 이 아니면(`A` · `B`) 표 순서대로 `S1` · `S2` 로 바꾸고, 선행 칸과 `→` 가 있는 착수 순서 줄도 같이 바꾼다. 작업 항목 칸은 비운다(draft 명세에는 작업 항목을 연결하지 않는다). 비운 칸이 있었으면 `Q-n` 으로 알린다. 단계가 하나뿐이고 AC 칸이 비었으면 모든 AC 를 그 단계에 건다.
3. **결정 필요**: 열 머리 `권장안` 을 `권장` 으로 바꾼다. 선택지 `①… ②…` 를 `1) … / 2) …` 로, 권장 `②` 를 `2` 로 바꾼다. `선택지별 결과` 열이 없으면 `outcome: unstated` 를 쓴다. `결정` 칸이 찬 행은 정해진 결정 표로 옮긴다. 표가 `없음` 이면 그대로 둔다.

## 빠진 절과 Q-n

빈 자리표시자를 쓰지 않는다. 변환기가 채울 수 없는 것은 초안에서 빼고 `Q-n` 질문 줄(decision/v1)로 돌려준다. 질문이 없으면 초안은 spec/v1 검증기를 통과한다.

| 경우 | 질문 |
| --- | --- |
| 필수 절(`problem` · `goals` · `non_goals` · `acceptance` · `steps` · `boundaries` · `decisions` · `alternatives`)이 없거나 비었다 | `Q-n \| 설계 원본에 <절>(<키>) 절이 없다. 어떻게 채울까 \| 1) 설계 세션에서 원본에 쓰고 다시 변환한다 / 2) 이 초안에 직접 쓴다 \| 1 \| …` |
| `# 제목` 줄이 없다 | 제목을 묻는다. frontmatter `title` 이 빠진다 |
| Open Questions 에 남은 질문이 있다 | 질문마다 결정 필요 행(D-n)으로 옮길지 묻는다 |
| 결정 필요 행이 decision/v1 꼴이 아니다(선택지 · 권장) | 그 행을 빼고 묻는다 |
| 단계에 AC 가 없다 · AC 가 어느 단계에도 없다 · 결과 칸이 비었다 | 그 단계 · AC 를 이름으로 묻는다 |
| 원본 단계 표에 작업 항목 번호가 있었다 | 비운 칸을 알리고 승인 뒤 다시 걸지 묻는다 |
| 위 규칙으로도 검증을 통과하지 못했다 | 검증 오류를 묶어 묻는다 |

Open Questions 절이 있고 비어 있으면 열린 질문이 없다는 뜻이다. 이때 결정 필요 절이 없으면 `없음` 을 쓴다. Open Questions 절도 없으면 결정 필요 절을 `Q-n` 으로 묻는다.

## 적용 기준 A · B · C 의 근거를 읽는 곳

L1 은 설계가 필요한지(`full` · `none`)를 세 기준으로 판정한다. egm 문서에서는 아래 절이 근거다. 판정은 스킬(`design-intake`)이 하고, 변환기는 판정하지 않는다.

| 기준 | 뜻 | egm 에서 읽는 곳 |
| --- | --- | --- |
| A 저장 구조 | 새 모델 · 테이블 · 클라이언트 저장소, 또는 저장 구조의 의미(원천 · 단위 · 키)를 바꾼다. 필드 1~2개 추가는 제외 | Technical Plan (Architecture) 의 data structures · 저장소 그림, Detailed Implementation Plan 의 Create 파일 중 모델 · 마이그레이션 |
| B 모듈 경계 | 새 모듈 · 패키지 · 도메인, 모듈 사이 책임 이동 | Technical Plan (Architecture) 의 component mapping · 데이터 흐름 그림 |
| C ADR 후보 | 되돌리는 데 비용이 들고 실제로 검토한 대안이 둘 이상인 구조 결정 | Alternatives Considered(대안 수 · 버린 이유), Non-Functional Requirements 의 Rollout & Rollback(되돌림 비용) |

## 원본 도구 쪽 대응

egm 은 사람이 명령을 입력하는 설계 도구다. L1 연산과 egm 쪽 대응은 아래와 같다.

| L1 연산 | egm 쪽 |
| --- | --- |
| 긴 설계 세션 · 새 컨텍스트 리뷰어 | Elephant 세션 · Goldfish 리뷰어(Elephant-Goldfish Model) |
| 설계 세션 시작 | 사람이 `/egm:egm-brainstorm` 을 입력한다. 프롬프트 첫 줄 `EGM artifact directory: <work_dir>`, 다음 줄에 요청. egm 은 이 줄이 있을 때만 그 폴더에 쓴다 |
| 명령 순서 | brainstorm → `concepts_brief.md`, draft → 작업 중 초안 → 마지막 저장 단계에서 work_dir 의 명세 파일 하나를 직접 지정, review |
| 설계 리뷰 | review 프리셋 Feature spec only(Stage 5~8). 구현 준비도 Stage(implementation-readiness)는 실행 층 analyze 가 작업 항목에 한 번 돌린다 |
| 리뷰 상한 | 1-Audit Convergence Cap 을 켠다. 리뷰 단계마다 재검토 1회, 전체 라운드 상한은 egm 문서 기본값. 상한 뒤 남은 Major 는 결정 필요 · 경계로 옮긴다 |
| 생략 단계 | draft 의 Step 5 Detailed Implementation(파일 단위 상세는 명세에 쓰지 않는다) |
| 큰 갱신 | 승인된 명세를 Context File 로 넣고 work_dir 에서 draft 를 다시 돌린 뒤 다시 변환한다 |
| 스킬 호출 | egm 스킬은 모델이 스킬 도구로 부를 수 없다. 다른 egm 스킬을 이어야 하면 그 스킬 파일을 읽고 같은 세션에서 따른다 |

## 하지 않는 것

- egm 명령을 실행하지 않는다. 명령은 사람이 입력한다.
- 명세를 승인하지 않는다. `status` 는 언제나 `draft` 다.
- 판정 · 결정을 대신하지 않는다. 채울 수 없는 것은 `Q-n` 으로 묻는다.
- 작성자 이름 · 연락처를 옮기지 않는다.
