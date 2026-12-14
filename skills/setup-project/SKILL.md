---
name: setup-project
description: 설치 스킬. 대상 프로젝트 하나에 agent-workflow 를 연결한다. 준비물(Python 3.11 이상 · Git)을 확인한다. 처음 연결할 때는 profile 초안을 만들고 계층별 기본 런타임과 모델, effort를 선택할 수 있게 한다. 이미 연결한 프로젝트는 models 모드로 선택을 바꾼다. 사람이 확인한 값만 쓴다. 체크아웃 설치면 link-skills.py 로 스킬을 링크하고, aw agents gen 으로 역할 정의와 훅을 만들고, aw profile check 로 검증한다. 처음 연결할 때, 모델 설정을 바꿀 때, 업데이트 뒤 역할을 다시 맞출 때, 연결을 점검하거나 풀 때 쓴다.
---

# setup-project — 프로젝트 연결

이 스킬은 대상 프로젝트 하나를 agent-workflow 에 연결한다. 연결이 끝나면 대상 프로젝트에서 `supervise` · `run-item` 을 쓸 수 있다.

설치 방식은 [ADR 0019](../../docs/adr/0019-distribution-and-core-boundary.md) 를 따른다. 이 스킬은 두 방식을 모두 맡는다. 런타임 플러그인 설치면 스킬은 이미 보이므로 profile · 역할 정의 · 훅만 만든다. 체크아웃 하나 + 프로젝트 링크 설치면 스킬 링크도 만든다. 판단(profile 값 · 덮어쓰기 · 충돌)은 이 스킬이 하고 사람이 확인한다. 링크 · 생성 · 검사는 스크립트가 한다.

## 언제 쓰나

| 호출 | 하는 일 |
| --- | --- |
| `<프로젝트 경로>` | 처음 연결한다. 이미 연결된 부분은 건너뛴다 |
| `models <프로젝트 경로>` | 연결한 프로젝트에서 계층별 기본 런타임과 모델, effort를 선택하고 필요한 역할 정의를 다시 만든다 |
| `update <프로젝트 경로>` | 체크아웃의 태그를 바꾸거나 플러그인을 업데이트한 뒤 링크 · 역할 정의 · 훅을 다시 맞추고 검사한다. profile 은 고치지 않는다 |
| `check <프로젝트 경로>` | 아무것도 쓰지 않고 연결 상태만 보고한다 |
| `unlink <프로젝트 경로>` | 이 체크아웃을 가리키는 스킬 링크만 지운다 |
| `board <프로젝트 경로>` | Orca 보드 설치와 프로젝트 연결을 안내한다 |

경로를 주지 않으면 현재 폴더를 대상으로 하되, 그 폴더가 agent-workflow 체크아웃 자신이면 대상 경로를 묻는다.

쓰지 않는 때:

- 한 프로젝트에서 플러그인 설치와 링크 설치를 같이 쓰지 않는다(ADR 0019 의 4번). `link-skills.py` 는 플러그인이 켜진 런타임을 링크하지 않고 `겹침` 줄을 낸다.

## 입력

- 대상 프로젝트 경로. Git 저장소여야 한다.
- `<agent-workflow>`: 체크아웃 또는 플러그인 캐시의 루트. 찾는 법은 [docs/cli.md](../../docs/cli.md#aw-찾기)다(`AW_HOME`, 없으면 `cd -P <이 스킬 폴더>/../.. && pwd`). 그 폴더에 `scripts/aw` 가 없으면 멈추고 묻는다.
- 아래에서 `aw` 는 `<agent-workflow>/scripts/aw --profile <대상>/.agent-workflow/profile.toml` 이다. `<python>` 은 1단계에서 고른 실행 파일이고 `link-skills.py` 를 부를 때 쓴다.

## 절차 — 연결

1. 준비물을 확인한다.
   1. Python 3.11 이상 실행 파일을 고른다(공식 3.13). `python3.13` → `python3.12` → `python3.11` → `python3` 순서로 `--version` 을 보고 처음 맞는 것을 `<python>` 으로 쓴다. `scripts/aw` 도 같은 순서로 고른다. 없으면 멈추고 설치를 알린다.
   2. 생성되는 훅은 6단계의 `aw` 가 고른 실행 파일을 쓴다. PATH 의 `python3` 판은 영향이 없다.
   3. `git -C <대상> rev-parse --show-toplevel` 로 Git 저장소인지 본다. 아니면 멈춘다. 대상은 저장소 루트로 정한다.
   4. 대상 프로젝트의 AGENTS.md · CLAUDE.md 를 읽는다. 검사 명령 · 금지 사항이 있으면 profile 초안에 쓴다.
2. 지금 상태를 본다. 쓰지 않는다.
   - profile: `<대상>/.agent-workflow/profile.toml` 이 있는가.
   - 링크: `<python> <agent-workflow>/scripts/link-skills.py <대상> --runtime <런타임> --dry-run` 의 `skip` · `link` · `충돌` · `겹침` 줄. `겹침` 이 난 런타임은 플러그인 설치다.
   - 역할 정의: 런타임별 역할 파일이 있는가([Claude Code](../../adapters/runtime/claude-code/README.md) · [Codex](../../adapters/runtime/codex/README.md)).
3. profile 이 없으면 초안을 만든다([references/profile-draft.md](references/profile-draft.md)).
   1. 프로젝트 파일에서 값을 읽어 초안을 채운다. 읽지 못한 값은 기본값을 쓰고 초안에 쓰지 않는다.
   2. [사람에게 묻는 값](references/profile-draft.md#사람에게-묻는-값) 순서로 묻는다. 기록 경로를 지정받지 않았으면 명세 · ADR · CIR 의 저장 위치를 묻는다. 한 번에 하나씩, 권장안을 첫째로 둔다.
   3. 런타임과 오케스트레이터를 정한 뒤 [계층별 모델 선택](references/profile-draft.md#계층별-모델과-effort-선택)을 진행한다.
   4. 팀 profile 초안, 개인 파일에 쓸 변경, 적용될 명세 · ADR · CIR 경로를 함께 보이고 확인받는다.
   5. 확인받은 초안을 `<대상>/.agent-workflow/profile.toml` 에 쓰고, 개인 값은 `profile.local.toml` 에 합친다.
   6. profile 이 이미 있으면 4단계로 간다. 모델을 바꾸려면 `models` 모드를 쓴다.
4. `aw profile check` 를 돌린다. `PROFILE=ok` 가 아니면 위반을 보이고 멈춘다. 초안을 이 스킬이 만들었으면 고친 초안을 다시 확인받는다.
5. 스킬을 링크한다. 런타임은 profile `runtime.targets` 다(`aw profile show --json` 의 값). 둘 이상이면 `--runtime all` 을 쓴다. 모든 런타임이 플러그인 설치면 이 단계를 건너뛴다.

   ```sh
   <python> <agent-workflow>/scripts/link-skills.py <대상> --runtime <claude-code|codex|all>
   ```

   - `충돌` 줄이 있으면 그 경로를 지우거나 덮지 않는다. 경로와 지금 내용(다른 링크 대상 · 일반 폴더)을 보이고 사람에게 정하게 한다.
   - `겹침` 줄은 그 런타임이 플러그인 설치라는 뜻이다. 링크하지 않은 것이 맞다. 그 런타임에 남아 있는 옛 링크가 있으면 `--unlink` 로 지울지 묻는다.
   - 종료 코드가 1 이면 충돌이나 겹침이 남은 것이다. `충돌` 만 결과 줄의 확인 필요로 남긴다.
6. `runtime.targets` 에 있는 런타임마다 역할 정의와 훅을 만든다.

   ```sh
   aw agents gen --runtime <런타임> --target <대상>
   ```

   - `--scope user` 를 쓰지 않는다. 사용자 단위 폴더에 쓰지 않는다.
   - `SKIPPED` 에 있는 파일은 생성 표지가 없는 사람 파일이다. 덮지 않고 결과 줄에 남긴다.
   - `WARN` 줄은 그대로 결과 줄에 옮긴다. 종료 5 면 읽지 못한 역할 파일이 있다.
   - `WARN=codex-hook-review-required` 면 Codex에서 가드 훅을 검토하고 신뢰하는 방법을 알린다. [Codex 설치 확인](../../adapters/runtime/codex/README.md#설치와-업데이트).
   - 플러그인 설치면 훅이 플러그인 캐시의 판 폴더를 가리킨다. 플러그인을 업데이트하면 `update` 로 다시 만들어야 한다고 알린다.
7. 끝 검사를 한다.
   1. `aw profile check` 를 다시 돌린다. `WARN=dual-install` 줄이 있으면 확인 필요로 남긴다.
   2. 링크 설치면 링크 dry-run 을 다시 돌려 모든 줄이 `skip` 인지 본다.
   3. `aw agents gen` 출력의 `RESTART=yes` 면 대상 프로젝트에서 런타임 세션을 다시 열라고 알린다. 역할 정의와 훅은 새 세션부터 읽힌다.
   4. `aw profile show --json` 에서 개인 설정을 합친 명세 · ADR · CIR 경로를 확인하고 결과에 쓴다.
8. Orca 보드를 쓰려는 경우 아래 보드 절차를 진행한다. 보드를 요청하지 않았으면 설치하지 않고 호출 방법을 결과에 알린다.
9. 결과를 보고한다(아래 출력).

## 절차 — board

보드는 런타임 스킬과 별도의 Orca 플러그인이다. [접근 범위](../../.orca-plugin/README.md#접근-범위)를 알리고 다음을 진행한다.

1. 대상의 `.agent-workflow/profile.toml` 과 Orca 데스크톱 · CLI 를 확인한다. profile 이 없으면 먼저 연결 절차를 진행한다. Orca 나 CLI 가 없으면 설치 안내를 남긴다.
2. `orca plugin list` 에서 Agent Workflow Board 설치와 활성 상태를 확인한다. 이미 설치되어 있으면 중복 설치하지 않는다. 활성 보드가 여러 개면 하나만 활성화하도록 안내한다.
3. 설치가 필요하면 `<agent-workflow>/.orca-plugin` 이 있는지 확인하고 `orca plugin install "<agent-workflow>/.orca-plugin"` 을 실행한다. Orca가 권한 검토를 요청하면 사람이 화면에서 검토하도록 안내한다. 설치 또는 승인이 끝나지 않으면 이후 단계를 완료한 것으로 보고하지 않는다. 플러그인 캐시에서 설치하는 경우 캐시가 갱신되거나 제거될 수 있으므로 안정적인 체크아웃 경로를 권한다.
4. Orca Settings → Plugins → Agent Workflow Board에서 `profile` 을 `<대상>/.agent-workflow/profile.toml` 의 절대 경로로 설정한다. 기존 설정이 다른 프로젝트를 가리키면 덮어쓰지 않고, [프로젝트별 보드 파일](../../.orca-plugin/README.md#대상-프로젝트)을 쓰는 방법도 안내한다.
5. Orca 명령 팔레트에서 `Agent Workflow Board: 보드 열기` 를 실행하거나 상태 표시줄 항목을 누른다. 명령은 등록된 플러그인이 제공하며 별도 팔레트 설정은 필요 없다. 대상 프로젝트와 보드 표시를 확인하고, 실제로 열어 확인하지 못했다면 수동 확인 단계로 남긴다.
6. 새 보드는 계층별 현황으로 열린다. 기존 보드는 파일이 지정한 보기로 열린다. 상단에서 계층별 현황과 Orca Run을 전환하고, 계층 카드를 눌러 담당 작업을 확인하도록 안내한다. 상세 설정과 샘플은 [보드 안내](../../.orca-plugin/README.md#프로젝트-보드-열기)를 따른다.

## 절차 — models

1. 연결 절차 1 · 2 · 4단계로 준비물과 기존 profile 을 확인한다. profile 이 없으면 처음 연결 절차로 간다.
2. `aw profile show --json` 에서 적용 중인 `runtime.targets` · `runtime.layers` · `orchestrator.kind` · `models` · `efforts` 와 개인 파일 경로를 확인한다. [계층별 모델 선택](references/profile-draft.md#계층별-모델과-effort-선택)에 따라 변경할 값만 고른다.
3. 변경할 파일과 줄을 보이고 확인받는다. 선택한 계층의 런타임 · 모델 · effort 키만 고치고 `aw profile check` 를 돌린다. 검사가 실패하면 이번 변경을 되돌리고 위반을 알린다.
4. L3a 모델이나 effort 가 바뀐 런타임의 역할 정의를 연결 절차 6단계로 다시 만든다. 적용값은 `aw profile show --json` 으로 확인하고, 연결 절차 7.3과 출력 규칙에 따라 보고한다.

## 절차 — update · check · unlink

- `update`: 1 · 2단계를 하고 5 · 6 · 7단계를 한다. profile 은 쓰지 않는다. 4단계 검사가 실패하면(새 판에서 키가 바뀐 경우) 위반과 옮기는 방법을 CHANGELOG 에서 찾아 보이고, 고칠지는 사람이 정한다.
- `check`: 1 · 2단계와 `aw profile check` 만 한다. 쓰는 명령을 돌리지 않는다.
- `unlink`: 사람에게 대상과 지울 링크 목록(`--unlink --dry-run` 출력)을 보이고 확인받은 뒤 `link-skills.py <대상> --runtime all --unlink` 를 돌린다. profile · 역할 정의 · 상태 · 기록은 지우지 않는다. 생성한 역할 정의를 지울지는 사람에게 묻는다.

## 출력

결과를 먼저 쓰고, 바뀐 것 · 확인한 방법 · 확인하지 못한 것으로 나눈다. 모델을 선택했다면 런타임별 적용값과 [새 세션에 적용하는 방법](../../docs/cli.md#계층별-세션-열기)을 함께 알린다.

```text
SETUP: ok | partial | blocked
TARGET: <대상 저장소 루트>
INSTALL: link | plugin(<런타임>)
AW_HOME: <agent-workflow 루트> (<체크아웃이면 git describe --tags --always, 플러그인이면 매니페스트 version>)
PROFILE: created | kept | updated | invalid
LINKS: <runtime>=<link 수>/<skip 수>/<충돌 수>
AGENTS: <runtime>=<ROLE_FILES> | n/a
RESTART: yes | no
확인 필요: <한 줄씩. 없으면 없음>
다음: <대상>에서 런타임 세션을 열고 supervise 로 요청을 넘긴다
```

- `partial`: 연결은 됐지만 충돌 · `SKIPPED` · `WARN` · `python3` 판 문제가 남았다.
- `blocked`: 준비물이 없거나 profile 검사가 실패해 멈췄다.

## 하지 않는 것

- 새 profile 과 모델 설정 변경에는 초안 확인이 필요하다. 기존 설정은 `models` 모드에서 확인받은 키만 고친다.
- 충돌한 파일 · 폴더 · 다른 곳을 가리키는 링크를 지우거나 덮지 않는다.
- 사용자 단위 스킬 폴더(`~/.claude/skills` · `~/.agents/skills`)와 `~/.claude/agents` 에 쓰지 않는다(ADR 0019 의 3번).
- 런타임의 플러그인 캐시 폴더를 건드리지 않는다.
- 토큰 · 비밀번호 같은 비밀 값을 profile · 명령 줄 · 결과 줄에 쓰지 않는다. 원격 트래커 인증은 그 도구의 로그인 절차로 사람이 한다.
- 커밋 · 푸시를 하지 않는다. 링크 · 역할 정의 · profile 을 대상 저장소에 커밋할지는 사람이 정한다. 링크와 역할 정의의 훅은 이 컴퓨터의 절대 경로를 가리키므로 다른 사람의 컴퓨터에서는 깨진다는 점을 함께 알린다.
- 런타임 스킬 플러그인을 설치 · 업데이트 · 제거하지 않는다. Orca 보드는 요청한 경우 위 보드 절차를 따른다.
- 체크아웃의 태그를 바꾸거나 `git pull` 하지 않는다. 버전 선택은 사람이 한다.

## 참조

- [references/profile-draft.md](references/profile-draft.md) — profile 초안을 채우는 법과 묻는 질문
- [contracts/profile/v1](../../contracts/profile/v1/README.md) — 키 · 기본값 전체 표, 개인 덮어쓰기
- [docs/cli.md](../../docs/cli.md) — `aw profile` · `aw agents gen`
- 런타임별 생성 파일과 훅 — [Claude Code](../../adapters/runtime/claude-code/README.md) · [Codex](../../adapters/runtime/codex/README.md)
- [ADR 0019](../../docs/adr/0019-distribution-and-core-boundary.md) — 설치 방식 · core 와 사용자 값의 경계
