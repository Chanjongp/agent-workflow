# 머지 전 정렬 (`align`)

보안 확인 뒤 전달물이 기준 브랜치와 충돌하거나 뒤처지면 감독이 후속 `align` 을 보낸다(`merge` 게이트의 `align` 판정도 같다). 겹치는 전달물을 한 번에 하나만 정렬하는 대기열은 감독이 맡는다. 원칙은 [overview 10절](../../../docs/overview.md#10-머지-전-정렬)이다. rebase · 커밋 · push · patch-id 비교는 ship 이 VCS 명령으로 하고, 러너는 역할 보고를 `aw report apply <key> <보고> --stage <역할> --mode align` 으로 기록해 그 `NEXT` 로 다음 걸음을 고른다(아래 6번 표). 이 명령은 상태 stage 를 `align` 으로 두고 되돌림 회차를 올리지 않는다.

- 정렬은 코드 리뷰를 다시 하지 않는다. rebase 와 파생 경로 다시 만들기는 코드 의미를 바꾸지 않기 때문이다.
- 코드에서 기계로 다시 만드는 파생 경로(`merge.derived_paths`)의 충돌은 손으로 합치지 않는다. 기준 쪽을 받은 뒤 이 변경의 판으로 다시 만든다. 근거: 파생 파일은 병렬 변경끼리 충돌하기 쉽고, 파생 값은 코드에서 다시 만들 수 있다.
- 아래에서 `<ws>` 는 상태 `workspace`, `BASE` 는 `<vcs.remote>/<vcs.base_branch>`, `EXCL` 은 `merge.derived_paths` 의 글롭마다 `':(glob,exclude)<글롭>'` 을 붙인 pathspec 이다.

## 1. 시작 기록

1. `aw state set <key> stage=align` 을 쓴다.
2. `aw state incr <key> followups_count.rebase` 로 정렬 회차 `j` 를 정한다(칸이 없으면 0 에서 만든다).
3. `aw ledger add <key> --stage align --status start --summary "머지 전 정렬 <j>" --next rebase` 를 쓴다.

## 2. rebase (ship)

1. rebase 전 HEAD 를 적는다: `OLD=$(git -C <ws> rev-parse HEAD)`, `aw state set <key> pre_rebase_sha=<OLD>`.
2. 가장 최근 ship 인스턴스에 `resume_role` 로 rebase 를 시킨다. 인스턴스가 없으면 `aw role-input <key> ship` 으로 입력을 만들어 같은 등급으로 `-h<m>` 이름을 띄운다. 상태 stage 가 `align` 이고 `pre_rebase_sha` 가 있으므로 입력에 정렬 시작 신호 `MODE: align` · `PRE_REBASE_SHA` 가 자동으로 들어간다(검사 게이트 줄은 없어도 된다). 아래 메시지는 입력 블록 뒤 사람 글로 붙인다. 메시지:

```text
ALIGN: rebase onto <BASE>
PRE_REBASE_SHA: <OLD>
DERIVED_PATHS: <merge.derived_paths>
추적 파일에 미커밋 변경이 있거나 HEAD 가 PRE_REBASE_SHA 와 다르면 blocked 로 보고한다.
기준 브랜치를 받아 와 rebase 한다. 충돌 파일이 모두 DERIVED_PATHS 아래면 기준 쪽을 받고 잇는다(rebase 중에는 ours 가 기준 쪽이다). 커밋이 비면 건너뛴다.
DERIVED_PATHS 밖 충돌이 하나라도 있으면 rebase 를 취소하고 blocked, NEXT_INPUT 에 code conflict: <파일 목록>.
rebase 가 끝나면 push 하지 않고 done 으로 보고한다. ARTIFACTS: change=<전달물> · head=<rebase 뒤 HEAD> · old=<OLD> · conflicts=<기준 쪽을 받은 파일 또는 none>.
코드를 고치지 않고 충돌을 손으로 합치지 않는다. 리뷰 역할을 띄우지 않는다.
```

3. 보고를 `aw report apply <key> <보고> --stage ship --mode align` 으로 검증 · 기록한다. rebase 만 끝난 보고(`range_diff` 없음)는 `NEXT=align` 이다. 3번으로 간다.
4. `blocked` 이고 `code conflict:` 면 `NEXT=gate` `KIND=align-conflict` `QUESTION=` 이 나온다. 아래 코드 충돌 절로 간다.
5. 그 밖의 `blocked` 면 러너 인계 파일을 쓰고 `BLOCKED environment — <이유>` 로 끝낸다.

## 코드 충돌

1. `aw card <key> --stage align-conflict --done "rebase 중 파생 경로 밖 충돌" --why "두 변경의 의도를 함께 읽어야 한다" --evidence <충돌 파일 목록>` 뒤에 `QUESTION` 줄을 붙여 묻는다(권장: 사람이 직접 푼다).
2. 답이 무엇이든 러너 인계 파일을 쓴다. `remaining` 에 다시 시작할 단계(아래 3번)와 `pre_rebase_sha` 를 적는다.
3. 답 1(사람이 푼다): `BLOCKED align-conflict — 사람이 푼다: <파일 목록>` 으로 끝낸다. 답 2(머지 보류): `BLOCKED align-conflict — 머지 보류: <파일 목록>` 으로 끝낸다. 감독은 건너뛰기 없는 environment 게이트를 만든다.
4. 사람이 충돌을 합치고 push 한 뒤 `env-resolved` 가 오면 3번부터 한다. 사람이 코드를 합쳤으므로 이 정렬의 `aw report apply … --mode align` 에는 모두 `--human-merged` 를 붙인다. 이 명령이 비교 결과와 관계없이 `RANGE_DIFF=changed` 로 보고, delta 재리뷰(`NEXT=review`, 7번)와 verify 를 다시 하게 한다.

## 3. 파생 경로 다시 만들기

1. 이 변경이 파생 경로를 바꿨는지 본다: `git -C <ws> diff --name-only $(git -C <ws> merge-base HEAD BASE) HEAD -- <merge.derived_paths>`. 충돌이 없어도 목록이 있으면 다시 만든다. 목록이 비었고 `conflicts=none` 이면 4번으로 간다.
2. 새 implement 를 띄운다. 되돌림으로 세지 않는다. `aw state incr <key> followups_count.regenerate` 로 `j` 를 올리고, 입력은 `aw role-input <key> implement --followup regenerate ROLLBACK_INPUT=@<파일>` 로 만든다. 이름은 `implement-<item>-<k>g<j>`([roles.md](roles.md#인스턴스-이름))다. 파일 첫 줄 `regenerate — <merge.regenerate>`, 다음 줄부터 다시 만들 경로와 기준 쪽을 받은 파일 목록.
3. implement 는 `pre_rebase_sha` 이후로 밀린 파생 값을 고친다. 충돌 파일마다 이 변경이 rebase 전에 더하거나 고친 항목이 빠졌으면 다시 넣는다. 파생 경로 밖은 고치지 않는다.
4. 보고를 `aw report apply <key> <보고> --stage implement --mode align` 으로 기록한다. done 이면 `NEXT=ship`, failed 면 `NEXT=implement`(되돌림 아님)다.
5. 검사 게이트는 파생 경로 검사 줄 하나다: implement 보고 `CHECKS` 에 `merge.regenerate` 명령(또는 `[[checks]]` 중 `produces` 가 파생 경로에 맞는 검사) 줄이 `pass` 인지 본다. 아니면(`NEXT=implement` 포함) 같은 인스턴스에 오류 전문을 주어 다시 받는다.

## 4. 커밋 · push (ship)

1. 같은 ship 인스턴스에 보낸다: 다시 만든 것을 커밋 하나로 남기고 lease 확인 강제 push 로 올린다. 바뀐 것이 없으면 커밋 없이 push 만 한다. 그 뒤 파생 경로를 뺀 patch-id 를 rebase 전후로 비교해 `ARTIFACTS` 에 `range_diff=same|changed` 를 싣는다(5번). 리뷰 역할을 띄우지 않는다.
2. 보고를 `aw report apply <key> <보고> --stage ship --mode align [--human-merged]` 로 기록한다. ship 보고의 `head=` 가 새 HEAD 다. `NEXT` 는 6번 표대로 간다.

## 5. 코드 비교 (patch-id, ship 이 한다)

ship 이 파생 경로를 뺀 diff 의 안정 patch-id 를 rebase 전후로 비교해 `range_diff` 로 보고한다. 러너는 다시 계산하지 않는다. 명령은 아래와 같다([stage-ship align.md](../../stage-ship/references/align.md)).

```sh
OLD_MB=$(git -C <ws> merge-base <pre_rebase_sha> BASE)
NEW_MB=$(git -C <ws> merge-base HEAD BASE)
OLD_ID=$(git -C <ws> diff "$OLD_MB" <pre_rebase_sha> -- . EXCL | git patch-id --stable | cut -d' ' -f1)
NEW_ID=$(git -C <ws> diff "$NEW_MB" HEAD -- . EXCL | git patch-id --stable | cut -d' ' -f1)
```

- 같으면 `range_diff=same`, 다르면 `range_diff=changed` 다.
- 사람이 코드 충돌을 합쳤으면 값과 관계없이 `changed` 다(`--human-merged` 가 그렇게 다룬다).

## 6. 다시 할 것 (`NEXT`)

`aw report apply … --mode align` 의 `NEXT` 를 따른다. 판정 근거는 보고의 `range_diff`, 상태 `ui_change`(implement 보고 `ui_change` 를 옮긴 값), profile `verify.kind` 다.

| `NEXT` | 언제 | 러너가 하는 것 |
| --- | --- | --- |
| `align` | rebase 만 끝났다 | 3번(파생 경로) → 4번(커밋 · push) |
| `ship` | 파생 경로를 다시 만들었다 | 4번 |
| `done` | `same`, 또는 `changed` 이고 화면 변경이 없거나 `verify.kind = none`, 또는 verify 가 끝났다 | 8번. `same` 이면 리뷰 · 보안 확인 · verify 를 다시 하지 않는다. `changed` 면 감독이 security 게이트부터 다시 연다 |
| `verify` | `changed` 이고 화면이 바뀌는 변경 | verify 다음 run([verify.md](verify.md)). 기준 쪽 스키마 변경으로 생성 산출물이 달라져 `changed` 가 나와도 같다. verify 보고도 `--mode align` 으로 기록한다 → `NEXT=done` |
| `review` | `--human-merged` 이고 보고에 delta 리뷰 줄이 없다 | 7번 |
| `gate` | rebase 코드 충돌(`KIND=align-conflict`) | 위 코드 충돌 절 |

## 7. delta 재리뷰 (사람이 충돌을 합쳤을 때만)

`NEXT=review` 면 verify 전에 같은 ship 인스턴스에 delta 재리뷰를 시킨다. rebase 전 변경 diff 와 지금 변경 diff 를 파생 경로를 빼고 견주어 다른 부분만 리뷰 인스턴스 하나(delta 등급)로 본다. 메시지에 `REVIEW_ROUND: <k>r<j>` 를 넣는다(`j` = `followups_count.rebase`, 값은 `aw handoff path <key> --scope role:review --followup rebase` 의 `ROUND`). 지적이 오면 [review-triage.md](review-triage.md) 를 그대로 적용한다. 지적 없이 끝난 ship 보고(`CHECKS` 에 `review — pass — round <k>r<j>: …`)를 `--mode align --human-merged` 로 기록하면 `NEXT` 가 `verify` 또는 `done` 이다.

## 8. 끝 (`NEXT=done`)

`DISPATCH=DONE rebase` · `RANGE_DIFF=` 가 함께 나온다.

1. `aw state set <key> verified_sha=<새 HEAD>` 를 쓴다(`changed` 로 verify 를 다시 했으면 verify 보고가 이미 썼다). 실행 환경을 띄웠으면 [finish.md](finish.md#실행-환경-내리기) 대로 내린다.
2. `aw ledger add <key> --stage align --status done --summary "RANGE_DIFF=<값> · CONFLICTS=<값>" --next "<merge 또는 security> 게이트"` 를 쓴다.
3. `aw state set <key> stage=merge status=waiting` 을 쓴다(`changed` 면 `stage=security`).
4. 완료 보고를 보낸다.

```text
DONE rebase
HEAD=<새 HEAD>
RANGE_DIFF=<same|changed>
CONFLICTS=<기준 쪽을 받은 파일 목록 또는 none>
```
