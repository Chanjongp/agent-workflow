# agent-workflow

사람의 요청 하나를 설계 → 계획 → 구현 → 전달 → 검증 → 머지까지 잇는 계층형 에이전트 워크플로와, 그 진행 상태를 보는 Orca 보드다.

## 왜 만들었나

에이전트 개발 도구는 빠르게 바뀐다. 오늘 쓰는 명세 도구 · 오케스트레이터 · 런타임보다 나은 오픈소스가 계속 나온다. 도구를 바꿀 때마다 워크플로 전체를 다시 짜면, 그 시간만큼 제품 개발에 집중하지 못한다.

이 저장소는 도구를 바꿔도 워크플로의 뼈대가 그대로 남게 만든다.

- **바뀌지 않는 것:** 계층(설계 · 계획 · 실행 · 감독 · 기록), 계층 사이를 넘기는 계약 16개, 사람이 개입하는 지점(결정 · 구현 승인 · 보안 확인 · 머지), 기록 형식(명세 · ADR · CIR).
- **바꿔 끼우는 것:** 도구마다 다른 부분은 어댑터 하나에 가둔다. 새 도구를 쓰려면 그 종류의 계약을 지키는 어댑터 폴더를 하나 더하고, 프로젝트의 `profile.toml` 에서 종류 값만 바꾼다.

| 바꿔 끼우는 것 | 지금 쓰는 것 | 어댑터 폴더 | 지키는 계약 |
| --- | --- | --- | --- |
| 명세 기반 설계 원본 | [EGM](https://github.com/google/elephant-goldfish-model) · 마크다운 PRD | `adapters/design-source/` | `spec/v1` |
| 오케스트레이터 | Orca(메인) · 같은 세션 안에서 돌리는 `inline` | `adapters/orchestrator/` | `backend/v1` |
| 에이전트 런타임 | Claude Code · Codex | `adapters/runtime/` | `runtime/v1` |
| 작업 항목 트래커 | 로컬 마크다운 · GitHub | `adapters/tracker/` | `tracker/v1` |

예를 들어 EGM 보다 나은 명세 도구가 나오면 `adapters/design-source/<새 도구>/` 에 변환기를 더한다. 변환 결과가 `spec/v1` 을 지키면 계획 · 실행 · 감독 · 기록 계층은 고치지 않는다. Orca 대신 다른 오케스트레이터를 쓸 때도 `backend/v1` 을 지키는 어댑터를 더하고 `orchestrator.kind` 만 바꾼다.

이 경계를 지키는 규칙은 [ADR 0019](docs/adr/0019-distribution-and-core-boundary.md)(core · 확장 · 사용자 값)와 [CONTRIBUTING.md](CONTRIBUTING.md)에 있다.

## Orca 보드 사용하기

**Agent Workflow Board**는 같은 탭에서 계층별 현황과 Orca Run, [감독 현황](.orca-plugin/README.md#감독-현황)을 보여 준다. [계층 카드](.orca-plugin/README.md#층-보기)를 누르면 설계 명세, 작업 항목 연결, 러너와 단계 역할, 판정 대기 게이트, 기록을 따로 볼 수 있다. 프로젝트마다 `profile.toml`을 연결하고 같은 플러그인을 쓴다.

[설치와 샘플 열기](.orca-plugin/README.md#설치와-샘플-열기)의 순서대로 폴더에서 플러그인을 설치하고 합성 데이터가 담긴 보드를 열 수 있다. 샘플은 Orca 데스크톱 · Orca CLI · Python 3.13(최소 3.11)으로 실행한다.

## 에이전트 워크플로

사람의 요청 하나를 설계 → 계획 → 구현 → 전달 → 검증 → 머지까지 잇는다. 프로젝트마다 다른 설정과 도구는 profile과 어댑터로 연결한다.

![계층 그림](docs/diagrams/layers.png)

## 한눈에 보기

| 계층 | 하는 일 | 스킬 |
| --- | --- | --- |
| L1 설계 | 설계가 필요한지 판정하고, 외부 설계 산출물을 명세(`spec/v1`)로 바꿔 번호를 붙인다 | `design-intake` |
| L2 계획 | 명세의 단계를 작업 항목(`work-item/v1`)으로 나눈다 | `plan-decompose` |
| L3 실행 러너 | 작업 항목 하나의 단계를 잇는다: 상태 · 되돌림 · 검사 게이트 · 리뷰 자동 판정 · 머지 전 정렬 | `run-item` |
| L3a 단계 역할 | 한 단계만 한다: analyze · implement · ship · verify | `stage-*` + `roles/` |
| L4 감독 | 경로 · 판단 슬롯 · 게이트 인박스 · 승인 · 보안 · 머지 · 인계 · 생존 감시 | `supervise` |
| L5 기록 | ADR(구조 결정) · CIR(변경 의도) 판정과 번호, 명세와 코드의 어긋남(drift) 판정, 판정된 게이트로 자동 판정 정책 재생 · 검증기 후보 제안 | `record-adr` · `record-cir` · `record-drift` · `record-eval` |

- 사람은 **결정 · 구현 승인 · 보안 확인 · 머지**에서만 개입한다.
- 계층 사이는 대화가 아니라 **계약 16개**로 넘긴다([contracts/README.md](contracts/README.md)).
- 프로젝트마다 다른 값은 `profile/v1` 하나에 모은다(`.agent-workflow/profile.toml`).
- 도구마다 다른 기능은 어댑터 뒤에 둔다.

## 읽는 순서

1. [docs/overview.md](docs/overview.md) — 계층 · 경로 · 한 작업 항목의 흐름 · 가로 공통 규칙 · 리뷰 자동 판정 · 머지 전 정렬
2. [contracts/README.md](contracts/README.md) — 계약 16개 색인
3. [skills/supervise/SKILL.md](skills/supervise/SKILL.md) → [skills/run-item/SKILL.md](skills/run-item/SKILL.md) → `skills/stage-*` — 실제 절차
4. [docs/cli.md](docs/cli.md) — 스킬이 부르는 결정적 명령(`aw`)
5. [docs/adr/](docs/adr/README.md) — 이 저장소의 설계 결정

## 최소 구성

계약 16개를 다 알아야 쓰는 것은 아니다. 작업 항목 하나를 사람이 지켜보며 돌리는 최소 구성은 계약 6개다.

`profile` → `work-item` → `role-input` → `stage-report` → `state` → `ledger`

설계 층(`spec`), 게이트 인박스(`gate` · `dispatch` · `backend`), 인계(`handoff`)는 규모가 커질 때 더한다.

## 구현 범위

| 종류 | 구현 | 문서(대응표)만 |
| --- | --- | --- |
| 오케스트레이터 | `inline` — 같은 세션이 감독 · 러너, 역할은 서브에이전트. `orca` — 러너를 따로 워커 세션으로 띄운다([ADR 0013](docs/adr/0013-orca-orchestrator.md)) | — |
| 런타임 | `claude-code` · `codex` — 역할 정의 생성, 역할 실행 · 재개, 컨텍스트 측정, 쓰기 가드 훅 | — |
| 트래커 | `local` — 작업 항목 · 기록 · 전달물을 마크다운 파일과 로컬 Git으로 관리. `github` — 이슈 생성과 본문 · 상태 갱신, PR 생성 · 리뷰 기록 · CI 조회를 지원 | [GitHub 지원 범위](adapters/tracker/github/README.md#구현-범위) |
| 설계 원본 | `egm` · `markdown-prd` 변환기 | — |

UI 디자인 경로(시안 여러 개 → 채택 → 캡처 확인)는 v2 다([ADR 0007](docs/adr/0007-ui-design-route-later.md)).

## 워크플로 연결하기

Python 3.13(최소 3.11)과 Git이 필요하다. 설치 방식은 두 가지다([ADR 0019](docs/adr/0019-distribution-and-core-boundary.md)). 한 프로젝트에서 두 방식을 같이 쓰지 않는다.

| 방식 | 맞는 사람 | 스킬 이름 |
| --- | --- | --- |
| 런타임 플러그인 | 런타임 하나를 쓰는 사람 | `agent-workflow:supervise` 꼴 |
| 체크아웃 하나 + 프로젝트 링크 | 런타임 둘을 같이 쓰는 사람, 이 저장소를 고치는 사람 | `supervise` 꼴 |

### 기존 워크플로 이관

[migrate-workflow](skills/migrate-workflow/SKILL.md)는 일하는 방식과 그동안 쌓인 프로젝트 지식을 함께 옮긴다. 세션 대화, 서브에이전트의 보고, 기존 스킬, 코드 이력을 대조해 [명세와 ADR·CIR 초안을 재구성](skills/migrate-workflow/references/reconstruct.md)한다. 이미 연결한 프로젝트에서는 현재 설정과 다른 부분만 제안한다.

예를 들어 `migrate-workflow로 작업 감독 스킬과 관련 세션을 이관해 줘. 검증 순서를 유지할 수 있는지 확인하고, 설계 결정과 변경 의도는 초안까지만 복원해 줘.`라고 요청한다. 플러그인에서는 `agent-workflow:migrate-workflow`로 부른다.

### 런타임 플러그인

GitHub 저장소(또는 복제한 폴더 경로)를 마켓플레이스로 등록하고 설치한다. Codex 플러그인은 모든 프로젝트에 적용된다.

```sh
# Claude Code — 프로젝트 폴더에서
claude plugin marketplace add Chanjongp/agent-workflow
claude plugin install agent-workflow@agent-workflow --scope project
# Codex
codex plugin marketplace add Chanjongp/agent-workflow
codex plugin add agent-workflow@agent-workflow
```

설치를 실제 세션으로 확인한 것은 로컬 폴더 등록뿐이다. GitHub 주소로 등록하는 경로는 공개 뒤 확인한다.

그다음 대상 프로젝트에서 런타임을 열고 `agent-workflow:setup-project` 스킬로 profile · 역할 정의 · 훅을 만든다. 플러그인을 업데이트한 뒤에는 `setup-project update` 로 역할 정의와 훅을 다시 만든다.

### 체크아웃 하나 + 프로젝트 링크

아래 예시는 Claude Code 런타임을 사용한다. 저장소 루트에서 `project_dir`을 사용할 프로젝트 경로로 정한다.

```sh
export AW_HOME="$PWD"
project_dir=/path/to/project
# 기존 profile이 없는 프로젝트에 설정 예시를 복사한다.
cp -Rn examples/sample-project/.agent-workflow "$project_dir/"
python3.13 scripts/link-skills.py "$project_dir" --runtime claude-code
python3.13 scripts/aw.py --profile "$project_dir/.agent-workflow/profile.toml" agents gen --runtime claude-code --target "$project_dir"
python3.13 scripts/aw.py --profile "$project_dir/.agent-workflow/profile.toml" profile check
```

위 명령 대신 `setup-project` 스킬에 맡길 수 있다. 에이전트에게 [skills/setup-project/SKILL.md](skills/setup-project/SKILL.md) 를 따라 대상 프로젝트를 연결하라고 하면, 준비물 확인 · profile 초안(사람이 확인한 것만 쓴다) · 링크 · 역할 정의 생성 · 검사를 차례로 한다. Orca 보드도 사용하려면 `setup-project board <프로젝트 경로>` 를 요청한다. 보드 설치와 profile 설정, 명령 팔레트에서 여는 방법을 안내한다. 한 번 연결한 프로젝트에서는 `setup-project update` 로 체크아웃의 태그를 바꾼 뒤 링크와 역할 정의를 다시 맞춘다.

그다음 대상 프로젝트에서 Claude Code 를 열고 `supervise` 스킬로 요청을 넘긴다. 작업 항목 하나만 돌릴 때는 `run-item` 스킬을 쓴다.

처음 연결할 때는 `setup-project` 에서 계층별 기본 런타임과 모델, effort를 고를 수 있다. 이미 연결했다면 `setup-project models` 로 바꾼다. `runtime.targets = ["claude-code", "codex"]` 는 두 런타임에 스킬과 단계 역할을 연결한다. Orca 보드에서도 [계층별 기본 런타임과 모델](.orca-plugin/README.md#계층별-모델과-effort)을 바꿀 수 있다. 계층별 설정이 없으면 첫 런타임을 쓴다. [계층별 세션 열기](docs/cli.md#계층별-세션-열기) · [Codex 설치 확인](adapters/runtime/codex/README.md#설치와-업데이트).

## 확인

```sh
python3.13 -m unittest discover -s tests
python3.13 scripts/validate.py state examples/sample-board/state/items/W-0001.json
```

CI 는 같은 검사와 호환성 테스트를 Python 3.11 · 3.12 · 3.13 에서 돌린다. 기여 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md) 에 있다.

[검증 가이드](docs/verification/README.md)에서 샘플 보드와 플러그인 검사 절차를 확인한다.

## 폴더

| 폴더 | 담는 것 |
| --- | --- |
| `contracts/` | 계약 문서 · 정상/위반 예시 · schema |
| `skills/` | 계층 스킬 11개와 설치 · 이관 스킬 `setup-project` · `migrate-workflow`(Agent Skills 형식) |
| `roles/` | 단계 역할 정의 5개(런타임 중립) |
| `adapters/` | 오케스트레이터 · 런타임 · 트래커 · 설계 원본 어댑터 |
| `styles/` | style pack(`ko-ste-lite` 기본, `plain-en`) |
| `templates/` | 명세 · ADR · CIR · 작업 항목 템플릿 |
| `scripts/` | `aw` 실행기 · `aw` CLI 와 `awf` 패키지(표준 라이브러리 Python, 최소 3.11) · 호환성 기준선 생성 |
| `.claude-plugin/` · `.codex-plugin/` · `.agents/plugins/` | 런타임 플러그인 매니페스트와 마켓플레이스 목록([ADR 0021](docs/adr/0021-plugin-manifests-and-aw-location.md)) |
| `tests/` | 단위 · 계약 예시 · 호환성 테스트. 기준선은 `tests/compat/baseline/` |
| `examples/sample-project/` | 종단 확인용 작은 프로젝트와 시나리오 입력 |
| `examples/sample-board/` | 계정이나 Run 없이 열어 볼 수 있는 보드와 합성 상태 |
| `docs/` | 개요 · CLI · ADR · 조사 · 검증 기록 · 그림 |
| `.orca-plugin/` | orca 보드 플러그인(Run · 워커 · 게이트, 작업 항목별 층). profile 로 대상 프로젝트를 정한다([ADR 0014](docs/adr/0014-orca-board-plugin.md)) |

## 라이선스

[MIT](LICENSE) 조건으로 배포한다. 그림에 포함된 외부 자산의 조건은 [외부 자산 고지](THIRD_PARTY_NOTICES.md)에 모아 두었다.
