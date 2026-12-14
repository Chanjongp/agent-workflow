# CHANGELOG

워크플로와 Orca 보드는 버전을 따로 올린다([ADR 0019](docs/adr/0019-distribution-and-core-boundary.md)).

| 대상 | 태그 | 버전 원본 |
| --- | --- | --- |
| 워크플로 | `v<x.y.z>` | `.claude-plugin/plugin.json` · `.codex-plugin/plugin.json` |
| Orca 보드 | `board-v<x.y.z>` | `.orca-plugin/orca-plugin.json` |

`0.x` 동안에는 minor 버전에서 core 를 깨는 변경을 할 수 있다. 그 변경은 이 파일에 옮기는 방법과 함께 쓴다.

## 다음 워크플로 릴리스

- GitHub 트래커에서 `aw tracker create`와 `aw decompose`로 이슈를 만든다. 명세 단계의 상위 · 선행 관계를 연결하고 중단 뒤에는 생성 기록을 확인한다([ADR 0032](docs/adr/0032-github-issue-creation.md)).
- [ADR 0031](docs/adr/0031-workflow-handoffs.md)에 따라 실행 완료 보고에 리뷰 결과를 더했다. 작업 공간의 역할 정의를 먼저 찾고, 완료 보고를 기동한 워커와 연결한다.
- `aw status`와 `aw gates history`로 러너 상태와 감독 판정, 자동 · 위임 판정을 함께 본다. 기존 상태와 완료 보고는 그대로 읽는다.
- GitHub 트래커에서 PR 생성, 리뷰 게시, CI와 파일 조회, 이슈 상태 변경을 지원한다. `aw health`는 읽지 못한 전달물을 발견으로 알린다.
- `aw checks compare`로 기준 진단을 대조한다. `aw usage`로 측정한 세션의 계층별 사용량과 재작업을 확인한다.

## 다음 보드 · 워크플로 릴리스

- Orca 보드에서 여섯 계층의 기본 런타임을 각각 고른다. 기존 profile은 그대로 쓴다. [ADR 0029](docs/adr/0029-layer-runtimes.md)
- 판정 대기 목록의 OTHERS로 직접 답한다. 워커 질문은 묶어서 회신하고, 감독 게이트의 추가 요청은 감독이 확인한다. [ADR 0030](docs/adr/0030-board-free-text.md)
- 두 기능을 쓰기 전에 워크플로와 보드를 함께 업데이트한다. 이전 워크플로는 `runtime.layers`가 있는 profile을 거부하고 OTHERS 요청을 읽지 못한다.

## v0.1.1 — 2026-12-12

- 설치에서 계층별 모델과 effort 를 고른다([ADR 0022](docs/adr/0022-layer-model-settings.md)). `profile/v1` 의 `models` · `efforts` 에 계층 키 `design` · `plan` · `runner` · `supervisor` · `record` 를 더했다(필드 추가, 기존 프로필은 그대로 통과한다).
- `setup-project` 가 처음 연결할 때 계층별 선택을 받는다. 이미 연결했으면 `setup-project models` 로 바꾼다.
- `aw runtime launch_session --layer <계층>` 이 고른 모델과 effort 를 새 세션에 넘긴다. Orca 워커는 `runner` 설정을 쓰고, 작업 등급에 모델이 있으면 그 값이 우선한다.
- 기본 런타임은 `runtime.targets` 의 첫 값이다. 별도 세션은 `--runtime` 으로 고를 수 있다.
- CI 검사 행렬을 Linux 의 Python 3.11 · 3.12 · 3.13 으로 정했다([ADR 0023](docs/adr/0023-linux-ci-runners.md)).

## v0.1.0 — 2026-12-12

첫 공개.

- 계층 L1~L5 스킬 11개와 설치 스킬 `setup-project`, 단계 역할 정의 5개.
- 계약 16개(문서 · schema · 정상/위반 예시)와 표준 라이브러리 검증기.
- `aw` CLI 와 실행기 `scripts/aw`(Python 3.11 이상을 골라 돌린다).
- 어댑터: 오케스트레이터 `inline` · `orca`, 런타임 `claude-code`(codex 는 대응표와 플러그인 감지), 트래커 `local` · `github`, 설계 원본 `egm` · `markdown-prd`.
- 설치: Claude Code · Codex 플러그인 매니페스트와 체크아웃 링크(`scripts/link-skills.py`). 두 방식이 겹치면 알린다([ADR 0021](docs/adr/0021-plugin-manifests-and-aw-location.md)).
- 지원 Python: 최소 3.11, 공식 3.13([ADR 0020](docs/adr/0020-python-support-and-ci.md)).
- CI: 단위 · 계약 예시 · 호환성 테스트를 3.11 · 3.12 · 3.13 에서 돌린다. 호환성 기준선은 이 릴리스로 만든다.

## board-v0.1.0 — 2026-12-12

첫 공개.

- Orca 커스텀 에디터 보드: Run · 워커 · 게이트 보기와 작업 항목별 층(L1~L5) 보기([ADR 0014](docs/adr/0014-orca-board-plugin.md) · [ADR 0018](docs/adr/0018-public-board-preparation.md)).
- 합성 상태가 담긴 샘플 보드(`examples/sample-board/`).
