---
name: design-intake
description: 설계 층(L1). 요청에 설계가 필요한지 판정하고(full · none), 외부 설계 도구 세션을 안내하고, 그 산출물을 spec/v1 명세 초안으로 변환 · 검증하고, 사람이 승인한 명세에 번호를 붙여 지식 저장소로 옮긴 뒤 다음 명령(분해 또는 감독)을 알려 준다. 실행 층이 [needs-spec-update] 로 알린 결정이나 drift 판정 결과로 승인된 명세를 고칠 때도 쓴다. 저장 구조 · 모듈 경계 · ADR 후보에 닿는 요청, 감독이 띄운 설계 세션(ROUTE design), 설계 원본 파일을 명세로 들일 때 쓴다. 분해만 필요한 요청과 버그 · 문구 · 설정 변경에는 쓰지 않는다.
---

# design-intake — 설계 판정과 명세 들이기 (L1)

설계 층은 사람과 대화하며 설계를 정하는 긴 세션이다. 리뷰어만 새 컨텍스트에서 돈다. 이 스킬은 판단을 하고, 결정적인 일(변환 · 검증 · 번호 · 이동)은 `aw` CLI 로 한다([docs/cli.md](../../docs/cli.md)).

설계 층과 실행 층은 세 곳에서만 만난다.

| 만나는 곳 | 방향 | 이 스킬의 몫 |
| --- | --- | --- |
| 승인된 명세(`spec/v1`) | 설계 → 실행 | 판정 · 변환 · 이동 · 인계 명령 |
| 구현 준비도 점검 | 실행 analyze 안 | 점검 범위를 정한다([references/execution.md](references/execution.md#구현-준비도-점검)) |
| drift 점검 | 실행 → 설계 | `record-drift` 결과를 받아 명세를 고친다(명세 갱신 절) |

## 언제 쓰나

| 호출 | 하는 일 | 시작 절차 |
| --- | --- | --- |
| 판정 + 세션 | 설계가 필요한지 판정하고, `full` 이면 설계 세션을 연다 | 1 |
| 판정만 | `full` · `none` 과 해당 기준 한 줄만 낸다 | 1 |
| 감독이 띄운 설계 세션 | `ROUTE: design` 기동 명세를 받았다. 판정하지 않는다 | 2 |
| 설계 원본 들이기 | 이미 있는 설계 원본 파일을 명세로 바꾼다 | 4 |
| 인계 명령 | 승인된 명세에서 다음 명령을 만든다 | 8 |
| 명세 갱신 | `[needs-spec-update]` 판정 · drift `ledger-behind` 를 명세에 반영한다 | 명세 갱신 절 |

쓰지 않는 때:

- 버그 수정 · 피드백 · 문구 · 라벨 · 상수 · 설정 변경 · 배치 작업. 판정은 언제나 `none` 이다.
- 작업 항목 여러 개로 나뉘기만 하고 설계 적용 기준(A · B · C)에 닿지 않는다. 설계 대상이 아니다. 일반 분해(상위 항목 → 하위 항목)로 나눈다.
- 남은 것이 실무자의 정책 결정뿐이다. 설계 대화는 실무자 결정을 대신 받을 수 없다. `D-n` 결정 게이트로 보낸다.

## 입력

| 입력 | 꼴 |
| --- | --- |
| 요청 | 요청 원문 파일 경로 또는 글 |
| 기동 명세 | [dispatch/v1](../../contracts/dispatch/v1/README.md) `ROUTE: design` 줄 묶음: `DESIGN_BASIS` · `REQUEST_FILE` · `WORK_DIR` · `WORKSPACE` |
| 설계 원본 | 설계 도구 산출물 파일 하나(작업 폴더 안) |
| 명세 | `SPEC-NNNN` 또는 명세 파일 경로 |
| 갱신 근거 | `[needs-spec-update]` 가 붙은 `D-n` 과 그 판정, 또는 drift 결과 표의 행 |

profile 키: `paths.work_dir` · `paths.specs_dir` · `paths.adr_dir` · `paths.cir_dir` · `time.zone`. 값은 `aw profile show` 로 읽는다.

설계 모델과 effort 를 적용할 새 세션은 [계층별 세션 열기](../../docs/cli.md#계층별-세션-열기)의 `--layer design` 으로 시작한다.

## 절차

### 1. 판정

1. 입력이 기동 명세나 승인된 명세면 판정하지 않고 2 로 간다. 기동 명세가 왔다는 것은 analyze 가 판정했고 사람이 게이트에서 설계 먼저를 골랐다는 뜻이다.
2. [references/criteria.md](references/criteria.md) 의 기준으로 `full` · `none` 을 정한다. 기준을 옮겨 적지 않고 그 파일을 읽는다.
3. 이미 정해진 결정인지 기록 색인으로 확인한다: `aw record adr list --status accepted` · `aw record cir list --status accepted` · `<specs_dir>/_index.md`.
4. `none` 이면 이유와 다음 명령(감독에 요청으로 넘긴다)을 알려 주고 멈춘다.
5. 판정만 호출이면 `full | none — <기준 한 줄>` 을 내고 멈춘다.

### 2. 작업 폴더

1. 기동 명세가 있으면 받은 `WORK_DIR` · `WORKSPACE` 를 그대로 쓴다. 새 slug 를 짓지 않는다. 근거: 설계 뒤 같은 작업 공간 · 작업 폴더로 실행 층에 다시 넘긴다.
2. 기동 명세가 있으면 `REQUEST_FILE` 을 요청 원문으로 쓰고, 첫 답에 `DESIGN_BASIS` 를 한 줄로 보인다.
3. 기동 명세가 없으면 slug(영문 소문자 kebab 2~4낱말)를 정하고 `aw profile show --slug <slug>` 로 작업 폴더를 얻는다. 폴더가 없으면 만든다.
4. 작업 공간의 코드는 읽기만 한다.

### 3. 설계 세션

1. 사람에게 설계 도구 세션을 안내한다. 도구별 시작 명령 · 순서 · 리뷰 설정은 설계 원본 어댑터 문서가 정한다: [egm](../../adapters/design-source/egm/README.md) · [markdown-prd](../../adapters/design-source/markdown-prd/README.md).
2. 세션 동안 [references/session.md](references/session.md) 의 규칙(산출물 위치, 명세 필수 절, 리뷰 상한)을 지킨다.
3. 세션이 끝나면 작업 폴더에 설계 원본 파일 하나가 있다.

### 4. 변환

1. `aw design convert --from <어댑터> <원본> -o <work_dir>/spec.md` 를 돌린다.
2. 종료 `0` 이면 질문이 없고 초안이 검증을 통과했다.
3. 종료 `1` 이면 나온 `Q-n` 줄을 사람에게 한 번에 묻는다. 답에 따라 원본을 고쳐 `--force` 로 다시 변환하거나 초안을 직접 고친다.
4. 종료 `3` 이면 초안이 이미 있다. 덮을지 묻는다.

### 5. 검증

약칭이나 내부 리뷰 ID를 썼으면 [명세의 로컬 표기](../../contracts/spec/v1/README.md#frontmatter)에 `local_aliases`와 `local_id_patterns`를 채운다. 뜻은 팀원이 이해할 공개 문장으로 쓴다. 단계 결과와 AC에서 로컬 ID를 인용한 곳은 내용을 풀어 쓴다.

1. `aw validate spec <work_dir>/spec.md` 가 `OK` 를 낼 때까지 초안을 고친다.
2. 고칠 수 없는 빈 곳은 지어내지 않고 `Q-n` 으로 묻는다.

### 6. 승인 확인

1. 초안 전문을 사람에게 보이고 승인을 묻는다. 승인은 사람이 한다.
2. 승인되면 초안 frontmatter 를 `status: approved` · `approved: <오늘>` 로 바꾸고 `revisions` 에 한 줄 더한다.
3. 결정 필요 표에 행이 남아 있어도 승인할 수 있다. 남은 행은 인계 뒤 실무자에게 한 번에 묻는다(8).
4. 설계 결정 중 구조 결정의 판정 세 조건을 채우는 것은 `record-adr` 에 후보로 제안한다. 명세에는 번호만 쓴다. 사용자가 겪는 규칙은 명세 결정 절에 두고, 구현이 끝난 뒤 `record-cir` 가 CIR 로 남긴다(CIR 은 구현 전에 쓰지 않는다).

### 7. 번호 · 이동

1. `aw spec intake <work_dir>/spec.md [--domain <D>] --slug <slug> --reason "<한 줄>"` 을 돌린다.
2. `SPEC` · `PATH` · `MOVED` · `INDEX` 를 확인한다. `INDEX_FIXED=yes` 면 색인 번호가 파일과 달라 파일 쪽으로 고쳤다고 알린다.
3. 종료 `1` 이면 승인본이 아니다. 6 으로 돌아간다.
4. 설계 원본 · 리뷰 보고서는 작업 폴더에 남는다. 복사본을 두 곳에 두지 않는다.

### 8. 인계 명령

단계 수와 작업 항목 유무로 다음 명령을 고른다. 명세는 지식 저장소 안 절대 경로로 넘긴다. 승인 전 초안이면 6 · 7 부터 한다.

| 명세 | 다음 명령 |
| --- | --- |
| 단계 1개, 작업 항목 없음 | 감독에 명세 경로를 넘긴다. 감독은 작업 항목 없이 analyze 부터 시작한다 |
| 단계 1개, 작업 항목 있음 | 감독에 작업 항목 ID 와 명세 경로를 넘긴다 |
| 단계 2개 이상 | `plan-decompose <SPEC>` — 상위 항목과 지금 착수할 항목을 만들고, 항목마다 감독을 부른다 |
| 단계 2개 이상, 앞 항목이 닫힘 | `plan-decompose <SPEC>` 를 다시 부른다. 선행이 모두 닫힌 항목만 만든다 |

- 계획 모델이나 effort 를 따로 정했으면 `--layer plan` 으로 새 세션을 열 수 있다고 다음 명령과 함께 알린다.
- 결정 필요 표에 행이 남았으면, 인계 뒤 상위 항목 결정 표나 analyze 의 `D-n` 게이트로 실무자에게 한 번에 묻는다고 알린다.
- 연결 필드는 분해 명령이 채운다. 단계 1개면 analyze 가 항목을 만든 뒤 감독이 번호를 알려 주고, 그 번호로 `aw spec link <SPEC> --step S1 --item <ID>` 를 돌린다. 이 번호가 있어야 drift 점검이 전달물을 모은다.

## 명세 갱신

명세는 살아 있는 문서다. 명세의 본문은 이 스킬만 고친다. 들어오는 것과 할 일:

| 들어온 것 | 할 일 |
| --- | --- |
| `[needs-spec-update]` 가 붙은 `D-n` 과 게이트 판정 | 판정을 기준으로 명세의 그 절만 고친다 |
| drift `ledger-behind` 를 사람이 골랐다 | 고칠 문장을 먼저 보이고 확인받은 뒤 고친다 |
| 설계 게이트에서 설계 먼저 | 감독이 이 스킬로 시작하라고 알린다. 절차 2 부터 한다 |
| analyze 가 상위 분해 먼저로 멈췄다 | `plan-decompose` 부터 한다 |

1. 고칠 절과 문장을 사람에게 보인다.
2. 작게 바꾸면 승인본의 그 절을 직접 고친다. 크게 바꾸면 명세를 입력으로 설계 초안을 다시 만들고 4 ~ 7 을 다시 한다.
3. `approved` 를 오늘 날짜로 바꾸고 `revisions` 에 `YYYY-MM-DD <무엇을> — <왜>` 한 줄을 더한다. 버전 관리 이력에 기대지 않는다.
4. `aw validate spec <명세>` 로 확인한다.
5. drift 판정에서 왔으면 `record-drift` 로 그 명세를 다시 점검해 `synced` 로 닫는다.
6. 처음부터 다시 설계하면 새 명세를 만들고 `supersedes` · `superseded_by` 로 잇는다.

## 출력

- 명세([spec/v1](../../contracts/spec/v1/README.md)): `<specs_dir>/[<domain>/]SPEC-NNNN-<slug>.md`, 색인 `<specs_dir>/_index.md`, 작업 폴더의 `MOVED.md`(`MOVED` · `DATE` · `REASON` 세 줄).
- 판정 줄 `full | none — <기준>`, 사람에게 묻는 `Q-n` · `D-n` 줄([decision/v1](../../contracts/decision/v1/README.md)).
- 인계 명령 한 줄과 남은 결정 필요 행 수.

## 하지 않는 것

- 코드를 고치지 않는다. 구현은 실행 층이 한다.
- 명세를 트래커 · 외부 문서 도구에 복사하지 않는다. 작업 항목에 명세 경로 · 로컬 경로를 쓰지 않는다. 지식 저장소로는 복사가 아니라 이동이다.
- 승인을 대신하지 않는다. 실무자 결정을 대신 정하지 않고 권장안만 쓴다.
- 승인 전 산출물을 지식 저장소에 쓰지 않는다.
- 명세에 진행 상태 · 파일 단위 구현 상세를 쓰지 않는다.
- drift 칸(`code_*`)을 쓰지 않는다. drift 판정은 `record-drift` 만 한다.

## 참조

- [references/criteria.md](references/criteria.md) — 설계 적용 기준(원본)
- [references/session.md](references/session.md) — 설계 세션 · 명세 작성 규칙 · 설계 리뷰 상한
- [references/execution.md](references/execution.md) — 설계 게이트, 실행 층에 명세 넘기기, 구현 준비도 점검
- 계약: [spec/v1](../../contracts/spec/v1/README.md) · [decision/v1](../../contracts/decision/v1/README.md) · [dispatch/v1](../../contracts/dispatch/v1/README.md) · [ledger/v1](../../contracts/ledger/v1/README.md)
- 틀: [templates/knowledge/spec.md](../../templates/knowledge/spec.md) · [templates/knowledge/specs-index.md](../../templates/knowledge/specs-index.md)
