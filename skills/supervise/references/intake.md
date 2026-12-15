# 접수 · 러너 기동

감독 세션을 시작하고, 요청 하나를 받아 러너를 띄우기까지의 절차다. 경로 판단과 판단 슬롯은 [routes.md](routes.md) 에 있다.

## 프리플라이트

감독 세션은 시작할 때 프리플라이트를 한 번 한다. 프리플라이트는 값을 모으기만 한다. 멈출지는 아래 표가 정한다.

| 순서 | 확인 | 방법 | 어긋날 때 |
| --- | --- | --- | --- |
| 1 | profile | `aw profile check` | 위반을 보이고 멈춘다 |
| 2 | 작업 폴더 | 이 세션의 작업 폴더가 저장소의 메인 체크아웃이고 `paths.worktree_root` 안이 아닌가 | 멈추고 메인 체크아웃에서 다시 부르라고 알린다 |
| 3 | 백엔드 응답 | `aw run list --open` | 종료 코드 1 이면 멈추고 출력을 그대로 보인다 |
| 4 | 역할 정의 · 스킬 | 러너가 띄울 역할 정의가 설치됐는가(runtime/v1 `install_guard`, `aw agents gen` 의 `ROLE_FILES`). `run-item` 과 단계 스킬 폴더가 있는가 | 빠진 것을 보이고 멈춘다 |
| 5 | 모델 | `aw profile show --json` 의 `models.supervisor` · `efforts.supervisor` 에서 이 런타임에 설정한 값을 세션에 표시된 값과 비교한다. 모델은 `aw context-usage --target self` 의 `MODEL` 에서도 확인할 수 있다 | [계층별 세션 열기](../../../docs/cli.md#계층별-세션-열기)의 `--layer supervisor` 를 안내한다. 사람이 그대로 하라고 하면 진행한다 |
| 6 | 슬롯 줄 | `aw slots` | 보이기만 한다 |
| 7 | 게시 설정 | `aw tracker preflight`로 작성 규칙과 보드를 확인한다 | 실패하면 러너 기동 전에 `environment` 게이트를 연다. `WRITE_SCOPE=unknown`이면 쓰기는 아직 확인하지 못했다고 알린다 |

- 메인 체크아웃에서는 읽기만 한다. 감독은 작업 공간을 `paths.worktree_root` 아래에 만들고, 러너는 그 작업 공간에서 뜬다.
- 프리플라이트 끝에 생존 감시를 한 번 돌리고 감시를 띄운다([health.md](health.md#감시-띄우기)). resume 이면 resume 끝에서 한 번만 한다.

## Run 고르기

감독 세션은 Run 하나를 잡는다. 열린 일이 남은 Run 은 날짜가 바뀌어도 이어 쓴다. 근거: 새 Run 으로 옮기면 옛 Run 의 게이트를 아무도 보지 않는다(backend/v1 규칙 4).

1. 입력이 `resume <run>` 이면 고르지 않는다. `aw run use <run>` 뒤 `aw run current` 로 그 Run 이 맞는지 본다. 거부되면 멈춘다.
2. 그 밖이면 `aw run list --open` 을 읽는다. 표는 고를 순서다(러너가 남은 Run 먼저, 그다음 최근 Task 순).
3. 열린 Run 이 있으면 맨 앞 Run 을 `aw run use <run>` 으로 잇는다.
4. 열린 Run 이 없을 때만 `aw run open --title "<한 줄>"` 한다.
5. `aw run list --open` 이 종료 코드 1 이면 새 Run 을 만들지 않는다. 사람이 정할 때까지 멈춘다.
6. 열린 Run 이 둘 이상이면, 하나를 고른 뒤 나머지에 Run 정리를 한다([health.md](health.md#run-정리)).

### 한 저장소에 감독 하나

`limits.one_orchestrator_per_repo`(기본 true)가 참이면 한 저장소에서 감독은 하나만 돈다. 근거: 감독 둘이 같은 저장소에서 돌면 서로의 작업 공간 · 산출물을 덮는다.

- `aw run open` 이 종료 코드 3 · `ERROR=other-run` 이면 다른 세션이 맡은 열린 Run 이 있다.
- 감독은 사람에게 하나만 묻는다: 1) 그 Run 을 넘겨받는다(`aw run use`, 권장) / 2) 이 세션을 멈춘다.
- `--force` 는 사람이 명시로 말할 때만 쓴다.

## 접수 순서

접수는 러너를 띄우기 전에 감독이 차례로 한다. 대기 Task 를 띄울 때도 작업 공간 단계부터 같다.

1. 경로를 고른다([routes.md](routes.md#경로-고르기)).
2. 판단이 필요한 항목인지 예외 기준으로 정한다([routes.md](routes.md#예외-exempt)).
3. 예외가 아니고 판단 슬롯이 다 찼으면 대기 Task 로 둔다([routes.md](routes.md#대기-task)). 예외는 슬롯과 관계없이 다음 단계로 간다.
4. 작업 공간을 준비한다(아래).
5. 요청 파일을 쓴다(아래).
6. 기동 명세를 쓰고 러너를 띄운다(아래).

## 작업 공간

- 감독은 접수 때 작업 공간을 만든다. 예외 항목도 같다. 그 뒤 결정을 받아 작업 항목을 게시하고(analyze), 구현 승인 뒤 실행 러너가 구현 · 전달 · 검증을 잇는다.
- 만드는 명령은 `commands.worktree_create` 다. 자리표시자 `{key}` · `{branch}` · `{workspace}` 를 채운다. 작업 공간 경로는 `<paths.worktree_root>/<key>` 다.
- `commands.worktree_create` 가 비어 있으면 감독은 만들지 않는다. 기동 명세에서 `WORKSPACE` 를 빼고, 러너의 작업 공간 준비 단계가 만든다(dispatch/v1).
- 브랜치 이름은 `vcs.branch_pattern` 으로 만든다.
  - `{kind}` 는 작업 항목 kind 를 `fix` 또는 `feat` 로 접은 값이다(kind 가 `fix` 면 `fix`, 그 밖은 `feat`). 항목이 없는 새 요청은 요청이 결함 · 오류를 말할 때만 `fix` 를 쓰고, 그 밖은 `feat` 을 쓴다. 고른 값은 요청 파일 둘째 줄 `KIND:` 에 적는다([profile/v1](../../../contracts/profile/v1/README.md) `vcs.branch_pattern`).
  - `{key}` 는 상태 키를 소문자로 바꾼 값이다. 새 요청은 항목 ID 가 아직 없으므로 `new-<slug>` 를 쓴다.
  - `{slug}` 는 요청을 줄인 영문 소문자 kebab 2~4 낱말이다.
- 기존 작업 항목은 제목 · 라벨만 읽는다(`aw tracker show <ID>`). 본문은 읽지 않는다.
- 같은 이름의 작업 공간 경로나 로컬 브랜치가 이미 있으면 `-2`, `-3` 을 붙인다.
- 감독은 작업 공간을 지우지 않는다. 러너가 머지 뒤 환경을 내리고 작업 공간을 비운다([merge.md](merge.md#머지-확인-뒤-정리)).

### 작업 공간을 만들지 못했을 때

1. 러너를 띄우지 않는다.
2. `environment` Task 와 게이트를 만든다([gates.md](gates.md#워커-없는-게이트)). 카드 `evidence` 는 명령의 오류 줄이나 로그 끝이다.
3. 이 접수 단계의 environment 게이트는 `aw gates create … --context intake` 로 만든다. 선택지는 `fix-myself` · `abort` 둘이다. 건너뛸 단계가 없기 때문이다(gate/v1).
4. `fix-myself`: 작업 공간은 생겼고 초기화만 실패했으면, 사람이 초기화를 직접 돌린 뒤 같은 작업 공간으로 analyze 러너를 띄운다. 작업 공간이 없으면, 사람이 원인을 푼 뒤 만들기부터 다시 한다.
5. `abort`: environment Task 를 닫고 항목을 `failed`(cancelled)로 둔다. 남은 작업 공간 · 브랜치 경로를 알리고 정리는 사람에게 맡긴다.

## 요청 파일

- 경로: `<work_dir>/request.md`. `work_dir` 는 `aw profile show --slug <key>` 의 `paths.work_dir` 다. `work_dir` 는 작업 공간 밖에 있어 작업 공간을 지워도 남는다.
- 첫 줄은 `ROUTE: <경로> — <이유>` 다([routes.md](routes.md#route-줄)).
- 작업 항목이 없는 요청이면 둘째 줄에 `KIND: fix|feat` 를 쓴다. 러너가 브랜치 이름 `{kind}` 로 읽는다. 없으면 러너는 `fix` 로 본다.
- 그다음 줄부터 요청 원문을 그대로 쓴다. 첨부 캡처는 경로만 쓴다. 사람이 붙여 준 다른 세션의 발견도 그대로 옮긴다.
- 감독은 원문을 확인하거나 보태지 않는다.
- 상태 키는 작업 항목 ID 또는 `new-<slug>` 다. 나중에 작업 항목이 생겨도 키를 바꾸지 않는다.

## 러너 기동

러너 Task 의 `stage` 는 셋이다: `analyze`(standard 의 첫 러너) · `run`(구현 승인 뒤 실행 러너) · `direct`(direct 경로 러너 하나).

### 기동 명세

기동 명세의 꼴과 키는 [dispatch/v1](../../../contracts/dispatch/v1/README.md#1-기동-명세) 이 정한다. 감독은 경우마다 아래 키를 넣는다.

| 경우 | 넣는 키 |
| --- | --- |
| standard · analyze | `ROUTE: standard — <이유>` · `KEY` · `TASK` · `ITEM`(기존 항목) 또는 `REQUEST_FILE` · `TITLE` · `WORKSPACE` · `BRANCH` · `WORK_DIR` · `DESIGN_DOC` 또는 `DESIGN_JUDGMENT: yes` · 선택 `EXEMPT` · `MODELS` |
| standard · run | 위 키 + `APPROVED_PLAN`(계획 파일 또는 계획 기록 위치) · `DESIGN_DOC`(있으면) |
| direct | `ROUTE: direct — <이유>` · `KEY: new-<slug>` · `TASK` · `REQUEST_FILE` · `TITLE` · `WORKSPACE` · `BRANCH` · `WORK_DIR`, 분석 문서가 이미 있으면(다시 띄움) `ANALYSIS`. `ITEM` · `APPROVED_PLAN` 은 쓰지 않는다 |
| design | `ROUTE: design` · `KEY` · `TASK` · `DESIGN_BASIS` · `REQUEST_FILE` · `WORK_DIR` · `WORKSPACE`. 러너가 아니라 L1 설계 세션을 띄운다([routes.md](routes.md#design-경로와-명세-입력)) |

- `DESIGN_DOC` 는 `<절대 경로> (step S<n>)` 꼴이다. 경로가 있는지 확인하고 절대 경로로 바꾼다. 단계를 모르면 넣지 않고 사람에게 묻는다.
- `DESIGN_DOC` 이 없는 analyze 러너에는 `DESIGN_JUDGMENT: yes` 를 넣는다. 두 키는 감독 경로만 넣는다.
- `MODELS` 는 사람이 그 항목에 모델 등급을 지시했을 때만 넣는다. 감독은 작업 범위를 보고 등급을 스스로 올리거나 내리지 않는다. 근거: 구현은 기본 등급으로 충분하다고 사람이 정했다.
- 여러 줄 값(요청 원문, 되돌림 입력)은 기동 명세에 넣지 않고 파일 경로로 넘긴다.
- 값을 모르는 키는 빼고, 빈 값이나 채우지 않은 자리표시자를 남기지 않는다.

### 띄우기

1. 기동 명세를 `TASK` 줄 없이 `<state_dir>/runs/<run>/specs/<key>-<stage>[-<n>].txt` 에 쓴다.
2. `aw task create --item <key> --stage <analyze|run|direct> --title "<제목>" --spec <파일> [--exempt] [--due <YYYY-MM-DD>] [--handoff-n <n>] [--retry-task <옛 Task>]` 로 Task 를 만든다. 이 명령이 만든 Task ID 를 `TASK:` 줄로 넣고 dispatch/v1 로 검증한 뒤 Task 와 그 파일에 함께 쓴다. 출력 `TASK=` · `SPEC=` 를 받는다.
3. 종료 코드 2 · `invalid-spec` 이면 Task 가 생기지 않았다. 위반 목록대로 명세를 고쳐 2 를 다시 한다.
4. `aw task start <TASK>` 로 워커 기록을 만든다. 종료 코드 3 · `busy` 면 그 Task 에 살아 있는 러너가 있다. 다시 띄우지 않는다.
5. inline 이면 출력에 `RUN_HERE=yes` 가 있다. 이 세션이 2 의 기동 명세 파일(`SPEC=`)로 `run-item` 스킬을 시작한다. 러너가 `aw msg ask` 로 질문하거나 `aw msg done` 으로 끝나면 이 세션은 감독으로 돌아온다.
6. inline 이 아니면 러너는 그 작업 공간을 작업 폴더로 따로 뜬다. 감독은 턴을 끝내고 오케스트레이터 알림으로 깨어난다. 감독은 폴링하지 않는다.

- Task 의 구조화 필드는 만든 뒤 바꿀 수 없다(backend/v1 규칙 1). 그래서 `TASK` 줄은 만들 때 `aw task create` 가 넣는다. 다시 띄울 때 옛 spec(`aw task show`)을 그대로 넘겨도 `TASK` 줄은 새 Task ID 로 바뀐다.
- 만들기 연산(`aw task create` · `aw task start` · `aw gates create`)의 응답을 잃으면 같은 `--op-key` 로만 다시 부른다. `--op-key` 없이 불렀다면 다시 부르기 전에 `aw task list` · `aw task show` 로 이미 생겼는지 본다.
- inline 에서는 한 번에 러너 하나만 돈다. 다른 Task 는 게이트를 기다리거나(`blocked`) 대기한다(`pending` · `ready`).
- 후속 메시지 · 답은 그 항목의 같은 `stage` Task 중 가장 최근 Task 의 가장 최근 워커로 보낸다. 근거: 인계로 워커가 바뀌었을 수 있다(backend/v1 규칙 7).

## 다시 띄우기

다시 띄우는 러너도 처음과 같은 기동 명세 키와 모델을 쓴다. 바뀌는 것은 아래 표의 키뿐이다. 다시 띄우기는 언제나 새 Task 다(backend/v1 규칙 2).

| 이유 | 새 Task | 기동 명세에 더할 것 | 옛 Task |
| --- | --- | --- | --- |
| 러너 인계(`HANDOFF <경로>`) | 같은 stage, `--handoff-n` = 옛 값 + 1 | `RESUME_FROM: <경로>` | `completed` · `handoff`(`aw msg done` 이 적는다) |
| 멈춤 재시도 · stall `relaunch` | `--retry-task <옛 Task>` | `RESUME_FROM`(가장 최근 러너 인계 파일), 받지 못한 판정 `ANSWERS`, 끝나지 않은 후속 `FOLLOWUP` | `completed` · `retried` |
| 판정 답이 `inactive` 로 거부됨 | `--retry-task <옛 Task>` | `ANSWERS: <답 줄>`(판정을 되돌림 입력으로) · `RESUME_FROM` | `completed` · `retried` |
| 후속 메시지가 `inactive` 로 거부됨 | 같은 stage, 옛 spec 그대로 | 없음. 띄운 뒤 새 워커로 후속을 보낸다. 러너는 시작할 때 자기 앞 메시지를 먼저 읽는다 | 그대로 |
| environment `fix-myself` 뒤 러너가 메시지를 받지 못함 | `--retry-task <옛 Task>` | `RESUME_FROM` · `FOLLOWUP: env-resolved` | `completed` · `retried` |
| 대기 Task 풀기 | 대기 명세로 새 Task(`ready`) | 접수 4 단계부터 한 값 | `completed` · `released` |

- 가장 최근 러너 인계 파일은 `<state_dir>/handoffs/<key>/runner-w<m>.md` 중 `m` 이 가장 큰 것이다. 상태의 `handoffs` 목록(`aw state get <key> handoffs`)으로도 찾는다. 감독은 상태를 읽기만 한다.
- 인계 파일이 없어도 러너는 처음부터 하지 않는다. 상태 · 작업 항목 · 전달물로 지금 위치를 다시 정한다(dispatch/v1 시작 단계 규칙).
- 인계 · 재시도로 다시 띄우는 러너는 이미 그 항목의 것이므로 판단 슬롯과 관계없이 띄운다.
