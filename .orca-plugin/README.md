# Agent Workflow Board (orca 플러그인)

agent-workflow의 Run과 작업 항목 진행을 Orca 에디터 탭에 보여 준다. Task와 게이트를 조회하고, 워커의 터미널이나 감독 워크스페이스로 이동할 수 있다. 판정은 감독 세션에서 한다. [보드 설계](../docs/adr/0014-orca-board-plugin.md)

## 설치와 샘플 열기

macOS에서 Orca 데스크톱과 Orca CLI를 준비한다. 매니페스트의 최소 버전은 Orca 1.4.248이며, 로컬 검사에는 1.4.305를 사용했다. 샘플 보드 파일은 Python 3.13(최소 3.11)으로 만든다.

1. agent-workflow 저장소 루트에서 폴더 설치 명령을 실행한다. Orca가 권한 검토를 요청하면 아래의 [접근 범위](#접근-범위)와 승인 화면을 확인한다.

   ```sh
   orca plugin install "$PWD/.orca-plugin"
   ```

2. 설치가 완료되면 합성 데이터 보드를 연다. `W-0001` 행의 L3a 단계 역할 칸에 `implement 진행 중`이 표시되는지 확인한다. 샘플은 로컬 상태를 읽으므로 모델 계정, `gh`, 실제 Run을 준비할 필요가 없다.

   ```sh
   board_path="$(python3.13 examples/sample-board/prepare.py)"
   orca plugin open local.agent-workflow-board --editor "$board_path"
   ```

3. 샘플 사용을 끝내면 탭을 닫는다. 폴더 설치를 제거하려면 Settings의 Plugins에서 제거하거나 다음 명령을 실행한다.

   ```sh
   orca plugin uninstall local.agent-workflow-board
   ```

샘플 보드 파일은 전용 임시 폴더에 만들어진다. 실제 프로젝트를 연결하려면 [대상 프로젝트](#대상-프로젝트)와 [프로젝트 보드 열기](#프로젝트-보드-열기)를 따른다.

## 접근 범위

- 플러그인은 `trusted-worker`로 동작한다. 워커는 Orca가 실행되는 컴퓨터에서 사용자 계정 권한으로 설정 파일과 상태 파일을 읽고, Orca CLI와 선택적으로 GitHub CLI를 실행한다.
- 프로젝트를 정한 뒤 Run과 상태 파일을 읽는다. 보드가 표시하는 Run은 선택한 프로젝트의 Run이다. 열어 볼 `.awboard` 파일의 대상 경로와 프로젝트 이름을 확인한다.
- 터미널 출력은 기본으로 읽지 않는다. `tailLines`를 1 이상으로 지정하면 출력 마지막 줄을 카드에서 볼 수 있다.
- GitHub 조회는 대상 저장소와 PR 번호가 있을 때 `gh pr view`로 수행한다. 해당 호스트의 기존 `gh` 인증을 사용한다.
- 보드 열기 명령은 설정된 경로에 파일이 없을 때 새 보드 파일을 만든다.

## 보기 두 가지

보드 파일(`.awboard`, JSON)의 `view` 로 고른다.

| `view` | 보이는 것 | 읽는 곳 |
| --- | --- | --- |
| `run`(기본) | orca Run 하나의 감독 세션 · 워커 카드 · 판정 대기 게이트 · 대기 Task · 최근 끝난 Task | orca CLI |
| `layers` | 작업 항목마다 지금 있는 층(L1 설계 ~ L5 기록), 대기열, 명세, 끝난 작업 항목 | `state_dir` 파일, orca CLI(orca 오케스트레이터일 때), 명세 색인, gh(선택) |

### Run 보기

- 머리줄: Run 선택(기본 자동), 감독 세션으로 이동 버튼, Run 목표 · `consumer_generation`, 갱신 시각, 새로고침.
- 자동 선택은 목표의 첫 낱말이 `aw:<project.name>`인 첫 Run을 고른다. 없으면 목표의 첫 낱말이 프로젝트 이름인 첫 수동 Run을 고른다. 선택 목록과 직접 지정한 Run ID에도 같은 프로젝트 조건을 적용한다. [Run 이름 규칙](../docs/adr/0013-orca-orchestrator.md)
- 숫자 칩: 워커, 판정 대기 게이트, 입력 대기 워커, 실패, 멈춤 의심 워커, 대기 Task.
- 감독 카드: `<state_dir>/runs/<run>/launch-receipt.json`(runtime/v1 영수증)의 `new_session` 으로 찾는다. 영수증이 없으면 제목에 Run 목표가 든 가장 최근 채팅을 감독으로 본다.
- 워커 카드(dispatched Task 마다 하나): 단계 · 작업 항목 꼬리표, 상태 색, 에이전트 · liveness · activity, 그 항목의 판정 대기 게이트, 터미널 열기 버튼. 마지막 출력은 `tailLines`를 지정한 경우에 보인다.
- Task 제목은 orca 어댑터의 직렬화 `<stage> <item> <사람 제목>[ <꼬리>]…` 로 읽는다. 이 꼴이 아니면 처음 나오는 `#<키>` 를 작업 항목으로 본다.
- 게이트는 질문 직렬화 `<kind> <item> <stage> …` 의 `item` 으로 워커 카드에 붙인다.

카드 상태:

| 상태 | 색 | 조건 |
| --- | --- | --- |
| 실패 | 빨강 | `state` 가 failed, 또는 attention 에 failure · interruption |
| 입력 대기 | 노랑 | attention 에 input · approval · guidance, 또는 `waitingOnHuman` 이 `unknown` 이 아닌 값 |
| 멈춤 의심 | 빨강 | Task 는 dispatched 인데 liveness 가 exited 이거나 워커 기록이 없음 |
| 확인 불가 | 파랑 | liveness 가 live 가 아님(unverifiable 등), 또는 워커 출처를 읽지 못함. 멈춤으로 읽지 않는다 |
| 작업 중 · 쉬는 중 | 초록 · 회색 | liveness live. activity 가 idle 이 아니면 작업 중 |

### 층 보기

```json
{ "view": "layers", "refreshSeconds": 30,
  "profile": "~/work/todo-app/.agent-workflow/profile.toml",
  "manual": [{ "title": "자료를 기다리는 일", "layer": "L4", "label": "자료 대기", "note": "…", "tags": ["…"] }] }
```

- 층 띠: 층마다 지금 그 층에 있는 행 수.
- 진행 중 표: 행마다 지나온 층(✓) · 지금 층 · 다음 층(점선)과 막힌 것.
  1. 작업 항목 상태(`<state_dir>/items/*.json`, state/v1): `stage` 로 층을 정한다. analyze · implement · ship · verify → L3a, workspace · checks · align → L3, intake · approval · security · merge → L4. `spec_ref` 가 있으면 L1 · L2 를 지났다.
  2. 작업 항목 상태가 없는 열린 Task → L4 대기열. inline 은 `<state_dir>/runs/<run>/tasks/*.json`(최근 Run 5개), orca 는 목표의 첫 낱말이 `aw:<project.name>` 인 Run 의 `task-list` 다. 손으로 만든 Run 은 층 보기에 넣지 않는다.
  3. 명세 색인(`<specs_dir>/_index.md`)의 승인된 명세: 분해 잠금 파일(`<state_dir>/locks/decompose-<SPEC>.lock`)이 있고 명세 `items` 가 비어 있으면 L2(분해 중이거나 멈춤), 작업 항목이 모두 끝났는데 `code_sync` 가 `synced` 가 아니면 L5(drift 대기), 러너가 없으면 L4(착수 전). 잠금 파일은 분해가 끝나도 지우지 않으므로(`scripts/awf/fsutil.py`) 파일만으로 분해 중이라고 보지 않는다. `items` 는 한 줄 꼴과 블록 꼴(`  - W-0012`)을 모두 읽는다.
  4. `manual`: 데이터로 알 수 없는 일을 손으로 적는다(최대 20개).
- 끝난 작업 항목 표: `status` 가 done · closed 인 작업 항목. 경로(state/v1 `route`)로 거를 수 있다. 거친 층은 L3 · L3a · L4 에 `spec_ref` 가 있으면 L1 · L2, 명세 `code_sync` 가 `synced` 면 L5 를 더한다.
- `repo` 를 정하면 `change_ref` 가 PR 번호인 작업 항목의 PR 상태를 `gh pr view` 로 읽는다(최근 40개). MERGED · CLOSED 는 워커가 기억해 다시 부르지 않는다.
- 갱신은 `refreshSeconds`(층 보기 기본 30초)마다 한다. 에이전트 이벤트로는 다시 읽지 않는다. 워커는 20초 안의 같은 요청에 앞 결과를 준다.

## 대상 프로젝트

보드가 볼 프로젝트는 아래 값으로 정한다. 뒤쪽이 앞쪽을 이긴다.

1. 기본값: profile/v1 기본값과 같다. `state_dir` = `~/.local/state/agent-workflow/{project}`, `specs_dir` = `~/notes/{project}/specs`
2. 플러그인 설정의 `profile` 이 가리키는 profile.toml(옆의 `profile.local.toml` 의 `paths` · `orchestrator` 표도 겹친다)
3. 플러그인 설정의 직접 값(`project` · `stateDir` · `specsDir` · `repo` · `orchestrator`)
4. 보드 파일의 `profile`
5. 보드 파일의 직접 값

보드 파일이 `profile` 이나 `project` 를 정하면 2 · 3 을 버린다. 다른 프로젝트를 보는 보드에 설정 프로젝트의 `state_dir` · `repo` 가 섞이지 않게 하기 위해서다. 이때 플러그인 설정의 `run` 도 쓰지 않고 자동으로 고른다.

profile 에서 읽는 키: `project.name`(없으면 `<프로젝트 루트>/.agent-workflow/profile.toml` 의 프로젝트 폴더 이름), `paths.state_dir` · `paths.knowledge_dir` · `paths.specs_dir`, `tracker.repo`(`tracker.kind` 가 `github` 일 때), `orchestrator.kind`. 경로의 `{project}` · `{tool}` · `{knowledge_dir}` · `~` 를 펼친다. 보드는 TOML 전체를 해석하지 않고 표 아래의 `키 = "문자열"` 줄만 읽는다.

프로젝트마다 보드 파일을 하나씩 두면 탭마다 다른 프로젝트를 볼 수 있다. 상태 표시줄은 플러그인 설정의 대상만 본다.

`orchestrator`:

| 값 | Task · 게이트를 읽는 곳 |
| --- | --- |
| `inline` | `<state_dir>/runs` 만 |
| `orca` | 목표의 첫 낱말이 `aw:<project.name>` 인 orca Run 만 |
| `auto`(기본) | `<state_dir>/runs`, 그리고 프로젝트 이름이 있으면 orca Run 도 |

## 프로젝트 보드 열기

1. Settings → Plugins → Agent Workflow Board에서 `profile`을 대상 프로젝트의 profile.toml 경로로 지정한다.
2. 명령 팔레트에서 Agent Workflow Board: 보드 열기를 실행하거나 상태 표시줄의 보드 항목을 누른다. 활성화된 보드가 여러 개이면 Settings의 Plugins에서 하나를 활성화한 상태로 둔다.
3. 층 보기를 열려면 `"view": "layers"`를 적은 `.awboard` 파일을 만들어 Orca에서 연다.

파일이 워크스페이스 밖에 있으면 orca 가 그 폴더를 폴더 워크스페이스로 사이드바에 추가한다. 보드는 보드 파일을 고치지 않는다.

## 보드 파일

| 키 | 기본값 | 뜻 |
| --- | --- | --- |
| `view` | `run` | `run` · `layers` |
| `run` | `auto` | Run 보기의 Run. 같은 프로젝트의 Run ID 또는 자동 선택 |
| `refreshSeconds` | `run` 10 · `layers` 30 | 5~600 |
| `profile` · `project` · `stateDir` · `specsDir` · `repo` · `orchestrator` | 없음 | 대상 프로젝트. 위 절 |
| `manual` | `[]` | 층 보기에 손으로 적는 행 |

## 설정 (Settings → Plugins → Agent Workflow Board)

| 키 | 기본값 | 뜻 |
| --- | --- | --- |
| `profile` | 비움 | 대상 프로젝트의 profile.toml |
| `project` · `stateDir` · `specsDir` · `repo` · `orchestrator` | 비움 · `auto` | profile 대신 직접 정하는 값 |
| `run` | `auto` | 상태 표시줄과 보드 파일이 run 을 정하지 않은 보드가 볼 Run |
| `orcaPath` | `/Applications/Orca.app/Contents/Resources/bin/orca` | orca CLI 경로 |
| `ghPath` | `gh` | gh CLI 경로. `PATH` 에 `/opt/homebrew/bin` · `/usr/local/bin` 을 더해 찾는다 |
| `boardFile` | `~/.config/agent-workflow/board/runs.awboard` | 보드 열기 명령이 여는 파일 |
| `tailLines` | 0 | 워커 카드의 터미널 줄 수(0~40). 0이면 출력을 읽지 않는다 |
| `statusBarSeconds` | 30 | 상태 표시줄 갱신 간격. 0 이면 숨긴다 |

## 데이터 출처

orca 플러그인 API 에는 Run · Task · 게이트 조회가 없다. 그래서 워커(`src/worker.ts`)가 orca CLI 를 직접 부른다. `src/cli.ts` 의 허용 목록 밖 명령은 프로세스를 띄우기 전에 거부한다. 허용 목록에 상태를 바꾸는 오케스트레이션 명령은 없다.

| 화면 | 명령 |
| --- | --- |
| Run 목록 · 선택 | `orchestration run-list`, `run-show --full` |
| 워커 카드 | `task-list --full` 의 dispatched Task, `worker-list`, `worker-show`, `terminal read --limit N` |
| 게이트 | `gate-list --status pending --full` |
| 감독 카드 | 영수증의 `new_session` → `agent show`. 영수증이 없으면 `agent list` |
| 터미널 열기 | `terminal switch` |
| 감독 세션으로 이동 | `worktree activate --worktree id:<worktreeId>` |
| 보드 열기 | `plugin list`에서 설치 식별자를 찾고 `plugin open --editor`로 파일 열기 |
| 층 보기 PR 상태 | `gh pr view <번호> -R <repo> --json number,state,mergedAt` |

- CLI 프로세스 하나가 Electron(약 75MB)이라 orca · gh 를 합쳐 동시에 4개까지만 띄운다.
- 같은 Run 의 스냅샷 요청이 3초 안에 겹치면 한 번만 만든다.
- `task-list` 를 읽지 못하면 Run 보기는 이전 화면을 그대로 두고 오류를 위에 보인다.

## 제한

- 워커 카드의 터미널은 텍스트 스냅샷이다. 카드 안에서 입력할 수 없다.
- orca 는 오케스트레이션 이벤트를 플러그인에 주지 않는다. 보드는 주기 갱신과 `agent.status.changed` 로 다시 읽는다.
- 러너 워커 안의 단계 역할(서브에이전트) 진행은 orca 가 모른다. 카드에는 터미널 마지막 줄로만 보인다. 층 보기는 state/v1 `stage` 로 보인다.
- CLI JSON 모양은 orca 판이 바뀌면 달라질 수 있다. 확인한 판: orca 1.4.288.
- 개인 덮어쓰기는 profile.toml 옆의 `profile.local.toml` 만 읽는다. profile/v1 이 함께 찾는 메인 체크아웃의 개인 파일과 `AW_PROFILE_LOCAL` 은 읽지 않는다. 그 값이 필요하면 보드 파일이나 설정에 직접 적는다.
- 확장자는 `.awboard` 다. 다른 플러그인과 확장자가 겹치지 않게 골랐다.

## 소스 배포

이 저장소에서는 `.orca-plugin/` 폴더가 설치 단위다. Orca 디렉터리에 자동 등록하려면 [등록 안내](https://api.onorca.dev/plugins/add)에 따라 배포용 저장소 루트에 매니페스트와 플러그인 파일을 준비한다. 자체 카탈로그를 쓰면 카탈로그의 [`source.path` 설정](https://github.com/stablyai/orca/blob/main/docs/reference/plugin-catalog.md)으로 하위 폴더를 지정할 수 있다.

## 개발

저장소 루트에서 `.orca-plugin/`으로 이동해 검사한다.

```sh
orca plugin types . --json
npx --package typescript@5.9.3 tsc -p .
orca plugin test . --json
orca plugin validate . --json
orca plugin check . --json
```

개발 중에는 `orca plugin dev load .`로 소스 폴더를 불러온다. 개발을 마치면 `orca plugin dev unload .`로 내린다. [라이선스](LICENSE)

| 파일 | 하는 일 |
| --- | --- |
| `src/target.ts` | profile · 설정 · 보드 파일로 대상 프로젝트를 정한다 |
| `src/model.ts` | Run 보기 스냅샷. Task 제목 · 게이트 질문 직렬화 읽기 |
| `src/layers.ts` | 층 보기 스냅샷 |
| `src/cli.ts` | orca · gh 허용 목록과 동시 실행 제한 |
| `src/worker.ts` | 요청 처리 · 캐시 · 상태 표시줄 |
| `editor/board.ts` · `editor/layers.ts` | 커스텀 에디터 화면 |
