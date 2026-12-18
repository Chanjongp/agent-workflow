# CHANGELOG

워크플로와 Orca 보드는 버전을 따로 올린다([ADR 0019](docs/adr/0019-distribution-and-core-boundary.md)).

| 대상 | 태그 | 버전 원본 |
| --- | --- | --- |
| 워크플로 | `v<x.y.z>` | `.claude-plugin/plugin.json` · `.codex-plugin/plugin.json` |
| Orca 보드 | `board-v<x.y.z>` | `.orca-plugin/orca-plugin.json` |

`0.x` 동안에는 minor 버전에서 core 를 깨는 변경을 할 수 있다. 그 변경은 이 파일에 옮기는 방법과 함께 쓴다.

## 다음 워크플로 릴리스

- 병목 측정을 더한다: `aw metrics [key …]` 가 상태 · ledger · 게이트 스냅숏 · 사용량 기록을 읽어 게이트 대기, 되돌림, 다시 받기, 단계별 시간, 토큰을 낸다. state/v1 선택 칸 `reasks` 를 더하고, 러너가 `NEXT=reask` 를 낼 때 그 값을 올린다. 기존 상태 파일은 그대로 유효하다([ADR 0037](docs/adr/0037-bottleneck-metrics.md)).
- orca 어댑터가 `run open` · `run use` 때 감독 세션을 `orca-ledger.json` 의 `coordinators` 에 남긴다. 보드의 감독 현황이 이 기록으로 감독 세션을 찾는다([ADR 0036](docs/adr/0036-board-supervision-view.md)).
- R 게이트에 리뷰 회차와 출처를 남긴다: gate/v1 선택 칸 `review_round` · `origin`(review 게이트에만), 카드 줄 `CARD review`, `aw card --origin [--review-round]`. 러너 절차(review-triage · 코멘트 후속)가 표지를 넘긴다. 기존 게이트 레코드는 그대로 유효하다([ADR 0035](docs/adr/0035-review-gate-round-and-origin.md)).
- 게이트 eval 과 검증기 후보 제안을 더한다: `aw eval gates|pool|show|candidates add`, 확장 스킬 `record-eval`, 판정 정책 `runner.TriagePolicy`(기본값은 지금 표와 같다)([ADR 0034](docs/adr/0034-gate-eval-and-host-bindings.md)).
- 정기 실행을 호스트 바인딩으로 붙인다: profile `eval.bindings`(개인 파일에도 쓸 수 있다), `aw eval bind plan|apply`, 호스트 어댑터 `orca-bot` · `cron`. 기존 profile 은 그대로 쓴다.
- GitHub 트래커가 PR 을 만들 때도 `tracker.github.assignees` 로 담당자를 지정한다. 지정에 실패하면 PR 은 그대로 두고 `WARN=assignee-partial` 로 알린다([ADR 0033](docs/adr/0033-tracker-publish-policy.md)).

## 다음 보드 릴리스 (board-v0.1.3)

- 감독 현황 보기를 더한다. 감독 세션 한 줄과 러너별 섹션(현재 단계 · 최근 ledger · 감독과 주고받은 메시지 · 대기 중인 게이트 · 터미널 열기)을 보인다. 섹션 보기와 탭 보기를 바꿀 수 있다([ADR 0036](docs/adr/0036-board-supervision-view.md)).
- 보드 파일에 `view: "supervision"` 과 `supervisionLayout`(`sections` · `tabs`)을 더했다. 기존 보드 파일은 그대로 열린다.
- Orca CLI 허용 목록에 읽기 명령 `orchestration inbox` 를 더했다. 보드는 메일을 처리됨으로 바꾸거나 보내지 않는다.
- 샘플 보드에 러너 하나의 Task · 워커 · 메시지 · 게이트 · ledger 를 더했다. `prepare.py` 는 상태와 작업 폴더를 임시 폴더에 복사한다.

## v0.1.2 — 2026-12-14

`board-v0.1.2` 와 함께 올린다. 이전 워크플로는 `runtime.layers` 가 있는 profile 을 거부하고 보드의 OTHERS 요청을 읽지 못한다. 업데이트한 뒤 대상 프로젝트에서 `setup-project update` 로 역할 정의와 훅을 다시 만든다.

- 계층마다 기본 런타임을 고른다([ADR 0029](docs/adr/0029-layer-runtimes.md)). 기존 profile 은 그대로 쓴다.
- Codex 런타임에서 단계 역할을 독립 세션으로 실행하고 재개한다([ADR 0024](docs/adr/0024-codex-runtime.md)).
- `aw health` 가 다음 작업이 없는 항목을 FOLLOWUP_MISSING 으로 찾는다. 다음 작업에 사람의 승인이나 입력이 필요하면 감독이 continuation 게이트(proceed · defer)를 만든다([ADR 0025](docs/adr/0025-followup-gates.md)).
- 보드에서 낸 게이트 판정 요청을 감독이 `aw gates requests` · `apply-request` · `acknowledge` 로 적용한다. `aw health` 는 접수된 요청을 BOARD_DECISION 으로 알린다([ADR 0026](docs/adr/0026-board-gate-decisions.md)).
- 보드 OTHERS 의 직접 답을 감독이 읽는다. 워커 질문은 묶어서 회신하고, 감독 게이트의 추가 요청은 감독이 확인한다([ADR 0030](docs/adr/0030-board-free-text.md)). 러너 표준 질문은 답이 선택지 번호일 때만 판정으로 기록한다.
- ship 이 전달물을 만든 뒤 새 세션의 Claude 가 전달물을 리뷰하고 지적을 전달물 코멘트로 단다([ADR 0028](docs/adr/0028-change-review.md)).
- 실행 완료 보고에 리뷰 결과를 더했다. 작업 공간의 역할 정의를 먼저 찾고, 완료 보고를 기동한 워커와 연결한다([ADR 0031](docs/adr/0031-workflow-handoffs.md)).
- `aw status` 와 `aw gates history` 로 러너 상태와 감독 판정, 자동 · 위임 판정을 함께 본다. 기존 상태와 완료 보고는 그대로 읽는다.
- GitHub 트래커에서 `aw tracker create` 와 `aw decompose` 로 이슈를 만든다. 명세 단계의 상위 · 선행 관계를 연결하고 중단 뒤에는 생성 기록을 확인한다([ADR 0032](docs/adr/0032-github-issue-creation.md)).
- GitHub 트래커에서 PR 생성, 리뷰 게시, CI 와 파일 조회, 이슈 상태 변경을 지원한다. `aw health` 는 읽지 못한 전달물을 발견으로 알린다.
- `aw checks compare` 로 기준 진단을 대조한다. `aw usage` 로 측정한 세션의 계층별 사용량과 재작업을 확인한다.
- 이관 스킬 `migrate-workflow` 를 더했다. 기존 워크플로와 세션 기록에서 명세 · ADR · CIR 초안을 재구성한다.
- `setup-project` 가 명세 · ADR · CIR 기록 경로를 묻는다. `setup-project board` 로 Orca 보드 설치와 연결을 안내한다.
- 새 세션에 부모 세션 변수(`CLAUDE_CODE_SESSION_ID` · `CODEX_THREAD_ID` · `AW_SESSION`)를 넘기지 않는다.
- 계약 필드 추가: `profile/v1` 에 `runtime.layers` · `change_review` · `tracker.in_progress_label` 과 `models` · `efforts` 의 `change-review` 키, `gate/v1` 에 `continuation` 종류. 기존 profile 과 상태는 그대로 통과한다.

## board-v0.1.2 — 2026-12-14

`v0.1.2` 워크플로와 함께 쓴다. 워크플로와 번호를 맞추려고 `board-v0.1.1` 은 건너뛰었다.

- 보드가 계층별 현황으로 열리고, 같은 탭에서 Orca Run 보기로 바꾼다. 요청은 현재 단계를 맡은 계층에서 한 번만 센다([ADR 0027](docs/adr/0027-board-model-settings.md)).
- 판정 대기 게이트에 YES · NO 를 내면 Run 의 판정 요청으로 저장한다([ADR 0026](docs/adr/0026-board-gate-decisions.md)).
- 판정 대기 목록의 OTHERS 로 직접 답한다([ADR 0030](docs/adr/0030-board-free-text.md)).
- 계층 상세에서 런타임별 모델과 effort 를 고르면 `profile.local.toml` 의 그 칸만 고친다([ADR 0027](docs/adr/0027-board-model-settings.md)).
- 여섯 계층의 기본 런타임을 각각 고른다([ADR 0029](docs/adr/0029-layer-runtimes.md)).
- 샘플 보드에 여섯 계층을 채우는 합성 상태를 더했다.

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
