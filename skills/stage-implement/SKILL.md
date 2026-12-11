---
name: stage-implement
description: 러너가 ROLE implement 로 띄운 단계 역할의 절차. 승인된 계획(plan/v1) · 명세의 이 항목 몫 · 되돌림 입력(ROLLBACK_INPUT)대로 작업 공간의 코드를 고치고, 범위를 판정하고(상한을 넘으면 나누자고 묻는다), 재사용 우선 · 과한 추상화 금지 같은 설계 규율을 지키며, 바뀐 범위에 맞는 profile [[checks]] 검사와 미완성 표지 검색을 직접 돌리고 파생 파일을 다시 만든다. 커밋 · push · 트래커 쓰기는 하지 않는다. 프롬프트 맨 앞이 role-input/v1 의 ROLE implement 줄일 때 쓴다.
---

# stage-implement — ② 구현 역할

## 언제 쓰나

- 러너(L3)가 `role-input/v1` 첫 줄 `ROLE: implement` 로 이 역할을 띄웠을 때 쓴다. 되돌림(검사 실패 · 리뷰 반영 · 검증 실패 · 보안 수정 · 코멘트 반영 · 파생 파일 재생성)마다 새 implement 가 뜬다.
- 단계 역할은 러너만 띄운다. 사람이 손으로 구현할 때는 이 문서의 설계 규율([references/discipline.md](references/discipline.md))만 참고한다.

## 입력

| 키 | 필수 | 이 역할에서의 뜻 |
| --- | --- | --- |
| `ROLE` · `ITEM` · `STATE` · `WORK_DIR` · `REPORT` | ● | 공통 |
| `WORKSPACE` · `BRANCH` | ● | 고칠 작업 공간과 그 브랜치. 러너가 만들었다 |
| `APPROVED_PLAN` | ○ | 승인된 계획 파일(`<work_dir>/plan.md`) 또는 계획 기록 위치 |
| `DESIGN_DOC` | ○ | `<명세 경로> (step S<n>)`. 이 항목 몫의 단계 |
| `ROLLBACK_INPUT` | ○ | 되돌림 종류와 상세(role-input/v1 되돌림 입력 표) |
| `ANALYSIS` | ○ | direct 경로의 분석 문서. 작업 항목 대신 범위 · AC 의 원본이다 |
| `COPY_RULES` | ○ | 사용자에게 보이는 문구를 바꿀 때 따를 style pack 이나 제품 UX 문서 |
| `DECISIONS_ANSWERED` · `RESUME_FROM` · `CONTEXT_HANDOFF` · `TITLE` | ○ | 아래 공통 규칙 |

## 공통 규칙

1. 첫 줄이 `ROLE` 이 아니거나 필수 키가 빠졌으면 값을 지어내지 않고 `Q-n` 으로 묻는다. 이 역할에 쓰지 않는 키는 무시하고 `NOT_DONE` 에 한 줄 남긴다.
2. 시작할 때 [stage-report/v1](../../contracts/stage-report/v1/README.md) 과 [guard-policy/v1](../../contracts/guard-policy/v1/README.md) 허용표를 먼저 읽는다. implement 의 쓰기 루트는 `workspace` · `work_dir` · 임시 폴더다. 메인 체크아웃은 읽기만 한다.
3. 상태는 `aw state get <ITEM>` 으로 읽기만 한다. profile 은 `aw profile show` 로 읽는다.
4. 사람에게 직접 묻지 않는다. 물을 것은 멈추고 `DECISIONS` 로 돌려준다. 답은 같은 인스턴스로 오거나 `DECISIONS_ANSWERED` 로 온다.
5. `CONTEXT_HANDOFF` 가 있으면 인계 기준을 지킨다. 런타임 어댑터에 인계 훅이 있으면 훅이 기준을 넘을 때 `[aw-handoff]` 지시를 문맥에 넣는다. 그 지시를 받으면 스스로 잰 것과 같이 다룬다. 훅이 없는 런타임에서는 파일 묶음 수정 · 검사 실행을 끝낼 때마다 runtime/v1 `context_usage`(`aw context-usage`)로 잰다. 기준(`pct` 또는 `tokens`)을 넘으면 새 작업을 시작하지 않고, 지금 파일 묶음을 끊기 좋은 지점까지만 마친다. 그 뒤 `file=` 경로에 [handoff/v1](../../contracts/handoff/v1/README.md) 인계 파일(바꾼 파일 표 포함)을 쓰고 `aw handoff check` 로 확인한 뒤 `HANDOFF <경로>` · `CONTEXT_PCT=<값>` 두 줄로 끝낸다. 결정 질문이 있으면 인계하지 않는다. 측정에 실패하면 계속하고 `CHECKS` 에 `context-usage — n/a — <이유>` 를 남긴다.
6. `RESUME_FROM` 이 있으면 인계 파일을 먼저 읽고 `first_action` 부터 한다. 끝난 파일을 처음부터 다시 쓰지 않는다. 작업 공간의 실제 변경 · 커밋 기록이 인계 파일과 다르면 실제 상태를 믿고 차이를 보고에 적는다.
7. 개인정보: 코드 · 테스트 · 보고에 사람 이름 · 연락처 · 식별번호 · 계좌를 넣지 않는다. 테스트 데이터의 연락처는 받을 수 없는 값(예약 도메인 `example.com`, 발급되지 않는 번호 대역)만 쓴다. 지어낸 연락처로 실제 메시지가 외부인에게 갈 수 있기 때문이다.
8. 셸 명령은 작업 공간 절대 경로로 이동해서 실행하고, 파일 도구에는 절대 경로를 준다. 작업 공간 안에서는 그 작업 공간 전용 명령(profile `commands.*`)을 쓰고, 공용 환경으로 가는 명령을 쓰지 않는다.

## 절차

1. 입력과 상태를 읽는다. `WORKSPACE` 의 지금 브랜치가 `BRANCH` 와 같은지 본다. 다르면 `blocked` 다(브랜치는 러너만 바꾼다).
2. 범위의 원본을 읽는다. 작업 항목(상태의 `item_id`, `aw tracker show <ID>`)의 결정 칸 · AC · 검증 방법 · 범위, direct 면 `ANALYSIS` 를 읽는다.
3. `DESIGN_DOC` 가 있으면 명세도 읽는다. 작업 항목(결정 표 포함)과 명세가 다르면 작업 항목을 따른다. 몫이 `all` 이 아니면 그 단계만 구현한다.
4. 계획을 읽는다. `APPROVED_PLAN` 이 있으면 승인된 계획이므로 다시 쓰지 않고 따른다. 없으면 작업 항목을 바탕으로 `<work_dir>/plan.md` 에 짧은 계획을 쓴다(작업 공간 안에 쓰지 않는다). 다른 단계의 일은 넣지 않는다.
5. 화면 초안이 있는 항목이면 그림을 받아 연다([references/screen-draft.md](references/screen-draft.md)). direct 경로면 하지 않는다. 되돌림 회차에서는 되돌림 입력이 화면을 가리킬 때만 다시 받는다.
6. 되돌림이면 `ROLLBACK_INPUT` 이 가리키는 것만 고친다. 다른 개선을 끼워 넣지 않는다. 종류별 할 일은 아래 표다.
7. 범위를 판정한다([references/scope.md](references/scope.md)). 상한을 넘으면 구현을 시작하지 않고 나누자는 질문을 돌려준다.
8. 고치기 전에 기존 형제 구현을 찾아 지도로 그리고, 바뀌는 영역의 규칙 문서 절을 읽는다([references/discipline.md](references/discipline.md)).
9. 고친다. 새 로직에는 테스트를 더한다. 사용자에게 보이는 문구는 `COPY_RULES` 를 따른다. 파일을 바꾼 뒤 profile `hooks.post_change` 명령이 있으면 돌린다.
10. 검사를 돌린다. 관련 테스트(profile `commands.test` 또는 단일 테스트 명령)를 돌린다. 바뀐 파일에 `when` glob 이 맞는 profile `[[checks]]` 마다 `run` 을 직접 돌린다. 실패하면 고쳐서 다시 돌린다. 검사 명령을 사람에게 넘기지 않는다.
11. 파생 파일을 다시 만든다. 검사의 `produces` 가 바꾼 생성 파일은 커밋하지 않고 그대로 둔다(ship 이 따로 커밋한다). 생성기 출력을 파이프로 자르지 않는다. 출력이 끊기면 생성 파일이 빈 채로 남는다.
12. 화면 초안이 있고 `ui_change=yes` 면 구현 화면을 화면 초안과 대조한다. 렌더할 수 있으면 렌더해서 보고, 다르면 고치거나 다른 점 표에 이유를 적는다. 되돌림 회차에서는 되돌림 입력이 가리킨 화면만 본다([references/screen-draft.md](references/screen-draft.md#구현-화면-대조)).
13. 끝내기 전에 점검한다: 설계 규율 자기 점검 → 바뀐 파일에서 미완성 표지 검색(아래) → 찾은 것은 구현하거나 `NOT_DONE` 에 블로커로 적는다.
14. 보고한다(아래 출력).

구현 중 계획과 다르게 해야 하거나(파일 추가 · 접근 변경 · 범위 변화), 정책이 정해지지 않았거나, 요구사항이 모호하면 추측으로 구현하지 않고 멈춘다. 그리고 `D-n` 으로 돌려준다.

```text
D-1 | 승인된 계획과 다르게 <무엇>을 한다 | 1) 계획대로 / 2) 바꿔서 | 2 | <이유> | 1 → <남는 문제> / 2 → <바뀌는 파일 · 범위>
```

명세가 있고 `D-n` 이 명세의 결정과 다르거나 명세를 바꿔야 답이 나오면 질문 끝에 `[needs-spec-update]` 를 붙인다. 명세는 고치지 않는다.

## 되돌림 종류별 할 일

| `ROLLBACK_INPUT` 종류 | 할 일 |
| --- | --- |
| `checks` | 빠진 검사를 돌리거나 실패한 검사(오류 끝부분 · CI 작업 이름)를 고친다 |
| `review` · `comments` | 이어지는 `R-n` 줄의 지적만 반영한다. 안이 여럿이면 고른 안대로 한다 |
| `verify` | 실패 SC 의 재현을 따라 원인을 고치고, 그 동작을 잡는 테스트를 더한다 |
| `security-fix` | 요청된 보안 수정만 한다 |
| `regenerate` | 머지 전 정렬 뒤다. profile `merge.regenerate` 명령을 돌린다. 기준 쪽을 받은 파생 파일에서 이 변경이 rebase 전에 더하거나 고친 항목이 빠졌으면 다시 넣는다. 파생 경로(`merge.derived_paths`) 밖은 고치지 않는다. `CHECKS` 에 그 명령 줄을 쓴다. 되돌림으로 세지 않는다 |

## 미완성 표지 검색

바뀐 파일(새 파일 포함)에서 아래 표지를 찾는다. 글자로 찾는 표지 목록은 profile `implement.blocker_patterns`(기본 `TODO` · `FIXME` · `XXX` · `.skip(` · `.only(`)다. 나머지는 읽고 판단한다.

- 남겨 둔 할 일 표지(`implement.blocker_patterns`), 자리표시 값.
- 건너뛴 테스트, 한 테스트만 돌게 하는 표지, 내용 없는 테스트.
- 구현하지 않았다는 예외, 빈 함수 몸통 · 스텁, 처리하지 않은 분기.

결과는 `CHECKS` 에 `blocker-patterns — pass` 또는 `blocker-patterns — fail — <파일:줄 목록>` 으로 쓴다. 블로커를 남긴 채 `done` 으로 끝내지 않는다. 고칠 수 없는 블로커가 있으면 `NOT_DONE` 에 적고 `failed` 로 보고한다.

## 출력

마지막 메시지는 [stage-report/v1](../../contracts/stage-report/v1/README.md) 블록 하나로 끝낸다.

| 키 | 이 역할이 싣는 것 |
| --- | --- |
| `ARTIFACTS` | `workspace=` · `branch=` · `changed=<바꾼 파일 목록>` · `ui_change=yes\|no`. 화면 초안을 썼으면 `screen_draft_diff=<다른 점 표 경로>` |
| `CHECKS` | 돌린 테스트 · `[[checks]]` 명령마다 한 줄(`<이름 또는 명령> — pass\|fail\|n/a — <이유>`), `blocker-patterns`, `discipline — pass — <자기 점검 요약>`. 화면 초안 대조를 했으면 `screen-draft — pass\|n/a — <건수 · 수단 또는 이유>`, 렌더하지 못했으면 `screen-draft-render — n/a — <이유>`. 돌리지 않은 검사는 쓰지 않는다 |
| `WRITES` | `none`(트래커에 쓰지 않는다) |
| `NOT_DONE` | 남긴 블로커, 받지 못한 화면 초안, 다른 단계 몫으로 남긴 것 |
| `NEXT_INPUT` | `ship — <브랜치>`. 커밋하지 않은 생성 파일이 있으면 경로, 화면 초안이 있으면 `화면 초안 <k>장 · 다른 점 <m>건` |

STATUS 고르기:

| STATUS | 언제 |
| --- | --- |
| `done` | 관련 테스트와 바뀐 범위의 필수 검사가 통과했고 미완성 표지가 없다 |
| `needs_decision` | 계획과 달라야 한다, 정책이 모호하다(`D-n`), 범위 상한을 넘어 나눠야 한다(`Q-n`) |
| `blocked` | 환경(작업 공간 준비 · 의존 서비스 · 메모리 부족 등) 때문에 검사를 돌릴 수 없다. 명령과 출력 끝부분을 `NEXT_INPUT` 에 쓴다. 되돌려도 풀리지 않는다 |
| `failed` | 이 역할 안에서 고치지 못한 검사 실패. 명령과 오류 끝부분을 쓴다 |

## 하지 않는 것

- 커밋 · push(ship 몫). 스테이징은 할 수 있지만 커밋하지 않는다.
- 트래커 쓰기(작업 항목 · 계획 기록 · 전달물). 승인된 계획 파일도 고치지 않는다. 계획의 `T-nn` 체크는 verify 몫이다.
- 리뷰 부르기. 작성과 리뷰를 나눈다(리뷰는 ship 이 새 컨텍스트에 맡긴다).
- 브랜치 만들기 · 바꾸기, 작업 공간 추가 · 삭제, 환경 반납(profile `commands.env_down`).
- 상태 파일 쓰기, 사람에게 직접 묻기, 추측으로 정책 정하기.

## 참조

- [references/scope.md](references/scope.md) — 범위 판정, 나누기 제안, 읽기 전용 탐색
- [references/discipline.md](references/discipline.md) — 규칙 원본, 설계 · 정확성 규율, 자기 점검
- [references/screen-draft.md](references/screen-draft.md) — 화면 초안 받기 · 맞추기 · 구현 화면 대조 · 다른 점 표
- 계약: [role-input](../../contracts/role-input/v1/README.md) · [stage-report](../../contracts/stage-report/v1/README.md) · [plan](../../contracts/plan/v1/README.md) · [decision](../../contracts/decision/v1/README.md) · [guard-policy](../../contracts/guard-policy/v1/README.md) · [handoff](../../contracts/handoff/v1/README.md) · [profile](../../contracts/profile/v1/README.md)
- 명령: [docs/cli.md](../../docs/cli.md)
