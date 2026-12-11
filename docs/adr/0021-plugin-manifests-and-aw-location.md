# 0021 플러그인 매니페스트를 두고, 스킬이 aw 를 찾는 법과 설치 겹침 감지를 정한다

- 상태: 승인 · 2026-12-12

## 맥락

[0019](0019-distribution-and-core-boundary.md)는 런타임 플러그인 설치와 체크아웃 링크 설치를 공식 경로로 정하고, 몇 가지를 플러그인 매니페스트 단계로 미뤘다.

- 스킬이 `aw` 를 찾는 법(7번). 세 설치 방식(Claude Code 플러그인 · Codex 플러그인 · 체크아웃 링크)에서 모두 동작해야 한다.
- 두 설치 방식이 한 프로젝트에서 겹칠 때 알아내는 법(4번).
- 플러그인 설치에서 스킬 이름에 접두사가 붙는지, 인계 훅이 그 이름을 알아보는지.
- 로컬 폴더를 마켓플레이스로 등록하면 런타임이 캐시에 사본을 만드는지.

이 단계에서 Claude Code 2.1.332 와 codex-cli 0.177.1 로, 사용자 설정과 떨어진 임시 설정 폴더(`CLAUDE_CONFIG_DIR` · `CODEX_HOME`)에 실제로 설치해 확인했다. 확인한 것은 다음과 같다.

| 항목 | Claude Code | Codex |
| --- | --- | --- |
| 매니페스트 | `.claude-plugin/plugin.json` · `marketplace.json`. `claude plugin validate .` 통과(경고: author · 아이콘 없음) | `.codex-plugin/plugin.json` · `.agents/plugins/marketplace.json`. 설치 성공 |
| 설치 범위 | `user` · `project` · `local` | 사용자 단위만 |
| 캐시 | 로컬 폴더 마켓플레이스도 `.../cache/agent-workflow/agent-workflow/<버전>/` 에 저장소 전체를 복사한다 | 같다 |
| 스킬 이름 | `agent-workflow:<스킬>` | `agent-workflow:<스킬>` |
| 스킬 폴더 위치 | 스킬 본문 앞의 `Base directory for this skill:` 줄 | 모델 입력 스킬 목록의 `SKILL.md` 경로 |

로그인 정보가 없는 격리 환경이라 여기서는 두 런타임 모두 실제 세션을 띄우지 못했다. 세션 확인은 사용자 설정을 백업한 뒤 실제 환경에서 따로 했다(아래 결과 절의 세션 확인).

또 하나, `aw agents gen` 이 만드는 역할 정의는 `skills:` 칸에 스킬 이름을 쓴다. 플러그인 설치에서는 그 이름이 `agent-workflow:<스킬>` 이어야 한다.

## 결정

### 매니페스트

1. 저장소 루트에 Claude Code 매니페스트(`.claude-plugin/plugin.json` · `marketplace.json`)와 Codex 매니페스트(`.codex-plugin/plugin.json` · `.agents/plugins/marketplace.json`)를 둔다. 둘 다 저장소 루트를 플러그인 루트로 삼고 `skills/` 를 싣는다.
2. 플러그인 이름은 `agent-workflow` 이고 `awf.PLUGIN_NAME` 과 같다. 두 매니페스트의 `version` 은 같다. 테스트(`tests/test_plugin_manifests.py`)가 이름 · 버전 · 마켓플레이스 항목을 확인하고 CI 가 돌린다.
3. 매니페스트에 author 를 쓰지 않는다. 저장소 규칙이 사람 이름을 쓰지 않게 한다(AGENTS.md 규칙 3). 검증기의 author 경고는 받아들인다.
4. 루트에 `agents/` · `hooks/` · `commands/` 폴더를 두지 않는다. 런타임이 그 폴더를 플러그인 구성 요소로 싣는데, 역할 정의와 훅은 profile 값이 들어가므로 `aw agents gen` 이 대상 프로젝트에 만든다(0019 의 6번).

### aw 찾기

5. 스킬은 `<agent-workflow>` 를 이 순서로 정한다. (1) 환경 변수 `AW_HOME`. (2) 지금 읽는 스킬 폴더에서 링크를 따라 두 단계 위(`cd -P <스킬 폴더>/../.. && pwd`). (3) 그 폴더에 `scripts/aw` 가 없으면 멈추고 묻는다. 정의는 [docs/cli.md](../cli.md#aw-찾기) 한 곳에 두고 스킬은 그곳을 가리킨다.
6. 스킬 폴더의 절대 경로를 런타임이 알려 주는 방법은 런타임 어댑터 README 에 쓴다(0019 의 7번). 스킬 본문에 런타임 전용 변수를 쓰지 않는다.
7. 스킬은 `<agent-workflow>/scripts/aw` 로 `aw` 를 부른다. `scripts/aw` 는 POSIX 셸 실행기다. `AW_PYTHON` → `python3.13` → `python3.12` → `python3.11` → `python3` 순서로 처음 3.11 이상인 실행 파일을 골라 `scripts/aw.py` 를 돌린다. 맞는 판이 없으면 안내하고 종료 2 로 끝난다. 이 실행기는 Python 표준 라이브러리 규칙(AGENTS.md 규칙 5)의 예외이고, 판을 고르는 일만 한다.

### 설치 겹침

8. 런타임마다 플러그인 설치 기록을 읽는 코드는 `adapters/runtime/<이름>/plugin.py` 의 `installs(target, plugin)` 에 둔다. core 의 `awf.plugins` 는 profile 의 런타임 이름으로 이 파일을 찾아 부른다. 파일이 없는 런타임은 찾지 않는다. 기존 `adapter.py` 가 없는 런타임(codex)에 `adapter.py` 를 만들지 않으므로, 세션 연산을 고르는 코드의 동작은 바뀌지 않는다.
9. `link-skills.py` 는 그 런타임에 플러그인이 켜져 있으면 그 런타임을 링크하지 않고 `겹침` 줄을 내며 종료 1 로 끝난다. 다른 런타임은 그대로 링크한다.
10. `aw profile check` 는 링크와 플러그인이 함께 있는 런타임마다 `WARN=dual-install:<런타임>:<설치>` 줄을 낸다. 경고만 내고 종료 코드는 바꾸지 않는다.

### 스킬 이름

11. `aw agents gen` 은 역할의 스킬이 프로젝트에 링크되어 있으면 이름 그대로, 없고 그 프로젝트에 플러그인이 켜져 있으면 `agent-workflow:<스킬>` 로 쓴다. 둘 다 아니면 이름 그대로 쓰고 `skill-not-linked` 를 알린다.
12. 스킬 이름을 알아보는 곳(인계 훅)은 마지막 `:` 뒤만 본다. 이미 그렇게 구현되어 있고, 두 꼴을 모두 테스트한다.

## 결과

- 0019 의 미확인 항목 "로컬 폴더 마켓플레이스가 캐시 사본을 만드는가"는 두 런타임 모두 만든다로 확인했다. 다만 Claude Code 는 로컬 폴더 마켓플레이스의 스킬을 캐시가 아니라 원본 폴더에서 읽는다(아래 세션 확인). Codex 는 캐시에서 읽는다. 두 런타임이 같은 폴더를 읽는다는 보장은 여전히 없으므로 0019 의 2번 표는 그대로다. 런타임 둘의 버전과 폴더를 하나로 맞추려면 체크아웃 링크 설치를 쓴다.
- Codex 플러그인은 사용자 단위라, Codex 플러그인을 설치한 사람이 어느 프로젝트에서 Codex 링크 설치를 쓰면 겹친다. 9 · 10번이 알린다.
- 플러그인 설치에서 `aw agents gen` 을 돌리면 훅이 캐시의 판 폴더를 가리킨다. 플러그인을 업데이트하면 `setup-project update` 로 다시 만들어야 한다. 런타임이 옛 판 폴더를 바로 지우는지는 확인하지 않았다.
- 스킬 본문의 `aw` 가 PATH 의 `python3` 판에 기대지 않는다. 0020 결과 절에 남긴 문제가 풀린다.
- `link-skills.py` 가 `awf` 를 불러오므로 3.11 이상이 필요하다(0020 의 최소 판과 같다).
- 세션 확인(2026-12-12, 실제 환경, 시험용 프로젝트에만 설치하고 끝난 뒤 제거 · 설정 파일을 백업과 대조):

  | 확인 | Claude Code 2.1.332 | codex-cli 0.177.1 |
  | --- | --- | --- |
  | 스킬을 부른 모델이 스킬 폴더에서 `<agent-workflow>` 를 정하고 `scripts/aw` 로 `aw` 를 실행한다 | 된다. `Base directory` 는 원본 체크아웃 경로였다 | 된다. 캐시의 `SKILL.md` 를 읽고 캐시 경로에서 정했다 |
  | 역할 정의의 `skills:` 에 `agent-workflow:stage-verify` 를 쓰면 서브에이전트가 그 스킬을 미리 불러온다 | 된다(`aw-verify` 가 스킬 이름과 첫 제목을 도구 없이 답했다) | 해당 없음(역할 정의 생성기가 없다) |
  | 스킬을 어디서 읽는가 | 로컬 폴더 마켓플레이스: 원본 폴더(캐시 사본에 넣은 표지가 보이지 않았다) | 캐시 |

- Claude Code 를 로컬 폴더 마켓플레이스로 쓰면 `<agent-workflow>` 가 원본 체크아웃이므로, 플러그인을 업데이트해도 훅 경로가 바뀌지 않는다. Git 마켓플레이스에서 어디서 읽는지는 확인하지 않았다.
- Claude Code 는 플러그인을 제거해도 캐시 사본을 바로 지우지 않았다.

## 검토한 대안

- 스킬 본문에 `${CLAUDE_PLUGIN_ROOT}` 같은 런타임 변수를 쓴다: 0019 의 7번이 막는다. Codex 와 링크 설치에서는 그 변수가 없다.
- `aw` 를 PATH 에 설치한다(사용자 bin 폴더에 링크): 사용자 단위 설치가 되어 프로젝트마다 다른 버전을 쓸 수 없다(0019 의 3번과 같은 이유).
- 스킬마다 `scripts/` 사본이나 실행기를 둔다: 같은 파일이 열두 벌 생기고, 스킬 폴더만으로는 `awf` 를 찾지 못한다.
- 실행기를 Python 으로 쓴다: 실행기를 돌릴 Python 판부터 골라야 하는 같은 문제가 남는다.
- 겹치면 `link-skills.py` 가 경고만 하고 링크한다: 같은 스킬이 두 번 보이고 서로 다른 버전일 수 있다. 0019 의 4번이 같이 쓰지 말라고 정했다.
- codex 런타임 어댑터에 `adapter.py` 를 만들어 감지 함수를 둔다: 세션 연산을 고르는 코드가 codex 를 구현된 어댑터로 보게 되어, 연산이 없을 때의 오류 꼴이 바뀐다.
