# codex 런타임 어댑터 — runtime/v1 대응표

- 상태: 문서만(구현 없음, [ADR 0001](../../../docs/adr/0001-scope-one-executable-path.md))
- 계약: [runtime/v1](../../../contracts/runtime/v1/README.md)
- 근거: 런타임 조사(조사 기록 원본은 저장소에 담지 않는다). 대상 판 codex-cli 0.166.0
- 확인 범위: CLI 도움말과 오프라인 입력 조립(`codex debug prompt-input`)만 실측했다. 모델 요청을 보내는 실제 실행은 확인하지 못했다. 공식 문서 원문은 열지 못해 검색 색인 요약으로 읽었다. 허용된 네트워크에서 이 표의 미확인 칸부터 다시 확인한다

## 근거 표기

근거 표기: 문서(원문) · 색인(검색 색인 요약) · 소스(`openai/codex@rust-v0.166.0`) · 실측(직접 실행) · 미확인(출처 없음, 추측으로 채우지 않음).

## 연산 대응표

| runtime/v1 연산 | codex 명령 · 방법 | 출력 대응 | 근거 |
| --- | --- | --- | --- |
| `headless_run` | `codex exec -C <workspace> [-m <모델>] [-c model_reasoning_effort="<effort>"] --json -o <마지막 메시지 파일> [--output-schema <스키마>] -s <sandbox> "<프롬프트>"` | `OUTPUT` = `-o` 파일. `SESSION` = JSONL 이벤트 `thread.started` 의 `thread_id`(재개 ID 와 같은지는 미확인). `TOKENS` = `turn.completed.usage` 의 `input_tokens` + `cached_input_tokens`. 실패는 `turn.failed` · `error` 이벤트 | 실측(도움말) · 색인. 실행 실측은 실패(프록시 차단) |
| `spawn_role` | 서브에이전트 정의 `.codex/agents/<role>.toml` 을 둔다. 세션 안에서 서브에이전트를 부르는 방법은 미확인이다. 그래서 `headless_run` 에 역할 지시(`developer_instructions`)를 프롬프트 앞에 붙여 따로 세션으로 띄운다 | `INSTANCE` = 인스턴스 이름, `SESSION` = 그 세션 ID | 소스(역할 파일 꼴) · 미확인(세션 안 호출) |
| `resume_role` | `codex exec resume <SESSION_ID> "<메시지>"` | `RESUMED=yes`. 세션 ID 를 모르면 `RESUMED=no`. `--last`(현재 폴더의 최근 세션)는 쓰지 않는다. 다른 역할의 세션을 잡을 수 있다 | 실측(도움말). 재개 결과는 미확인 |
| `launch_session` | `interactive`: `codex -C <workspace> "<프롬프트>"` 를 사람이 새 터미널에서 실행한다(`LAUNCHED=no` · `SURFACE=manual` · `MANUAL`). `background`: 대응 명령 없음 → `manual` | 대화형 세션 ID 를 스크립트로 얻는 방법은 미확인 | 실측(도움말) |
| `model_for` | profile `models.<tier>.codex` → `-m <모델>`. effort 는 `-c model_reasoning_effort="<값>"` 또는 `~/.codex/config.toml`. 서브에이전트는 정의 파일의 `model` · `model_reasoning_effort`, 없으면 부모 값 · `agents.default_subagent_model` | `MODEL` · `EFFORT` · `MODEL_SOURCE` | 실측(도움말) · 색인 |
| `context_usage` | headless: `turn.completed.usage` 합. 창 크기: 내장 모델 목록의 `context_window` · `effective_context_window_percent`. 대화형: `/status` 가 보여 주지만 스크립트로 읽는 방법은 미확인 | `CONTEXT_PCT` 계산식은 미확인이다. `WINDOW_SOURCE=observed` 대신 `assumed` 로 내고 `REASON=ratio-formula-unverified` | 색인 · 실측(모델 목록) |
| `session_state` | 대응 명령 미확인 | `STATE=unknown` | 미확인 |
| `close_session` | 대화형 세션을 닫는 명령 미확인. headless 는 끝나면 스스로 닫힌다 | `CLOSED=manual` | 미확인 |
| `tool_available` | MCP 서버는 `codex mcp` 하위 명령으로 관리한다. 세션 안에서 도구 연결을 확인하는 방법은 미확인 | `AVAILABLE=unknown` | 실측(도움말) · 미확인 |
| `install_guard` | 역할 정의: `.codex/agents/<role>.toml`(필수 `name` · `description` · `developer_instructions`, 모르는 키는 거부). 가드: `hooks.json` 또는 `config.toml` 의 `[hooks]` 에 `pre-tool-use` 훅을 두고, 거부는 `hookSpecificOutput.permissionDecision: "deny"` | `GUARD=attached`. 훅마다 신뢰 기록(`enabled` · `trusted_hash`)이 사용자 설정에 남아 처음 한 번 신뢰를 받아야 한다. `RESTART` 는 미확인 | 색인 · 소스 · 실측(설정 키) |
| `usage_limits` | 대응 미확인 | 빈 값 | 미확인 |

## 지시 파일 · 스킬

- 지시 파일: Codex 는 프로젝트 루트부터 현재 폴더까지 폴더마다 `AGENTS.override.md` → `AGENTS.md` 순으로 하나를 읽어 이어 붙인다. 합계가 `project_doc_max_bytes`(기본 32 KiB)를 넘으면 더하지 않는다(색인 · 소스). 이 저장소는 지시를 `AGENTS.md` 에 쓴다([ADR 0005](../../../docs/adr/0005-agents-md-entry.md)).
- 스킬: Codex 는 `.agents/skills` 를 읽는다(색인 · 소스 · 실측). 스킬 목록(이름 · 설명 · 경로)이 모델 입력에 들어간다. 사용자가 스킬을 명시로 부르는 문법은 미확인이다.
- `codex debug prompt-input` 은 모델 입력을 네트워크 없이 보여 준다. 지시 파일 · 스킬이 들어갔는지 확인할 때 쓴다.

## 스킬 폴더와 플러그인

[aw 찾기](../../../docs/cli.md#aw-찾기)와 [ADR 0021](../../../docs/adr/0021-plugin-manifests-and-aw-location.md) 의 Codex 쪽이다. 확인한 판은 codex-cli 0.177.1 이다.

| 항목 | 방법 | 근거 |
| --- | --- | --- |
| 플러그인 매니페스트 | `.codex-plugin/plugin.json`(`skills: "./skills/"`, `interface`) · 마켓플레이스 목록 `.agents/plugins/marketplace.json`(`source: local`, `path: "./"`) | 실측(설치 성공) |
| 설치 | `codex plugin marketplace add <저장소 경로>` → `codex plugin add agent-workflow@agent-workflow`. 범위 선택이 없어 사용자 단위로 모든 프로젝트에 쓰인다 | 실측(격리 `CODEX_HOME`) |
| 캐시 | `<CODEX_HOME>/plugins/cache/agent-workflow/agent-workflow/<버전>/` 에 저장소 전체를 복사한다 | 실측 |
| 스킬 이름 | `agent-workflow:<스킬>` | 실측(`codex debug prompt-input` 의 스킬 목록) |
| 스킬 폴더 | 모델 입력의 스킬 목록이 스킬마다 `SKILL.md` 경로를 준다(뿌리 표 `rN` + 상대 경로). 그 파일의 폴더가 `<스킬 폴더>` 다. 플러그인 설치에서는 캐시 폴더이고, 모델은 그 경로로 `aw` 를 찾아 실행했다 | 실측(`codex debug prompt-input`, 실제 세션) |
| 설치 기록 | `<CODEX_HOME>/config.toml` 의 `[plugins."agent-workflow@<마켓플레이스>"]` `enabled`(설정 폴더는 `CODEX_HOME`, 없으면 `~/.codex`) | 실측. 읽는 코드는 `plugin.py` |

- Codex 플러그인은 사용자 단위라, 한 프로젝트라도 링크 설치를 쓰면 그 프로젝트에서 두 방식이 겹친다. 두 런타임을 같이 쓰는 사람은 체크아웃 링크 설치를 쓴다(ADR 0019 의 2번 표).
- 실제 세션(`codex exec -s read-only`)에서 `agent-workflow:setup-project` 의 check 모드가 캐시의 `scripts/aw` 로 끝까지 돌았다(2026-12-12). 제거하면 캐시에는 빈 폴더가 남았다.

## 가드 차이

| 항목 | Claude Code | Codex |
| --- | --- | --- |
| 역할별 도구 허용 · 거부 목록 | 정의 파일 `tools` · `disallowedTools` | 미확인. 색인은 sandbox · 승인 · MCP 를 부모에게서 물려받는다고만 한다 |
| 도구 호출 전 차단 | `PreToolUse` 훅, JSON `permissionDecision` | `pre-tool-use` 훅, `hookSpecificOutput.permissionDecision: "deny"`. `ask` 는 아직 지원하지 않는다(색인) |
| 끝내기 거부 | `Stop` 훅 종료 코드 2 | `Stop` 의 `block` 은 거부하지 않고 이유를 새 프롬프트로 이어 간다(색인) |

- Codex 에서는 역할별 도구 제한을 정의 파일로 걸 수 있는지 모른다. 그래서 쓰기 가드는 훅 판정에만 기댄다. 훅 판정기는 훅 입력에서 역할 이름을 알아야 하는데, Codex 훅 입력에 역할(서브에이전트) 이름이 들어 있는지는 미확인이다. 역할을 따로 headless 세션으로 띄우면, 그 세션의 환경 변수(`AW_ROLE=<role>`)로 역할을 넘긴다.

## 미확인 칸 (다시 확인할 것)

1. `thread.started.thread_id` 가 `codex exec resume` 의 세션 ID 와 같은가.
2. 세션 안에서 서브에이전트를 띄우고 이어 가는 방법. 확인되면 `spawn_role` · `resume_role` 을 `tool` 꼴로 바꿀 수 있다.
3. 컨텍스트 사용률 계산식(`effective_context_window_percent` 를 어떻게 적용하는가).
4. 대화형 세션의 상태 읽기와 닫기.
5. 훅 입력에 역할 이름이 있는가. 새 훅의 신뢰를 받은 뒤 세션을 다시 시작해야 하는가.
6. 상태 + 인계 파일 + 스킬만으로 다음 행동을 맞게 정하는가(런타임 조사 실측 c 의 Codex 칸).

## 알려진 함정

1. **`--last` 금지**: 현재 폴더의 최근 세션을 잡는다. 같은 작업 공간에서 역할 여럿이 돌면 다른 역할의 세션을 잇는다.
2. **역할 파일의 모르는 키는 오류**: Claude Code 와 달리 정의 파일에 모르는 키가 있으면 거부한다. `install_guard` 는 Codex 가 받는 키만 쓴다.
3. **훅 신뢰**: 새 훅은 사용자가 한 번 신뢰해야 돈다. 신뢰를 건너뛰는 플래그(`--dangerously-bypass-hook-trust`)는 쓰지 않는다. 쓰면 가드가 아닌 훅도 확인 없이 돈다.
4. **네트워크 정책**: 프록시가 모델 요청 앞 단계(`workspace routing discovery`)에서 막으면 인증이 맞아도 실행이 실패한다. `codex doctor` 로 인증과 네트워크를 따로 본다.
