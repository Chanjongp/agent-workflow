# 이 저장소의 설계 결정(ADR)

| 번호 | 제목 | 상태 |
| --- | --- | --- |
| [0001](0001-scope-one-executable-path.md) | 실행 경로 하나만 구현한다 | 일부 대체됨(→ 0013, 0019, 0024) |
| [0002](0002-korean-docs-ascii-markers.md) | 문서는 한국어, 계약 표지는 ASCII | 승인 |
| [0003](0003-single-knowledge-dir.md) | 지식 저장소는 `knowledge_dir` 하나 | 승인 |
| [0004](0004-toml-profile.md) | 프로젝트 설정은 TOML | 승인 |
| [0005](0005-agents-md-entry.md) | 진입 문서는 AGENTS.md | 승인 |
| [0006](0006-stdlib-validators.md) | 검증기는 표준 라이브러리 Python | 승인 |
| [0007](0007-ui-design-route-later.md) | UI 디자인 경로는 v2 | 승인 |
| [0008](0008-state-keyed-by-work-item.md) | 상태는 작업 항목 ID 로 찾는다 | 승인 |
| [0009](0009-change-without-work-item.md) | 작업 항목 없이도 전달물을 만든다 | 승인 |
| [0010](0010-change-intent-records.md) | L5 기록은 ADR 과 변경 의도 기록(CIR) 두 가지 | 승인 |
| [0011](0011-personal-profile-override.md) | 개인 값은 profile.local.toml 로 덮어쓴다 | 승인 |
| [0013](0013-orca-orchestrator.md) | orca 오케스트레이터 어댑터를 구현한다 | 승인 |
| [0014](0014-orca-board-plugin.md) | orca 보드 플러그인을 저장소 안 `.orca-plugin/` 에 둔다 | 일부 대체됨(→ 0026, 0027, 0036) |
| [0015](0015-github-tracker-write-adapter.md) | github 트래커 쓰기 어댑터 1단계를 구현한다 | 승인 |
| [0016](0016-handoff-hook.md) | 인계 측정을 런타임 훅으로 강제한다 | 승인 |
| [0017](0017-screen-draft-earlier.md) | 화면 초안 대조를 implement · review 로 앞당긴다 | 승인 |
| [0018](0018-public-board-preparation.md) | Orca 보드 공개 준비와 첫 실행 범위를 정한다 | 승인 |
| [0019](0019-distribution-and-core-boundary.md) | 공개 저장소 하나로 배포하고 core · 확장 · 사용자 값의 경계를 정한다 | 승인 |
| [0020](0020-python-support-and-ci.md) | 지원 Python 판과 CI · 호환성 기준선을 정한다 | 일부 대체됨(→ 0023) |
| [0021](0021-plugin-manifests-and-aw-location.md) | 플러그인 매니페스트를 두고, 스킬이 aw 를 찾는 법과 설치 겹침 감지를 정한다 | 승인 |
| [0022](0022-layer-model-settings.md) | 설치에서 계층별 모델과 effort 를 고른다 | 적용 |
| [0023](0023-linux-ci-runners.md) | CI 검사 행렬을 Linux 에서 돌린다 | 적용 |
| [0024](0024-codex-runtime.md) | Codex 단계 역할을 독립 세션으로 실행한다 | 적용 |
| [0025](0025-followup-gates.md) | 후속 작업 누락을 찾고 인박스에서 재개한다 | 적용 |
| [0026](0026-board-gate-decisions.md) | Orca 보드의 사용자 판정을 Run에 연결한다 | 적용 |
| [0027](0027-board-model-settings.md) | Orca 보드에서 계층별 모델과 effort 를 고른다 | 적용 |
| [0028](0028-change-review.md) | 전달물을 만든 뒤 Claude 가 리뷰하고 코멘트를 단다 | 적용 |
| [0029](0029-layer-runtimes.md) | 계층마다 기본 런타임을 고른다 | 적용 |
| [0030](0030-board-free-text.md) | 보드에서 게이트에 직접 답한다 | 적용 |
| [0031](0031-workflow-handoffs.md) | 실행 결과와 감독 판정을 함께 조회한다 | 적용 |
| [0032](0032-github-issue-creation.md) | GitHub 이슈를 만들고 중단 뒤에 생성 기록을 확인한다 | 적용 |
| [0033](0033-tracker-publish-policy.md) | 원격 게시 글을 검사하고 담당자와 보드, 작성 규칙을 설정한다 | 승인 |
| [0034](0034-gate-eval-and-host-bindings.md) | 판정된 게이트로 자동 판정 정책을 재생하고, 정기 실행은 교체할 수 있는 호스트 바인딩으로 붙인다 | 승인 |
| [0035](0035-review-gate-round-and-origin.md) | R 게이트에 리뷰 회차와 출처를 남긴다 | 승인 |
| [0036](0036-board-supervision-view.md) | Orca 보드에 감독 현황 보기를 더한다 | 승인 |
| [0037](0037-bottleneck-metrics.md) | 남은 기록으로 병목을 재고, 다시 받기 횟수를 상태에 센다 | 승인 |

0012 는 비어 있는 번호다.

형식: 맥락 → 결정 → 결과 → 검토한 대안. 결정을 바꿀 때는 새 ADR 을 쓰고 옛 ADR 의 상태를 `대체됨(→ 번호)` 으로 바꾼다.
