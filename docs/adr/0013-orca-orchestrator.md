# 0013 orca 오케스트레이터 어댑터를 구현한다

- 상태: 승인 · 2026-12-11 · [0001](0001-scope-one-executable-path.md) 결정 2 · 3 을 오케스트레이터에 한해 일부 대체한다

## 맥락

[0001](0001-scope-one-executable-path.md) 은 실행 가능한 구현을 inline 오케스트레이터 하나로 정했다. inline 에서는 감독 세션이 러너가 된다. 그래서 한 번에 러너 하나만 돌고, 감독이 러너를 기다리는 동안 다른 요청을 받지 못한다. 실제로 여러 작업 항목을 병렬로 돌리려면 러너를 따로 세션으로 띄우고, 감독은 턴을 끝낸 뒤 메시지로 깨어나야 한다. orca 는 이 일을 하는 오케스트레이터이고, 대응표 문서(`adapters/orchestrator/orca/README.md`)는 이미 있었다.

## 결정

1. orca 오케스트레이터 어댑터를 구현한다. backend/v1 연산은 `adapters/orchestrator/orca/adapter.py` 가 orca CLI 로 낸다(명령 대응표는 어댑터 README).
2. orca 위에서 새 세션을 띄우는 runtime/v1 연산(`launch_session` · `session_state` · `close_session`)은 오케스트레이터 어댑터가 낸다(`adapters/orchestrator/orca/session.py`). 런타임 어댑터는 orca 탭을 열 수 없기 때문이다. 어느 쪽이 내는지는 `scripts/awf/session.py` 가 profile `orchestrator.kind` 로 고른다.
3. 같은 orca 에 다른 도구의 Run 이 있을 수 있다. 이 워크플로의 Run 은 objective 첫 낱말을 `aw:<project.name>` 으로 쓰고, 그 접두어의 Run 만 읽는다.
4. 생존 감시는 백엔드와 무관한 감시 프로세스(`aw health --watch`)로 둔다. orca 워커는 보고 없이 멈출 수 있고, 그러면 감독을 깨우는 메시지가 오지 않기 때문이다.
5. 런타임(Codex)과 트래커(github)는 0001 그대로 대응표 문서만 둔다.

## 결과

- 감독이 러너를 orca 워커로 띄우고 턴을 끝낼 수 있다. 판단 슬롯 안에서 러너 여러 개가 동시에 돈다.
- orca 의 공개되지 않은 동작에 기대는 곳이 생긴다. 채팅 탭 닫기는 앱 런타임 RPC 를 부르고(`chat-close.js`), 실패하면 사람이 닫는다(`CLOSED=manual`). 대응표와 실측 결과는 어댑터 README 에 남긴다.
- 테스트는 가짜 orca CLI(`adapters/orchestrator/orca/tests/fake_orca.py`)로 돈다. 실제 orca 와의 차이는 어댑터 README 의 시험 Run 결과에 적고, 가짜 CLI 를 그 결과에 맞춘다.
- inline 은 그대로 기본값이다. profile `orchestrator.kind = "orca"` 일 때만 orca 를 쓴다.

## 검토한 대안

- inline 만 유지: 병렬 실행을 못 한다. 감독이 러너 하나를 기다리는 동안 다른 요청 · 게이트 판정이 밀린다.
- 런타임 어댑터에 orca 탭 띄우기를 넣기: 런타임(Claude Code · Codex)마다 같은 orca 코드가 중복된다. 탭은 오케스트레이터의 것이다.
