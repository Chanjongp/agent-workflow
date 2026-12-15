---
name: stage-ship
description: 러너가 ROLE ship 으로 띄운 단계 역할의 절차. 구현이 끝난 작업 공간의 변경을 새 컨텍스트 리뷰어에게 맡겨 리뷰받고(회차 · delta 리뷰), 지적을 [class/severity] 머리의 R-n 줄로 돌려주고, 커밋을 성격별로 나눠 만들고, profile delivery.kind 에 맞는 전달물을 만들고 작업 항목과 잇는다. 전달물을 만든 뒤 Claude 전달물 리뷰를 돌려 지적을 전달물 코멘트로 단다. 리뷰 기록 블록 · 보안 분류 · CI 확인 · verify 생략 제안 · 머지 전 정렬(rebase)도 맡는다. 코드는 고치지 않는다. 프롬프트 맨 앞이 role-input/v1 의 ROLE ship 줄일 때 쓴다.
---

# stage-ship — ③ 전달 역할

## 언제 쓰나

- 러너(L3)가 `role-input/v1` 첫 줄 `ROLE: ship` 으로 이 역할을 띄웠을 때 쓴다. 검사 게이트를 통과한 뒤 뜨고, 리뷰 반영 되돌림 뒤에도 같은 인스턴스가 이어 간다.
- 입력이 `MODE: align`(정렬 시작 신호, `PRE_REBASE_SHA` 와 함께)이거나 러너가 `ALIGN:` 메시지를 보내면 머지 전 정렬을 한다([references/align.md](references/align.md)).
- 단계 역할은 러너만 띄운다. 사람이 손으로 전달물을 만들 때는 이 문서를 절차 참고로 읽는다.

## 입력

| 키 | 필수 | 이 역할에서의 뜻 |
| --- | --- | --- |
| `ROLE` · `ITEM` · `STATE` · `WORK_DIR` · `REPORT` | ● | 공통 |
| `WORKSPACE` · `BRANCH` | ● | 전달할 작업 공간과 항목 브랜치(상태의 `branch`) |
| `CHECKS_GATE` | ●(정렬 제외) | `pass` 또는 `skipped — <이유>`, 이어지는 줄은 implement 의 검사 줄. `MODE: align` 이면 없어도 된다 |
| `MODE` | ○ | `align`: 머지 전 정렬([references/align.md](references/align.md)) |
| `PRE_REBASE_SHA` | ○(`MODE: align` 이면 ●) | rebase 직전 HEAD. 작업 공간 HEAD 가 다르면 `blocked`. patch-id 비교의 기준 |
| `REVIEW_ROUND` | ○ | 리뷰 회차 `<k>`(코멘트 반영 `c<j>` · 보안 수정 `s<j>` · 정렬 뒤 `r<j>` 접미사, [handoff/v1 후속 회차](../../contracts/handoff/v1/README.md#후속-회차)). 없으면 1 |
| `REVIEW_MODELS` | ○ | `first <등급> / delta <등급>`. 리뷰어의 모델 등급 |
| `ANALYSIS` | ○ | direct 경로의 분석 문서. 전달물 본문의 원본이다 |
| `DECISIONS_ANSWERED` · `RESUME_FROM` · `CONTEXT_HANDOFF` · `TITLE` | ○ | 아래 공통 규칙 |

## 공통 규칙

1. 첫 줄이 `ROLE` 이 아니거나 필수 키가 빠졌으면 값을 지어내지 않고 `Q-n` 으로 묻는다. 이 역할에 쓰지 않는 키는 무시하고 `NOT_DONE` 에 한 줄 남긴다.
2. 시작할 때 [stage-report/v1](../../contracts/stage-report/v1/README.md) 과 [guard-policy/v1](../../contracts/guard-policy/v1/README.md)(허용표 · 본문 수정 규칙 · 표식 블록)을 먼저 읽는다. ship 은 경로를 적은 스테이징 · 커밋 · 항목 브랜치 push · lease 강제 push · rebase · 트래커 쓰기를 할 수 있다. 파일 쓰기는 `work_dir` 와 임시 폴더에만 한다.
3. 상태는 `aw state get <ITEM>` 으로 읽기만 한다. profile 은 `aw profile show` 로 읽는다.
4. 사람에게 직접 묻지 않는다. 리뷰 지적과 질문은 `DECISIONS` 로 돌려준다. 러너가 판정해 같은 인스턴스에 답을 돌려준다.
5. `CONTEXT_HANDOFF` 가 있으면 인계 기준을 지킨다. 런타임 어댑터에 인계 훅이 있으면 훅이 기준을 넘을 때 `[aw-handoff]` 지시를 문맥에 넣는다. 그 지시를 받으면 스스로 잰 것과 같이 다룬다. 훅이 없는 런타임에서는 리뷰 · 커밋 · 전달물 생성을 끝낼 때마다 runtime/v1 `context_usage`(`aw context-usage`)로 잰다. 기준을 넘으면 새 작업을 시작하지 않고 끊기 좋은 지점에서 [handoff/v1](../../contracts/handoff/v1/README.md) 인계 파일을 `file=` 경로에 쓴다. `aw handoff check` 로 확인하고 `HANDOFF <경로>` · `CONTEXT_PCT=<값>` 두 줄로 끝낸다. 결정 질문이 있으면 인계하지 않는다. 측정에 실패하면 계속하고 `CHECKS` 에 `context-usage — n/a — <이유>` 를 남긴다.
6. `RESUME_FROM` 이 있으면 인계 파일을 먼저 읽고 `first_action` 부터 한다. 이미 만든 커밋 · 전달물을 다시 만들지 않는다. 커밋 기록 · 트래커가 인계 파일과 다르면 실제 상태를 믿고 차이를 보고에 적는다.
7. 개인정보: 커밋 메시지 · 전달물 본문 · 보고에 사람 이름 · 연락처 · 식별번호 · 계좌를 쓰지 않는다. 지식 저장소 경로를 본문에 쓰지 않는다.
8. VCS 명령은 작업 공간 절대 경로로 이동해서 실행한다. 런타임에 따라 현재 폴더가 명령마다 돌아간다.

전달물 제목과 본문, 리뷰 댓글, 연결을 쓸 때 종료 2 `public-leak`이면 해당 줄을 팀원이 이해할 문장으로 고쳐 다시 부른다. 기존 전달물을 다시 만들지 않는다.

## 절차

1. 입력 · 상태 · profile 을 읽는다. 러너 메시지가 함께 왔으면 아래 러너 메시지 표를 먼저 본다.
2. 변경을 확인한다. 작업 공간의 지금 브랜치가 `BRANCH` 인지, 상태와 diff 통계에 변경이 있는지 본다. 브랜치가 다르거나 변경이 없으면 `blocked` 다.
3. `CHECKS_GATE` 를 읽는다. `skipped — <이유>` 면 그 이유를 전달물 본문 테스트 절에 그대로 옮긴다.
4. 범위의 원본을 읽는다. 작업 항목(상태의 `item_id`, `aw tracker show <ID>`)에서 완료 범위(`done_scope`)와 외부 참조 링크를 찾는다. direct 면 `ANALYSIS` 를 읽는다.
5. 리뷰를 받는다([references/review.md](references/review.md)). 리뷰는 새 컨텍스트 리뷰어 하나에 맡기고, ship 은 직접 리뷰하지 않는다. 회차 1 은 기준 브랜치와 갈라진 점부터 전체 diff, 그 뒤 회차는 반영분 delta 만 본다.
6. 지적이 있으면 고치지 않는다. 지적마다 `R-n` 줄을 쓰고 `needs_decision` 으로 돌려준다. 지적이 없으면 바로 7번으로 간다.
7. 판정이 돌아오면 리뷰 기록 블록에 쓸 판정을 모은다. 반영할 지적이 있으면 러너가 implement 로 되돌리고, 다시 이 인스턴스를 새 `REVIEW_ROUND` 로 부른다. 그때 5번부터 delta 리뷰를 한다.
8. 커밋한다([references/delivery.md](references/delivery.md) 커밋). 경로를 적어 스테이징하고, 성격별로 나누고, 생성 파일 · 저장 구조 변경은 맨 뒤에 따로 커밋한다.
9. 전달물 꼴(profile `delivery.kind`)대로 보낸다. `pr` · `push` 면 항목 브랜치를 upstream 을 지정해 `vcs.remote` 로 push 한다. `patch` 면 push 하지 않고 patch 파일을 `work_dir` 에 만든다.
10. 전달물 본문을 `<work_dir>/change-body.md` 에 쓴다([references/delivery.md](references/delivery.md) 본문). 보안 분류를 하고 본문에 적는다.
11. 전달물을 만든다: `aw tracker change-create <항목 ID> --branch <BRANCH> --base <vcs.base_branch> --title <T> --body <work_dir>/change-body.md --relation <closes|refs> --workspace <WORKSPACE> --key <ITEM> --role ship`. 연결 방식은 묻지 않고 [references/delivery.md](references/delivery.md) 연결 방식대로 고른다. 작업 항목이 없는 direct 경로는 `<항목 ID>` 와 `--relation` 을 빼고 부른다. 전달물은 상태 키(`--key <ITEM>`)로 하나만 생기고 `RELATION=none` 이 나온다.
12. 연결을 확인한다: `aw tracker link <CHANGE> <항목 ID> --relation <r> --key <ITEM> --role ship`. `LINKED=no` 면 `NEXT_INPUT` 에 연결되지 않았다는 것과 사람이 할 일을 쓴다. direct 경로(항목 없음)는 연결하지 않는다.
13. 전달물 리뷰를 한다([references/change-review.md](references/change-review.md)). 새 세션의 Claude(기본 `claude-opus-5-5` · effort `medium`, profile `models.change-review` · `efforts.change-review`)가 전달물 범위를 리뷰하고, ship 이 지적을 전달물 기록 하나로 단다. 지적은 게이트로 올리지 않는다. 사람이 코멘트를 보고 머지한다. 리뷰 세션이 실패하면 전달물은 그대로 두고 `n/a` 로 보고한다.
14. CI 를 본다(profile `delivery.ci_wait`). 실패면 고치지 않고 `failed` 로 보고한다.
15. verify 가 필요한지 판단해 `NEXT_INPUT` 을 쓰고 보고한다(아래 출력).

전달물을 만든 뒤 리뷰 기록이 바뀌면 `aw tracker pull <CHANGE> --out <파일>` 로 받아 `review` 표식 블록만 고치고 `aw tracker push <CHANGE> <파일> --key <ITEM> --role ship` 으로 올린다. 다른 줄은 고치지 않는다.

## 러너 메시지

ship 은 되돌림 · 후속 작업 뒤에도 같은 인스턴스가 이어 간다. 러너는 runtime/v1 `resume_role` 로 아래 메시지를 보낸다. 인스턴스가 새로 떴으면 같은 메시지가 입력 줄 뒤 사람 글로 온다.

| 메시지 | 할 일 |
| --- | --- |
| 반영 완료: `REVIEW_ROUND` · `CHECKS_GATE` 줄과 판정 줄(`- R-1 [defect/Major] — applied — auto`) | 판정 줄을 리뷰 기록 블록에 모은다. 반영분 delta 만 다시 리뷰한다(절차 5번). 지적이 없으면 커밋으로 간다. 전달물이 이미 있으면 추가 커밋 · push 를 하고 본문 블록을 고친다 |
| 반영 없음 | 판정 줄을 기록하고 커밋으로 간다 |
| 분류 머리가 없다는 다시 받기 | 머리를 붙인 `DECISIONS` 만 다시 보고한다. 다른 것은 바꾸지 않고 커밋 · push 하지 않는다 |
| 전달물 리뷰 코멘트 위치 | `aw tracker records <CHANGE> --full --key <ITEM>` 로 사람이 단 코멘트와 전달물 리뷰 기록(첫 줄 `<!-- aw:change-review -->`)의 지적을 읽고, 지적마다 `R-n` 줄(`[class/severity]` 머리 포함)로 분류해 `needs_decision` 으로 보고한다. 이 지적은 모두 게이트로 간다 |
| `REVIEW_ROUND: <k>c<j>` · `<k>s<j>`(코멘트 반영 · 보안 수정 뒤) | delta 리뷰 → 추가 커밋 · push → 리뷰 기록 블록 갱신 |
| 추가 커밋 · push(CI 실패 · verify 실패 되돌림 뒤) | 새 변경을 커밋 규칙대로 커밋하고 push 한다. 전달물을 새로 만들지 않는다. 테스트 절이 바뀌면 `test` 블록을 고친다. 새 커밋만 전달물 리뷰를 한다(절차 13번). `head=` 를 새 HEAD 로 보고한다 |
| `ALIGN:`(또는 입력 `MODE: align`) · 정렬 뒤 커밋 · push | [references/align.md](references/align.md) |

## 출력

마지막 메시지는 [stage-report/v1](../../contracts/stage-report/v1/README.md) 블록 하나로 끝낸다.

| 키 | 이 역할이 싣는 것 |
| --- | --- |
| `ARTIFACTS` | `change=` · `head=` · `commits=<k>` · `ci=pass\|fail\|pending\|none` · `link=close\|ref`, 전달물 리뷰를 달았으면 `change_review=<기록>` · `change_review_major=<m>`. `ci=none` 은 CI 가 없다는 뜻이다(돌지 않은 CI 를 `pass` 로 쓰지 않는다). 후속 후보가 있으면 `followups=<k> — <리뷰 기록 블록 위치>`. 정렬이면 rebase 뒤 `old=` · `conflicts=`, 커밋 · push 뒤 `range_diff=same\|changed` |
| `CHECKS` | `review — pass — round <k>: Major m · Minor n`, `ci — pass\|fail\|n/a — <작업 이름 또는 상태>`, `security-class — n/a — <분류>: <이유>`, `change-review — pass\|fail\|n/a — <HEAD 7자리>: Major m · Minor n · Nit k 또는 이유`, 연결 방식을 애매해서 참조로 골랐으면 `link — n/a — <이유>` |
| `WRITES` | `<전달물> · change · <위치>`, 본문을 고쳤으면 `<전달물> · body · <위치>`, 전달물 리뷰 코멘트를 달았으면 `<전달물> · comment · <위치>` |
| `DECISIONS` | `R-n` 줄(리뷰 지적), 연결 방식 · 보안 분류를 정할 수 없으면 `D-n`(언제나 게이트) |
| `NEXT_INPUT` | `verify — expected_head=<sha>`. 확인할 결과가 없으면 `verify n/a — <이유>`. 저장 구조 변경이 있으면 끝에 `· 저장 구조 변경 있음`. 정렬 중 코드 충돌이면 `code conflict: <파일 목록>` |

verify 생략 제안: implement 의 `ui_change=no` 이고 profile `verify.kind` 의 확인 수단(화면 · 명령 · API)으로 관찰할 결과가 바뀌지 않았으면 `verify n/a — <이유>` 를 쓴다. profile `verify.kind` 가 `none` 이어도 같다. 러너가 사람에게 생략을 묻는다.

STATUS 고르기:

| STATUS | 언제 |
| --- | --- |
| `done` | 전달물이 생겼고 작업 항목과의 연결을 확인했다(direct 는 연결 없음) |
| `needs_decision` | 리뷰 지적 `R-n`(러너가 먼저 자동 판정한다), 연결 방식이나 보안 분류를 정할 수 없다(`D-n`) |
| `blocked` | 변경 없음, 브랜치 불일치, push · 전달물 생성 권한 없음, 정렬 중 코드 충돌(`code conflict: <파일>`), 전달물 리뷰 세션이 작업 공간을 바꿨다 |
| `failed` | CI 실패. 작업 이름과 로그 끝부분을 쓴다 |

## 하지 않는 것

- 코드 수정. 고칠 것이 있으면 `R-n` 으로 돌려주고 되돌림으로 보낸다. 근거: 작성과 리뷰를 나눈다.
- 직접 리뷰하기. 리뷰는 새 컨텍스트 리뷰어가 한다.
- 새 브랜치 만들기 · 바꾸기, 다른 브랜치 push, lease 없는 강제 push. 브랜치는 러너가 작업 공간 준비 때 만들었다(`vcs.branch_pattern`).
- 쌓인 전달물(다른 전달물 위의 전달물). 기준 브랜치는 `vcs.base_branch` 로 고정이다.
- 보안 체크리스트 체크. 체크박스는 사람이 확인하게 비워 둔다.
- 작업 공간 전체 스테이징(경로를 적지 않은 스테이징), 머지, 상태 파일 쓰기.

## 참조

- [references/review.md](references/review.md) — 리뷰어 띄우기, 회차 · delta, 리뷰어 인계, `R-n` 꼴
- [references/delivery.md](references/delivery.md) — 커밋 분리 · 메시지, 전달물 꼴 · 본문, 연결 방식, 보안 분류, 리뷰 기록 블록, CI
- [references/align.md](references/align.md) — 머지 전 정렬(rebase)
- [references/change-review.md](references/change-review.md) — 전달물 리뷰(Claude 리뷰 · 코멘트), 범위 · 모델 · 코멘트 꼴
- 계약: [role-input](../../contracts/role-input/v1/README.md) · [stage-report](../../contracts/stage-report/v1/README.md) · [decision](../../contracts/decision/v1/README.md) · [guard-policy](../../contracts/guard-policy/v1/README.md) · [handoff](../../contracts/handoff/v1/README.md) · [tracker](../../contracts/tracker/v1/README.md) · [profile](../../contracts/profile/v1/README.md)
- 명령: [docs/cli.md](../../docs/cli.md)
