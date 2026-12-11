# CHANGELOG

워크플로와 Orca 보드는 버전을 따로 올린다([ADR 0019](docs/adr/0019-distribution-and-core-boundary.md)).

| 대상 | 태그 | 버전 원본 |
| --- | --- | --- |
| 워크플로 | `v<x.y.z>` | `.claude-plugin/plugin.json` · `.codex-plugin/plugin.json` |
| Orca 보드 | `board-v<x.y.z>` | `.orca-plugin/orca-plugin.json` |

`0.x` 동안에는 minor 버전에서 core 를 깨는 변경을 할 수 있다. 그 변경은 이 파일에 옮기는 방법과 함께 쓴다.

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
