# Agent Workflow Board (orca 플러그인)

한 탭에서 프로젝트의 계층별 현황과 Orca Run, 감독 현황을 전환한다. 계층 카드를 누르면 그 계층이 맡은 요청을 보고, 기본 런타임과 모델, effort를 고를 수 있다. Run에서는 워커의 터미널이나 감독 워크스페이스로 이동할 수 있다. 감독 현황에서는 감독 세션과 러너별 단계 · ledger · 메시지 · 게이트를 한 페이지에서 본다. L4 감독의 판정 대기 목록에서 질문에 직접 답할 수 있다. [보드 설계](../docs/adr/0014-orca-board-plugin.md)

## 설치와 샘플 열기

macOS에서 Orca 데스크톱과 Orca CLI를 준비한다. 매니페스트의 최소 버전은 Orca 1.4.248이며, 로컬 검사에는 1.4.305를 사용했다. 샘플 보드 파일은 Python 3.13(최소 3.11)으로 만든다.

1. agent-workflow 저장소 루트에서 폴더 설치 명령을 실행한다. Orca가 권한 검토를 요청하면 아래의 [접근 범위](#접근-범위)와 승인 화면을 확인한다.

   ```sh
   orca plugin install "$PWD/.orca-plugin"
   ```

2. 설치가 완료되면 합성 데이터 보드를 연다. 여섯 계층에 한 건씩 표시된다. L3a 단계 역할을 누르면 `W-0001`의 `implement 진행 중`이 보인다. 감독 현황을 누르면 `W-0001` 러너의 ledger 5줄과 메시지 4개, 게이트 `gate-0002`가 보인다. 샘플은 로컬 상태를 읽으므로 모델 계정, `gh`, 실제 Run을 준비할 필요가 없다.

   ```sh
   board_path="$(python3.13 examples/sample-board/prepare.py)"
   orca plugin open local.agent-workflow-board --editor "$board_path"
   ```

3. 샘플 사용을 끝내면 탭을 닫는다. 폴더 설치를 제거하려면 Settings의 Plugins에서 제거하거나 다음 명령을 실행한다.

   ```sh
   orca plugin uninstall local.agent-workflow-board
   ```

샘플 보드 파일과 샘플 상태의 사본은 전용 임시 폴더에 만들어진다. 실제 프로젝트를 연결하려면 [대상 프로젝트](#대상-프로젝트)와 [프로젝트 보드 열기](#프로젝트-보드-열기)를 따른다.

## 접근 범위

- 플러그인은 `trusted-worker`로 동작한다. 워커는 Orca가 실행되는 컴퓨터에서 사용자 계정 권한으로 설정 파일과 상태 파일을 읽고, Orca CLI와 선택적으로 GitHub CLI를 실행한다.
- 프로젝트를 정한 뒤 Run과 상태 파일을 읽는다. 보드가 표시하는 Run은 선택한 프로젝트의 Run이다. 열어 볼 `.awboard` 파일의 대상 경로와 프로젝트 이름을 확인한다.
- 감독 현황은 대상 Run의 메일(`orchestration inbox`)과 작업 항목의 ledger 파일을 읽는다. 메시지 본문이 보드 탭에 보인다. 보드는 메일을 보내거나 처리됨으로 바꾸지 않는다.
- 터미널 출력은 기본으로 읽지 않는다. `tailLines`를 1 이상으로 지정하면 출력 마지막 줄을 카드에서 볼 수 있다.
- GitHub 조회는 대상 저장소와 PR 번호가 있을 때 `gh pr view`로 수행한다. 해당 호스트의 기존 `gh` 인증을 사용한다.
- 보드 열기 명령은 설정된 경로에 파일이 없을 때 새 보드 파일을 만든다.
- 계층 상세에서 기본 런타임이나 모델, effort를 고르면 대상 profile.toml 옆의 `profile.local.toml` 에서 그 한 칸만 고친다. 팀 `profile.toml` 은 고치지 않는다. Codex 모델 목록은 `$CODEX_HOME/models_cache.json`(기본 `~/.codex`)에서 읽는다.
- 판정 요청과 사유, 직접 쓴 답변은 `<state_dir>/board-decisions/<run>`에 저장한다. 감독에게 보내는 알림에는 고정 문구만 넣는다. 답변에는 비밀번호나 개인정보를 쓰지 않는다.

## 보기 세 가지

상단에서 계층별 현황과 Orca Run, 감독 현황을 고른다. 보드 파일(`.awboard`, JSON)의 `view`는 처음 열 화면을 정한다. 명령으로 만드는 새 파일에는 `"view": "layers"`가 들어간다. 기존 파일에 `view`와 `layer`가 없으면 이전처럼 Run으로 열린다. 화면에서 보기를 바꿔도 파일은 그대로다.

| `view` | 보이는 것 | 읽는 곳 |
| --- | --- | --- |
| `layers` | 계층별 현황 · 명세 · 대기열 · 판정 대기 · 기록 · 끝난 작업 항목 | `state_dir` 파일, 명세 색인, 설정에 따라 Orca CLI와 gh |
| `run` | Orca Run 하나의 감독 세션 · 워커 카드 · 판정 대기 게이트 · 대기 Task · 최근 끝난 Task | Orca CLI |
| `supervision` | 감독 세션 한 줄과 러너별 섹션(현재 단계 · 최근 ledger · 감독과 주고받은 메시지 · 대기 중인 게이트) | Orca CLI 또는 `<state_dir>/runs`, `state_dir` 의 작업 항목 상태, ledger 파일 |

### Run 보기

- 머리줄: Run 선택(기본 자동), 감독 세션으로 이동 버튼, Run 목표 · `consumer_generation`, 갱신 시각, 새로고침.
- 자동 선택은 목표의 첫 낱말이 `aw:<project.name>`인 첫 Run을 고른다. 없으면 목표의 첫 낱말이 프로젝트 이름인 첫 수동 Run을 고른다. 선택 목록과 직접 지정한 Run ID에도 같은 프로젝트 조건을 적용한다. [Run 이름 규칙](../docs/adr/0013-orca-orchestrator.md)
- 상단 요약에는 워커, 판정 대기 게이트, 입력 대기 워커, 실패, 멈춤 의심 워커, 대기 Task 수가 보인다. 게이트를 읽지 못하면 요약과 대기 Task 표에 `?`가 보인다.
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

### 감독 현황

어느 채팅이 감독인지, 러너마다 무엇을 하고 감독과 무엇을 주고받았는지 한곳에서 본다. 러너는 작업 항목 하나를 맡은 실행 러너(L3)이고, Run 보기의 워커 카드와 같은 dispatched Task 다. [ADR 0036](../docs/adr/0036-board-supervision-view.md)

- 감독 세션 줄: 채팅 제목, 상태, 마지막 활동, 마지막 응답, 감독 세션으로 이동 버튼. 버튼은 감독 채팅이 열린 워크스페이스를 띄운다. orca 에서는 Run 을 열거나 이은 세션의 기록(`<state_dir>/orca-ledger.json` 의 `coordinators`)을 먼저 읽는다. 그 세션이 닫혔으면 인계 영수증, 채팅 제목, 러너에게 메시지를 보낸 채팅 순서로 찾는다.
- 러너 섹션: 작업 항목 ID · 제목 · 상태 색, state/v1 `stage` · `status`, 아래 세 묶음, 러너 터미널 열기 버튼.

| 묶음 | 보이는 것 |
| --- | --- |
| 최근 ledger | `ledger.md` 단계 기록 표의 마지막 5줄(시각 · 단계 · 상태 · 요약 · 다음). `writes` 열은 보이지 않는다 |
| 감독과 주고받은 메시지 | 최근 8개. 러너 → 감독은 질문 · 완료 보고 · 메시지, 감독 → 러너는 답 · 후속 메시지. 본문은 600자까지 |
| 대기 중인 게이트 | 그 작업 항목의 pending 게이트 질문 |

- 러너가 보낸 메시지에는 감독의 처리 표시가 붙는다. 질문은 답함 · 답 대기, 완료 보고와 그 밖의 메시지는 감독 처리함 · 감독 미처리다. 처리 기록을 읽지 못하면 표시를 붙이지 않는다.
- 같은 작업 항목의 앞선 Task(예: analyze 워커, 인계 전 러너)가 주고받은 메시지도 그 섹션에 보인다. 자동 안내(워커 종료 알림, 진행 안내)는 보이지 않는다.
- 섹션 보기는 모든 러너를 한 페이지에 보인다. 탭 보기는 러너마다 탭 하나를 두고 고른 러너만 보인다. 탭에는 상태와 대기 중인 게이트 수가 보인다. 게이트가 없으면 감독이 답하거나 처리하지 않은 메시지 수가 보인다.
- 처음 배치는 보드 파일의 `supervisionLayout` 이 정한다. 화면에서 배치와 탭을 바꿔도 파일은 그대로다. 새로고침해도 고른 배치와 탭은 유지된다.
- 이 보기에서는 게이트를 판정하지 않는다. 판정은 계층별 현황의 판정 대기 목록에서 한다.
- 원본이 없는 칸은 원본 없음과 이유를 보인다.

| 원본 없음이 보이는 경우 | 이유 |
| --- | --- |
| 감독 세션 | Run 을 열거나 이은 세션의 기록이 없거나 그 세션이 닫혔고, 인계 영수증의 세션이 닫혔고, 제목에 Run 목표가 든 채팅도, 러너에게 바로 메시지를 보낸 채팅도 없다 |
| 현재 단계 · ledger | `<state_dir>/items/<작업 항목 ID>.json` 이 없거나, 그 파일에 `ledger` · `work_dir` 가 없거나, ledger 파일을 읽지 못했다 |
| 러너 터미널 | 워커 기록에 터미널 핸들이 없다. inline 러너는 감독 세션 안에서 돈다 |
| inline 의 감독 상태 · 이동 | inline Run 은 `run.json` 에 감독 세션 ID 만 남긴다 |

### 층 보기

계층별 현황에서 카드를 누르면 선택한 계층이 맡은 요청이 보인다. 전체 계층을 누르거나 같은 카드를 다시 누르면 전체 목록으로 돌아간다.

- 진행 중인 요청에서 화살표가 있는 제목을 누르면 거친 단계와 남은 단계를 펼쳐 볼 수 있다. 보드를 새로고침해도 펼친 요청과 선택한 경로 필터는 유지된다.
- 판정 대기 버튼을 누르면 L4 감독의 질문 목록으로 이동한다. 아래 네 가지 Orca 게이트에는 YES · NO · OTHERS가 보인다. NO를 누르면 사유를 입력한다.

| 게이트 | YES | NO |
| --- | --- | --- |
| 후속 작업 | 카드 범위로 진행 | 사유와 함께 보류 |
| 구현 승인 | 승인된 계획으로 착수 | 사유를 분석 단계에 보내 계획 수정 |
| 보안 | 보안 확인 통과 | 사유를 구현 단계에 보내 보안 수정 |
| 머지 | 이미 머지된 전달물 확인 | 사유와 함께 머지 보류 |

- **직접 답하려면** OTHERS를 누르고 500자 이내로 적은 뒤 답변 전달을 누른다. 워커 질문은 선택지 번호나 직접 쓴 답을 받는다. 러너의 표준 질문(검증 생략 · 되돌림 상한 · 정렬 충돌 · 인계 상한)은 선택지에 맞는 답만 바로 기록하고, 선택지 밖 글은 감독이 확인한다. 같은 묶음에 있는 질문에 모두 답하면 감독이 워커에게 한 번만 회신한다.
- 감독이 만든 게이트에서는 OTHERS로 추가 요청을 보낸다. 감독이 내용을 확인하고 필요한 판정을 다시 받는다. 직접 쓴 답변만으로 구현 승인이나 보안 확인, 머지 확인을 처리하지 않는다.
- 요청을 저장하면 감독 처리 대기가 보인다. 감독이 바로 알림을 받지 못하면 다음 `gates` 호출에서 이어간다. [ADR 0030](../docs/adr/0030-board-free-text.md)
- 좁은 화면에서는 요청마다 현재 계층과 상태를 함께 보여 준다. 끝난 작업 항목과 명세, 게이트도 세로로 읽을 수 있다.

#### 계층별 모델과 effort

1. 계층 카드를 누르고 **기본 런타임**에서 프로젝트에 연결한 런타임(`runtime.targets`) 중 하나를 고른다. 해당 계층의 `runtime.layers` 값만 바뀐다.
2. Claude Code와 Codex 열에서 각각 모델과 effort를 고른다. 개인 설정에 바로 저장된다. 기본 런타임을 바꿔도 다른 열의 값은 유지된다. 카드에는 선택한 런타임의 값이 보인다.
3. 기본 런타임을 첫 항목으로 되돌리면 팀 설정을 따른다. 팀 설정이 없으면 `runtime.targets`의 첫 값을 쓴다. 새 세션을 열 때 명시한 `--runtime`이 우선한다. [ADR 0029](../docs/adr/0029-layer-runtimes.md)

계층별 런타임과 직접 답변을 쓰려면 워크플로와 보드를 함께 업데이트한다.

| 계층 | 고르는 키 | 적용 시점 |
| --- | --- | --- |
| L1 · L2 · L5 | `models.design` · `plan` · `record`, `efforts` 같은 키 | 새 세션 |
| L3 | `models.runner` · `efforts.runner` | 다음에 띄우는 러너 워커. inline 러너는 감독 세션을 함께 쓴다 |
| L3a | `models.deep` · `models.standard`, `efforts.analyze` · `implement` · `review` · `ship` · `verify` | 새 역할부터 적용한다. 역할 모델이나 effort를 바꾸면 대상 프로젝트에서 `aw agents gen --runtime <런타임> --target .`으로 역할 정의를 다시 만든다 |
| L3a 전달물 리뷰 | `models.change-review` · `efforts.change-review`(비우면 `claude-opus-5-5` · `medium`) | 다음 전달물 리뷰부터 `change_review.runtime`을 따른다 |
| L4 | `models.supervisor` · `efforts.supervisor` | 새 감독 세션 또는 감독 인계 |

- 지금 돌고 있는 세션과 워커는 바뀌지 않는다.
- 모델과 effort 선택 상자의 첫 항목은 개인 값을 지운다. 팀 `profile.toml` 에 값이 있으면 `팀 설정 · <값>`, 없으면 `<런타임> 기본값` 으로 보인다.
- 모델 목록: claude-code 는 세션 모델 별칭(`opus` · `sonnet` · `haiku` · `fable` · `opusplan`), codex 는 Codex 모델 목록에서 보이는 모델을 priority 순으로 보인다. effort 목록은 그 계층에 적용되는 모델이 받는 값이다. 목록에 없는 지금 값은 `(목록 밖)` 으로 남는다.
- 화면이 읽은 뒤 개인 파일이 바뀌었으면 저장하지 않고 다시 고르라고 알린다. 임시 파일에 쓴 뒤 이름을 바꾸므로 반쯤 쓴 파일이 남지 않는다. 권한은 `0600` 이다.
- 개인 파일의 값은 한 줄 표(`runner = { codex = "…" }`), `[models.runner]` 표, `[models]` 아래 점 키 꼴을 고칠 수 있다. 그 밖의 꼴이면 고치지 않고 파일에서 직접 고치라고 알린다.
- 보드 파일이 `project` 만 정하고 `profile` 을 정하지 않으면 고를 수 없다.

| 계층 | 확인하는 내용 |
| --- | --- |
| L1 설계 | 명세 색인의 ID와 상태. 색인에 없는 초안은 `manual`로 표시할 수 있다 |
| L2 계획 | 분해 잠금, 승인 명세별 작업 항목 ID와 종료 건수 |
| L3 실행 러너 | 작업 공간 준비 · 검사 · 머지 전 정렬, 되돌림 횟수 |
| L3a 단계 역할 | 분석 · 구현 · 전달 · 검증 중 현재 단계, 리뷰와 검증 회차 |
| L4 감독 | 접수 · 승인 · 보안 · 머지 · 대기열, 작업 항목 상태가 없는 질문을 포함한 판정 대기 게이트 |
| L5 기록 | 명세의 `code_sync`와 연결한 ADR · CIR 번호. 참조한 문서의 존재나 내용은 검사하지 않는다 |

진행 중인 요청은 현재 계층 한 곳에서만 센다. 명세와 게이트는 따로 센다. 예를 들어 L3a에서 검증하는 항목에 질문이 있으면 L4의 판정 대기 목록에도 질문이 보인다. 계층별 현황은 프로젝트 전체를 보고, Run 선택은 Orca Run 화면에만 적용된다.

다음 파일은 할 일 앱의 L4 감독 화면으로 열린다.

```json
{ "view": "layers", "layer": "L4", "refreshSeconds": 30,
  "profile": "~/work/todo-app/.agent-workflow/profile.toml",
  "manual": [{ "title": "자료를 기다리는 일", "layer": "L4", "label": "자료 대기", "note": "…", "tags": ["…"] }] }
```

- 진행 중 표: 행마다 지나온 층(✓) · 지금 층 · 다음 층(점선)과 막힌 것.
  1. 작업 항목 상태(`<state_dir>/items/*.json`, state/v1): `stage` 로 층을 정한다. analyze · implement · ship · verify → L3a, workspace · checks · align → L3, intake · approval · security · merge → L4. `spec_ref` 가 있으면 L1 · L2 를 지났다.
  2. 상태가 없는 열린 Task는 L4에 표시한다. 게이트를 담는 `gate` Task는 대기열에서 뺀다. inline은 상태 폴더에서 최근 Run 5개를 읽는다. 목표 첫 낱말이 다른 프로젝트 이름이면 건너뛴다. Orca는 첫 낱말이 `aw:<project.name>`인 Run의 Task와 게이트를 읽는다.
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

프로젝트마다 보드 파일을 하나씩 두면 탭마다 다른 프로젝트를 볼 수 있다. 상태 표시줄은 플러그인 설정의 대상만 본다. 플러그인 설정의 `orchestrator`가 `auto`이면 profile에 지정한 종류를 따른다. 보드 파일은 종류를 직접 지정할 수 있다.

`orchestrator`:

| 값 | Task · 게이트를 읽는 곳 |
| --- | --- |
| `inline` | 계층별 현황과 감독 현황에서 `<state_dir>/runs`만 읽는다. Orca Run 화면과 상태 표시줄에서는 Orca Run을 조회하지 않는다 |
| `orca` | 목표의 첫 낱말이 `aw:<project.name>` 인 orca Run 만 |
| `auto`(기본) | `<state_dir>/runs`, 그리고 프로젝트 이름이 있으면 orca Run 도. 감독 현황은 orca Run 을 먼저 찾고, 없으면 가장 최근 inline Run 을 읽는다 |

## 프로젝트 보드 열기

1. Settings → Plugins → Agent Workflow Board에서 `profile`을 대상 프로젝트의 profile.toml 경로로 지정한다.
2. 명령 팔레트에서 Agent Workflow Board: 보드 열기를 실행하거나 상태 표시줄의 보드 항목을 누른다. 활성화된 보드가 여러 개이면 Settings의 Plugins에서 하나를 활성화한 상태로 둔다.
3. 계층별 현황에서 원하는 카드를 누른다. 기존 파일이 Run으로 열려도 같은 탭에서 계층별 현황을 선택할 수 있다.

파일이 워크스페이스 밖에 있으면 orca 가 그 폴더를 폴더 워크스페이스로 사이드바에 추가한다. 보드는 보드 파일을 고치지 않는다.

## 보드 파일

| 키 | 기본값 | 뜻 |
| --- | --- | --- |
| `view` | 새 파일 `layers` | `run` · `layers` · `supervision`. `view`와 `layer`가 모두 없으면 `run` |
| `supervisionLayout` | `sections` | 감독 현황의 처음 배치. `sections`(한 페이지에 모든 러너) · `tabs`(러너마다 탭 하나) |
| `layer` | 전체 계층 | `L1` · `L2` · `L3` · `L3a` · `L4` · `L5`. `view`를 생략하면 선택한 계층부터 연다 |
| `run` | `auto` | Run 보기와 감독 현황의 Run. 같은 프로젝트의 Run ID 또는 자동 선택 |
| `refreshSeconds` | `run` 10 · `supervision` 15 · `layers` 30 | 5~600 |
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

orca 플러그인 API 에는 Run · Task · 게이트 조회가 없다. 그래서 워커(`src/worker.ts`)가 orca CLI 를 직접 부른다. `src/cli.ts` 의 허용 목록 밖 명령은 프로세스를 띄우기 전에 거부한다. 판정을 제출할 때는 대상 Run에 고정 알림을 보낸다. 게이트 처리는 감독이 한다.

| 화면 | 명령 |
| --- | --- |
| Run 목록 · 선택 | `orchestration run-list`, `run-show --full` |
| 워커 카드 | `task-list --full` 의 dispatched Task, `worker-list`, `worker-show`, `terminal read --limit N` |
| 게이트 | `gate-list --status pending --full`, 판정 요청을 저장한 뒤 `orchestration send`로 감독에게 알림 |
| 감독 카드 | 영수증의 `new_session` → `agent show`. 영수증이 없으면 `agent list` |
| 감독 현황의 러너 · 게이트 | Run 보기와 같은 명령. 터미널 출력은 읽지 않는다 |
| 감독 현황의 메시지 | `inbox --run <run> --limit 300 --full`. 워커와 Task 의 연결 · 감독 처리 표시는 `<state_dir>/orca-ledger.json` |
| 감독 현황의 감독 세션 | 감독 카드와 같다. 못 찾았거나 인계 뒤에 다른 채팅이 러너에게 메시지를 보냈으면 그 메일의 보낸 쪽 세션 → `agent show` |
| 터미널 열기 | `terminal switch` |
| 감독 세션으로 이동 | `worktree activate --worktree id:<worktreeId>` |
| 보드 열기 | `plugin list`에서 설치 식별자를 찾고 `plugin open --editor`로 파일 열기 |
| 층 보기 PR 상태 | `gh pr view <번호> -R <repo> --json number,state,mergedAt` |

- CLI 프로세스 하나가 Electron(약 75MB)이라 orca · gh 를 합쳐 동시에 4개까지만 띄운다.
- 같은 Run 의 스냅샷 요청이 3초 안에 겹치면 한 번만 만든다. 감독 현황도 같다.
- Run과 워커 목록은 한 쪽에 최대 100행씩 읽는다. 다음 쪽이 있으면 이어 읽는다. 커서가 반복되거나 50쪽 안에 끝나지 않으면 해당 목록을 조회 실패로 표시한다.
- 감독 현황은 스냅샷 하나를 만드는 동안 같은 CLI 호출(`task-list` · `worker-list`의 같은 쪽)을 한 번만 한다.
- inline Run 의 감독 현황은 `<state_dir>/runs/<run>` 의 `run.json` · `tasks` · `workers` · `messages` · `gates` 파일을 읽고 Orca CLI 를 부르지 않는다.
- `task-list` 를 읽지 못하면 Run 보기는 이전 화면을 그대로 두고 오류를 위에 보인다.

## 제한

- 워커 카드의 터미널은 텍스트 스냅샷이다. 카드 안에서 입력할 수 없다.
- orca 는 오케스트레이션 이벤트를 플러그인에 주지 않는다. 보드는 주기 갱신과 `agent.status.changed` 로 다시 읽는다.
- 러너 워커 안의 단계 역할(서브에이전트) 진행은 orca 가 모른다. 카드에는 터미널 마지막 줄로만 보인다. 층 보기는 state/v1 `stage` 로 보인다.
- CLI JSON 모양은 orca 판이 바뀌면 달라질 수 있다. 확인한 판: orca 1.4.288. `inbox` 는 1.4.312 에서 확인했다.
- 감독이 `reply` · `send` 명령으로 보낸 메일에는 보낸 세션이 없다. 그래서 영수증 없이 다시 연 감독 세션은, 채팅에서 러너에게 바로 메시지를 보낸 적이 있을 때만 찾는다.
- 감독 현황은 Run 의 최근 메일 300개에서 메시지를 찾는다. 그보다 앞선 메시지는 보이지 않는다.
- 감독 세션으로 이동은 워크스페이스를 띄운다. 채팅 탭을 고르는 명령이 없어 탭은 사람이 고른다.
- 개인 덮어쓰기는 profile.toml 옆의 `profile.local.toml` 만 읽는다. profile/v1 이 함께 찾는 메인 체크아웃의 개인 파일과 `AW_PROFILE_LOCAL` 은 읽지 않는다. 그 값이 필요하면 보드 파일이나 설정에 직접 적는다. 계층별 런타임과 모델, effort도 같다. profile 이 워크트리 안에 있으면 보드가 고친 값은 그 워크트리에만 적용되고, `AW_PROFILE_LOCAL` 을 쓰면 그 파일의 값이 보드가 고친 값을 이긴다.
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
| `src/layers.ts` · `src/layers/schema.ts` | 계층별 집계와 화면에서 공유하는 자료 구조 |
| `src/layers/sources.ts` | 파일 · inline · Orca · PR 조회와 형식 변환 |
| `src/layers/specs.ts` | L1 명세 · L2 작업 항목 연결 · L5 기록 |
| `src/layers/items.ts` | L3 러너 · L3a 단계 역할 · L4의 현재 단계, 종료 항목 |
| `src/layers/supervision.ts` | L4의 판정 대기 질문과 대기열 |
| `src/supervision.ts` | 감독 현황 스냅샷. ledger 표 · Orca 메일 · inline 메시지 파일 읽기 |
| `src/cli.ts` | orca · gh 허용 목록과 동시 실행 제한 |
| `src/model-settings.ts` · `src/model-files.ts` | 계층별 런타임 · 모델 · effort 읽기, 선택지, 개인 파일 한 칸 고치기 |
| `src/worker.ts` | 요청 처리 · 캐시 · 상태 표시줄 |
| `editor/config.ts` · `editor/board.ts` | 보드 파일 해석, 보기 전환과 갱신 |
| `editor/layers.ts` · `editor/run.ts` · `editor/ui.ts` | 계층별 현황, Run 화면, 공통 화면 요소 |
| `editor/supervision.ts` | 감독 현황의 감독 세션 줄, 러너 섹션, 섹션 · 탭 전환 |
| `editor/models.ts` | 계층 카드의 요약과 계층 상세의 런타임 · 모델 · effort 선택 상자 |
| `editor/styles.ts` | Orca 테마와 화면 너비에 따라 달라지는 보드 스타일 |
