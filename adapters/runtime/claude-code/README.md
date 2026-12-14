# claude-code 런타임 어댑터 — 설계

- 상태: 일부 구현(아래 구현 상태 표). 실행 경로 하나에 들어간다([ADR 0001](../../../docs/adr/0001-scope-one-executable-path.md))
- 계약: [runtime/v1](../../../contracts/runtime/v1/README.md)
- 근거: 런타임 조사(조사 기록 원본은 저장소에 담지 않는다). 대상 판 Claude Code 2.1.340. 판이 바뀌면 그 기능표부터 다시 확인한다
- 구현 위치: `adapter.py`(이 폴더, 연산 함수), 테스트 `tests/test_claude_code_adapter.py`(이 폴더, `tests/test_runtime_claude_code.py` 가 불러 돌린다). core 는 `scripts/awf/adapters.py` 의 `load_runtime("claude-code")` 로 불러 쓴다. 폴더 이름에 하이픈이 있어 파일 경로로 불러온다

## 구현 상태

| 연산 | 꼴 | 구현 | 진입점 |
| --- | --- | --- | --- |
| `install_guard` | `cli` | 구현 | `aw agents gen` · `gen_agents()` |
| `context_usage` | `cli` | 구현 | `aw context-usage` · `context_usage()` |
| 가드 훅 | `cli` | 구현 | `aw hook guard` · `hook_guard()` |
| 인계 훅 | `cli` | 구현 | `aw hook context` · `hook_context()`. 아래 인계 훅 절 |
| 상태 줄 도우미 · `usage_limits` | `cli` | 구현(함수) | `aw hook statusline` · `statusline()` · `usage_limits()` |
| `model_for` | `cli` | 구현(함수) | `model_for()` |
| `headless_run` · `spawn_role` · `resume_role` | `cli` | 구현 | `headless_run()` · `spawn_role()` · `resume_role()` |
| `launch_session` | `cli` | 구현(함수) | 명령 줄: `build_launch_cmd()` · `manual_command()`, 실행: `launch_session()` |
| `spawn_role` · `resume_role`(tool 꼴) | `tool` | 도구 인자만 | `spawn_role_args()` · `resume_role_args()`. 아래 `spawn_role` 절 |
| `session_state` | `cli` | 일부(함수) | `session_id()` · `session_state()`. 이 세션만 `working`, 그 밖은 `unknown` |
| `close_session` · `tool_available` | | 미구현 | 백그라운드 세션 목록의 출력 꼴을 아직 확인하지 않았다 · 논리 이름 → 도구 이름 대응 키가 profile 에 없다 |

- 프로세스를 띄우는 연산은 명령 줄을 만드는 순수 함수와 실행 함수를 나눈다. 테스트는 순수 함수와 가짜 실행기만 쓰고 실제 런타임을 띄우지 않는다.
- `aw runtime <연산>` CLI 묶음(runtime/v1 `cli` 꼴)은 아직 없다. 러너 · 감독은 위 CLI 세 개와 스킬 지시로 이 어댑터를 쓴다.

## 파일 배치

| 파일 | 위치 | 쓰는 쪽 | 내용 |
| --- | --- | --- | --- |
| 역할 정의 | `<프로젝트>/.claude/agents/aw-<role>.md`(`scope=user` 면 `~/.claude/agents/`) | `install_guard`(`aw agents gen`) | `roles/<role>.md` 를 Claude Code 서브에이전트 꼴로 바꾼 것 |
| 스킬 링크 | `<프로젝트>/.claude/skills` → `../.agents/skills` | `scripts/link-skills.py` | Claude Code 는 `.claude/skills` 만 읽는다(기능표 · 실측 c) |
| 창 크기 캐시 | `<state_dir>/runtime/claude-code/windows.json` | 상태 줄 도우미(`aw hook statusline`) | `{"<모델 ID>": {"window": <토큰>, "at": <시각>}}` |
| 관측 기록 | `<state_dir>/runtime/claude-code/windows-seen.json` | `context_usage` | 작은 창의 95% 이상을 쓴 것을 본 모델 목록. 큰 창을 가진 증거다 |
| 인계 훅 상태 | `<state_dir>/runtime/claude-code/hook-context/<세션 ID>-<에이전트 ID 또는 main>.json` | 인계 훅(`aw hook context`) | 호출 수 · 다음 측정 호출 · 범위(`supervise` · `runner` · `role`) · 알림 수 · 마지막 측정. profile 이 없으면 시스템 임시 폴더의 `aw-hook-context/` 에 쓴다 |
| 사용 한도 캐시 | `<state_dir>/runtime/claude-code/quota.json` | 상태 줄 도우미 | 상태 줄 입력의 사용 한도 값과 기록 시각 |
| headless 결과 | `<work_dir>/runtime/<name>.json`(원문) · `<name>.out.md`(마지막 메시지) | `headless_run` | |
| 영수증 | 호출자가 준 `receipt` 경로 | `launch_session` | runtime/v1 영수증 |

- 모든 쓰기는 `scripts/awf/fsutil.py` 의 원자적 쓰기를 쓴다([inline 설계](../../orchestrator/inline/README.md#원자적-쓰기--잠금--id-할당)).
- `windows.json` · `windows-seen.json` · `quota.json` 처럼 여러 세션이 고치는 파일은 `file_lock` 안에서 읽고 고친다. 잠금을 10초 안에 못 잡으면 그 갱신만 건너뛴다(캐시는 참고값이다).
- 캐시는 profile 파일이 있을 때만 쓴다(`state_dir` 를 알아야 한다). profile 이 없으면 창 크기는 `assumed` 로만 정한다.
- 이 세션 ID 는 환경 변수 `CLAUDE_CODE_SESSION_ID` 에서 읽는다. 훅 안에서는 훅 입력 JSON 의 `session_id` 를 쓴다. 서브에이전트의 `session_id` 는 부모 세션 ID 다.

## 연산별 설계

### `headless_run` (`cli`)

```text
cd <workspace> && claude -p --output-format json [--model <모델>] [--effort <effort>] \
  [--max-turns <n>] [--resume <세션 ID>] [-n <name>] [--json-schema <스키마>] < <프롬프트 파일>
```

- 결과 JSON 의 `session_id` → `SESSION`, `result` → `<name>.out.md`(`OUTPUT`), 프로세스 종료 코드 → `EXIT`. 사용량의 입력 토큰(캐시 읽기 · 캐시 만들기 포함)을 `TOKENS` 로 낸다.
- 이어 가기는 `--resume <세션 ID>` 로만 한다. `-c/--continue` 는 `-p` 로 만든 세션을 건너뛴다(기능표 · 문서).
- `--bare` 를 쓰지 않는다. `--bare` 는 훅을 건너뛰어 쓰기 가드가 꺼진다. 반대로 `--bare` 없이 돌리면 그 폴더의 훅 · MCP 를 신뢰 확인 없이 적재하므로, 믿을 수 있는 작업 공간에서만 돌린다.
- 권한 확인 창에 답할 사람이 없다. 역할에 필요한 도구는 프로젝트 설정 허용 목록에 미리 둔다. 허용 목록 밖 호출은 거부로 끝나므로 역할 보고의 `blocked` 로 드러난다.
- `--max-turns` 는 `--help` 에 없지만 문서에 있고 실행된다(실측 a).
- `--json-schema` 에는 `schema` 파일의 내용(JSON 문자열)을 넘긴다(도움말: `--json-schema <schema>`).
- 원문은 `<out_dir>/<name>.json`, 마지막 메시지는 `<name>.out.md` 에 쓴다. 호출자가 `out_dir` 로 `<work_dir>/runtime` 을 준다.

### `spawn_role` (`tool`)

러너와 단계 역할이 모두 Claude Code면 러너가 Agent 도구를 부른다. 역할은 러너 세션 안의 서브에이전트로 뜬다. `spawn_role_args()` 는 같은 인자를 만들어 스킬 문서 · 테스트의 기준으로 쓴다. 역할 정의(`aw-<role>.md`)가 없으면 `RoleNotInstalled`(runtime/v1 `2 no-role`)를 낸다.

| Agent 도구 인자 | 값 |
| --- | --- |
| `subagent_type` | `aw-<role>`(`install_guard` 가 만든 정의 이름) |
| `name` | runtime/v1 이름 규칙의 인스턴스 이름(`implement-w-0012-2`) |
| `model` | `model_for` 가 Agent 도구가 받는 별칭(`opus` · `sonnet` · `haiku` · `fable`)을 돌려줄 때만 준다. 전체 모델 ID 나 `[1m]` 별칭이면 주지 않는다. 정의의 `model` 이 쓰인다 |
| `description` | 인스턴스 이름(Agent 도구의 필수 인자) |
| `prompt` | role-input/v1 줄 + 역할 지시. 경로는 모두 절대 경로 |

- 서브에이전트의 마지막 메시지가 도구 결과로 돌아온다. 러너는 그 안의 stage-report/v1 블록을 읽는다.
- 서브에이전트에는 사람 질문 도구(AskUserQuestion)가 없다. 질문은 보고의 `DECISIONS` 로 올라온다.
- 서브에이전트는 자동 메모리를 받지 않는다. 역할이 읽을 지식 파일은 역할 지시에 경로로 준다.
- 서브에이전트의 현재 폴더는 명령마다 메인 체크아웃으로 돌아간다. 역할 지시에 "셸 명령은 `cd <작업 공간> && …` 로 시작한다"를 넣는다.
- 중첩은 기본 3단계까지다(`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`). 감독 세션 → 역할 → 하위 역할(리뷰)이 한도 안에 든다. 역할이 하위 역할을 띄우려면 역할 정의의 능력에 `spawn` 이 있어야 한다(생성한 정의의 `tools` 에 Agent 가 들어간다).

### 다른 런타임의 러너가 역할을 부를 때

`runtime.layers.role = "claude-code"`이면 다른 런타임의 러너가 `aw runtime spawn_role`로 별도 세션을 띄운다. 설치한 역할 정의를 확인하고 [이름으로 역할을 고른다](https://code.claude.com/docs/en/sub-agents)(`--agent aw-<role>`). 연결된 워크트리의 메인 체크아웃에 역할 정의가 있으면 그 경로를 `--add-dir`로 넘긴다. 역할 입력은 표준 입력으로 보낸다. 인스턴스에 작업 공간과 모델, effort, 세션 ID를 기록한다. `headless_run`과 `launch_session`으로 띄운 새 세션에는 부모 세션 변수(`CLAUDE_CODE_SESSION_ID` · `CODEX_THREAD_ID` · `AW_SESSION`)를 넘기지 않는다. 새 세션의 `aw context-usage --target self`가 부모 세션을 재지 않게 하기 위해서다.

### `resume_role` (`tool` 또는 `cli`)

| 경우 | 방법 | `RESUMED` |
| --- | --- | --- |
| 이 세션이 띄운 인스턴스 | SendMessage 도구, `to` = 인스턴스 이름. 전체 기록을 가진 채 이어 간다 | `yes` |
| headless 로 띄운 역할(`SESSION` 을 안다) | `claude -p --resume <세션 ID>` 에 메시지를 프롬프트로 준다 | `yes` |
| 다른 세션이 띄운 인스턴스(인계 뒤) | 할 수 없다. 새 세션은 다른 세션의 서브에이전트에 SendMessage 를 보낼 수 없다 | `no` |

- 서브에이전트 기록 위치: `~/.claude/projects/<프로젝트 키>/<세션 ID>/subagents/agent-<agentId>.jsonl`.

### `launch_session` (`cli`)

Claude Code 만으로는 새 대화 화면(탭 · 창)을 열 수 없다. 백그라운드 세션으로 띄우고 사람이 붙는다.

```text
cd <workspace> && claude --bg -n <name>-<op_key 앞 6자> [--model <모델>] [--effort <effort>] "<프롬프트>"
```

| `surface` 입력 | 동작 | 출력 |
| --- | --- | --- |
| `background` | 위 명령. 띄운 뒤 `claude agents --json` 에서 이름이 같은 세션의 짧은 ID(`id`)가 새 세션이다 | `LAUNCHED=yes` · `SURFACE=background` · `NEW_SESSION=<ID>` · `WARN=attach: claude attach <ID>` |
| `interactive`(기본) | 대화 화면을 열 수 없으므로 `background` 로 띄운다 | 위와 같고 `WARN` 에 `interactive-unsupported` 를 더한다 |
| `manual` | 띄우지 않는다 | `LAUNCHED=no` · `SURFACE=manual` · `MANUAL=cd <workspace> && claude -n <name> "$(cat <프롬프트 파일>)"` |

- 멱등: `--bg` 에는 멱등 키가 없다. 그래서 띄우기 전에 영수증에 `op_key` 와 `launching` 표시를 쓴다. 같은 `op_key` 로 다시 부르면 먼저 영수증을 본다. `new_session` 이 있으면 `LAUNCHED=already` 다. `launching` 만 있으면(응답을 잃었다) 다시 띄우지 않는다. `claude agents --json` 에서 이름 `<name>-<op_key 앞 6자>` 을 찾아(`recover_launch()`) 있으면 영수증을 마저 쓰고 `LAUNCHED=already` 를, 없으면 `LAUNCHED=no` · `ERROR=unconfirmed-launch` 를 낸다. `aw runtime launch_session` 은 이 세션의 영수증이면 `op_key` 와 상관없이 같은 방법으로 찾는다.
- 새 세션 ID 는 `--bg` 출력이 아니라 목록에서 읽는다(`find_session_id()`). `--bg` 출력의 마지막 낱말이 ID 가 아닌 경우를 실측했다(`session` 이 ID 로 기록됨). 목록은 `[{"id": "<16진 8자>", "name": …, "startedAt": <ms>, "sessionId": …, "kind": …, "state": …}]` 꼴이다(실측). 이름이 같은 세션이 여럿이면 `startedAt` 이 가장 늦은 것을 고른다. 띄운 직후 목록에 없을 수 있어 1초 간격으로 5번까지 본다. 끝내 없으면 출력 마지막 낱말이 16진 8자일 때만 그 값을 쓰고, 아니면 `LAUNCHED=no` · `ERROR=unconfirmed-launch`(영수증의 `launching` 은 남긴다)다.
- `dry_run` 이면 띄우지 않고 `LAUNCHED=dry-run` 과 명령(`CMD`, 프롬프트 자리는 줄임)을 낸다.
- 백그라운드 세션은 `claude attach <ID>` 로 열고, `claude logs <ID>` 로 최근 출력을 보고, `claude stop <ID>` 로 멈춘다(실측 a).
- `-w/--worktree` 는 쓰지 않는다. 작업 공간은 profile 명령(`commands.*`)이 만든다.

### `model_for` (`cli`)

- 값: profile `models.<tier>.claude-code`. 비어 있으면 `MODEL` 을 비운다(호출자 모델을 따른다).
- 별칭(`default` · `best` · `fable` · `sonnet` · `opus` · `haiku`, `[1m]` 접미 포함)과 전체 모델 ID 를 모두 받는다. 단 Agent 도구의 `model` 인자는 별칭만 받는다. 전체 ID 는 역할 정의의 `model` 과 CLI `--model` 에만 쓴다.
- `EFFORT` 는 `--effort`(CLI)와 역할 정의의 `effort` 로 넘긴다. 역할 정의의 `effort` 는 등급이 아니라 역할로 정한다(`effort_for`, 아래 `install_guard`).
- 별칭이 가리키는 모델은 런타임 판에 따라 바뀐다. 실제 모델은 대화 기록의 응답 모델 이름으로 확인한다.

### `context_usage` (`cli`)

| `target` | 읽는 대화 기록 |
| --- | --- |
| `self` | `~/.claude/projects/*/<CLAUDE_CODE_SESSION_ID>.jsonl` |
| `instance:<이름>` | `~/.claude/projects/*/<CLAUDE_CODE_SESSION_ID>/subagents/agent-*.meta.json` 중 `name` 이 같은 것의 가장 최근 `agent-*.jsonl` |
| `session:<ID>` | `~/.claude/projects/*/<ID>.jsonl` |
| `--transcript F` | 그 파일. 경로에 `subagents` 폴더가 있으면 역할 인스턴스로 본다 |

- 프로젝트 키(세션 시작 폴더 경로를 바꾼 폴더 이름)를 계산하지 않고 세션 ID 로 `projects/*/` 를 찾는다. 세션 ID 는 겹치지 않는다. `~/.claude` 대신 환경 변수 `CLAUDE_CONFIG_DIR` 이 있으면 그 폴더를 쓴다.
- 서브에이전트 메타 파일의 `name` 은 이름을 주고 띄운 인스턴스에만 있다(실측).
- 본 대화 기록의 곁가지 줄(`isSidechain: true`)과 `<synthetic>` 모델 줄은 세지 않는다. 본 대화 줄이 하나도 없으면(서브에이전트 기록) 곁가지 줄을 쓴다.
- 기록을 끝까지 읽어 마지막 assistant 메시지의 `usage` 에서 `input_tokens + cache_read_input_tokens + cache_creation_input_tokens` 를 `CONTEXT_TOKENS` 로, 응답 모델 이름을 `MODEL` 로 낸다.
- 창 크기 고르기:
  0. `--window N` 을 받으면 그 값 · `known`(호출자가 상태 줄 값을 안다).
  1. `windows.json` 에 그 모델이 있고 쓴 토큰보다 크면 `known`. 모델 이름 접미 변형이 여럿이면 쓴 토큰보다 큰 창 중 가장 작은 것을 쓴다.
  2. 그 모델이 `windows-seen.json` 에 있으면 큰 창(1,000,000) · `observed`.
  3. 둘 다 없으면 큰 창 · `assumed`. 이번에 쓴 토큰이 작은 창(200,000)의 95% 이상이면 그 모델을 `windows-seen.json` 에 적는다.
- 상태 줄 도우미는 대화형 세션에서만 돈다. 백그라운드 · headless 세션만 쓴 모델은 `windows.json` 에 없다. 작은 창 모델은 자동 압축이 인계보다 먼저 올 수 있으므로, 그 모델로 대화형 세션을 한 번 열어 창 크기를 기록하게 한다.
- `assumed` 일 때 `HANDOFF_AT` 은 입력 `unknown_window_tokens` 다. 입력이 없으면 가정한 큰 창 × `threshold_pct` 를 쓴다.
- 측정하지 못하면 `CONTEXT_PCT=unknown` · `HANDOFF=unknown` · `REASON` 과 종료 코드 `0` 을 낸다. `REASON`: `no-session-id` · `bad-session-id` · `transcript-not-found` · `transcript-unreadable` · `no-usage`(사용량 줄이 없거나 기록이 깨졌다) · `profile-invalid`.
- 역할 인스턴스(`instance:` 또는 `subagents` 경로)는 `HANDOFF_AT` 을 `subagent_tokens`(기본 `limits.subagent_handoff_tokens`)와 비교해 작은 값으로 둔다.

### `session_state` (`cli`)

| 대상 | 방법 | `STATE` |
| --- | --- | --- |
| 인자 없음(이 세션) | `CLAUDE_CODE_SESSION_ID` | `working` |
| 이 어댑터가 `--bg` 로 띄운 세션 | `claude agents` 목록의 상태 | 목록 꼴은 구현 때 확인한다. 읽지 못하면 `unknown` |
| 그 밖 | 없음 | `unknown` |

### `close_session` (`cli`)

- runtime/v1 넘겨받음 확인 조건을 먼저 본다. 맞지 않으면 `CLOSED=skipped`.
- `--bg` 세션: `claude stop <ID>`. 대화는 남는다(`claude attach` 로 다시 연다).
- 대화형 세션: 스크립트로 닫을 수 없다. `CLOSED=manual` 과 "그 창에서 대화를 끝내라" 는 `REASON` 을 낸다.

### `tool_available` (`tool`)

- 세션이 자기 도구 목록을 본다. 지연 적재 도구는 ToolSearch 의 `select:<도구 이름>` 으로 불러 본다. 불러지면 `yes`.
- MCP 서버가 끊겼으면 `no` · `HINT=/mcp 로 다시 연결`. 이 세션에서 MCP 설정을 처음 만들었으면 세션을 다시 시작해야 한다.
- 논리 이름 → 실제 도구 이름(예: `browser` → 브라우저 자동화 MCP 서버의 도구)은 프로젝트가 정한다. profile 에 아직 이 대응을 둘 키가 없다.

### `install_guard` (`cli`)

`aw agents gen --runtime claude-code --target <프로젝트>` 가 `roles/<role>.md`(런타임 중립)마다 `.claude/agents/aw-<role>.md` 를 만든다.

```markdown
---
# aw:generated 생성됨 — 직접 고치지 말 것, 원본 roles/implement.md
name: aw-implement
description: "<roles 의 description>"
tools: Read, Grep, Glob, Edit, Write, NotebookEdit, Bash, Skill, ToolSearch
model: "<models.<tier>.claude-code, 없으면 이 줄을 쓰지 않는다>"
effort: "<efforts.<role>.claude-code, 없으면 이 줄을 쓰지 않는다>"
skills:
  - "stage-implement"
hooks:
  PreToolUse:
    - matcher: "Bash|Write|Edit|NotebookEdit"
      hooks:
        - type: command
          command: "python3 <저장소>/scripts/aw.py --profile <profile 경로> hook guard --runtime claude-code --role implement"
  PostToolUse:
    - hooks:
        - type: command
          command: "python3 <저장소>/scripts/aw.py --profile <profile 경로> hook context --runtime claude-code --role implement"
---
<roles/implement.md 본문>
```

- 필드는 sub-agents 문서의 frontmatter 표에 있는 것만 쓴다. 모르는 필드는 런타임이 오류 없이 무시하므로 철자가 틀려도 드러나지 않는다.
- 생성 표지: frontmatter 둘째 줄의 YAML 주석 `# aw:generated …`. 다시 생성하면 표지가 있는 파일만 덮는다. 표지가 없는 같은 이름 파일은 손으로 쓴 정의로 보고 건너뛰어 `SKIPPED` 에 적는다.
- `model`: profile `models.<tier>.claude-code`. 없으면 줄을 쓰지 않는다(런타임의 서브에이전트 모델 순서를 따른다). 별칭과 전체 모델 ID 를 모두 쓸 수 있다.
- `effort`: profile `efforts.<role>.claude-code`. 없으면 줄을 쓰지 않는다(역할을 띄운 세션의 노력 수준을 따른다). `low` · `medium` · `high` · `xhigh` · `max` 밖의 값이면 줄을 쓰지 않고 `WARN=<role>:effort-form:<값>` 을 낸다.
- `skills`: 역할의 `skill` 하나. 문서상 이 필드는 스킬 전체 내용을 시작 때 컨텍스트에 넣는다. `<대상>/.claude/skills/<skill>/SKILL.md` 가 있으면 이름 그대로 쓴다. 없고 이 워크플로가 그 프로젝트에 플러그인으로 켜져 있으면 `agent-workflow:<skill>` 로 쓴다(플러그인 스킬 이름, 아래 [스킬 폴더와 플러그인](#스킬-폴더와-플러그인)). 둘 다 아니면 이름 그대로 쓰고 `WARN=<role>:skill-not-linked:<skill>` 을 낸다(`scripts/link-skills.py <대상>` 으로 연결한다).
- `tools`: 능력 어휘를 도구 이름으로 바꾼다. `read` → Read · Grep · Glob, `edit` → Edit · Write · NotebookEdit, `shell` · `tracker` → Bash, `web` → WebFetch · WebSearch, `spawn` → Agent(하위 역할 · 리뷰어를 서브에이전트로 띄운다. `spawn` 이 없는 역할은 Agent 를 쓰지 못한다). 모든 역할에 Skill · ToolSearch 를 더한다. 모르는 능력은 `WARN=<role>:unknown-capability:<능력>` 으로 알리고 건너뛴다. AskUserQuestion 은 넣지 않는다(문서: 서브에이전트에서는 목록에 있어도 쓸 수 없다).
- `browser`: profile `verify.kind` 가 `browser` 일 때만 쓴다. 브라우저 도구 이름은 프로젝트가 정하므로(아래 `tool_available`) 허용 목록 `tools` 를 쓰지 않고, 능력에 없는 도구를 `disallowedTools` 로 뺀다.
- MultiEdit 은 현재 sub-agents 문서의 도구 목록에 없어 `tools` · matcher 에 넣지 않는다. 훅이 MultiEdit 입력을 받으면 파일 쓰기로 판정한다.
- 가드 명령의 `--profile` 은 생성할 때 찾은 profile 경로다(작업 공간이 저장소 밖 폴더라 현재 폴더에서 위로 찾지 못할 수 있다). `scope=user` 에서는 넣지 않는다. `--role` 은 역할의 `guard_role`(기본 `name`)이다.
- 역할 이름 전달: 정의의 훅 명령이 `--role` 로 넘긴다. 설정 파일에 건 훅처럼 `--role` 이 없으면 훅 입력의 `agent_type`(서브에이전트의 `name`, hooks 문서)에서 `aw-` 를 뗀 값을 쓴다. 둘 다 없으면 역할 밖 세션으로 보고 허용한다(guard-policy 규칙 5).
- 가드 명령은 훅 입력 JSON(stdin: `tool_name` · `tool_input` · `cwd` · `agent_type`)을 읽어 `awf.guard.check_bash`(Bash) · `awf.guard.check(role, "fs.write", path)`(Write · Edit · NotebookEdit 의 `file_path` · `notebook_path`)로 판정한다. 훅 입력의 `cwd` 는 가드의 `prof["_cwd"]` 로 넘긴다(상대 경로 기준).
- 허용이면 아무것도 출력하지 않고 종료 코드 0. `permissionDecision: "allow"` 를 내지 않는다(allow 는 권한 확인을 건너뛰어 프로젝트 권한 설정보다 넓어진다). 거부면 아래 JSON 한 줄을 출력하고 종료 코드 0:

  ```json
  {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[aw-guard] <이유 한 줄>"}}
  ```

- 닫힌 쪽으로 실패한다: 훅 입력 JSON 이 깨졌거나, profile 검사가 실패했거나, `awf.guard` 가 없거나, 판정 중 예외가 나면 거부한다. 어댑터를 불러오지 못하면 종료 코드 2 와 stderr 로 막는다(hooks 문서: 종료 2 는 PreToolUse 를 막고 stderr 를 이유로 보인다).
- 이전 설계의 훅 입력 `scratchpad_dir` 는 hooks 문서에 없어 쓰지 않는다. `tmp` 쓰기 루트는 가드가 시스템 임시 경로로 정한다.
- `.claude/agents` 폴더를 이번에 처음 만들었으면 `RESTART=yes`. 그 폴더를 처음 만든 세션에서는 새 정의가 보이지 않는다.
- 프로젝트 폴더의 정의에 든 훅은 그 폴더의 작업 공간 신뢰 확인을 받아야 돈다(sub-agents 문서).
- `PostToolUse` 훅은 인계 훅이다(아래 인계 훅 절). matcher 를 두지 않아 모든 도구 호출 뒤에 돈다.
- 출력: `ROLE_FILES=<만든 수>/<roles 의 역할 수>` · `GUARD=attached` · `CONTEXT_HOOK=attached` · `RESTART` · `AGENTS_DIR` · `SKIPPED` · `WARN`. 읽지 못한 역할 파일(필수 필드 없음 · 모르는 등급)이 있으면 종료 코드 5.

### `usage_limits` (`cli`)

- `quota.json` 을 읽어 `QUOTA_USED_PCT` · `QUOTA_WINDOW` 를 내고, 파일 갱신 뒤 지난 초를 `QUOTA_AGE_S` 로 낸다. 파일이 없으면 빈 값.
- 상태 줄 입력의 사용 한도는 `rate_limits.<창>.used_percentage` · `resets_at` 이다(statusline 문서, 창: `five_hour` · `seven_day` · `spend_limit`). 구독 사용자에게만, 첫 응답 뒤에만 온다. 여러 창 중 사용률이 가장 높은 것을 `QUOTA_WINDOW` 로 낸다.

## 스킬 폴더와 플러그인

[aw 찾기](../../../docs/cli.md#aw-찾기)와 [ADR 0021](../../../docs/adr/0021-plugin-manifests-and-aw-location.md) 의 Claude Code 쪽이다. 확인한 판은 2.1.332 이다.

| 항목 | 방법 | 근거 |
| --- | --- | --- |
| 플러그인 매니페스트 | 저장소 루트의 `.claude-plugin/plugin.json`(이름 · 버전) · `.claude-plugin/marketplace.json`(`source: "./"`) | 실측(`claude plugin validate .` 통과, 경고는 author · 아이콘 없음) |
| 설치 | `claude plugin marketplace add <저장소 경로 또는 Git>` → `claude plugin install agent-workflow@agent-workflow --scope project`. 범위는 `user` · `project` · `local` | 실측(격리 설정 폴더) |
| 캐시 | 로컬 폴더 마켓플레이스도 `<설정 폴더>/plugins/cache/agent-workflow/agent-workflow/<버전>/` 에 저장소 전체를 복사한다. `scripts/` 도 들어 있다. 그러나 스킬은 원본 폴더에서 읽는다(캐시 사본에 넣은 표지가 세션에 보이지 않았다). 제거해도 캐시 사본은 남는다 | 실측(실제 세션) |
| 스킬 이름 | `agent-workflow:<스킬>`. 프로젝트 링크 설치는 접두사가 없다 | 실측(`claude plugin validate` · `details` 의 스킬 목록) |
| 스킬 폴더 | 스킬을 부르면 본문 앞에 `Base directory for this skill: <경로>` 줄이 붙는다. 그 경로가 `<스킬 폴더>` 다. 로컬 폴더 마켓플레이스에서는 원본 체크아웃의 `skills/<스킬>` 이다. 모델은 이 경로로 `aw` 를 찾아 실행했다 | 실측(실제 세션). Git 마켓플레이스는 미확인 |
| 설치 기록 | `<설정 폴더>/plugins/installed_plugins.json`(설정 폴더는 `CLAUDE_CONFIG_DIR`, 없으면 `~/.claude`). `project` · `local` 범위는 `projectPath` 가 있다. 켜짐은 사용자 · 프로젝트 · 개인 `settings.json` 의 `enabledPlugins` | 실측. 읽는 코드는 `plugin.py` |
| 역할 정의의 플러그인 스킬 | `skills:` 에 `agent-workflow:<스킬>` 을 쓰면 서브에이전트가 시작할 때 그 스킬을 불러온다 | 실측(실제 세션, `aw-verify`) |
| 인계 훅의 스킬 이름 | `Skill` 도구 입력의 `skill` 과 슬래시 명령에서 마지막 `:` 뒤만 본다. 두 꼴 모두 `supervise` · `run-item` 으로 알아본다 | 구현 · 테스트 |

- 훅은 `aw agents gen` 을 돌린 `<agent-workflow>` 를 가리킨다. 로컬 폴더 마켓플레이스면 원본 체크아웃이라 업데이트해도 그대로다. 캐시를 가리키게 만든 경우(캐시의 `scripts/aw` 로 돌린 경우)에는 플러그인을 업데이트하면 판 폴더가 바뀌므로 `setup-project update` 로 다시 만든다.
- 플러그인은 역할 정의 · 훅을 싣지 않는다(ADR 0019 의 6번). 매니페스트 루트에 `agents/` · `hooks/` 폴더를 두지 않는다.

## 인계 훅

감독 · 러너 · 역할이 컨텍스트를 스스로 재라는 문서 규칙만으로는 재지 않는 일이 생긴다([ADR 0016](../../../docs/adr/0016-handoff-hook.md)). 그래서 `aw hook context` 가 도구 호출 뒤(`PostToolUse`)와 프롬프트 제출(`UserPromptSubmit`)에 돌며 `context_usage` 로 재고, 기준을 넘으면 인계 지시를 모델 문맥에 넣는다.

### 대상 고르기

| 훅 입력 · 인자 | 범위 | 재는 대화 기록 |
| --- | --- | --- |
| `agent_id` 가 있고 `--role` 이 있거나 `agent_type` 이 `aw-<역할>`(이 저장소 `roles/<역할>.md` 가 있는 역할만. 정의 훅은 `--role` 을 넘기므로 이 확인을 거치지 않는다) | `role` | `<transcript_path 에서 .jsonl 을 뗀 폴더>/subagents/agent-<agent_id>.jsonl`. 없으면 `projects/*/<세션 ID>/subagents/agent-<agent_id>.jsonl` 을 찾는다 |
| `agent_id` 가 있고 역할이 아님 | 대상 아님 | — |
| `agent_id` 가 없고 `--role` 이 있거나 `agent_type` 이 `aw-<역할>`(`claude --agent`) | `role` | `transcript_path` |
| `--scope supervise\|runner` | 그 범위 | `transcript_path` |
| 이 세션이 `supervise` · `run-item` 스킬을 불렀다: Skill 도구 호출(`tool_input.skill`, 플러그인 접두 `x:` 는 뗀다) 또는 슬래시 명령 프롬프트(`/supervise …`) | `supervise` · `runner`. 상태 파일에 기억해 그 세션이 끝날 때까지 유지한다 | `transcript_path` |
| 그 밖 | 대상 아님. 상태 파일 · 잠금 파일을 만들지 않고 아무것도 내지 않는다 | — |

- hooks 문서는 서브에이전트 안 `PostToolUse` 의 `transcript_path` 가 어느 기록인지 적지 않는다. SubagentStop 에서는 `transcript_path` 가 본 세션 기록이고 `agent_transcript_path` 가 `subagents/` 아래 서브에이전트 기록이다. 그래서 역할은 `transcript_path` 를 믿지 않고 `agent_id` 로 자기 기록을 찾는다. 서브에이전트 기록이면 기준은 `limits.subagent_handoff_tokens` 와 비교한 작은 값이다(`context_usage` 규칙).
- 본 세션에 걸린 훅은 서브에이전트의 도구 호출에도 돈다(입력에 `agent_id` · `agent_type` 이 온다). 역할 정의 훅과 설정 훅이 같은 호출에 함께 돌면 상태 파일에 둔 최근 `tool_use_id` 16개로 한 번만 센다(병렬 도구 호출이 엇갈려 돌아도 같다).
- 역할 정의 훅의 `--role` 은 가드 역할(`guard_role`)이 아니라 역할 이름(`name`)이다. 지시문을 역할마다 고르기 때문이다.

### 측정 간격 · 알림 억제

1. 대상 세션의 호출마다 상태 파일의 호출 수를 하나 올린다(잠금 2초, 못 잡으면 이번 호출은 건너뛴다).
2. 호출 수가 다음 측정 호출에 이르면 잰다. 첫 호출과 스킬을 부른 호출에서는 바로 잰다. 기준 아래면 다음 측정은 `limits.handoff_check_every`(기본 5) 호출 뒤다.
3. 기준을 넘으면 알림을 내고 다음 측정을 `limits.handoff_remind_every`(기본 10) 호출 뒤로 둔다. 그 사이 호출은 재지 않는다. 다시 잴 때도 넘었으면 다시 알리고, 알릴 때마다 간격을 두 배로 늘린다(10 → 20 → 40 …, 64배까지). 근거: 인계하지 않기로 한 세션(열린 질문 · 연쇄 인계 가드 · `CONTEXT_HANDOFF` 없는 역할)에 같은 지시가 쌓이면 컨텍스트를 더 빨리 채운다.
4. 잰 값이 기준 아래로 내려가면(압축 뒤 등) 알림 수를 0 으로 되돌린다.
5. 대화 기록은 끝 1 MiB 만 먼저 읽는다. 본 세션 기록은 끝부분에 본 대화 줄이 없을 때만 처음부터 읽는다. 서브에이전트 기록은 줄이 모두 곁가지 줄이므로 끝부분의 곁가지 줄을 그대로 쓴다.
6. 새 상태 파일을 만들 때 30일 넘게 바뀌지 않은 상태 파일과 그 잠금 파일을 같은 폴더에서 지운다. 잠금 파일은 짝인 상태 파일이 오래됐거나 없을 때만 지운다. 30일 넘게 쉬었다가 이어 간 감독 · 러너 세션은 기억한 범위를 잃으므로, 스킬을 다시 부를 때부터 다시 잰다.

### 출력

기준을 넘었을 때만 아래 JSON 한 줄을 내고, 언제나 종료 코드 0 이다. `hookEventName` 은 입력 이벤트 이름이다.

```json
{"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "[aw-handoff] 컨텍스트 45%(450000 토큰, 창 1000000 · assumed)가 인계 기준 400000 토큰을 넘었다. 새 작업을 시작하지 않는다. …"}}
```

- 지시문은 범위마다 인계 절차를 가리킨다: 감독 `supervise` references/handoff.md 감독 인계, 러너 `run-item` references/finish.md 러너 인계, 역할 `stage-<역할>` 공통 규칙의 인계, 리뷰어는 지적을 인계 파일에 적고 `HANDOFF` 두 줄.
- 지시문은 결정 질문 규칙을 함께 쓴다: 러너는 답을 기다리는 질문이 있으면 인계하지 않는다. 역할은 결정 질문이 있으면 인계하지 않고 `needs_decision` 으로 보고한다. 역할 입력에 `CONTEXT_HANDOFF` 가 없으면 인계하지 않고 계속한다. 연쇄 인계 가드는 각 인계 절차가 그대로 본다.
- 열린 쪽으로 실패한다: 훅 입력이 깨졌거나, profile 을 읽지 못했거나 검사가 실패했거나(TOML 문법 오류 포함, 기본값으로 잰다), 어댑터를 불러오지 못했거나, 기록을 못 찾았거나, 측정 중 예외가 나면 아무것도 내지 않고 종료 0 이다. 가드 훅(닫힌 쪽)과 반대다. 인계 알림이 없어도 일은 계속되기 때문이다.

### 거는 법

| 대상 | 방법 |
| --- | --- |
| 역할 서브에이전트(`aw-*`) | `aw agents gen` 이 역할 정의 frontmatter 에 `PostToolUse` 훅을 넣는다. 서브에이전트가 도는 동안만 걸린다 |
| 감독 · 러너 세션 | 대상 프로젝트 설정(`.claude/settings.json`)에 아래 두 훅을 건다. 세션이 `supervise` · `run-item` 스킬을 부른 뒤부터만 잰다 |

```json
{
  "hooks": {
    "PostToolUse": [{"hooks": [{"type": "command", "command": "python3 <저장소>/scripts/aw.py --profile <profile 경로> hook context --runtime claude-code"}]}],
    "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python3 <저장소>/scripts/aw.py --profile <profile 경로> hook context --runtime claude-code"}]}]
  }
}
```

- `UserPromptSubmit` 훅은 사람이 슬래시 명령(`/supervise`)으로 스킬을 부른 세션을 알아보려고 둔다. Skill 도구로 부르면 `PostToolUse` 만으로 알아본다.
- 감독 · 러너 전용 세션을 따로 띄우면 `--scope supervise` · `--scope runner` 를 붙인 훅을 그 세션 설정에만 걸 수 있다.
- 설정 훅은 그 폴더의 모든 세션에서 호출마다 파이썬 프로세스 하나를 띄운다(측정 시험 0.1초 안팎). 대상이 아닌 세션에서는 profile 을 읽고 상태 파일이 있는지만 본다. 상태 파일 · 잠금 파일을 만들지 않고 아무것도 내지 않는다.
- orca 러너는 기동 명세 머리 주석(`RUNNER_HEADER`)이 run-item 을 스킬 도구로 부르라고 한다. 러너가 스킬 파일을 읽기만 하고 스킬 도구를 부르지 않으면 훅이 러너 세션을 알아보지 못한다(열린 쪽 실패라 드러나지 않는다).
- 스킬 frontmatter 의 `hooks` 로 걸지 않는다. 스킬은 런타임 중립이고 런타임 전용 이름은 이 어댑터에만 둔다(AGENTS.md 규칙).

## 상태 줄 도우미

`aw hook statusline` 을 Claude Code 상태 줄 명령으로 등록한다(사용자 설정 `statusLine`: `{"type": "command", "command": "python3 <저장소>/scripts/aw.py hook statusline --runtime claude-code"}`). stdin JSON 에서 `model.id` · `context_window.context_window_size` · `rate_limits` 를 읽어 `windows.json` · `quota.json` 을 고치고(값이 바뀔 때만), `<모델 표시 이름> <total_input_tokens × 100 / context_window_size>%` 한 줄을 출력한다. 비율은 문서가 권하는 전체 창 기준 계산이다(`used_percentage` 는 2.1.336 부터 자동 압축 창 기준이다). 이미 다른 상태 줄 명령을 쓰는 사용자는 그 명령 안에서 이 도우미를 부르게 안내한다.

## 사람에게 묻기 (runtime/v1 밖)

감독은 게이트를 사람에게 보일 때 AskUserQuestion 도구를 쓴다. runtime/v1 에 이 연산이 없어 여기에 적는다.

- `header` 에 질문 ID(`D-1` · `R-2`) 또는 게이트 이름을 쓴다.
- 질문 하나에 선택지 4개까지. 권장안을 첫째로 두고 설명 끝에 권장 표시를 붙인다.
- 리뷰 지적 묶음만 여러 개 고르기(`multiSelect`)를 쓴다. 한 번에 4건까지다.
- 대화창이 질문 상자만 보여 줄 수 있다. 묻는 이유(`why_ask`)를 질문 글에 붙인다.

## 알려진 함정

1. **`--continue` 금지**: `-p` 세션을 건너뛰어 엉뚱한 대화를 잇는다. 세션 ID 로만 잇는다.
2. **Agent 도구 모델 인자는 별칭만**: 전체 모델 ID 를 주면 거부되거나 무시된다. 전체 ID 는 역할 정의에 쓴다.
3. **세션 사이 SendMessage 불가**: 인계로 세션이 바뀌면 옛 세션의 역할 인스턴스에 답할 수 없다. 새 인스턴스(`-h<m>`)를 인계 파일과 함께 띄운다.
4. **현재 폴더 되돌림**: 서브에이전트의 셸 명령은 명령마다 메인 체크아웃에서 시작한다. 작업 공간 밖 파일을 고치는 사고를 막으려고 모든 명령을 `cd <작업 공간> && …` 로 시작한다.
5. **CLAUDE.md 가 AGENTS.md 를 가림**: 시작 폴더와 그 위에 CLAUDE.md 가 있으면 AGENTS.md 를 읽지 않는다. 대상 프로젝트의 CLAUDE.md 첫 줄은 `@AGENTS.md` 로 둔다([ADR 0005](../../../docs/adr/0005-agents-md-entry.md)).
6. **scratchpad 안 지시 파일 무시**: 세션 scratchpad 경로 안의 CLAUDE.md · AGENTS.md 는 읽지 않는다. 시험 견본은 scratchpad 밖에 둔다(실측 b).
7. **역할 정의를 바꾼 뒤**: 이미 띄운 인스턴스는 옛 정의로 돈다. 정의를 바꾸면 새 인스턴스부터 적용된다.
