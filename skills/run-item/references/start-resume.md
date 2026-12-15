# 시작 · 재개 재판정 · 작업 공간 준비

러너가 처음 뜨거나 다시 뜰 때 하는 일이다. 순서는 사전 점검 → 상태 → 재개 재판정 → (필요하면) 작업 공간 준비다.

## 사전 점검

시작할 때 한 번 한다. 결과는 `KEY=value` 줄로 보고에 남긴다.

1. `aw profile check` 로 profile 을 검사한다. 실패하면 위반을 보이고 멈춘다.
2. `aw state list` 로 진행 중인 상태를 본다.
   - 이 실행(`run_key`)이 다른 작업 항목을 쥐고 있으면 멈춘다. 끝난 항목은 닫고, 이어 갈 항목은 그 항목의 재개로 한다.
   - 다른 실행의 진행 목록은 알리기만 한다.
   - 같은 항목을 다른 실행이 쥐고 있으면 상태 만들기가 거부된다(아래 상태 절).
3. 메인 체크아웃을 확인한다: 지금 브랜치(`git -C <저장소> rev-parse --abbrev-ref HEAD`)와 추적 파일 변경 수(`git -C <저장소> status --porcelain --untracked-files=no`). 출력 `MAIN_BRANCH=` · `MAIN_DIRTY_TRACKED=`. 러너는 메인 체크아웃의 파일을 고치지 않는다.
4. 역할이 쓸 도구를 확인한다. `verify.kind` 가 `browser` 면 runtime/v1 `tool_available`(`browser`)을 부른다. 도구가 없으면 처음에 알리고 앞 단계는 진행한다. verify 는 도구를 연결한 뒤 재개로 한다.
5. 이 실행이 부를 profile 명령(`commands.worktree_create` · `commands.env_up` 등)이 실행할 수 없는 상태(파일 없음, 실행 권한 없음)면 `WARN=` 줄을 남긴다.

## 상태

키는 기동 명세의 `KEY` 다(작업 항목 ID 또는 `new-<slug>`). 나중에 작업 항목이 생겨도 키를 바꾸지 않는다([ADR 0008](../../../docs/adr/0008-state-keyed-by-work-item.md)). direct 경로도 같은 키로 상태를 찾는다. 그래서 다시 뜬 러너가 작업 폴더의 사본에서 상태를 되살리는 절차는 두지 않는다.

상태가 없을 때:

1. 감독 없이 요청 원문만 받았으면 원문을 글자 그대로 `<work_dir>/request.md` 에 쓴다. 원문을 고치거나 줄이지 않는다.
2. `aw state init <KEY> --route <ROUTE> [--item <ITEM>] [--title <TITLE>] [--request-file <REQUEST_FILE>] --run-key <TASK>` 를 부른다. 출력 `STATE=` · `WORK_DIR=`. ledger 에 `start` 줄이 생긴다.
3. 기동 명세의 `WORKSPACE` · `BRANCH` 가 있으면 상태에 적는다: `aw state set <key> workspace=<경로> branch=<브랜치>`. 감독이 이미 만든 작업 공간은 다시 만들지 않는다.

상태가 있을 때:

1. `aw state resume <KEY> --run-key <TASK>` 를 부른다.
2. 종료 3 이고 다른 실행이 쥐고 있으면, 그 실행이 끝났다는 근거가 있을 때만 `--force` 로 넘겨받는다.
   - 근거: 기동 명세가 approval 승인 · stall 다시 띄우기 · `RESUME_FROM`(인계)으로 왔다. 또는 앞 Task 가 끝났다(backend `task.list`).
   - analyze 러너는 완료 보고 뒤 멈춰 있다. 그래서 승인 뒤 뜬 실행 러너는 analyze 러너의 소유를 넘겨받는다.
   - 근거가 없으면 넘겨받지 않는다. `Q-1`(입력 부족)로 그 실행이 끝났는지 묻는다.
3. 종료 3 이고 상태가 이미 `done` · `closed` 면 새로 하지 않고 그 사실을 완료 보고에 쓴다.
4. 되살린 상태의 `workspace` 가 기동 명세의 `WORKSPACE` 와 다르면 `BLOCKED environment — 작업 공간이 상태와 다르다` 로 끝낸다.
5. 상태 파일이 state/v1 검증에 실패하면 고치지 않고 멈춘 뒤 알린다.

## 재개 재판정

인계 · 재시도 · 사람 해결 뒤 · 다시 띄우기로 뜬 러너는 처음부터 하지 않는다. 이미 게시한 작업 항목을 다시 만들지 않고, 이미 있는 변경 위에서 처음부터 구현하지 않는다.

1. `RESUME_FROM` 이 있으면 러너 인계 파일을 먼저 읽는다. `first_action` 부터 하고 `remaining` 순서로 간다([handoff/v1 이어받기 규칙](../../../contracts/handoff/v1/README.md#이어받기-규칙)).
2. 인계 파일이 없으면 상태의 `stage` 를 그대로 믿지 않는다. 아래 표의 위에서부터 실제 상태를 확인하고 처음 맞는 줄에서 멈춘다([state/v1 재개 재판정 순서](../../../contracts/state/v1/README.md#재개-재판정-순서)).

| 순서 | 확인할 것 | 확인 방법 | 맞으면 |
| --- | --- | --- | --- |
| 1 | 소유 | `aw state resume` | 위 상태 절 |
| 2 | 작업 항목 | `aw tracker show <item_id>` 의 상태, 상태의 `plan_ref` | 닫혔으면 `closed` 로 끝낸다. 항목은 있는데 계획 기록이 없거나 결정 칸이 비었으면 analyze 부터(analyze 는 게시를 건너뛰고 결정 · AC 만 점검한다) |
| 3 | 작업 공간 · 브랜치 | 상태 `workspace` 폴더와 `git -C <ws> rev-parse --abbrev-ref HEAD` | 없으면 workspace 단계부터 |
| 4 | 전달물 | 상태 `change_ref`, `aw tracker change-status <C>` | 비었으면 `aw ledger show <key>` 의 마지막 줄로 implement · checks · ship 중 이을 곳을 정한다. 머지됐으면 `merged`, 닫혔으면 `closed` 후속처럼 정리한다 |
| 5 | 검증 | 상태 `verified_sha` 와 전달물 `HEAD=` | 같으면 verify 를 다시 하지 않는다. 다르면 verify 다음 run |
| 6 | 미커밋 변경 | `git -C <ws> status --porcelain` | 있으면 ship 앞으로 돌아간다 |

3. analyze 러너는 작업 항목이 있으면(`item_id`) 게시를 건너뛰고, 상태에 계획 기록(`plan_ref`)이 있으면 계획 작성도 건너뛴다. 이 판단은 analyze 가 입력 줄 `INPUT`(항목 ID)으로 한다.
4. 기동 명세에 `ANSWERS` 가 있으면 그 판정을 받은 것으로 보고 다시 묻지 않는다. 답을 질문한 역할 인스턴스에 넘긴다. 인스턴스가 없으면 새로 띄우고 `DECISIONS_ANSWERED` 로 넣는다.
5. 기동 명세에 `FOLLOWUP` 이 있으면 재개 위치를 정한 뒤 그 후속을 [followups.md](followups.md) 대로 한다.
6. 실제 상태(작업 공간 · 상태 파일 · 트래커 · 백엔드)가 인계 파일이나 상태 파일과 다르면 실제 상태를 믿는다. 재판정 결과와 이어 갈 단계를 한 줄로 남긴다: `aw ledger add <key> --stage <단계> --status start --summary "재개: <다른 점> → <이어 갈 단계>"`. 감독 없이 돌리면 같은 줄을 사람에게도 보인다.

## 설계 문서 단계

- 기동 명세에 `DESIGN_DOC` 이 있으면 analyze 에는 그대로, implement 에는 `<경로> (step S<n>)` 꼴로 넘긴다.
- 단계 값은 analyze 보고의 `ARTIFACTS`(`design_doc=` · `step=`) → 기동 명세 `DESIGN_DOC` 의 `(step S<n>)` 순서로 처음 찾은 곳에서 읽는다.
- 재개할 때 명세 연결이 비었으면 `aw tracker show <ID>`의 `spec_ref`와 `step`을 확인한다. 라벨을 끈 프로젝트에서도 `item_id`와 명세 단계 표로 조회한다. 후보가 여러 개면 추측하지 않는다.
- 설계 문서가 없으면 `DESIGN_DOC` 줄을 넣지 않는다.
- 문서는 있는데 단계를 모르면 implement 를 띄우지 않고 `Q-1` 로 묻는다. 근거: 문서 전체를 넘기면 여러 단계 설계에서 구현 범위가 조용히 넓어진다.

## 작업 공간 준비 (`workspace`)

판단이 없는 셸 작업이라 역할을 띄우지 않고 러너가 직접 한다. standard 는 승인 뒤 실행 러너가, direct 는 analyze 뒤 같은 러너가 한다. analyze 러너는 작업 공간을 만들지 않는다.

### 새로 만들 때

1. `aw profile show --json` 으로 값을 정한다.
   - 브랜치: `vcs.branch_pattern` 을 채운다. `{key}` 는 상태 키 소문자, `{slug}` 는 제목에서 만든 ASCII 소문자 · 숫자 · `-` 다. `{kind}` 는 작업 항목 kind 를 둘로 접은 값이다: kind 가 `fix` 면 `fix`, 그 밖은 `feat`. 작업 항목이 없으면(direct) 요청 파일 머리(`ROUTE:` 줄 다음 줄)의 `KIND: fix|feat` 를 쓰고, 그 줄도 없으면 `fix` 다([profile/v1](../../../contracts/profile/v1/README.md) `vcs.branch_pattern`).
   - 경로: `<paths.worktree_root>/<상태 키 소문자>`.
2. 같은 경로의 작업 공간이나 같은 이름의 로컬 브랜치가 있으면 만들지 않는다. `BLOCKED environment — 같은 이름의 브랜치 또는 작업 공간이 있다` 로 끝낸다. 감독이 slug 에 접미사를 붙여 다시 띄운다.
3. 기준 브랜치를 받아 온다: `git -C <저장소> fetch <vcs.remote> <vcs.base_branch>`.
4. 작업 공간을 만든다. 출력은 `<work_dir>/workspace.log` 로 보낸다.
   - `commands.worktree_create` 가 있으면 자리표시자(`{key}` · `{branch}` · `{workspace}`)를 채워 실행한다.
   - 없으면 `git -C <저장소> worktree add --no-track -b <브랜치> <경로> <vcs.remote>/<vcs.base_branch>` 를 실행한다.
   - 추적 없이 만든다. 추적하면 대상 없는 push 가 기준 브랜치로 가기 때문이다.
5. 로그 끝 3줄(색 코드 제거)만 읽는다. 실패하면 그 3줄을 싣고 `BLOCKED environment — 작업 공간 준비 실패` 로 끝낸다.
6. 상태에 적는다: `aw state set <key> workspace=<경로> branch=<브랜치> stage=implement`.
7. ledger 에 적는다: `aw ledger add <key> --stage workspace --status done --summary "workspace=<경로> · branch=<브랜치>" --next implement`. 출력 `WORKTREE=` · `BRANCH=` · `LEDGER=` · `BOOTSTRAP=ok|fail` · `LOG=` 를 보고에 남긴다.

### 기동 명세에 작업 공간이 있을 때 (브랜치 준비)

1. 기준 브랜치를 받아 온다.
2. 작업 공간의 지금 브랜치와 미커밋 변경을 본다.
3. 지금 브랜치가 기동 명세 `BRANCH` 면 그대로 쓴다(처음 만든 작업 공간이거나 다시 뜬 러너다).
4. 다른 브랜치인데 미커밋 변경이 있으면 고치거나 치우지 않는다. `BLOCKED environment — 미커밋 변경 · <브랜치> · <줄 수>` 로 끝낸다.
5. 다른 브랜치가 앞 요청의 브랜치면 그 전달물이 끝났는지 `aw tracker change-status` 로 본다. 열려 있으면 `BLOCKED environment — 앞 요청의 전달물이 열려 있다` 로 끝낸다.
6. 새 브랜치를 기준 브랜치에서 추적 없이 만든다: `git -C <ws> switch --no-track -c <브랜치> <vcs.remote>/<vcs.base_branch>`. 같은 이름의 로컬 브랜치가 있어 실패하면 위 2번과 같이 끝낸다.
7. 상태 · ledger 는 새로 만들 때의 6 · 7번과 같다.

브랜치를 만들고 바꾸는 일은 러너만 한다. 역할은 브랜치를 만들거나 바꾸지 않는다(guard-policy/v1 `vcs.branch`).
