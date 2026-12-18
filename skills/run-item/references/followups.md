# 감독 후속 메시지 처리

실행 러너는 `DONE` 뒤에도 상태를 닫지 않고 후속 메시지를 받는다. 후속 메시지가 같은 상태를 쓰기 때문이다. 메시지 꼴은 첫 줄 `<종류> [값]` 이고, 둘째 줄부터 사람 글이 올 수 있다([dispatch/v1 후속 메시지 종류](../../../contracts/dispatch/v1/README.md#후속-메시지-종류)).

공통:

1. 첫 줄의 종류로 아래 표에서 행을 고른다. 모르는 종류면 처리하지 않고 `FAILED 모르는 후속 메시지 — <첫 줄>` 로 끝낸다.
2. 상태를 다시 잡는다: `aw state resume <key> --run-key <TASK>`. 러너가 바뀌었으면 [start-resume.md](start-resume.md#재개-재판정)의 재개 재판정을 먼저 한다.
3. 처리를 시작할 때 `aw ledger add <key> --stage <단계> --status start --summary "후속 <종류>"` 를 쓴다.
4. 기동 명세의 `FOLLOWUP` 으로 받은 후속도 같은 표로 처리한다.

| 종류 | 러너가 하는 일 | 완료 보고 첫 줄 |
| --- | --- | --- |
| `decision <답>` | 답을 질문한 역할 인스턴스에 넘기고 이어 간다([decisions.md](decisions.md#답-처리)) | 그 단계가 끝날 때의 보고 |
| `comments <위치>` | 아래 comments 절 | `DONE comments` + `HEAD=` |
| `security-fix <내용>` | 아래 security-fix 절 | `DONE fix` + `HEAD=` |
| `env-resolved [사람이 한 일]` | 러너 인계 파일의 `remaining`(막힌 단계 · 역할 인스턴스)부터 다시 하고 끝까지 간다. 막힌 곳이 머지 전 정렬이면 그 절차의 인계 파일에 적힌 단계부터 한다([align.md](align.md)) | `DONE`, 정렬이면 `DONE rebase` |
| `checks-skipped <이유>` | 아래 checks-skipped 절 | `DONE` |
| `align` | [align.md](align.md) | `DONE rebase` |
| `merged` | 아래 merged · closed 절 | `DONE merged` + `WORKTREE_CLEAN=` |
| `closed [이유]` | 아래 merged · closed 절 | `DONE closed` + `WORKTREE_CLEAN=` |
| `plan-revision <내용>` | 아래 plan-revision 절 | `DONE plan` |

## comments

전달물에 사람이 단 리뷰 코멘트를 반영한다. 사람의 코멘트는 자동 판정하지 않고 모두 게이트다.

1. `aw state incr <key> followups_count.comment` 로 `j` 를 정한다(칸이 없으면 0 에서 만든다).
2. 가장 최근 ship 인스턴스에 코멘트 위치를 주고, 코멘트를 `R-n` 줄(`[class/severity]` 머리 포함)로 분류해 `needs_decision` 으로 보고하게 한다. 러너는 코멘트 본문을 직접 읽지 않는다.
3. `R` 줄을 모두 게이트로 묻는다([decisions.md](decisions.md#카드와-질문-파일), 카드 `--stage ship --origin change-comment`. 리뷰 회차는 `aw card` 가 상태에서 채운다).
4. 반영할 것이 있으면 새 implement(`implement-<item>-<k>c<j>`)를 `aw role-input <key> implement --followup comment ROLLBACK_INPUT=@<파일>`(첫 줄 `comments — <R 목록>`)로 띄운다 → 검사 게이트 → 같은 ship 에 반영 완료 메시지(`REVIEW_ROUND: <k>c<j>`, 값은 `aw role-input <key> ship --followup comment` 의 `REVIEW_ROUND`)를 보낸다. 메시지 꼴은 [review-triage.md](review-triage.md#반영)와 같다.
5. 반영할 것이 없으면 ship 에 반영 없음 메시지로 기록만 시킨다.
6. ship 이 push 를 끝내면 ledger 를 쓰고 `DONE comments` 와 `HEAD=<새 HEAD>` 로 보고한다.

## security-fix

1. `aw state incr <key> followups_count.security` 로 `j` 를 정한다(칸이 없으면 0 에서 만든다).
2. 새 implement(`implement-<item>-<k>s<j>`)를 `aw role-input <key> implement --followup security ROLLBACK_INPUT=@<파일>`(첫 줄 `security-fix — <요약>`, 다음 줄 요청 내용 전문)로 띄운다.
3. 검사 게이트를 본다([rollback.md](rollback.md#검사-게이트-checks)).
4. 같은 ship 인스턴스에 추가 커밋 · push 를 시킨다. 메시지에 `REVIEW_ROUND: <k>s<j>` 를 넣는다(delta 재리뷰, 값은 `aw role-input <key> ship --followup security`).
5. implement 보고가 `ui_change=yes` 면 새 HEAD 로 verify 다음 run 을 한다([verify.md](verify.md)).
6. ledger 를 쓰고 `DONE fix` 와 `HEAD=<새 HEAD>` 로 보고한다.

## checks-skipped

사람이 environment 게이트에서 건너뛰기를 골랐다. 근거: CI 가 같은 검사를 돌린다.

1. 막힌 곳이 검사 게이트면 `aw ledger add <key> --stage checks --status done --summary "checks skipped — <이유>" --next ship` 를 쓴다. ship 입력에 `CHECKS_GATE=skipped — <이유>` 를 넣고 ship 부터 끝까지 간다.
2. 막힌 곳이 verify 면 `aw ledger add <key> --stage verify --status done --summary "verify n/a — <이유>" --next "security 게이트"` 를 쓴다. 완료 보고에 `VERIFIED=skipped — <이유>` 를 쓴다.
3. 끝까지 진행해 `DONE` 으로 보고한다.

## merged · closed

머지가 끝났거나 전달물이 닫혔다(사람의 중단 포함).

1. 실행 환경이 떠 있으면 내린다([finish.md](finish.md#실행-환경-내리기)).
2. 작업 공간을 비운다.
   1. 미커밋 변경을 본다: `git -C <ws> status --porcelain`. 있으면 기준 브랜치로 옮기지 않는다. `WORKTREE_CLEAN=no — <줄 수>` 로 보고한다.
   2. 없으면 기준 브랜치를 받아 와 기준 커밋으로 옮긴다: `git -C <ws> fetch <vcs.remote> <vcs.base_branch>` 뒤 `git -C <ws> switch --detach <vcs.remote>/<vcs.base_branch>`. `WORKTREE_CLEAN=yes` 와 `DETACHED=<sha>` 를 쓴다.
   3. 작업 공간 폴더와 로컬 브랜치는 지우지 않는다. 정리는 다른 도구나 사람이 한다.
3. 상태를 닫는다: `merged` 는 `aw state done <key>`, `closed` 는 `aw state set <key> status=closed`.
4. ledger 를 쓰고 `DONE merged` 또는 `DONE closed` 로 보고한다.

## plan-revision

approval 게이트에서 사람이 계획 수정을 골랐다(analyze 러너가 받는다).

1. 같은 analyze 인스턴스(`roles.analyze`)에 `resume_role` 로 계획 수정 내용을 넘긴다.
2. 인스턴스가 없으면 같은 이름 규칙으로 새로 띄우고 `PLAN_REVISION=<내용> — record <plan_ref>` 를 넣는다. 이 줄이 있으면 analyze 는 분석 · 게시를 건너뛰고 계획만 고친다.
3. analyze 가 `done` 이면 `aw report apply` 가 `DISPATCH=DONE plan` 을 낸다(ledger 에 앞선 analyze done 줄이 있어서다. 첫 analyze 완료는 `DONE`). `DONE plan` 과 마지막 analyze 보고 블록으로 보고한다. 감독이 approval 게이트를 다시 만든다.
