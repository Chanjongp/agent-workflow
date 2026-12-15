# security · merge 게이트, 머지 대기열, 자동 머지

러너가 실행 단계를 끝내면 사람이 보안을 확인하고 머지한다. 머지는 되돌리기 비싼 행위라 사람이 기본으로 한다(`auto_merge.enabled` 기본 false). 감독은 머지 명령을 실행하지 않는다. 예외는 아래 자동 머지 하나다.

## security 게이트

- 만드는 때: 실행 러너(standard `run` · `direct`)의 `DONE`(verify 까지, 또는 verify 생략 확정 뒤), `DONE comments` · `DONE fix`, `RANGE_DIFF=changed` 인 `DONE rebase`.
- 사람이 판정한다. 러너는 보안을 판정하지 않는다.
- Task 는 `aw task create --item <key> --stage security --change <C> --spec <질문 + 카드 파일> [--due <D>]`, 다시 만들면 게이트에 `--round` 를 1 올린다. 질문 · 카드는 [gates.md](gates.md#워커-없는-게이트).

| 판정 | 감독 행동 |
| --- | --- |
| `ok` | 1) 이 전달물이 security 를 처음 통과한 시각을 머지 대기열 순서로 적는다. 2) `aw tracker change-status <C>` 로 머지 가능 상태를 본다. 3) `MERGEABLE` 이 `conflict` · `behind` 면 정렬 보내기 전 검사를 한다(아래). 그 밖이면 merge Task · 게이트를 만든다 |
| `needs-fix: <사람 글>` | 러너에 `security-fix <사람 글>` 을 보낸다. 러너가 `DONE fix` 를 보내면 security 게이트를 다시 만든다 |
| `escalate` | 항목을 `blocked` 로 두고 `security.escalation` 안내만 사람에게 보인다. 감독은 외부 채널에 쓰지 않는다 |

## merge 게이트

- `aw msg inbox --json`의 해당 완료 메시지에서 `change_review.record`와 `major`를 읽는다. 필드가 없거나 `major`가 비면 자동 머지 조건을 충족하지 않는다.
- 카드 `done` = security 통과 + CI 상태(`aw tracker change-status` 의 `CHECKS`) + 전달물 리뷰 결과(러너 `DONE` 의 `CHANGE_REVIEW`), `evidence` = 전달물 위치 · 전달물 리뷰 기록 위치.
- 전달물 리뷰는 ship 이 전달물을 만든 뒤 Claude 가 남긴 코멘트다(stage-ship references/change-review.md). 사람은 코멘트를 보고 머지하거나, 반영하려면 `apply-review` 를 고른다.
- 사람은 `merge.method` 로 머지한 뒤 판정한다.

| 판정 | 감독 행동 |
| --- | --- |
| `merged` | 1) `aw tracker change-status <C>` 가 `STATE=merged` 인지 확인한다. 머지되지 않았으면 그렇다고 알리고 다시 묻는다. 충돌 · 뒤처짐이면 정렬 뒤 merge 게이트를 다시 만든다. 2) merge Task 를 `completed` 로 닫는다. 3) 러너에 `merged` 를 보낸다. 4) 머지 대기열에서 빼고 대기 풀기를 한다. 5) 결과를 한 번에 알린다(아래) |
| `hold: <사유>` | merge Task 를 `blocked` · `hold — <사유>` 로 둔다. 머지 대기열에서 빠지므로 대기 풀기를 한다 |
| `apply-review` | 러너에 `comments <위치>` 를 보낸다(아래 리뷰 코멘트 전달) |
| `align` | 정렬 보내기 전 검사를 한 뒤 러너에 `align` 을 보낸다 |

- 감독은 트래커에서 전달물이 머지됐음을 확인한 뒤에만 merge Task 를 완료로 바꾼다.
- 전달물이 머지 없이 닫혔으면 merge Task 를 `blocked` 로 두고 알린다. 머지 대기열에서 빠지므로 대기 풀기를 한다.
- 사람이 게이트를 거치지 않고 머지했으면 생존 감시가 찾는다([health.md](health.md#처리표)).

## 머지 대기열과 머지 전 정렬

머지 전 정렬(rebase · 파생 경로 다시 만들기 · patch-id 비교)은 러너가 한다([overview](../../../docs/overview.md) 10절, `run-item`). 감독은 언제 누구에게 `align` 을 보낼지만 정한다.

겹치는 전달물끼리는 한 번에 하나만 정렬한다. 근거: 같은 파일을 고친 전달물이 동시에 정렬하면 한쪽의 머지가 다른 쪽을 다시 충돌시킨다.

### 대기열

- 대기열은 security 를 통과했지만 머지되지 않은 전달물이다.
- 순서는 security 를 처음 통과한 시각이다. 다시 통과해도 첫 시각을 쓴다. 사람이 순서를 정하면 그 순서를 따른다.
- 상태는 셋이다: `aligning`(정렬을 보냄) · `merge_gate`(merge 게이트 대기) · `align_wait <앞선 전달물>`(차례 기다림).
- 대기열의 원본은 merge Task 의 상태 · 결과(`align-wait — <앞선 전달물>, 겹친 파일 <n>`)와 security 게이트의 판정 시각이다. 감독 인계 파일의 `align_queue` 절에도 적는다.

### 정렬 보내기 전 검사

1. 앞선 전달물을 정한다: 대기열의 `aligning` · `merge_gate` 전달물(순서와 관계없이)과, 이 전달물보다 순서가 앞선 `align_wait` 전달물이다. 이 전달물을 기다리는 `align_wait` 전달물은 앞선 전달물로 보지 않는다. 머지 게이트에서 다시 정렬할 때 서로 기다리는 교착을 막기 위해서다.
2. `aw tracker changed-files <C>` 로 이 전달물과 앞선 전달물의 바뀐 파일을 비교한다. `merge.derived_paths` 는 비교에서 뺀다.
3. 겹치지 않으면 러너에 `align` 을 보낸다. 상태는 `aligning` 이다.
4. 겹치면 보내지 않는다. merge Task 를 `blocked` · `align-wait — <앞선 전달물>, 겹친 파일 <n>` 으로 두고 한 줄 알린다.

### 대기 풀기

앞선 전달물이 대기열에서 빠지면(머지 확인, 닫힘, merge Task 실패, 사람 보류, 정렬 중 `BLOCKED`) 감독은 `align_wait` 전달물을 순서대로 다시 검사한다.

1. 겹침이 남으면 결과의 앞선 전달물만 고친다(`aw task update <task> result="align-wait — …"`).
2. 겹침이 없으면 대기 Task 를 `completed` · `released` 로 닫는다.
3. `aw tracker change-status <C>` 로 머지 가능 상태를 본다. 충돌 · 뒤처짐이면 `align` 을 보내고, 아니면 merge Task 와 게이트를 만든다.
4. 그러면 그 전달물이 다음 검사에서 앞선 전달물로 잡혀, 겹치는 전달물끼리 한 번에 하나만 나간다.

- 앞선 전달물이 보류로 빠지면 뒤 전달물이 먼저 나간다. 보류가 풀린 전달물은, 겹치는 전달물이 이미 나갔으면 `align_wait` 가 된다.
- resume 때 `align-wait` 결과의 merge Task 는 보류가 아니다. 대기 풀기를 한 번 한다.

### 정렬 결과

- `DONE rebase` · `RANGE_DIFF=same`: security · verify 를 다시 하지 않는다. merge 게이트를 만든다.
- `DONE rebase` · `RANGE_DIFF=changed`: security 부터 다시 한다.
- 정렬 중 충돌은 러너가 `align-conflict` 질문(게이트)이나 `BLOCKED align-conflict`(environment 게이트, `skip` 없음)로 올린다.

## 자동 머지

`auto_merge.enabled` 가 true 일 때만 한다. 기본은 꺼짐이다. 근거: 머지는 되돌리기 비싼 행위다. 켰을 때의 근거: 간단한 수정은 사람의 머지 확인 단계가 가장 오래 기다렸다.

- 대상: direct 경로 전달물만. standard 경로 전달물은 언제나 사람이 security 확인 · 머지를 한다.
- 시점: direct 러너의 `DONE`(후속 `DONE comments` · `DONE fix` 포함)을 받았을 때.
- 아래 조건을 차례로 본다. 하나라도 어긋나면 그 자리에서 멈추고 평소 게이트(security → merge)로 간다. 카드 `done` 칸에 어긋난 조건을 적는다.

| 순서 | 조건 | 어긋날 때 |
| --- | --- | --- |
| 1 | 리뷰: 그 항목의 pending review 게이트가 없다. 전달물에 사람이 단 미해결 코멘트나 변경 요청 리뷰가 없다. 러너 `DONE` 의 `CHANGE_REVIEW` 가 `major=0` 이다(`n/a` 면 어긋난 것으로 본다) | 평소 게이트 |
| 2 | 검증: 완료 보고 `VERIFIED` 가 HEAD 이고(`skipped` 가 아님) 검증 기록 위치가 있고 통과했다 | `skipped` 면 자동 머지하지 않는다 |
| 3 | CI: `aw tracker change-status` 의 `CHECKS` 가 모두 통과 또는 건너뜀이다. 진행 중이면 한 번만 끝날 때까지 기다린다 | 실패면 평소 게이트. dispatch/v1 에 CI 실패 후속 종류가 없으므로 러너에 따로 보내지 않는다 |
| 4 | 보안 자동 통과: 전달물 본문의 보안 분류가 해당 없음이고, `aw tracker changed-files` 의 파일이 모두 `auto_merge.safe_paths` 안이다 | security 게이트를 사람에게 올린다. 사람이 `ok` 로 판정하면 merge 게이트 대신 5 로 간다 |
| 5 | 머지 상태: `MERGEABLE=clean` | `conflict` · `behind` 면 정렬 보내기 전 검사 → 정렬 뒤 5 부터 다시. `unknown` 이면 merge 게이트를 사람에게 올린다 |
| 6 | 머지: `aw tracker merge <C> --expected-head <VERIFIED 의 HEAD> --method <merge.method> --role supervisor` | 실패(`head-moved` · `not-mergeable` · `dirty-base`)면 merge 게이트를 사람에게 올린다. 카드 `evidence` = 오류 줄 |

자동 머지 끝:

1. `aw tracker change-status <C>` 로 머지를 확인한다.
2. security 게이트를 만들지 않았으면 기록용 security Task 를 만들고 바로 `completed` · `auto-pass` 로 닫는다.
3. 러너에 `merged` 를 보낸다.
4. 대기 풀기를 한다.
5. 보고한다. 첫 줄: `자동 머지 <key> <C> — 리뷰 · CI · 검증 통과, 보안 <자동 통과|사람 확인>`.

## 머지 확인 뒤 정리

보드를 설정했으면 작업 항목을 `aw tracker show <ID>`로 다시 읽는다. 이미 `done`이나 `closed`이면 `aw tracker status <ID> <확인한 상태> --board-only --key <KEY> --role supervisor`로 보드를 맞춘다. 열려 있는 항목은 닫지 않는다. `WARN`은 기록하고 사람에게 알린다.

러너의 `DONE merged` · `DONE closed` 를 받으면 다음 Task 를 만들지 않고, 묻지 않고 정리한다.

1. 그 항목의 Task 를 모두 닫고, 끝난 워커를 모두 놓는다(`aw task release <worker>`). 근거: 워커가 남아 있으면 정리 도구가 그 작업 공간을 지우지 못하는 것으로 남긴다.
2. 머지 대기열에서 빼고 대기 풀기를 한다.
3. `WORKTREE_CLEAN=no` 면 남은 변경 줄 수를 사람에게 알린다.
4. 프로젝트가 정리 명령(`commands.cleanup`)을 두었으면 머지를 확인한 뒤에만 돌린다. 그 명령이 정리할 수 있다고 한 것만 지우고, 확인 필요 · 보존은 보고만 한다. 감독은 작업 공간 폴더 · 브랜치를 직접 지우지 않는다.
5. 한 번에 알린다: 작업 항목 · 전달물 · 검증 기록 위치, 체크된 AC, 후속 후보와 올리는 법, 남은 일. 그 항목에서 판정된 decision 게이트(`D-n`)나 review 게이트(`R-n`)가 하나라도 있었으면 `CIR 후보 — record-cir <항목 또는 전달물> 로 판정한다` 한 줄을 더한다. 감독은 게이트 이력(`aw gates list`)만 보고, CIR 판정 · 초안 · 등록을 하지 않는다. 근거: 사람이 방향을 정한 흔적이 게이트이고, CIR 은 사람이 확인해야 의도 기록이 된다.

- 러너가 `merged` 를 받지 못하면(`inactive`) 같은 spec 으로 새 `run`(direct 는 `direct`) Task 를 띄워 보낸다([intake.md](intake.md#다시-띄우기)).

## 리뷰 코멘트 전달

입력 `comments <전달물>` 이나 merge 판정 `apply-review` 로 한다.

1. 전달물로 항목을 찾는다. `aw tracker change-status <C>` 의 `BRANCH` 에서 상태 키를 읽는다(`vcs.branch_pattern` 에 `{key}` 가 있다). direct 는 `new-<slug>` 다.
2. 그 항목의 가장 최근 러너 Task 를 찾는다: `aw task list --item <key> --stage run --all`(direct 는 `--stage direct`). 인계로 여러 개일 수 있으므로 가장 최근 것을 쓴다.
3. `comments <위치>` 한 줄을 파일에 쓰고 `aw msg send <task> <파일> --subject comments` 로 보낸다. 감독은 코멘트 본문을 읽지 않고 위치만 넘긴다.
4. 종료 코드 3 · `waiting-reply` 면 러너가 답을 기다린다. 보내지 않고 그 질문이 풀린 뒤 보낸다. `inactive` 면 같은 stage 의 새 Task 를 옛 spec 으로 띄운 뒤 보낸다.
5. 러너는 코멘트를 `R-n` 으로 분류해 모두 게이트로 올린다. 사람이 단 코멘트는 자동 판정하지 않는다.
6. 러너가 `DONE comments` 를 보내면 security 부터 다시 한다.
