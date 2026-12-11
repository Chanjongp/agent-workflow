# 머지 전 정렬 (rebase)

보안 확인 뒤 전달물이 기준 브랜치와 충돌하거나 뒤처지면 감독이 러너에 정렬을 보낸다. 러너는 상태의 `stage` 를 `align` 으로, `pre_rebase_sha` 를 지금 HEAD 로 적고 가장 최근 ship 인스턴스에 메시지를 보낸다. 인스턴스가 없으면 새 ship 을 띄운다. 그때 입력 줄에 정렬 시작 신호 `MODE: align` 과 `PRE_REBASE_SHA` 가 있고(role-input/v1), 같은 메시지가 입력 뒤 사람 글로 붙는다. 전체 흐름은 [overview 10절](../../../docs/overview.md) 이다.

ship 은 rebase, 커밋 · push, rebase 전후 비교(patch-id)를 한다. 파생 파일 다시 만들기는 implement, 보안 확인 · verify 재실행 판단은 러너가 `aw report apply --mode align` 으로 한다. 정렬은 코드 리뷰를 다시 하지 않는다. 사람이 코드 충돌을 합친 경우만 delta 재리뷰를 한다.

## 1단계 — rebase

러너 메시지:

```text
ALIGN: rebase onto <원격>/<기준 브랜치>
PRE_REBASE_SHA: <rebase 전 HEAD>
DERIVED_PATHS: <profile merge.derived_paths>
```

1. 추적 파일에 커밋하지 않은 변경이 있거나 HEAD 가 `PRE_REBASE_SHA` 와 다르면 `blocked` 로 보고한다.
2. 원격(`vcs.remote`)을 받는다. 작업 트리는 바꾸지 않는다.
3. 메시지의 기준 위로 대화형이 아닌 rebase 를 한다. 비게 된 커밋은 건너뛴다.
4. 충돌이 나면 파일마다 나눈다.

| 충돌 파일 | 행동 |
| --- | --- |
| 모두 `DERIVED_PATHS` 아래다 | 기준 쪽 내용을 받고 rebase 를 잇는다(rebase 중에는 ours 가 기준 쪽이다). 받은 파일을 기록한다 |
| 하나라도 `DERIVED_PATHS` 밖이다 | rebase 를 취소해 원래 HEAD 로 돌아간다. 손으로 합치지 않는다. 두 변경의 의도를 함께 읽어야 하기 때문이다 |

5. 코드 충돌로 취소했으면 `blocked` 로 보고한다. `NEXT_INPUT` 은 `code conflict: <파일 목록>` 으로 시작한다. 러너가 이 줄로 `align-conflict` 질문을 만든다.
6. rebase 가 끝나면 push 하지 않고 `done` 으로 보고한다. `ARTIFACTS`: `change=<전달물>` · `head=<rebase 뒤 HEAD>` · `old=<PRE_REBASE_SHA>` · `conflicts=<기준 쪽을 받은 파일 또는 none>`.

## 2단계 — 커밋 · push

러너가 implement 에게 파생 경로를 다시 만들게 한 뒤(`ROLLBACK_INPUT: regenerate`) 같은 ship 인스턴스에 커밋 · push 를 시킨다.

1. 다시 만든 파생 파일을 파생 경로 커밋 하나로 남긴다. 바뀐 것이 없으면 커밋 없이 push 만 한다.
2. lease 확인 강제 push(`--force-with-lease`, 원격의 옛 머리 = `PRE_REBASE_SHA`)로 항목 브랜치를 보낸다. `delivery.kind = patch` 면 push 대신 patch 파일을 다시 만든다.
3. 리뷰 역할을 띄우지 않는다.
4. 파생 경로를 뺀 diff 의 안정 patch-id 를 rebase 전후로 비교한다. `BASE` 는 `<vcs.remote>/<vcs.base_branch>`, `EXCL` 은 `DERIVED_PATHS` 의 글롭마다 `':(glob,exclude)<글롭>'` 을 붙인 pathspec 이다.

```sh
OLD_MB=$(git -C <ws> merge-base <PRE_REBASE_SHA> BASE)
NEW_MB=$(git -C <ws> merge-base HEAD BASE)
OLD_ID=$(git -C <ws> diff "$OLD_MB" <PRE_REBASE_SHA> -- . EXCL | git patch-id --stable | cut -d' ' -f1)
NEW_ID=$(git -C <ws> diff "$NEW_MB" HEAD -- . EXCL | git patch-id --stable | cut -d' ' -f1)
```

5. `done` 으로 보고한다. `ARTIFACTS` 에 `change=` · 새 `head=` · `range_diff=same`(두 값이 같다) 또는 `range_diff=changed` 를 쓴다. 비교 명령이 실패하면 `range_diff=changed` 로 쓰고 `NOT_DONE` 에 이유를 남긴다(같다고 추측하지 않는다).

## 사람이 코드 충돌을 합친 뒤

- 사람이 충돌을 합치고 push 하면 러너가 `REVIEW_ROUND: <k>r<j>` 로 delta 재리뷰를 시킨다.
- 리뷰 범위는 rebase 전 변경 diff 와 지금 변경 diff 를 파생 경로를 빼고 견준 차이뿐이다. 리뷰 인스턴스 하나(`REVIEW_MODELS` 의 delta 등급)로 본다([review.md](review.md)).
- 지적이 있으면 보통의 리뷰처럼 `R-n` 으로 돌려준다.

## 하지 않는 것

- 코드 충돌을 직접 풀기, 파생 경로 밖 파일을 기준 쪽으로 덮기, 파생 파일을 손으로 고치기.
- 병합 커밋 만들기, 기준 브랜치에 push, lease 없는 강제 push.
- 다른 전달물 정렬. 겹치는 전달물을 한 번에 하나만 정렬하는 순서는 감독의 정렬 대기열이 정한다.
