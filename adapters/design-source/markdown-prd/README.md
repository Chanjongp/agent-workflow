# markdown-prd 설계 원본 어댑터

- 상태: 구현. 변환기 [convert.py](convert.py), 공통 부분 `scripts/awf/specdraft.py`
- 계약: [spec/v1](../../../contracts/spec/v1/README.md)(결과), [decision/v1](../../../contracts/decision/v1/README.md)(`Q-n` 질문 줄)
- 부르는 곳: `aw design convert --from markdown-prd <원본> -o <spec 초안>`([docs/cli.md](../../../docs/cli.md)). 스킬은 L1 `design-intake`
- 견본: [examples/complete.md](examples/complete.md)(변환하면 spec/v1 검증 통과) · [examples/missing-sections.md](examples/missing-sections.md)(필수 절이 빠져 `Q-n` 이 나온다)

## 무엇을 하는가

사람이나 다른 도구가 쓴 마크다운 PRD(제품 요구사항 문서) 하나를 `spec/v1` 초안 하나로 바꾼다. 결과는 언제나 `status: draft` 다. 승인 · 번호 · 이동은 사람과 L1 이 `aw spec intake` 로 한다.

## 원본 꼴

정해진 양식이 없다. 아래만 가정한다.

1. 제목: frontmatter `title` 또는 첫 `# <제목>` 줄.
2. 절: `##` 제목으로 나눈다. `###` 이하는 그 절 안의 내용이다.
3. 제목 아래 첫 `##` 앞의 글은 개요 후보다. 그중 `키: 값` 꼴 줄(작성자 · 날짜 · 상태)은 버린다.

## 절 대응표

제목은 앞 번호 · 꾸밈 · 대소문자 · 괄호 꼬리를 떼고 비교한다. spec 절 키와 style pack 표시 문자열(예: `문제`, `Problem`)도 그대로 받는다. 같은 spec 절로 가는 원본 절이 여럿이면 첫 절 뒤에 `### <원본 제목>` 을 붙여 잇는다.

| 원본 절(예) | spec/v1 절 키 | 필수 |
| --- | --- | --- |
| 개요 · 요약 · Summary · 배경 · Background · Context · 소개 | `overview` | 아니오 |
| 문제 · 문제 정의 · Problem Statement · 현재 문제 · Pain Points | `problem` | 예 |
| 목표 · Goals · Objectives · 성공 지표 · Success Metrics · 요구사항 · Requirements | `goals` | 예 |
| 목표 아님 · Non-goals · 하지 않을 것 | `non_goals` | 예 |
| 경계 · 범위 밖 · Out of Scope | `boundaries` | 예 |
| 사용자 스토리 · User Stories · 사용자 흐름 · Use Cases · 시나리오 | `flows` | 아니오 |
| 기술 계획 · 기술 설계 · Design · 아키텍처 · 데이터 모델 | `tech_plan` | 아니오 |
| 단계 · 마일스톤 · Milestones · Phases · 릴리스 계획 | `steps` | 예 |
| 수용 기준 · 인수 조건 · Acceptance Criteria · 완료 조건 · Definition of Done | `acceptance` | 예 |
| 검토한 대안 · 대안 · Alternatives | `alternatives` | 예 |
| 비기능 요구사항 · Non-Functional Requirements | `nfr` | 아니오 |
| 위험 · 위험과 대응 · Risks | `risks` | 아니오 |
| 용어 · 정의 · Glossary | `terms` | 아니오 |
| 결정 필요 · 미결 사항 · 열린 질문 · Open Questions · 확인 필요 | `decisions` | 예 |
| 정해진 결정 · 결정 사항 · Decisions Made | `decided` | 아니오 |

### 옮기지 않는 것

| 원본 | 이유 |
| --- | --- |
| 구현 · 구현 계획 · 작업 목록 · Tasks · 테스트 계획 | 명세에 파일 단위 구현 상세를 쓰지 않는다(spec/v1 규칙 2) |
| 참고 · 부록 · 변경 이력 | 내용이 아니라 참고 자료 · 이력이다 |
| 대응표에 없는 절 | 어느 spec 절인지 알 수 없다. 필요하면 대응표에 더한다 |
| 머리의 `키: 값` 줄 | 작성자는 사람 이름이다 |

## 정리 규칙

[egm 어댑터의 정리 규칙](../egm/README.md#정리-규칙)과 같다(공통 부분이 한다). PRD 에서 자주 나오는 꼴만 더 적는다.

1. **수용 기준이 ID 없는 목록**이면 나온 순서대로 `AC-01` · `AC-02` 를 붙인다.
2. **단계가 표가 아니라 목록**이면 목록 줄 하나를 단계 하나로 본다. 줄의 `S<n>:` 머리를 단계 ID 로, 괄호 안 AC ID 를 AC 칸으로, `(선행: S1)` 을 선행 칸으로 옮기고 나머지를 확인할 결과로 쓴다. 예: `1. S2: 운영자가 기간을 골라 내려받는다 (AC-03) (선행: S1)`.
3. **결정 필요가 목록**이면 줄마다 `Q-n` 으로 묻는다(선택지 · 권장 · 선택지별 결과가 없어 decision/v1 표로 옮길 수 없다). `없음` · `None` 한 줄이면 `없음` 을 쓴다.

## 빠진 절과 Q-n

[egm 어댑터의 표](../egm/README.md#빠진-절과-q-n)와 같다. 질문이 없으면 초안은 spec/v1 검증기를 통과한다.

## 적용 기준 A · B · C 의 근거를 읽는 곳

| 기준 | 뜻 | PRD 에서 읽는 곳 |
| --- | --- | --- |
| A 저장 구조 | 새 모델 · 테이블 · 클라이언트 저장소, 또는 저장 구조의 의미를 바꾼다 | 기술 설계 · 데이터 모델 절, 요구사항 중 저장 · 이관 요구 |
| B 모듈 경계 | 새 모듈 · 패키지 · 도메인, 모듈 사이 책임 이동 | 기술 설계 · 아키텍처 절, 범위 밖 · 경계 절의 맡는 곳 |
| C ADR 후보 | 되돌리는 데 비용이 들고 실제로 검토한 대안이 둘 이상인 구조 결정 | 대안 절(대안 수 · 버린 이유), 위험 절의 되돌림 · 이관 비용 |

PRD 에 기술 설계 절이 없으면 A · B 의 근거가 없다. 이때 스킬은 판정을 지어내지 않고 코드 · 사람에게 확인한다.

## 하지 않는 것

- 명세를 승인하지 않는다. `status` 는 언제나 `draft` 다.
- 판정 · 결정을 대신하지 않는다. 채울 수 없는 것은 `Q-n` 으로 묻는다.
- 작성자 이름 · 연락처를 옮기지 않는다.
