# agent-workflow 개요

이 문서는 계층 · 경로 · 계약 · 가로 공통 규칙을 한곳에 모은 설명이다. 세부 형식은 `contracts/<이름>/v1/README.md` 가 정한다. 이 문서와 계약 문서가 다르면 계약 문서를 따른다.

## 1. 무엇을 하는가

사람의 요청 하나를 설계 → 계획 → 구현 → 전달 → 검증 → 머지까지 잇는 에이전트 워크플로다.

- 사람은 결정 · 승인 · 보안 확인 · 머지에서만 개입한다.
- 에이전트끼리는 대화가 아니라 **계약**(버전 붙은 형식)으로 넘긴다. 계약만 지키면 어떤 도구 · 모델의 산출물도 그 계층에 들어간다.
- 프로젝트마다 다른 값(명령, 경로, 검사, 위험 영역)은 `profile/v1` 하나에 모은다. 계층 문서와 스킬에는 프로젝트 값을 쓰지 않는다.
- 도구마다 다른 기능(오케스트레이터, 런타임, 트래커, 설계 도구)은 어댑터 뒤에 둔다.

## 2. 계층

```text
 외부 설계 산출물 ─ design-source 어댑터 ─▶ L1 설계 ── spec ──▶ L2 계획 ── work-item ──▶ L3 실행 러너
                                          판정·변환·저장          분해·작성              상태·되돌림·검사 게이트
                                            ▲                                            리뷰 자동 판정·머지 전 정렬
                                            │ drift 결과                                   │ role-input ▼ ▲ stage-report
                                            │                                    L3a 단계 역할: analyze · implement · ship · verify
                                         L5 기록 ◀──────── ledger ─────────────── L3
                                         ADR·CIR·drift                              │ dispatch(완료 보고) + decision·gate card
                                                                                    ▼ ▲ dispatch(기동 명세 · 후속 메시지 · 판정 답)
                                                                    L4 감독: 경로 · 판단 슬롯 · 게이트 인박스 · 머지 대기열 · 인계 · 생존 감시
                                                                                    │ backend
                                                                       오케스트레이터 어댑터(inline · orca)
 가로 공통: profile · state · handoff · guard-policy · tracker · runtime · style pack
```

| 계층 | 하는 일 | 받는 것 | 내는 것 | 스킬 |
| --- | --- | --- | --- | --- |
| L1 설계 | 설계가 필요한지 판정한다(`full` · `none`). 외부 산출물을 `spec/v1` 로 변환 · 검증하고 번호를 붙여 `specs_dir` 로 옮긴다. 작업 폴더에는 MOVED 표지를 남긴다. 다음 명령(분해)을 알려 준다 | 외부 설계 산출물, DESIGN 게이트 판정 | `spec/v1` | `design-intake` |
| L2 계획 | 단계가 둘 이상인 명세를 작업 항목으로 나눈다. 계층 규칙(`tracker.hierarchy`)을 적용하고, AC · 결정 필요 표를 옮기고, 명세의 연결 필드를 채운다 | `spec/v1` | `work-item/v1` | `plan-decompose` |
| L3 실행 러너 | 작업 항목 하나의 단계를 잇는다. 상태 · 재개 재판정 · 되돌림 계수 · 검사 게이트 · 리뷰 자동 판정 · 결정 기록 · 카드 작성 · 머지 전 정렬 · ledger 를 맡는다. 코드를 고치지 않는다 | `dispatch` 기동 명세, 판정 답 | `dispatch` 완료 보고, `decision/v1` + card, `ledger/v1` | `run-item` |
| L3a 단계 역할 | 한 단계만 한다. 상태 · 인계 파일 · 입력 줄만으로 새로 띄워도 이어 간다 | `role-input/v1`, `plan/v1` | `stage-report/v1`, `plan/v1`(analyze) | `stage-analyze` · `stage-implement` · `stage-ship` · `stage-verify` |
| L4 감독 | 경로를 고르고, 판단 슬롯 안에서 러너를 띄우고, 게이트를 만들고 순서를 매기고, 승인 · 보안 · 머지 게이트를 운영한다. 인계와 생존 감시를 맡는다. 사람이 정할 것을 대신 정하지 않는다 | 요청, `dispatch` 완료 보고, 질문 | `gate/v1`, `dispatch` 기동 명세 · 후속 메시지 | `supervise` |
| L5 기록 | ADR(구조 결정) · CIR(구현이 끝난 변경의 의도)이 필요한지 판정하고(세 조건, 제안 먼저) 번호 · supersede 를 관리한다. 명세와 코드의 어긋남(drift)을 판정 6종으로 기록하고 결과를 L1 에 넘긴다. 판정된 게이트로 자동 판정 정책을 재생하고 반복 지적을 검증기 후보로 낸다([ADR 0034](adr/0034-gate-eval-and-host-bindings.md)) | 모든 계약 | `ledger/v1`, ADR · CIR, eval 보고서 · 검증기 후보 | `record-adr` · `record-cir` · `record-drift` · `record-eval` |

### 책임 경계

- 감독(L4)은 되돌림 회차를 세지 않는다. 회차의 원본은 상태 파일 `rollbacks.<키>` 이고 러너(L3)가 센다.
- 러너(L3)는 코드 · 트래커 본문을 직접 고치지 않는다. 역할을 띄워 고치게 한다.
- 역할(L3a)은 다른 역할을 부르지 않고, 상태 파일을 쓰지 않는다(읽기만).
- 명세(`spec/v1`)는 L1 만 고친다. 다른 층이 명세와 다른 판정을 하면 `[needs-spec-update]` 표지로 사람에게 알린다.
- drift 판정은 L5 만 한다.

## 3. 경로

감독은 요청마다 경로 하나를 고르고, 그 이유를 요청 파일 첫 줄(`ROUTE:` 줄)에 남긴다.

| 경로 | 고르는 조건 | 흐름 |
| --- | --- | --- |
| `standard` | 기본 | analyze(작업 항목 게시 + 계획) → **approval** 게이트 → 러너(workspace → implement → checks → ship → verify) → **security** 게이트 → **merge** 게이트 → done |
| `direct` | 작은 수정(문구 · 사용성 · 작은 결함)이고, 바뀔 곳이 `routes.risk_areas` 에 닿지 않고, 결정할 정책이 없다 | 러너 하나가 analyze(분석 문서) → implement → checks → ship → verify 를 잇는다. approval 게이트가 없다. 중간에 위험 영역에 닿으면 러너가 경로 전환을 묻는다 |
| `design` | analyze 가 `DESIGN` 을 보고했다(저장 구조 · 모듈 경계 · ADR 후보 중 하나) | **design** 게이트 → L1 설계 세션 → `spec/v1` 승인 → 단계가 둘 이상이면 L2 분해 → 작업 항목마다 `standard` |
| `ui-design` | 예약(v2). v1 에서는 고르지 않는다 | — |

- `routes.risk_areas` 의 기본값: `schema` · `auth` · `pii` · `external-call` · `api-contract`.
- 판단 슬롯: 사람 판단이 필요한 작업 항목은 `limits.judgment_slots` 개까지만 동시에 진행하고, 넘치면 대기 작업으로 둔다. `exempt` 표지(간단한 작업, 배치 작업)는 슬롯을 쓰지 않는다. 다만 판단 게이트(decision · input · review · design)가 pending 인 동안은 쓴다. approval 게이트를 기다리는 항목도 슬롯을 쓰지 않는다.

## 4. 한 작업 항목의 흐름 (standard)

```text
요청 ─▶ L4 경로 판단 ─▶ analyze ──(needs_decision)──▶ decision 게이트 ──▶ analyze 재개
                          │ done(계획 포함)
                          ▼
                     approval 게이트 ── revise-plan ──▶ analyze(계획 수정)
                          │ approve
                          ▼
             L3 러너: workspace ▶ implement ▶ checks ▶ ship ▶ verify
                          ▲         │fail       │R-n      │failed
                          └─ 되돌림(rollbacks.checks · review · verify · decision, 상한 limits.rollback_max)
                          │ done
                          ▼
                     security 게이트 ── needs-fix ──▶ 러너 후속(security-fix)
                          │ ok
                          ▼
             (충돌 · 뒤처짐이면 러너가 머지 전 정렬) ▶ merge 게이트 ▶ done
```

1. analyze 역할은 작업 항목을 쓰고(트래커 게시), 막는 결정(`D-n`)을 묻고, 계획(`plan/v1`)을 쓴다.
2. 감독은 계획을 approval 게이트로 사람에게 보인다. 사람이 승인하면 감독은 러너를 띄운다.
3. 러너는 작업 공간을 만들고 implement 를 띄운다. implement 보고의 `CHECKS` 로 검사 게이트를 판정한다. 통과하면 ship 을 띄운다.
4. ship 은 리뷰를 받고 커밋 · 전달물(PR · patch · push)을 만든다. 리뷰 지적(`R-n`)은 러너가 자동 판정한다(9절). 전달물을 만든 뒤 Claude 가 전달물을 다시 리뷰하고 ship 이 지적을 전달물 코멘트로 단다(게이트가 아니다, [ADR 0028](adr/0028-change-review.md)).
5. verify 는 수용 기준(AC)을 검증 시나리오(SC)로 확인하고 기록한다. 실패면 되돌림이다.
6. 러너가 완료를 보고하면 감독은 security 게이트 → merge 게이트를 연다. 머지는 사람이 한다(`auto_merge.enabled` 가 켜져 있고 조건을 모두 만족하면 감독이 머지할 수 있다. 기본은 꺼짐).

## 5. 계약

계약은 16개다. 각 계약은 생산자와 소비자가 정해져 있다. 상세는 [contracts/README.md](../contracts/README.md).

| 묶음 | 계약 |
| --- | --- |
| 산출물 | `spec` · `work-item` · `plan` |
| 계층 사이 메시지 | `role-input` · `stage-report` · `decision` · `gate` · `dispatch` |
| 상태 · 기록 | `state` · `handoff` · `ledger` |
| 정책 · 설정 | `guard-policy` · `profile` |
| 어댑터 연산 | `backend` · `runtime` · `tracker` |

### 최소 구성

계약 16개를 모두 알아야 쓸 수 있는 것은 아니다. 작업 항목 하나를 사람이 직접 지켜보며 돌리는 최소 구성은 계약 6개만 쓴다.

`profile` → `work-item` → `role-input` → `stage-report` → `state` → `ledger`

설계 층(`spec`), 게이트 인박스(`gate` · `dispatch` · `backend`), 인계(`handoff`)는 규모가 커질 때 더한다.

## 6. 가로 공통 규칙

### 기계 표지와 사람 글

- 계약 안의 기계 표지는 ASCII 만 쓴다: `STATUS: done`, `AC-01`, `D-1: 2`, `[defect/Major]`.
- 사람에게 보이는 글(단계 이름 ①, 절 제목, 게이트 이름)은 style pack 이 바꿔 보여 준다. 기본 팩은 `ko-ste-lite`.
- 마크다운 계약의 절 제목은 활성 팩의 표시 문자열이나 ASCII 절 키 둘 다 받는다.

### ID 꼴

| 대상 | 꼴 | 예 |
| --- | --- | --- |
| 명세 | `SPEC-NNNN` | `SPEC-0003` |
| 작업 항목(local 트래커) | `W-NNNN` | `W-0012` |
| 작업 항목 키(항목 없는 경로) | `new-<slug>` | `new-fix-login-copy` |
| 전달물(local 트래커) | `C-NNNN` | `C-0004` |
| 수용 기준 · 검증 시나리오 · 계획 작업 | `AC-nn` · `SC-nn` · `T-nn` | `AC-01` |
| 결정 질문 | `D-n` · `Q-n` · `R-n` · `DESIGN` | `D-2` |
| 명세 단계 | `S<n>` | `S2` |
| ADR · CIR | `ADR-NNNN` · `CIR-NNNN` | `ADR-0007` |
| Run · Task · 게이트 · 질문 묶음(inline) | `run-<시각>` · `task-NNNN` · `gate-NNNN` · `ask-NNNN` | `gate-0004` |
| 워커 · 메시지(inline) | `wrk-NNNN` · `msg-NNNN` | `msg-0012` |
| 트래커 기록(local, 댓글에 해당) | `REC-NNNN` | `REC-0031` |

### 저장 위치

| 키 | 담는 것 | 기본값 |
| --- | --- | --- |
| `paths.knowledge_dir` | 명세 · ADR · CIR (오래 남는 지식) | `~/notes/{project}` |
| `paths.work_dir` | 작업 항목별 산출물(요청 원문, 분석, 계획, 인계 파일, ledger) | `~/work/{project}/{slug}` |
| `paths.state_dir` | 상태 · Run · 게이트 · local 트래커 | `~/.local/state/agent-workflow/{project}` |

`work_dir` · `state_dir` 는 작업 공간(worktree) 밖에 둔다. 작업 공간을 지우면 그 안의 산출물도 사라지기 때문이다.

### 인계 (context handoff)

- 감독 · 러너 · 역할 세 층 모두, 컨텍스트 사용률이 `limits.handoff_context_pct` 에 이르면 끊기 좋은 지점에서 인계 파일(`handoff/v1`)을 쓰고 새 세션이 잇는다.
- 역할에만 토큰 상한(`limits.subagent_handoff_tokens`)을 더 둔다. 역할의 사용량은 호출 수 × 컨텍스트 크기로 늘기 때문이다.
- 세션이 재는 것을 놓쳐도 런타임 어댑터의 인계 훅이 도구 호출 몇 번마다 재고, 기준을 넘으면 인계 지시를 넣는다([ADR 0016](adr/0016-handoff-hook.md)). 문서 규칙만으로는 재지 않는 일이 생겼기 때문이다.
- 결정 질문이 열려 있으면 인계하지 않고 `needs_decision` 으로 끝낸다.
- 측정에 실패하면 계속 일하고 보고에 남긴다. 방금 뜬 세션이 기준을 넘었다고 나오면 측정을 의심한다.
- 연쇄 인계 가드: 같은 단계 · 회차의 인계 파일이 `limits.handoff_max_per_stage_round` 개면 더 인계하지 않고 묻는다(`handoff-limit` 게이트).

### 쓰기 가드

- 역할마다 할 수 있는 행위가 `guard-policy/v1` 허용표로 정해져 있다. 예: implement 는 커밋 · push 를 못 하고, ship 은 코드를 고치지 못한다.
- 트래커 쓰기는 쓰기 래퍼로만 한다. 본문은 표식 블록(`<!-- aw:begin:<name> -->` ~ `<!-- aw:end:<name> -->`) 안만 고치고, 받은 원본과 비교해 사람이 쓴 줄을 지킨다. 갱신 시각이 받은 값과 다르면 거부한다.

### 개인정보

- 인계 파일 · ledger · 게이트 질문에 사람 이름 · 연락처 · 식별번호 · 계좌를 쓰지 않는다. ID 나 가린 값을 쓴다.
- 화면 캡처 전에 개인정보 칸을 가린다(`verify.mask_before_capture`).
- 고객 데이터 원문 파일은 받은 경로만 연다.

### 기본값과 근거

운영 규칙의 숫자는 profile 기본값과 근거 한 줄로 둔다. 숫자는 프로젝트가 바꿀 수 있다.

| 키 | 기본값 | 근거 |
| --- | --- | --- |
| `limits.judgment_slots` | 5 | 사람이 한 번에 맥락을 유지할 수 있는 판단 수에 맞춘다 |
| `limits.handoff_context_pct` | 40 | 컨텍스트가 길어지면 지시를 놓치는 일이 늘어난다 |
| `limits.rollback_max` | 2 | 같은 실패가 세 번째 나면 구현이 아니라 요구사항 · 환경 문제일 가능성이 크다 |
| `limits.review_followup_round` | 3 | 리뷰 세 번째 회차부터 Minor · Nit 은 후속 후보로 넘겨 끝없는 리뷰를 막는다 |
| `limits.report_max_lines` | 40 | 보고가 길면 러너 컨텍스트를 빨리 채운다 |
| `auto_merge.enabled` | false | 머지는 되돌리기 비싼 행위라 사람이 기본으로 한다 |
| verify 판정 근거 | 화면 문자열이 아니라 DOM · 저장소 값 | 화면 표시만 보면 서식 차이로 오판한다 |

## 7. 어댑터

| 종류 | 구현 | 문서만 |
| --- | --- | --- |
| 오케스트레이터(`backend/v1`) | `inline`: 같은 세션이 감독 · 러너를 하고 역할은 서브에이전트. Run · Task · 게이트 · 메시지는 `state_dir` 의 파일. `orca`: 러너를 orca 워커 세션으로 띄우고 감독은 메일로 깨어난다. 새 감독 세션 띄우기 · 닫기(runtime/v1 세션 연산)도 낸다([ADR 0013](adr/0013-orca-orchestrator.md)) | — |
| 런타임(`runtime/v1`) | `claude-code` · `codex`: 역할 정의 생성, 실행 · 재개, 모델 등급, 컨텍스트 측정, 쓰기 가드 | — |
| 트래커(`tracker/v1`) | `local`: 작업 항목 · 전달물 · 기록을 마크다운 파일로 | `github`: 이슈 갱신 · 전달물 생성 · 리뷰 기록 · 검사 상태 조회(ADR 0015 · 0031) |
| 설계 원본 | `egm` · `markdown-prd`: 변환 대응표 + 변환기 | — |
| 호스트(eval 바인딩) | `orca-bot`: 봇 자동화를 만들고 · 바꾸고 · 지운다. `cron`: crontab 줄을 사람에게 준다([ADR 0034](adr/0034-gate-eval-and-host-bindings.md), [인터페이스](../adapters/host/README.md)) | — |

## 8. 결정 질문과 게이트

- 역할이 사람에게 물을 것은 `decision/v1` 줄로 보고한다: `ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과`.
- ID 종류: `D-n`(정책 · 요구사항), `Q-n`(입력 부족, 러너의 상한 · 충돌 질문 포함), `R-n`(리뷰 지적), `DESIGN`(설계 먼저 판정, analyze 만, 혼자).
- 러너는 질문마다 카드(card: done · why_ask · evidence · rollbacks · 선택 auto_handled · review)를 붙여 감독에게 보낸다. R 질문 카드의 `review` 줄(리뷰 회차 · 출처)은 게이트 칸으로 옮겨진다([ADR 0035](adr/0035-review-gate-round-and-origin.md)). 근거가 모자라면 게이트를 만들기 **전에** 러너가 역할에게 근거를 더 받는다. 감독은 답을 기다리는 쪽에 판정 말고는 메시지를 보내지 않는다.
- 감독은 질문 하나에 게이트 하나를 만든다. 같은 질문 묶음(같은 `qid`)은 모두 풀린 뒤 답을 한 번에 돌려준다.
- 인박스 순위: 기한 임박(`due_soon`) → 기다리는 워커(`worker_waiting`) → 사람 확인(`human_check`: approval · security · merge). 같은 순위는 기한 → 만든 시각 순.

## 9. 리뷰 지적 자동 판정

러너는 ship 이 올린 `R-n` 을 아래 표의 위에서부터 처음 맞는 행으로 판정한다. `r` = 상태의 `rollbacks.review`.

| 순서 | 조건 | 판정 |
| --- | --- | --- |
| 1 | `[분류/심각도]` 머리가 없거나 모르는 분류 | ship 에 한 번 다시 받는다. 그래도 없으면 게이트 |
| 2 | 리뷰 회차 ≥ `limits.review_followup_round` 이고 Minor · Nit | 후속 후보 |
| 3 | 분류가 `security` · `policy` · `scope` | 게이트 |
| 4 | 안이 둘 이상이거나 권장이 없거나 결과가 미정 | 게이트 |
| 5 | 권장이 무시이고 Minor · Nit | 자동 무시 |
| 6 | 권장이 무시이고 Major | 게이트 |
| 7 | 리뷰 회차 ≥ `limits.review_followup_round` 이고 Major | 게이트 |
| 8 | 그 밖 | 자동 반영(새 implement) |

`D-n` 은 언제나 게이트다. 자동 처리한 지적은 카드의 `auto_handled` 줄과 전달물 본문의 리뷰 기록 블록에 남긴다.

이 표는 `runner.TriagePolicy` 의 기본값이다. 표를 바꾸기 전에 `record-eval` 의 gates 모드로 판정된 게이트에 새 정책을 다시 돌려, 줄어드는 게이트 수와 사람 판정과 다른 수를 본다([ADR 0034](adr/0034-gate-eval-and-host-bindings.md)).

## 10. 머지 전 정렬

보안 확인 뒤 전달물이 기준 브랜치와 충돌하거나 뒤처지면, 감독이 러너에 `align` 을 보낸다.

1. 러너는 `pre_rebase_sha` 를 상태에 적고 ship 에게 rebase 를 시킨다. 파생 경로(`merge.derived_paths`) 충돌은 기준 쪽을 받고 다시 만든다(`merge.regenerate`). 그 밖 충돌은 멈추고 `align-conflict` 질문을 올린다.
2. 파생 경로를 제외한 patch-id 를 rebase 전후로 비교한다.
3. 같으면(`RANGE_DIFF=same`) 보안 확인 · verify 를 다시 하지 않는다. 다르면 delta 리뷰와 verify 다음 run 을 한다.
4. 겹치는 전달물은 한 번에 하나만 정렬한다(감독의 정렬 대기열).
