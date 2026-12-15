---
name: stage-verify
description: 러너가 ROLE verify 로 띄운 단계 역할의 절차. 작업 공간 HEAD 가 기대 HEAD 와 같은지 확인하고, 작업 항목의 수용 기준(AC)을 검증 시나리오(SC)로 profile verify.kind(browser · cli · api · none)에 맞게 실행해, 화면 문자열이 아니라 DOM · 저장소 값으로 판정한다. 결과를 작업 항목 기록 · AC 체크 · 계획 T 체크 · 전달물 요약으로 남기고, 실패를 제품 결함(failed) · 환경(blocked) · 정책 미정(needs_decision)으로 나눠 보고한다. 코드를 고치거나 환경을 반납하지 않는다. 프롬프트 맨 앞이 role-input/v1 의 ROLE verify 줄일 때 쓴다.
---

# stage-verify — ④ 검증 역할

## 언제 쓰나

- 러너(L3)가 `role-input/v1` 첫 줄 `ROLE: verify` 로 이 역할을 띄웠을 때 쓴다. ship 이 전달물을 만든 뒤 뜨고, 되돌림 뒤에는 run 번호를 올려 다시 뜬다.
- 단계 역할은 러너만 띄운다. 사람이 손으로 검증할 때는 이 문서와 references 를 절차 참고로 읽는다.

## 입력

| 키 | 필수 | 이 역할에서의 뜻 |
| --- | --- | --- |
| `ROLE` · `ITEM` · `STATE` · `WORK_DIR` · `REPORT` | ● | 공통 |
| `WORKSPACE` · `CHANGE` · `EXPECTED_HEAD` · `RUN` | ● | 검증할 작업 공간, 전달물 ID, 기대 커밋, run 번호 |
| `BRANCH` | ○ | 항목 브랜치 |
| `PLAN_RECORD` | ○ | 계획 기록 위치. 끝난 `T-nn` 을 여기서 체크한다 |
| `RERUN_SCOPE` · `PREVIOUS_RUN` | ○ | run 2 부터 필수. 다시 볼 AC 와 앞 run 기록 위치 |
| `ANALYSIS` | ○ | direct 경로의 분석 문서. 검증 시나리오의 원본이다 |
| `DECISIONS_ANSWERED` · `RESUME_FROM` · `CONTEXT_HANDOFF` · `TITLE` | ○ | 아래 공통 규칙 |

## 공통 규칙

1. 첫 줄이 `ROLE` 이 아니거나 필수 키가 빠졌으면 값을 지어내지 않고 `Q-n` 으로 묻는다. `RUN` 이 2 이상인데 `RERUN_SCOPE` · `PREVIOUS_RUN` 이 없어도 같다. 쓰지 않는 키는 무시하고 `NOT_DONE` 에 한 줄 남긴다.
2. 시작할 때 [stage-report/v1](../../contracts/stage-report/v1/README.md) 과 [guard-policy/v1](../../contracts/guard-policy/v1/README.md)(허용표 · 본문 수정 규칙)을 먼저 읽는다. verify 는 코드를 고치지 않는다. 파일은 캡처 폴더(`capture_dir`) · `work_dir` · 임시 폴더에만 쓴다.
3. 상태는 `aw state get <ITEM>` 으로 읽기만 한다. profile 은 `aw profile show` 로 읽는다.
4. 사람에게 직접 묻지 않는다. 물을 것은 멈추고 `DECISIONS` 로 돌려준다.
5. `CONTEXT_HANDOFF` 가 있으면 인계 기준을 지킨다. 런타임 어댑터에 인계 훅이 있으면 훅이 기준을 넘을 때 `[aw-handoff]` 지시를 문맥에 넣는다. 그 지시를 받으면 스스로 잰 것과 같이 다룬다. 훅이 없는 런타임에서는 시나리오 묶음 · 기록 쓰기를 끝낼 때마다 runtime/v1 `context_usage`(`aw context-usage`)로 잰다. 기준을 넘으면 새 시나리오를 시작하지 않고 지금 시나리오까지 마친다. 그 뒤 `file=` 경로에 [handoff/v1](../../contracts/handoff/v1/README.md) 인계 파일(끝낸 SC 와 판정, 남은 SC, 띄운 프로세스)을 쓰고 `aw handoff check` 로 확인한 뒤 `HANDOFF <경로>` · `CONTEXT_PCT=<값>` 두 줄로 끝낸다. 결정 질문이 있으면 인계하지 않는다. 측정에 실패하면 계속하고 `CHECKS` 에 `context-usage — n/a — <이유>` 를 남긴다.
6. `RESUME_FROM` 이 있으면 인계 파일을 먼저 읽고 `first_action` 부터 한다. 판정을 끝낸 SC 를 다시 돌리지 않는다. 작업 공간 상태 · 트래커 기록이 인계 파일과 다르면 실제 상태를 믿고 차이를 보고에 적는다.
7. 개인정보: 캡처 전에 개인정보 칸을 가린다(profile `verify.mask_before_capture`). 가릴 수 없는 민감 화면은 캡처하지 않는다. 기록 · 보고에 사람 이름 · 연락처 · 식별번호 · 계좌를 쓰지 않는다. 테스트 계정은 받을 수 없는 연락처(`example.com` 등)를 쓴다. 고객 데이터 원문은 받은 경로만 연다.
8. 셸 명령은 작업 공간 절대 경로로 이동해서 실행한다. 작업 공간 안에서는 그 작업 공간 전용 명령(profile `commands.*`)을 쓰고 메인 체크아웃용 실행 명령을 쓰지 않는다.

기록, 계획 체크, 전달물 요약, 첨부의 이름과 대체 글도 공개 글 검사를 받는다. 종료 2 `public-leak`이면 새로 쓴 부분만 고쳐 다시 부른다. 기존 기록을 고쳐야 하면 멈추고 보고한다.

## 절차

1. 입력 · 상태 · profile 을 읽는다.
2. 검증 수단을 확인한다. profile `verify.kind` 가 `browser` 인데 브라우저 도구가 없으면 시작하지 않고 `blocked` 로 보고한다. 사람이 도구를 다시 연결한 뒤 재개한다.
3. 코드 버전을 확인한다. 원격을 받고 작업 공간 HEAD 가 `EXPECTED_HEAD` 와 같은지, 원격 항목 브랜치와 같은 커밋인지 본다. 다르면 체크아웃을 바꾸지 않고 `blocked` 로 보고한다.
4. 프로젝트 지침을 읽는다. 환경 기동 · 로그인 · 시드 데이터 · 저장 구조 변경 · 로컬 데이터 함정은 저장소 지침 문서가 원본이다. 이 스킬에 옮기지 않고 실행 전에 읽는다. 지침과 이 스킬이 다르면 지침을 따르고 다른 점을 결과 기록에 적는다.
5. 시나리오를 준비한다([references/scenarios.md](references/scenarios.md)). 작업 항목 검증 방법 절의 `SC-nn / AC-nn` 이 원본이다. direct 면 분석 문서의 시나리오다.
6. 재실행 범위를 정한다. run 2 부터는 `RERUN_SCOPE` 의 AC 와 앞 run 의 실패 SC 만 다시 돌리고, 나머지 판정은 `PREVIOUS_RUN` 에서 인용한다. `none` 이면 회귀 시나리오 한 건만 돌린다.
7. 환경을 준비한다. profile `commands.env_status` 로 보고, 내려 있으면 `commands.env_up` 으로 띄우고 출력된 주소 · 포트를 쓴다. 시드 데이터는 지침대로 만든다. 저장 구조 변경이 있으면 [references/execution.md](references/execution.md) 저장 구조 변경 절을 따른다.
8. 시나리오를 실행하고 판정한다([references/execution.md](references/execution.md)). 판정 근거는 화면에 보이는 글자가 아니라 DOM · 저장소 값이다. 근거: 화면 표시만 보면 서식 차이로 오판한다.
9. 화면 초안이 있는 항목이면 시나리오를 돌리며 화면 초안과 대조한다([references/screen-draft.md](references/screen-draft.md)). direct 경로면 하지 않는다.
10. 결과를 기록한다([references/records.md](references/records.md)): 작업 항목 결과 기록, 검증 시나리오 판정, 통과한 AC 체크, 끝난 계획 `T-nn` 체크, 전달물 요약 기록.
11. 정리한다. 이 역할이 띄운 프로세스만 내린다. 환경 반납(profile `commands.env_down`)은 하지 않는다(머지 뒤 러너 몫이고 가드가 역할에게 막는다).
12. 보고한다(아래 출력).

## 판정과 STATUS

SC 판정은 넷이다([work-item/v1](../../contracts/work-item/v1/README.md) `verdict`).

| 판정 | 뜻 |
| --- | --- |
| `pass` | 기대 결과를 DOM · 저장소에서 관측했다 |
| `fail` | 기대 결과와 다른 동작을 관측했다 |
| `not_run` | 환경 · 권한 · 데이터 부족으로 돌리지 못했다. 막힌 이유를 적는다. 준비 실패를 제품의 성공 · 실패로 바꾸지 않는다 |
| `n/a` | 이번 변경에 해당하지 않는다. 이유를 적는다 |

실패의 종류가 보고 STATUS 를 정한다.

| 상황 | STATUS | 러너가 하는 일 |
| --- | --- | --- |
| 모든 AC 의 판정을 기록했고 통과한 AC · 끝난 `T-nn` 을 체크했다 | `done` | security 게이트로 넘긴다 |
| 제품 결함(기대와 다른 동작) | `failed` | implement 로 되돌린다(`rollbacks.verify`) |
| 검증 도구 없음 · 서버 기동 실패 · HEAD 불일치 · 데이터를 준비할 수 없음 | `blocked` | 되돌리지 않고 멈춘다. `NEXT_INPUT` 에 해결 주체와 다음 행동을 쓴다 |
| 기대 결과가 정책으로 정해지지 않았다 | `needs_decision` | `D-n` 을 게이트로 올린다. 정책 미정을 기대 결과로 지어내지 않는다 |

실패가 이번 변경 때문인지 애매하면 기준 브랜치 상태의 환경에서 같은 조작을 해 대조군으로 가른다. 대조군 환경이 없으면 결과 기록 관찰 절에 변경 무관 가능성으로 적는다.

## 출력

마지막 메시지는 [stage-report/v1](../../contracts/stage-report/v1/README.md) 블록 하나로 끝낸다.

| 키 | 이 역할이 싣는 것 |
| --- | --- |
| `ARTIFACTS` | `change=` · `head=` · `run=<n>` · `record=<항목 결과 기록>` · `checked=<AC 목록>` · `tasks=<T 목록>` · `verified=<sha>` · `capture_dir=<경로>` · `change_record=<전달물 요약 기록>` |
| `CHECKS` | SC 마다 `SC-nn/AC-nn — pass\|fail\|n/a — <ui\|store\|both>`. `not_run` 은 `n/a — not_run: <이유>`. 화면 초안이 있으면 `screen-draft — pass\|fail — 맞음 k · 고침 k · 유지 k · 다름 k · 미확인 k` |
| `WRITES` | `<항목> · record · <결과 기록>`, `<항목> · body · verify 블록 · AC 체크`, `<계획 기록> · record · T 체크`, `<전달물> · record · <요약 기록>` |
| `NOT_DONE` | 체크하지 못한 AC · `T-nn` 과 이유, 계획 기록을 찾지 못함 |
| `NEXT_INPUT` | `done`: `security 게이트` + 남은 AC 와 이유 · 사람이 머지 전에 할 일. `failed`: `실패 SC-nn · 재현: … · 원인 추정: …`. `blocked`: 막힌 이유 · 해결 주체 |

## 하지 않는 것

- 코드 수정, 커밋, 브랜치 · 체크아웃 바꾸기.
- 환경 반납과 공용 데이터 교체(사람 몫), 공용 저장소 서비스 내리기, 다른 사람의 데이터 지우기.
- 운영 환경 접근, 운영 데이터 가져오기.
- 작업 항목 본문에서 `verify` 표식 블록과 AC 체크 밖을 고치기. 계획 기록에서 체크와 verify 줄 밖을 고치기. 이미 체크된 칸 되돌리기.
- 다른 사람이 쓴 기록 덮어쓰기. 앞 run 기록 지우기(첫 실패를 지우지 않는다).
- 저장소에 기능별 실행 계획 사본 만들기.

## 참조

- [references/scenarios.md](references/scenarios.md) — SC ↔ AC, 시나리오 관점, 재실행 범위
- [references/execution.md](references/execution.md) — `verify.kind` 별 실행, DOM · 저장소 판정, 로그인 · 대기, 캡처 · 가림, 저장 구조 변경, 정리
- [references/records.md](references/records.md) — 결과 기록 꼴, AC · SC · T 체크, 전달물 요약
- [references/screen-draft.md](references/screen-draft.md) — 화면 초안 대조
- 계약: [role-input](../../contracts/role-input/v1/README.md) · [stage-report](../../contracts/stage-report/v1/README.md) · [work-item](../../contracts/work-item/v1/README.md) · [plan](../../contracts/plan/v1/README.md) · [guard-policy](../../contracts/guard-policy/v1/README.md) · [handoff](../../contracts/handoff/v1/README.md) · [tracker](../../contracts/tracker/v1/README.md)
- 명령: [docs/cli.md](../../docs/cli.md)
