# CLI — `scripts/aw.py`

스킬은 결정적인(판단이 필요 없는) 일을 이 CLI 로 한다. 판단은 스킬을 읽는 에이전트가 한다.

- 실행: `<agent-workflow>/scripts/aw [--profile <경로>] <묶음> <연산> [인자]`. 스킬 안에서는 `aw` 로 줄여 쓴다. `<agent-workflow>` 를 찾는 법은 아래 [aw 찾기](#aw-찾기)다.
- `scripts/aw` 는 Python 3.11 이상(공식 3.13)을 골라 `scripts/aw.py` 를 돌리는 실행기다. 순서는 `AW_PYTHON` → `python3.13` → `python3.12` → `python3.11` → `python3` 이다. 맞는 판이 없으면 안내하고 종료 2 로 끝난다. `python3.13 <agent-workflow>/scripts/aw.py` 처럼 직접 불러도 같다. 3.11 보다 낮은 판으로 부르면 필요한 판을 알리고 종료 2 로 끝난다([ADR 0020](adr/0020-python-support-and-ci.md)).
- profile: 인자나 환경변수 `AW_PROFILE` 로 지정한다. 생략하면 현재 폴더부터 위로 `.agent-workflow/profile.toml` 을 찾고, 작업 트리에서 찾지 못하면 메인 체크아웃을 본다. 개인 덮어쓰기 `profile.local.toml` 은 메인 체크아웃 → profile 옆 → `AW_PROFILE_LOCAL` 순서로 합친다. [profile/v1](../contracts/profile/v1/README.md#개인-덮어쓰기).
- 출력: 사람이 읽는 줄과 `KEY=value` 줄. `--json` 을 받는 연산은 JSON 을 낸다.
- 종료 코드: `0` 성공 · `1` 판정 실패(검사 불통과, 상한 넘음) · `2` 사용 오류 · `3` 충돌(갱신 시각 · 잠금) · `4` 범위 위반(가드) · `5` 일부 실패.

모듈: 묶음마다 `scripts/awf/cli/<묶음>.py` 가 `register(subparsers)` 로 연산을 등록한다. 구현 로직은 `scripts/awf/<모듈>.py` 에 두고 CLI 모듈은 얇게 둔다.

## aw 찾기

`<agent-workflow>` 는 이 저장소(체크아웃 또는 런타임 플러그인 캐시)의 루트다. 스킬은 이 순서로 정한다([ADR 0021](adr/0021-plugin-manifests-and-aw-location.md)).

1. 환경 변수 `AW_HOME` 이 있으면 그 값.
2. 없으면 지금 읽는 스킬 폴더에서 링크를 따라 두 단계 위: `cd -P <스킬 폴더>/../.. && pwd`. 스킬 폴더는 `<agent-workflow>/skills/<스킬>` 이므로 프로젝트 링크 설치와 플러그인 설치에서 모두 맞다. `-P` 가 링크를 따라가므로 프로젝트의 `.claude/skills/<스킬>` 링크에서 시작해도 된다.
3. 그 폴더에 `scripts/aw` 가 없으면 멈추고 사람에게 묻는다.

스킬 폴더의 절대 경로를 런타임이 어떻게 알려 주는지는 런타임 어댑터 README 에 쓴다([claude-code](../adapters/runtime/claude-code/README.md#스킬-폴더와-플러그인) · [codex](../adapters/runtime/codex/README.md#스킬-폴더와-플러그인)).

플러그인으로 설치하면 `<agent-workflow>` 는 런타임이 스킬을 읽는 폴더다. Codex 는 캐시 폴더라 플러그인 버전마다 바뀌고, Claude Code 는 로컬 폴더 마켓플레이스면 원본 체크아웃이다(런타임 어댑터 README). 플러그인을 업데이트한 뒤에는 `setup-project update` 로 역할 정의와 훅을 다시 맞춘다.

## 묶음과 연산

### 계약 · 설정

| 명령 | 하는 일 | 출력 |
| --- | --- | --- |
| `aw validate <계약> <파일>… [--against <작업 항목 파일>] [--body-only]` | 계약 검증. `plan … --against F` 는 계획 검사에 더해 T-nn ↔ 작업 항목 AC 대응(모든 AC 가 T-nn 에 걸리고, T-nn 이 없는 AC 를 가리키지 않음)을 본다. `work-item … --body-only` 는 frontmatter 없이 본문만 본다(원격 트래커 본문 · 게시 전 초안). 다른 계약에 주면 종료 2 | `OK` · `FAIL` 줄 |
| `aw profile show [--json] [--slug S]` | 기본값을 채우고 경로를 펼친 profile | JSON 또는 `KEY=value` |
| `aw profile check` | profile 계약 검사. 이 워크플로가 런타임 플러그인으로도 설치되어 있고 그 프로젝트에 스킬 링크도 있으면 경고한다(종료 코드는 그대로) | `PROFILE=ok` 또는 오류. 겹치면 `WARN=dual-install:<런타임>:<설치>` 줄 |

### 상태 (`state/v1`, 러너만 쓰기)

| 명령 | 하는 일 | 출력 |
| --- | --- | --- |
| `aw state init <key> --route <r> [--item ID] [--title T] [--request-file F] [--run-key K] [--force]` | 상태를 만든다(stage `intake`, ledger 에 `start` 줄). `work_dir` 는 profile `paths.work_dir` 의 `{slug}` 를 key 로 펼친다. 이미 있으면 소유를 잡고 준 값만 고친다. 다른 실행이 쥐고 있으면 거부(종료 3) | `STATE=<경로>` `WORK_DIR=<경로>` `CREATED=yes\|no` `OWNER=` |
| `aw state get <key> [<점 경로>]` | 값 읽기 | 값 또는 JSON |
| `aw state set <key> <점 경로>=<값>… [--run-key K]` | 값 쓰기(JSON 리터럴이면 해석). `version` · `key` · `created_at` · `updated_at` · `owner` 는 못 고친다. status 를 done · closed 로 바꾸면 소유를 풀고 `finished_at` 을 채운다. 검증에 실패하면 쓰지 않는다(종료 2) | `STATE=<경로>` |
| `aw state incr <key> <점 경로> [--run-key K]` | 정수 칸 +1. 없는 칸 · 중첩 객체는 0 에서 만든다(예: `followups_count.rebase`). `rollbacks.<키>` 는 상한도 판정한다(`VALUE > rollback_max` 면 넘음, 종료 1). `review` 는 상한 대신 `limits.review_followup_round` 로 거르므로 늘 `OVER=no` | `VALUE=n` `LIMIT=<rollback_max, rollbacks 만>` `OVER=yes\|no` |
| `aw state append <key> <점 경로> <값> [--run-key K]` | 목록에 더하기 | `COUNT=n` |
| `aw state list` | 상태 목록 | 표 |
| `aw state resume <key> [--run-key K] [--force]` | 소유를 이 실행으로 가져오고 status 를 active 로 둔다. 끝난 상태면 종료 3 | `STATE=` `STAGE=` `STATUS=` `OWNER=` |
| `aw state done <key> [--run-key K]` | stage=done, finished_at, 소유 풀기 | `DONE=<key>` |
| `aw state path <key>` | 상태 파일 경로 | 경로 |

- `run_key`: `--run-key` 가 없으면 환경변수 `AW_RUN_KEY`, 그것도 없으면 `manual`(init · resume). 쓰기 연산(set · incr · append · done · `report apply` · `ledger add`)은 `--run-key` 나 `AW_RUN_KEY` 가 있을 때만 `owner.run_key` 와 대조한다(다르면 종료 3).
- 모든 쓰기는 잠금 파일 안에서 다시 읽고 계약 검증 뒤 임시 파일 → 교체로 쓴다. 시각은 profile `time.zone` 기준(테스트는 `AW_NOW` 로 고정).

### 러너 도구 (L3)

| 명령 | 하는 일 | 출력 |
| --- | --- | --- |
| `aw role-input <key> <role> [KEY=VALUE…] [--followup comment\|security\|regenerate\|rebase]` | 상태 · profile 로 `role-input/v1` 블록을 만들고 검증한다(실패면 종료 2). 자동으로 채우는 키: 공통 · `TITLE` · `WORKSPACE` · `BRANCH` · `CONTEXT_HANDOFF`(다음 역할 인계 경로), analyze `INPUT`(item_id 또는 request_file), direct 경로 `MODE: direct` · `ANALYSIS`, implement `APPROVED_PLAN`(`<work_dir>/plan.md` 가 있으면) · `COPY_RULES`(`style.product_copy`), ship `CHECKS_GATE`(`<work_dir>/checks-gate.txt`) · `REVIEW_ROUND`(rollbacks.review+1) · `REVIEW_MODELS`, 상태 stage 가 `align` 이고 `pre_rebase_sha` 가 있으면 ship `MODE: align` · `PRE_REBASE_SHA`, verify `CHANGE` · `EXPECTED_HEAD`(verify_last_sha) · `RUN` · `PLAN_RECORD`. `--followup` 은 되돌림으로 세지 않는 재실행의 회차 `<k><c\|s\|g\|r><j>`(j = `followups_count.<종류>`, 0 이면 종료 2)를 implement 인계 파일 경로 · ship `REVIEW_ROUND` 에 쓴다(implement · ship 만). `KEY=@<파일>` 은 파일에서 읽고(첫 줄 값, 나머지 이어지는 줄), `KEY=` 는 자동 키를 뺀다 | 블록 |
| `aw report apply <key> <보고 파일> [--stage S] [--summary …] [--run-key K] [--mode align [--human-merged]]` | 보고를 검증하고(줄 상한 `limits.report_max_lines`), 상태(stage · status · 산출물 칸, implement 의 `ui_change`)와 ledger 한 줄을 쓰고, 다음 행동을 정한다. failed 면 되돌림 회차를 올린다(implement · ship → `checks`, verify → `verify`, analyze 는 되돌리지 않음). implement · verify 의 `D-n` 질문은 `decision` 을 올린다. 상한을 넘으면 `NEXT=gate` `KIND=rollback-limit`. standard analyze 완료는 `DISPATCH=DONE`, ledger 에 앞선 analyze done 줄이 있으면(계획 수정 뒤) `DISPATCH=DONE plan`. `--mode align`(머지 전 정렬): stage 를 `align` 으로 두고 아래 정렬 표대로 `NEXT` 를 정한다. 되돌림 회차를 올리지 않는다(ship · verify 의 failed 는 보통 되돌림). `--human-merged` 는 사람이 코드 충돌을 합친 정렬이다(`RANGE_DIFF=changed`, delta 재리뷰). 종료 1 은 `NEXT=reask` 뿐 | `STATUS=` `NEXT=` `ROLLBACK_KEY=` `OVER=` `DECISIONS=n`, 값이 있을 때 `KIND=` `VALUE=` `LIMIT=` `DISPATCH=` `RESUME_FROM=` `MISSING=` `RANGE_DIFF=` `ROLLBACK_INPUT_FILE=` `CHAIN=` `LEDGER=` `QUESTION=` |
| `aw checks gate <key> <보고 파일> [--changed <파일 목록 파일>]` | implement 보고의 `CHECKS` 를 profile `[[checks]]` 와 바뀐 파일(없으면 보고의 `changed=`)로 대조. 상태는 고치지 않는다. 통과하면 ship 용 `<work_dir>/checks-gate.txt` 를 쓴다. 종료 0 pass · 1 fail · blocked | `GATE=pass\|fail\|blocked` `MISSING=` `FAILED=`, 값이 있을 때 `BLOCKED=` `APPLICABLE=` `CHANGED=` `ROLLBACK_INPUT=` `GATE_FILE=` |
| `aw triage <key> <R 줄 파일> [--reasked] [--round k]` | 리뷰 지적 자동 판정(overview 9절 표). 질문 줄 파일을 받는다. 보고 파일이면 마지막 보고의 `DECISIONS`만 읽는다. 질문이 없거나 ID가 겹치면 판정 기록을 쓰기 전에 종료 코드 2로 멈춘다. `D` · `Q` 는 `GATE`. `--reasked` 면 머리 없는 R 을 `[unclassified]` 로 게이트에 올린다. 회차 기본값 rollbacks.review+1. 상태는 `reasks.triage` 만 고친다(`NEXT=reask` 일 때 1 올린다. 소유가 다른 실행이면 올리지 않는다) | 판정 근거 줄, `ROUND=` `GATE=` `AUTO_APPLY=` `AUTO_IGNORE=` `FOLLOWUP=` `REASK=` `NEXT=reask\|gate\|implement\|<ship 다음 단계>`, `CARD auto_handled` 줄, 게이트로 올릴 질문 줄 원문 |
| `aw card <key> --stage S --done … --why … --evidence … [--auto …] [--rollback k=n] [--origin review\|change-comment [--review-round k]]` | 게이트 카드 텍스트(rollbacks · handoff 칸은 상태에서, 빈 칸은 `unverified`, `--evidence` 는 여러 번). `--origin` 은 R 질문 카드에 `CARD review` 줄을 남긴다. 회차를 주지 않으면 상태의 `rollbacks.review + 1`([ADR 0035](adr/0035-review-gate-round-and-origin.md)). 검증 실패면 종료 2 | 카드 |
| `aw ledger add <key> --stage S --status X --summary … [--writes …] [--next …] [--run-key K]` | ledger 한 줄(`--writes` 여러 번은 `; ` 로 잇는다). 머리 목록은 상태의 최신 값으로 다시 쓴다 | `LEDGER=<경로>` |
| `aw ledger show <key>` | ledger 표 | 표 |
| `aw handoff path <key> --scope role:<stage>\|runner\|supervisor [--round n \| --followup comment\|security\|regenerate\|rebase] [--rotate]` | 다음 인계 파일 경로. `CHAIN` 은 같은 `<stage>-<round>-` 파일 수, 그 수가 `limits.handoff_max_per_stage_round` 이상이면 `LIMIT=yes`(역할만). round 기본값은 handoff/v1 역할별 회차 표. `--round` 는 후속 회차 `<k>c<j>` · `<k>s<j>` · `<k>g<j>` · `<k>r<j>` 도 받고, `--followup` 은 그 회차를 상태로 계산한다(implement · ship · review). 감독은 key 자리에 Run ID, `--rotate` 면 옛 `handoff.md` 를 `handoff-<시각>.md` 로 옮긴다. 러너 · 감독은 세션 단위 연쇄 인계 가드도 낸다: 가장 최근 인계 파일(이 세션을 띄운 파일)의 수정 시각부터 `limits.handoff_chain_guard_minutes` 가 지나지 않았으면 `CHAIN_GUARD=yes`(다시 인계하지 않는다). 인계 파일을 쓰기 전에 부른다 | `HANDOFF_PATH=` `CHAIN=n` `LIMIT=yes\|no`, 값이 있을 때 `ROUND=` `ARCHIVED=`, 러너 · 감독 `CHAIN_GUARD=yes\|no`, 인계로 뜬 세션이면 `SESSION_AGE_MIN=` `SESSION_FROM=` |
| `aw handoff check <파일>` | handoff 계약 검사 | `OK`/오류 |

`report apply` 의 `NEXT` 값:

| 값 | 뜻 |
| --- | --- |
| `workspace` · `implement` · `checks` · `verify` · `<단계>` | 러너가 이어서 할 단계. 인계 보고면 같은 단계를 `RESUME_FROM` 으로 다시 띄운다 |
| `approval` · `security` | 감독 게이트를 기다린다. `DISPATCH`(`DONE plan` · `DONE`)를 감독에게 보낸다 |
| `gate` | 러너가 카드와 함께 질문을 올린다. `KIND` 가 게이트 종류, 러너 표준 Q 줄은 `QUESTION` 에 있다(`verify-skip` · `rollback-limit` · `align-conflict` · `handoff-limit`) |
| `triage` | `R-n` 이 있다. `aw triage` 를 먼저 돌린다 |
| `stop` | `DISPATCH`(`BLOCKED environment — …` · `FAILED …`)를 감독에게 보내고 멈춘다 |
| `reask` | 보고 꼴이 틀렸거나 산출물 키 · 인계 파일이 없다. 같은 역할에서 빠진 줄만 다시 받는다(단계 · 되돌림 · ledger 를 고치지 않고 상태의 `reasks.<단계>` 만 1 올린다, 종료 1) |

`--mode align` 의 `NEXT`(stage 는 `align` 그대로):

| 보고 | `NEXT` |
| --- | --- |
| ship done, `range_diff` 없음(rebase 만 끝남) | `align`: 파생 경로 다시 만들기 → 커밋 · push 를 잇는다 |
| implement done(파생 경로를 다시 만듦) · implement failed | `ship`(커밋 · push) · `implement`(같은 인스턴스에 다시, 되돌림 아님) |
| ship done, `range_diff=same` | `done`: `DISPATCH=DONE rebase`. 리뷰 · 보안 확인 · verify 를 다시 하지 않는다 |
| ship done, `range_diff=changed` | 상태 `ui_change` 가 false 가 아니고 profile `verify.kind` 가 `none` 이 아니면 `verify`, 아니면 `done` |
| `--human-merged` 이고 보고 `CHECKS` 에 `review — pass — round <k>r<j>` 줄이 없음 | `review`: 같은 ship 에 delta 재리뷰(`REVIEW_ROUND: <k>r<j>`)를 시킨다. 그 줄이 있으면 위 `changed` 행 |
| verify done | `done`(`RANGE_DIFF=changed`, `DISPATCH=DONE rebase`) |
| ship blocked `code conflict:` | `gate`(`KIND=align-conflict`) |

인계 보고(`HANDOFF` 두 줄)는 ledger 줄을 쓰지 않고 상태 `handoffs` 에 경로를 더한다.

### 감독 · 오케스트레이터 (`backend/v1`, L4)

- 백엔드: profile `orchestrator.kind` 로 고른다(`inline` 기본 · `orca`, [ADR 0013](adr/0013-orca-orchestrator.md)). 아래 명령과 출력은 둘이 같다. 저장 위치와 표지는 어댑터 README 에 있다.
- 세션: 모든 명령은 `--session <ID>` 를 받는다. 없으면 환경 변수 `AW_SESSION`, 그다음 세션 연산을 내는 오케스트레이터의 `session_id()`(orca), 그다음 런타임 어댑터의 `session_id()` 를 쓴다. 이 세션 ID 가 필요한 명령(`run open` · `run use` · `run current` · `task start`)은 셋 다 없으면 종료 2 · `ERROR=no-session` 이다. 읽기 명령은 세션을 모르면 모든 Run 을 본다.
- `--run` 이 없으면 이 세션이 코디네이터인 Run(`run current`)을 쓴다.
- 실패하면 `ERROR=<코드>` · `REASON=<한 줄>` 을 내고 backend/v1 종료 코드(2 사용 오류 · 3 충돌 · 4 범위 위반)로 끝난다. 계약 위반 목록은 `  - ` 줄로 낸다.

| 명령 | 하는 일 | 출력 |
| --- | --- | --- |
| `aw run open [--title T] [--objective O] [--force] [--op-key K]` | Run 을 열고 이 세션을 코디네이터로 묶는다. objective 첫 낱말은 `project.name`. 다른 세션이 맡은 열린 Run 이 있으면 종료 3 `other-run`(`--force` 로 넘긴다) | `RUN=` `GENERATION=1` |
| `aw run use <run>` | 코디네이터를 이 세션으로 바꾼다. 부를 때마다 세대 +1 | `RUN=` `GENERATION=` `PREVIOUS=` |
| `aw run current` · `aw run list [--open] [--json]` · `aw run counts [--run R]` | 지금 Run(없으면 `RUN=none`) · 목록(`--open`: 열린 일이 있는 Run 을 고를 순서로) · Run 마다 열린 Task · pending 게이트 수(JSON) | `RUN=` `GENERATION=` · 표 · JSON |
| `aw task create --item K --stage S [--title T] [--spec F] [--status ready\|pending\|blocked] [--exempt] [--due D] [--retry-task T] [--handoff-n n] [--plan-round n] [--change C] [--run R] [--op-key K]` | Task 를 만든다. stage: `analyze` · `run` · `direct`(워커) · `approval` · `security` · `merge` · `stall` · `environment` · `gate`(게이트를 담음, 기본 `blocked`). `--spec` 은 기동 명세 또는 질문 · 카드 파일. 기동 명세(첫 줄 `ROUTE:`)면 `TASK` 줄 없이 써도 된다: 만든 Task ID 를 `TASK:` 줄로 넣고(있으면 바꾸고) dispatch/v1 로 검증해 Task 와 그 파일에 쓴다. 위반이면 Task 를 만들지 않고 종료 2 `invalid-spec`. 명세의 `EXEMPT: yes` 는 `--exempt` 와 같다. 파일을 다시 쓰지 못하면 Task 는 남고 종료 5 `spec-write` | `TASK=`, 기동 명세 파일이면 `SPEC=<파일>` |
| `aw task update <task> status=… result=…` | status · result 만 바꾼다. 다른 키는 종료 2, 끝난 Task 의 status 는 종료 3 `final` | `TASK=` `STATUS=` |
| `aw task list [--status s,…] [--item K] [--stage S] [--run R] [--all] [--json]` | Task 목록 | 표 · JSON |
| `aw task start <task> [--op-key K]` | 워커 기록을 만들고 Task 를 `dispatched` 로(`worker.start`). 살아 있는 워커가 있으면 종료 3 `busy`. 부른 세션이 Task spec 으로 러너를 바로 시작한다 | `WORKER=` `TASK=` `STARTED_AT=` `RUN_HERE=yes` |
| `aw task show <task>` · `aw task release <worker>` · `aw task read <worker> [--lines n]` | Task 와 가장 최근 워커(`liveness`: alive · exited · missing · unknown) · 워커 놓음 표시 · 워커 출력 끝(inline: spec 의 `WORK_DIR` 의 ledger 끝) | JSON · `RELEASED=` · 글 |
| `aw msg ask <task> <질문 파일> [--from W]` | 질문을 올린다. 보내는 쪽은 그 Task 의 도는 워커(없으면 종료 2 `no-worker`) | `QID=` `ASK=` |
| `aw msg reply <qid> <답>` | 답(`D-1: 2 / D-2: 1`)을 질문한 워커에게 보내고 그 qid 의 풀린 게이트에 `answered_at` 을 쓴다. 그 워커 Task 가 게이트로 `blocked` 였고 pending 게이트가 남지 않았으면 `dispatched` 로 되돌린다(`hold` · `inspect` · `align-wait` 은 그대로). 워커가 끝났으면 종료 3 `inactive` | `MSG=` `TASK=` `TASK_STATUS=` |
| `aw msg send <task> <메시지 파일> [--subject s]` | 후속 메시지를 그 Task 의 가장 최근 워커로. 답을 기다리는 워커면 종료 3 `waiting-reply`, 끝난 워커면 종료 3 `inactive` | `MSG=` `TO=` |
| `aw msg inbox [--all] [--mark] [--to T] [--run R] [--json]` | 받은 메시지(기본: 코디네이터 앞, 처리 안 한 것). `--mark` 는 보인 것을 처리함으로 표시 | 표 · JSON |
| `aw msg done <task> <보고 파일> [--result succeeded\|failed]` | 완료 보고(dispatch/v1)를 보내고 워커를 끝낸다. 결과는 기본으로 보고 첫 줄(`DONE` · `HANDOFF` · `DESIGN` → succeeded, `BLOCKED` · `FAILED` → failed)로 정하고, Task 를 `completed`(done · handoff · design-stop) 또는 `failed` 로 바꾼다 | `MSG=` `TASK=` `OUTCOME=` |
| `aw gates create --item K --kind k --question-file F [--qid Q] [--card-file C] [--due D] [--stage S] [--task T] [--round n] [--options JSON] [--question-id ID] [--context intake\|stage\|align-conflict] [--run R] [--op-key K]` | 게이트를 만든다. 워커 kind 는 질문 파일의 decision/v1 질문 줄마다 하나(같은 qid), 질문 파일에 `STAGE:` · `CARD` 줄이 있으면 그것이 카드다. 감독 kind 는 질문문 하나에 고정 선택지. review 게이트는 카드의 `CARD review` 줄을 `review_round` · `origin` 칸으로 옮긴다. 만들기 전에 중복을 찾는다(워커: 같은 qid + 질문 ID 의 pending, 감독: 같은 item + kind + round 의 pending). 레코드는 gate/v1 검증기로 검사하고 위반이면 종료 2(고정 선택지 포함). `--context` 는 environment 게이트가 생긴 자리이고, `intake` · `align-conflict` 면 고정 선택지에서 `skip` 이 빠진다. 기한 · 단계 기본값은 Task 에서 온다 | `GATE=<ID 목록>` `DUPLICATE=<yes\|no 목록>`, 둘 이상이면 `COUNT=` |
| `aw gates list [--status pending\|resolved\|all] [--item K] [--qid Q] [--kind k] [--run R] [--all-runs] [--json]` · `aw gates next [--run R] [--all-runs]` | 인박스(gate/v1 순위 · 묶음: 첫 줄 `SLOTS`, 표, 끝 줄 `NEXT:`, 검증 실패 게이트는 `INVALID` 줄) · 맨 위 묶음의 질문 · 선택지 · 카드 | 표 · 카드 |
| `aw gates resolve <gate> <답>` | 판정 기록. 감독 게이트는 번호를 선택지 값으로 바꾼다. 이미 풀렸으면 종료 3 `already-resolved` 와 `RESOLUTION=`. 같은 qid 가 모두 풀리면 답 한 줄을 낸다 | `GATE=` `RESOLVED_AT=` `RESOLUTION=` `BUNDLE_DONE=yes\|no` `ANSWER=`, 워커 게이트면 `QID=` · 남은 `PENDING=` |
| `aw gates move --from <run>` | 워커 없는 pending 게이트(approval · continuation · security · merge · stall · environment)를 지금 Run 으로 옮긴다. 워커 게이트는 건너뛴다. 중간에 끊겨도 다시 부르면 게이트가 둘 생기지 않는다 | `MOVED=n` `GATES=` `SKIPPED=` `TO=` |
| `aw gates requests [--run R]` | 해당 Run 의 Orca 보드 판정 요청과 현재 게이트 상태를 읽는다 | JSON 배열 |
| `aw gates apply-request --run R G Q` | 현재 감독이 보드 요청 Q를 게이트 G에 적용한다. `deferred`(보류)와 `review`(감독이 직접 읽을 답변)는 게이트를 열어 둔다 | `GATE=` `CHOICE=` `APPLIED=`. 워커 질문이면 `QID=` `BUNDLE_DONE=`과 `ANSWER=` 또는 `PENDING=`. 이미 회신했으면 `ANSWERED=yes` |
| `aw gates acknowledge --run R G Q` | 후속 행동을 확인한 요청 Q 를 처리 기록으로 옮긴다 | `ACKNOWLEDGED=` |
| `aw slots [--run R]` | 판단 슬롯 사용 수. 항목마다 가장 최근 러너 Task 하나만 본다. 그 Task 가 ready · dispatched 거나, blocked 인데 슬롯을 쓰는 게이트를 기다리면(기다리는 게이트가 없어도) 센다. 슬롯을 쓰는 kind 의 pending 게이트가 있는 항목도 센다. approval · continuation · security · merge · verify-skip 만 기다리는 항목은 세지 않는다. exempt 항목은 판단 게이트(decision · input · review · design)가 pending 인 동안만 센다. `WAITING` 은 가장 최근 Task 가 pending 인 항목 수 | `USED=` `LIMIT=` `FREE=` `WAITING=` `ITEMS=` `RUN=` |
| `aw health [--json]` | Run 과 로컬 실행 상태를 대조한다. 러너 멈춤(`STALLED`), 게이트나 답 누락(`UNGATED_ASK` · `ANSWER_UNSENT`), 전달물 종료(`MERGED_OPEN` · `CLOSED_OPEN`)와 조회 실패(`CHANGE_UNCHECKED`), 후속 Task 나 게이트 누락(`FOLLOWUP_MISSING`)을 찾는다. 발견이 있어도 종료 0 | 발견 줄, 읽지 못한 전달물이 있으면 `UNCHECKED=`, 끝 줄 `HEALTH=ok\|findings <n>`. `--json` 이면 `findings` · `health` · `count` · `unchecked` |
| `aw health --watch [--interval S] [--max-minutes M] [--no-coordinator-check]` | 감시. `--interval`(기본 `limits.watch_interval_s`)마다 점검하고, 처음 보는 발견이 나오면 그 줄을 내고 끝난다. 이미 알린 발견은 `<state_dir>/health/seen.json` 에 적고 다시 알리지 않는다. 감시는 프로젝트마다 하나다(`<state_dir>/health/watch.pid`). 새 감시는 옛 감시에 종료 신호를 보낸다(그 pid 가 `aw health --watch` 프로세스일 때만). 시작할 때 이 세션이 코디네이터인 Run 이 있었는데 바뀌면 끝난다. 감독은 백그라운드로 띄우고 턴을 끝낸다. 종료 0 | 발견 줄, 끝 줄 `HEALTH_WATCH=found\|timeout\|replaced\|terminated\|not-coordinator\|error <이유>` |

### 실행과 판정 대조

| 명령 | 읽는 방법 |
| --- | --- |
| `aw runtime check_role --role review --workspace <경로>` | 지원하는 런타임에서 기동 전에 역할 정의와 가드 역할을 확인한다. 세션을 만들지 않는다. |
| `aw status <key> [--run R] [--json]` | `CURRENT`는 대기 게이트, 열린 Task, 러너 순으로 표시한다. `RUNNER`는 마지막 실행 위치다. 여러 Run을 함께 읽을 때는 각 Task의 Run을 확인한다. |
| `aw gates history <key> [--run R]` | 게이트와 자동 · 사전 위임 기록을 시간순으로 읽는다. 특정 Run을 지정하면 그 Run의 Task에 속한 로컬 기록만 포함한다. |
| `aw gates delegated <key> <질문 파일> --question-id Q-1 --basis-file <근거 파일> [--round n] [--run-key T]` | 명시적으로 위임받은 권장 번호와 근거를 남긴다. 질문 줄은 decision/v1이다. 게이트를 열거나 풀지 않는다. |
| `aw checks compare <기준 진단> <현재 진단> [--baseline-root A --current-root B]` | 같은 설정으로 실행한 검사에서 요약을 뺀 진단만 한 줄씩 준다. 중복도 센다. 두 소스 루트를 주면 `경로:행:진단`에서 그대로인 줄의 이동을 반영한다. 신규가 있으면 종료 1, 읽기에 실패하면 2다. 비교 결과는 검사 게이트를 바꾸지 않는다. |

`aw triage`는 자동 판정과 적용 규칙을 `<state_dir>/decisions/<key>.json`에 남긴다. Task · 회차 · 질문이 같으면 한 번만 센다. `aw msg inbox --json`은 검증한 실행 보고에 `change_review`를 붙인다. `major`가 비었거나 필드가 없으면 리뷰 통과로 보지 않는다.

### 계층별 실행 비용

`aw usage <key>`는 측정한 계층의 세션 수, 호출 수, 입력 · 캐시 · 캐시 제외 입력 · 출력 토큰, 실행 시간 합계(밀리초), 재작업 사용량과 상태의 되돌림 횟수를 JSON으로 낸다. 겹치는 실행 시간도 각각 센다. 일부 값이 없으면 해당 합계는 `null`이다. 사용량 파일은 `<state_dir>/usage/<key>.json`이다. 세션 식별자는 해시로 바꾸고 프롬프트와 응답 본문은 저장하지 않는다.

- 지원하는 런타임에서 역할 입력의 `STATE`로 작업을 찾는다. `ROLLBACK_INPUT` · `RERUN_SCOPE` · `PLAN_REVISION`이 있는 역할과 그 재개를 재작업으로 센다. 같은 인스턴스의 기동 결과를 다시 읽어도 더하지 않는다.
- `headless_run --layer`와 `usage --capture`는 지정한 계층의 런타임을 쓴다. 기존 세션의 런타임이 현재 계층 설정과 다르면 `--runtime`으로 지정한다.
- `aw runtime headless_run`에 `--key <key> --layer L3a`를 주면 집계한다. 재작업이면 `--rework`를 더한다.
- 전용 세션은 `aw usage <key> --capture L4 [--transcript <파일>] [--since <시각> --until <시각>] [--rework]`로 집계한다. L1 · L2 · L3 · L3a · L4 · L5 중 실제 계층을 고른다. 시간대를 포함한 ISO 시각으로 구간을 지정하면 시작 직전과 종료 시점까지의 마지막 토큰 누적치 차이를 쓴다. 경계에 걸친 호출은 일부 빠질 수 있다. 같은 세션을 다시 읽으면 최신 측정으로 교체한다. 자동 집계와 중복해 넣지 않는다.

### 병목 측정

`aw metrics [key …] [--since YYYY-MM-DD] [--route standard|direct|design] [--json]` 은 이미 남은 기록을 읽어 작업 항목별 값과 묶음(전체 · 경로별) 요약을 낸다. 아무것도 쓰지 않는다([ADR 0037](adr/0037-bottleneck-metrics.md)).

| 값 | 원본 | 뜻 |
| --- | --- | --- |
| `LEAD_S_MEDIAN` | 상태 `created_at` · `finished_at` | 끝난 항목의 전체 시간(초) 중앙값 |
| `GATE_WAIT_S_MEDIAN` · `GATE_WAIT_SHARE` · `GATE_KIND` 줄 | 게이트 스냅숏(`<state_dir>/eval/gates.jsonl`) | 게이트가 열려 있던 시간. 항목 안에서 겹치는 게이트는 한 번만 센다. `SHARE` 는 끝난 항목의 전체 시간에서 차지하는 비율이다. `GATE_KIND` 줄은 게이트 하나 기준이다 |
| `LEDGER_WAIT_SHARE` · `STAGE_S` | ledger 단계 기록 표 | 줄 사이 간격을 뒤 줄의 단계에 더한다. 앞 줄이 `needs_decision` · `blocked` 이거나 `next` 칸이 게이트 · 사람 차례면 대기로 센다. 시각이 분 단위이고 `next` 칸이 글이라 추정값이다 |
| `ROLLBACK_TOTAL` · `ROLLBACK_ITEMS` · `ROLLBACKS` | 상태 `rollbacks` | 되돌림 합계, 한 번이라도 되돌린 항목 수, 키별 합계 |
| `REASK_TOTAL` · `REASK_MEASURED_ITEMS` | 상태 `reasks` | 역할 보고를 다시 받은 횟수와 그 칸이 있는 항목 수 |
| `TOKENS` · `USAGE_ITEMS` | `<state_dir>/usage/<key>.json` | 토큰 · 실행 시간 합계와 사용량 기록이 있는 항목 수 |

- 값 `-`(JSON 은 `null`)는 원본이 없어 재지 못했다는 뜻이다. `0` 은 쟀고 없었다는 뜻이다.
- 시간은 벽시계 시간이다. 밤 · 주말처럼 사람이 없는 시간도 대기에 들어간다.
- 게이트 스냅숏은 `aw eval gates` 가 만든다. 먼저 돌려 최신으로 맞춘다. 스냅숏이 없으면 `GATES_SNAPSHOT=no` 이고 게이트 값은 `-` 다.
- `reasks` 칸이 생기기 전에 만든 상태에는 다시 받기 횟수가 없다.
- 경로별 요약은 `STANDARD_` · `DIRECT_` 같은 머리를 붙인 같은 키로 낸다. 항목마다 `ITEM <key> | …` 한 줄을 낸다.

### 트래커 (`tracker/v1`, local · github 어댑터)

profile `tracker.kind` 가 어댑터를 고른다. github 은 이슈 생성 · 읽기 · 갱신, PR 생성과 연결, 본문 · 댓글, 상태 · CI · 파일 조회를 지원한다. 이슈와 PR은 번호를 쓰고 기록은 댓글 ID를 쓴다. 전체 목록과 머지는 [지원 범위](../adapters/tracker/github/README.md#구현-범위)에서 제외한다.

- 쓰기 명령은 `--key`(상태 키, 기본: 환경 변수 `AW_KEY`)와 `--role` 을 쓴다. 작업 항목이 대상인 명령은 키가 없으면 항목 ID 를 키로 쓴다. 전달물 · 기록이 대상이면 키가 필요하다.
- 원본 사본은 `<work_dir>/pulled/<target>-<ID>.md` · `.json` 이다. work_dir 는 `--work-dir` → 상태 `work_dir` 순서로 찾고, 없으면 종료 2 `no-work-dir`.
- 실패 출력은 감독 묶음과 같다(`ERROR=` · `REASON=` · 위반 `  - ` 줄). 종료 코드: 2 사용 오류 · 3 충돌 · 4 범위 위반 · 5 첨부 일부 실패(`MISSING=`).

| 명령 | 하는 일 |
| --- | --- |
| `aw tracker preflight` | 작성 규칙과 보드 조회를 확인한다. `BOARD=disabled` 또는 `readable`. 쓰기 권한을 확인하지 못하면 `WRITE_SCOPE=unknown` |
| `aw tracker create [--dry-run] --kind k --title T --body F [--parent ID] [--spec-ref S --step S2] [--labels a,b] [--depends-on a,b] [--route r] [--attachment <경로>#<대체 글>…] [--key K] [--role analyze\|planner]` | 작업 항목 생성(work-item/v1 검사, analyze 는 키당 한 건) → `ITEM`(local은 `W-NNNN`, github은 이슈 번호) · `LOCATION` · 경고가 있으면 `WARN`. `--dry-run`이면 쓰기 없이 적용된 `meta`, `body`, `warnings`를 JSON으로 돌려준다 |
| `aw tracker show <ID> [--target item\|record]` · `aw tracker list [--what items\|changes\|records] [--json]` · `aw tracker records <ID> [--full] [--key K]` | 읽기(항목 레코드 JSON) · 목록 · 기록 목록(JSON, `own` 은 이 키가 쓴 기록) |
| `aw tracker pull <ID> [--out F] [--work-dir D] [--key K] [--target item\|record]` | 본문을 받아 원본 사본을 남긴다. `--out` 이면 고칠 사본을 그 파일에도 쓴다 → `BODY=` `UPDATED_AT=` |
| `aw tracker push <ID> <본문 파일> --role R [--base-updated M] [--work-dir D] [--key K] [--attachment …]` | 본문 가드를 거쳐 민다. 범위 위반이면 종료 4 `body-guard`(먼저 본다), 받은 뒤 바뀌었으면 종료 3 `conflict`, 받은 원본이 없으면 종료 2 `not-pulled`. `--base-updated` 기본값은 원본 사본의 값 → `UPDATED_AT=` |
| `aw tracker comment <ID> <파일> --role R [--key K] [--attachment <경로>#<대체 글>…]` · `aw tracker edit-comment <record> <파일> --role R --key K [--attachment <경로>#<대체 글>…]` | 기록 쓰기 → `RECORD=` `LOCATION=` · 이 키가 쓴 기록만 고치기(아니면 종료 4 `not-own-record`) → `RECORD=` `UPDATED_AT=`. 첨부는 여러 번 준다. 일부가 올라가지 않으면 종료 5 `MISSING=` |
| `aw tracker check-ac <ID> AC-01… [--role verify]` · `aw tracker status <ID> <status> [--board-only] [--role supervisor]` · `aw tracker decide <ID> D-n <답> [--source S] [--role analyze]` | AC · SC 체크(`CHECKED=`, 이미 체크면 종료 3) · 상태(`MARK=set\|already\|missing`과 선택 `ISSUE` · `BOARD` · `WARN`). `--board-only`는 이슈 상태가 같을 때만 보드를 보충한다 · 빈 결정 칸 채우기(`DECISION=`, 이미 적혔으면 종료 3 `decided`) |
| `aw tracker change-create [<ID>] --branch B [--base main] --title T --body F [--relation closes\|refs] [--workspace W] [--key K] [--role ship]` | 전달물(상태 키당 한 건, 작업 공간 브랜치가 다르면 종료 3 `branch-mismatch`). `<ID>` 는 작업 항목이고 `--relation` 기본은 `closes`. 항목이 없는 direct 경로는 `<ID>` · `--relation` 없이 `--key <new-slug>` 로 부르고 연결 없이 만든다(ADR 0009, 나중에 `link`) → `CHANGE=C-NNNN` `LOCATION=` `RELATION=closes\|refs\|none` |
| `aw tracker link <C> <ID> [--relation closes\|refs]` | 전달물과 작업 항목을 잇는다 → `LINKED=yes` `RELATION=` |
| `aw tracker change-status <C>` · `aw tracker changed-files <C>` | `STATE=` `MERGEABLE=clean\|conflict\|behind\|unknown` `HEAD=` `BRANCH=` `BASE=` `MERGED_AT=` `CHECKS=none` · 바뀐 파일(JSON) |
| `aw tracker merge <C> [--expected-head SHA] [--method rebase\|squash\|merge] [--role human\|supervisor]` | 로컬 git 머지. 머리가 다르면 종료 3 `head-moved`, clean 이 아니면 `not-mergeable`, 기준 브랜치 작업 공간에 커밋 안 한 변경이 있으면 `dirty-base`. 감독은 `auto_merge.enabled` 일 때만 → `MERGED=yes` `MERGE_SHA=` |

### 가드 (`guard-policy/v1`)

| 명령 | 하는 일 |
| --- | --- |
| `aw guard check --role R --action A [--path P] [--state F] [--cwd D]` | 허용(`ALLOW=yes`, 종료 0) · 거부(`ALLOW=no` `REASON=`, 종료 4). 상태는 `--state` → `AW_STATE` → `state_dir` 에서 경로가 맞는 상태 순서로 찾는다 |
| `aw guard bash --role R [--state F] [--cwd D] -- <셸 명령>` | 셸 명령을 행위로 분류하고 판정 → `ACTIONS=<행위[@경로] 목록>` `ALLOW=` `REASON=` |
| `aw guard policy` | 쓸 정책(default.toml 또는 `guard.policy`)을 검증 → `POLICY=ok\|invalid` `PATH=` `DENY_COMMANDS=` |

### 설계 · 계획 · 기록 (L1 · L2 · L5)

| 명령 | 하는 일 | 출력 |
| --- | --- | --- |
| `aw design convert --from egm\|markdown-prd <원본> -o <spec 초안> [--force]` | 외부 산출물 → `spec/v1` 초안(`status: draft`). 빠진 절은 자리표시자 대신 `Q-n` 줄(decision/v1)로 보고. 초안 파일이 있으면 덮지 않는다(종료 3, `--force` 로 덮음). 변환기는 `adapters/design-source/<이름>/convert.py` | `Q-n` 줄 · `SPEC=` `QUESTIONS=n` `VALID=yes\|no`. 질문이 있거나 검증 실패면 종료 1 |
| `aw spec next-id` | 다음 번호(색인 `next_spec` 과 파일 최대 + 1 비교, 다르면 파일 쪽) | `SPEC=` `INDEX_NEXT=` `FILE_NEXT=` `MISMATCH=yes\|no` |
| `aw spec intake <spec 파일> [--domain D] [--slug S] [--reason R]` | 승인본(`status: approved`)만 받는다(아니면 종료 1). 번호 붙이기 · `<specs_dir>/[<domain>/]SPEC-NNNN-<slug>.md` 로 이동 · `MOVED.md` · 색인 갱신. slug 기본값은 초안 폴더 이름 | `SPEC=` `PATH=` `MOVED=` `INDEX=` `NEXT_SPEC=` `INDEX_FIXED=yes\|no` |
| `aw spec link <SPEC> [--step S1 --item W-0001] [--parent W-0010] [--followup W-0020]` | 단계 표 item 칸 · `items` · `parent` · `followups` 갱신. 승인된 명세만(종료 1). 다른 항목이 이미 걸렸으면 종료 3 | `SPEC=` `PATH=` `LINKED=yes\|already` `CHANGED=` |
| `aw decompose <SPEC> [--dry-run [--json]] [--ready-only]` | `tracker.kind`가 고른 트래커에 단계마다 작업 항목 생성(상위 항목 하나 + 단계 항목, AC · 결정 옮김, spec_ref · step · parent · depends_on) 후 명세 연결. 단계 하나면 분해하지 않는다. `--ready-only` 는 선행 항목이 닫힌 단계만 만든다(지연 등록). 다시 부르면 남은 단계만 만든다 | `PLAN …`(dry-run) · `DECOMPOSE=done\|dry-run\|skip` `SPEC=` `PARENT=` `CREATED=S1:<ID>` `EXISTING=` `WAITING=` `REASON=single-step\|all-linked\|waiting` `NEXT=` |
| `aw record adr new --title T --why-structural X --why-alternatives Y --why-costly Z [--domain D] [--slug S] [--draft F] [--tags a,b]` | 판정 세 근거를 받아 근거 절에 남기고 `proposed` 기록을 만든다. 번호: 색인 다음 번호와 파일 최대 + 1 교차 확인(파일 우선), 재사용 금지. `--draft` 는 사람이 확인한 초안 본문 | `ADR=` `PATH=` `INDEX=` `NEXT=` `INDEX_FIXED=` |
| `aw record cir new --title T --why-intent X --why-alternatives Y --why-costly Z --decided-by <역할> […]` | CIR 도 같다. 판정 근거는 결정 절 앞에 붙는다. 판정자(역할)를 비우지 않는다 | `CIR=` … |
| `aw record adr\|cir accept <ID>` · `aw record adr\|cir supersede <옛> <새> [--reason R]` · `aw record adr\|cir list [--status s] [--json]` | 수락(상태 절 · status · 색인) · 대체(새 supersedes · 맥락 첫 줄, 옛 상태 줄 · status · superseded_by, 색인 두 행. CIR 은 새 기록의 의도 절 첫 줄과 현재 유효 의도 표도) · 목록 | `STATUS=` `MARK=set\|already` · `OLD=` `NEW=` `MARK=` · 표 `COUNT=` |
| `aw record adr\|cir deprecate <ID> --reason R` | 폐기: 상태 절 줄(`deprecated (<날짜>) — <이유>`) · frontmatter `status: deprecated` · 색인 행. CIR 은 현재 유효 의도 표에서 뺀다. proposed · accepted 만(대체된 기록은 종료 1). 본문 · drift 칸은 고치지 않는다(폐기 시점 판정으로 얼린다) | `ADR=`\|`CIR=` `PATH=` `STATUS=deprecated` `MARK=set\|already` `INDEX=` |
| `aw drift verdict <판정…>` | 판정 순위(`code-drift` > `ledger-behind` > `retire` > `pending` > `unverifiable` > `synced`)로 하나를 고른다. 쉼표 목록도 받는다 | `VERDICT=` `RECORD=auto\|choose` |
| `aw drift record <문서> --verdict v [--ref SHA] [--note …] [--anchors a,b\|none] [--live true\|false]` | 문서(`SPEC-NNNN` · `ADR-NNNN` · `CIR-NNNN` 또는 경로) frontmatter 의 drift 칸만 쓴다: `code_sync` · `code_checked`(오늘, `time.zone`) · `code_ref`(없으면 문서의 값) · `code_note`(synced 가 아니면 필수, synced 에 주지 않으면 지운다), 선택 `code_anchors` · `code_live`. 쓰기 전에 drift 칸 밖 줄(다른 frontmatter 줄 · 본문)이 그대로인지 확인하고 ledger/v1 drift 칸 검증을 한다. 어긋나면 쓰지 않는다. 대체 · 폐기 · 철회된 문서는 `code_live: true` 가 아니면 종료 1(판정을 얼린다) | `DOC=` `PATH=` `VERDICT=` `RECORD=auto\|choose` `CHANGED=<칸 목록\|none>` `MARK=set\|already` |
| `aw drift list [--open] [--json]` | 명세 · ADR · CIR 의 drift 칸 표. 판정 순위(나쁜 것부터) → 미점검 순서라 `code-drift` 와 `ledger-behind` 가 나뉘어 보인다. `--open` 은 열린 판정(`code-drift` · `ledger-behind` · `retire`)만. 얼린 문서는 상태 칸에 표시한다 | 표 `COUNT=` `OPEN=` · JSON |
| `aw eval gates [--run R]… [--since D] [--from-stdin --source S] [--by 칸,…] [--policy F] [--report] [--count-new] [--json]` | 판정된 게이트를 읽어 스냅숏(`state_dir/eval/gates.jsonl`, 참조와 파생 특징만)을 갱신한다. 묶음별 권장 따름 비율 · 95% Wilson 하한과 정책 재생(기본 정책, `--policy` 를 주면 그 정책도)을 낸다. 표준 입력은 gate/v1 레코드만 받는다. `--count-new` 는 스냅숏에 없는 판정 게이트만 세고 스냅숏을 쓰지 않는다. `--binding <id>` 를 붙이면 그 바인딩의 표지 뒤에 판정된 게이트만 세고, 있으면 표지를 옮긴다([ADR 0034](adr/0034-gate-eval-and-host-bindings.md)) | `ROWS=` `FULL=` `PARTIAL=` `READ=` `EXCLUDED=` `INVALID=` `ADDED=` `CHANGED=` `BASE_AUTO=` `ROUND_SENSITIVE=` `POLICY_*=` `SNAPSHOT=` `RESULT=` `REPORT=` · `GROUP …` 줄 · `--count-new` 는 `NEW=` `SINCE=`(있으면 종료 0, 없으면 1) |
| `aw eval pool [--min-count 3] [--min-items 2] [--since D] [--json]` | 사람이 반영으로 끝낸 R 지적과 자동 반영 기록을 분류별로 묶는다. 작업 항목이 `--min-items` 이상 걸친 묶음만 | `GROUPS=` `POOL=` · `GROUP …` · `REF=` 줄 |
| `aw eval show <ref>…` | 참조의 원문을 원본(백엔드)에서 읽어 표준 출력으로만 낸다. 파일을 쓰지 않는다 | `REF=` `QUESTION=` `OPTIONS=` `RECOMMEND=` `RESOLUTION=` · `UNREADABLE=`(모두 못 읽으면 종료 1) |
| `aw eval candidates add <file>` | 검증기 후보 목록을 검사하고(개인정보 꼴 거부) ID 를 붙여 `candidates.jsonl` 에 기록한다. 같은 주제의 열린 후보는 합친다 | `ADDED=` `MERGED=` `CANDIDATES=` |
| `aw eval bind plan [--json]` · `aw eval bind apply [--yes]` | profile `eval.bindings` 를 호스트 어댑터(`adapters/host/`)로 호스트 쪽 설정과 맞춘다. `apply` 는 `--yes` 가 있을 때만 바꾼다(없으면 `APPLY=dry-run`) | `WARN=` · 연산 줄(`CREATE` · `UPDATE` · `REPLACE` · `REMOVE` · `ORPHAN` · `KEEP`) · `DRIFT=` `BINDINGS=` · `MANUAL=` · `FAILED=` · `APPLIED=` `HOST_STATE=`(실패가 있으면 종료 1) |

### 런타임 세션 (`runtime/v1`)

새 세션을 열거나 감독을 인계하는 연산이다. `scripts/awf/session.py` 는 세션 연산을 제공하는 오케스트레이터 어댑터(Orca)를 먼저 고른다. 나머지 경우에는 런타임 어댑터를 쓴다. 런타임은 `--runtime` → `runtime.layers.<계층>` → `runtime.targets`의 첫 값 순으로 정한다. 출력은 `KEY=value` 줄이고, `WARN` 은 여러 줄일 수 있다.

| 명령 | 하는 일 | 출력 |
| --- | --- | --- |
| `aw runtime launch_session --workspace W --prompt <글\|@파일> --receipt R [--surface interactive\|background\|manual] [--name N] [--layer L] [--runtime RUNTIME] [--model M] [--effort E] [--op-key K] [--run RUN] [--task T] [--retry-op ID] [--dry-run]` | 새 세션을 띄워 프롬프트를 넘기고 영수증(runtime/v1)을 쓴다. 글로 준 프롬프트는 영수증 옆 `<영수증 이름>-prompt.txt` 에 쓴다. `--run` 을 주면 띄우기 전 `run.generation` 을 영수증에 적는다. 이 세션이 남긴 영수증에 새 세션이 있으면 `already` 를 낸다. 응답을 잃으면 어댑터가 새 세션을 찾고, 찾았으면 영수증을 고쳐 `already`, 찾지 못하면 `ERROR=unconfirmed-launch` 와 재시도 명령이 있을 때 `RETRY` 를 낸다. Orca 재시도는 영수증에 남긴 런타임 · 모델 · effort · 띄우기 전 세대와 시각을 쓴다 | `LAUNCHED=yes\|no\|already\|dry-run` `NEW_SESSION=` `NEW_SESSION_NAME=` `SURFACE=` `PROMPT_OUTCOME=` `RECEIPT=`, 선택 `MANUAL=` `RETRY=<다시 부를 명령>` `ERROR=` `ERROR_FILE=` `WARN=`. 띄우지 못하면 종료 1(`manual` 은 0) |
| `aw runtime session_state [--session S]` | 세션 상태. 인자가 없으면 이 세션 | `SESSION=` `STATE=working\|idle\|closed\|unknown` |
| `aw runtime takeover --run RUN --receipt R [--wait S]` | 넘겨받음 확인(runtime/v1). `--wait` 초 동안 5초 간격으로 본다(기본 0 = 한 번). 영수증을 남긴 세션이 이 세션이 아니면 `not-launched`(넘겨받은 새 세션이 확인해도 기다리지 않는다) | `TAKEOVER=done\|pending\|failed\|not-launched` `TAKEOVER_WAIT_S=` `CURRENT_RUN=` `GENERATION=` `GENERATION_AT_LAUNCH=` `NEW_SESSION_STATE=` |
| `aw runtime close_session --run RUN --receipt R [--no-wait-idle]` | 넘겨받음을 한 번 확인한 뒤 이 세션을 닫는다(다른 세션은 닫지 않는다). 조건: 영수증 `from_session` 이 이 세션, `TAKEOVER=done`. 턴이 끝난 뒤 닫도록 분리된 프로세스로 예약하고, 그 프로세스는 닫기 직전에 영수증이 예약 때와 같은지 다시 본다. 연산이 없는 런타임은 `manual` | `TAKEOVER=` `CLOSED=yes\|scheduled\|manual\|skipped\|no` `REASON=` `LOG=` |

#### 계층별 세션 열기

`--layer` 에 `design` · `plan` · `runner` · `supervisor` · `record` 중 하나를 주면, `aw` 가 합친 profile 에서 그 계층의 기본 런타임과 해당 런타임의 모델, effort를 읽는다. `--model` · `--effort` 인자로 각각 덮어쓸 수 있다. 이미 열린 세션에서 스킬을 부를 때는 그 세션의 모델과 effort 가 쓰인다.

예를 들어 대상 프로젝트에서 계획용 세션을 따로 열 때는 `--layer plan` 을 준다. 영수증은 새 경로에 쓴다. `--dry-run` 으로 어댑터에 전달할 인자를 확인할 수 있다.

```sh
aw runtime launch_session --layer plan --workspace "$PWD" \
  --prompt 'plan-decompose SPEC-0001' --receipt ./plan-session.json --dry-run
```

- Orca 워커는 `runtime.layers.runner`를 따른다. `--runtime`으로 `runtime.targets` 에 등록한 Claude Code 또는 Codex 세션을 따로 열 수 있다. Orca에서 세션 effort 를 지정하면 모델도 함께 준다.
- `inline` 의 세션 실행은 구현된 런타임 어댑터를 쓴다. Claude Code의 `--surface manual` 은 모델과 effort 가 포함된 명령을 돌려준다.

### 런타임 어댑터

`aw agents gen --target .`과 단계 역할의 모델 조회 및 실행은 `--runtime` → `runtime.layers.role` → `runtime.targets`의 첫 값 순으로 고른다. 러너와 역할의 런타임이 다르면 CLI로 역할을 실행한다. 실행한 인스턴스의 재개와 사용량 조회는 `--runtime`을 생략하면 원래 런타임을 따른다. [Claude Code](../adapters/runtime/claude-code/README.md) · [Codex](../adapters/runtime/codex/README.md).

| 명령 | 하는 일 | 출력 |
| --- | --- | --- |
| `aw agents gen --runtime claude-code --target <프로젝트> [--roles-dir D] [--scope project\|user]` | `roles/*.md` → `<프로젝트>/.claude/agents/aw-<role>.md`(모델은 profile `models`, 가드 훅과 인계 훅을 붙인다). 생성 표지가 없는 파일은 덮지 않는다. 생성된 훅은 이 명령을 돌린 실행 파일로 `aw` 를 부른다. 역할의 스킬은 프로젝트에 링크되어 있으면 이름 그대로, 플러그인으로 설치되어 있으면 `agent-workflow:<스킬>` 로 쓴다 | `ROLE_FILES=<만든 수>/<역할 수>` `GUARD=attached` `CONTEXT_HOOK=attached` `RESTART=yes\|no` `SKIPPED=` `WARN=`. 읽지 못한 역할 파일이 있으면 종료 5 |
| `aw agents gen --runtime codex --target <프로젝트> [--roles-dir D] [--scope project\|user]` | 같은 역할 원본에서 Codex 역할 정의를 만들고 기존 훅 설정에 가드를 등록한다. 세션에서 훅을 검토하고 신뢰하면 도구 호출에 가드가 적용된다 | `ROLE_FILES=` `GUARD=` `RESTART=` `SKIPPED=` `WARN=` |
| `aw runtime headless_run --workspace W --prompt @F [--tier T] [--model M] [--effort E] [--resume ID] [--schema F] [--out-dir D]` | 프롬프트를 돌리고 새 세션 또는 재개한 세션의 마지막 메시지를 파일로 저장한다 | `SESSION=` `OUTPUT=` `EXIT=`, 선택 `TOKENS=` `ERROR=` |
| `aw runtime spawn_role [--runtime RUNTIME] --role R --instance N --input @F --workspace W [--tier T] [--model M] [--effort E]` | 설치한 역할을 새 컨텍스트로 실행한다 | `INSTANCE=` `SESSION=` `OUTPUT=`. 역할 정의가 없으면 종료 2 및 `ERROR=no-role` |
| `aw runtime resume_role [--runtime RUNTIME] --instance N --message @F` | 인스턴스에 기록된 세션을 이어 간다 | `RESUMED=yes\|no` `OUTPUT=` |
| `aw runtime model_for --tier T [--override M]` | 단계 역할 런타임의 등급 모델을 조회한다 | `MODEL=` `EFFORT=` `MODEL_SOURCE=` |
| `aw runtime tool_available --runtime codex --tool T` | 도구 연결을 조회한다 | `AVAILABLE=unknown` |
| `aw context-usage [--runtime RUNTIME] [--transcript F \| --target self\|instance:<이름>\|session:<ID>] [--window N] [--threshold-pct P] [--subagent-tokens N] [--unknown-window-tokens N]` | 컨텍스트 사용률로 인계를 판정한다. `self`는 `--runtime`이나 대화 기록을 지정하지 않으면 설치 목록 순서로 현재 세션을 찾는다 | `CONTEXT_TOKENS=` `CONTEXT_WINDOW=` `WINDOW_SOURCE=known\|observed\|assumed` `CONTEXT_PCT=` `MODEL=` `HANDOFF_AT=` `HANDOFF=yes\|no`. 측정 실패면 `CONTEXT_PCT=unknown` `HANDOFF=unknown` `REASON=` 이고 종료 0 |
| `aw hook guard [--runtime RUNTIME] [--role R]` | 도구 호출 전 훅 입력(JSON, stdin)을 받아 런타임의 가드 판정을 돌려준다 | 허용은 출력 없음, 거부는 런타임 거부 JSON 한 줄. 둘 다 종료 0 |
| `aw hook context [--role R \| --scope supervise\|runner]` | Claude Code 의 도구 호출 뒤 · 프롬프트 제출 훅 입력(JSON, stdin)으로 컨텍스트를 재고, 인계 기준을 넘으면 인계 지시를 문맥에 넣는다. 대상은 역할 서브에이전트와 감독 · 러너 세션뿐이고, `limits.handoff_check_every` 호출마다 재며 넘은 뒤에는 `limits.handoff_remind_every` 호출 뒤 다시 알리고 알릴 때마다 간격을 두 배로 늘린다([어댑터 인계 훅](../adapters/runtime/claude-code/README.md#인계-훅)) | 넘음: 런타임 추가 문맥 JSON 한 줄 · 그 밖: 출력 없음. 실패해도 종료 0 |
| `aw hook statusline` | 상태 줄 입력(JSON, stdin)으로 창 크기 · 사용 한도 캐시를 고치고 상태 줄 한 줄을 낸다(`WINDOW_SOURCE=known` 의 출처) | 한 줄 |
