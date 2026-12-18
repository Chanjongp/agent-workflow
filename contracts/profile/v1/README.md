# profile/v1 — 프로젝트 설정

- 상태: v1 · 생산자: 사람(프로젝트 관리자) · 소비자: 모든 계층과 어댑터
- 검증기: `scripts/awf/contracts/profile.py` — TOML 을 읽어 `scripts/awf/profile.py` 의 `check()` 에 넘긴다. 스키마는 `schema.json`, 기본값은 `scripts/awf/profile.py` 의 `DEFAULTS`.

## 목적

계층 문서와 스킬에는 프로젝트 값(명령, 경로, 검사, 위험 영역, 숫자 상한)을 쓰지 않는다. 그 값은 모두 이 파일 하나에 모은다. 이 계약이 없으면 프로젝트마다 스킬을 고쳐야 하고, 같은 값이 여러 곳에 흩어져 서로 어긋난다.

## 형식

- 파일: `<프로젝트 루트>/.agent-workflow/profile.toml`. TOML([ADR 0004](../../../docs/adr/0004-toml-profile.md)).
- 찾는 순서: 인자로 받은 경로 → 환경 변수 `AW_PROFILE` → 현재 폴더부터 위로 올라가며 `.agent-workflow/profile.toml`.
- 연결된 Git 작업 트리에서 이 순서로 profile을 찾지 못하면 메인 체크아웃의 `.agent-workflow/profile.toml` 을 읽는다.
- 사용자가 쓴 파일을 먼저 검사한 뒤 `DEFAULTS` 와 합친다. 쓰지 않은 키는 기본값을 쓴다.
- 개인 덮어쓰기 파일(`profile.local.toml`)이 있으면 팀 profile 위에 합친 뒤 검사한다. 아래 "개인 덮어쓰기" 절.

```toml
version = 1

[project]
name = "todo-app"

[delivery]
kind = "pr"

[limits]
judgment_slots = 4

[time]
zone = "Asia/Seoul"
```

## 필드

### 경로 자리표시자

| 자리표시자 | 값 | 쓸 수 있는 키 |
| --- | --- | --- |
| `{project}` | `project.name` | `paths.*` |
| `{tool}` | `agent-workflow` | `paths.*` |
| `{slug}` | 작업 항목 slug | `paths.work_dir` |
| `{knowledge_dir}` | 펼친 `paths.knowledge_dir` | `paths.specs_dir` · `paths.adr_dir` · `paths.cir_dir` |

`~` 는 홈 폴더로 펼친다.

### 전체 키

쓰는 계층: L1 설계 · L2 계획 · L3 러너 · L3a 역할 · L4 감독 · L5 기록 · X 가로 공통 · 어댑터.

| 키 | 기본값 | 쓰는 계층 | 근거 |
| --- | --- | --- | --- |
| `version` | 필수, `1` | 모두 | 소비자는 아는 major 만 받는다 |
| `project.name` | 프로젝트 폴더 이름 | X | 경로 자리표시자 `{project}`. 소문자 · 숫자 · `.` · `_` · `-` |
| `paths.knowledge_dir` | `~/notes/{project}` | L1 · L5 | 오래 남는 지식(명세 · ADR · CIR)을 작업 공간 밖 한곳에 둔다 |
| `paths.work_dir` | `~/work/{project}/{slug}` | L3 · L3a · L5 | 작업 공간을 지워도 요청 원문 · 계획 · 인계 · ledger 가 남는다 |
| `paths.state_dir` | `~/.local/state/{tool}/{project}` | L3 · L4 · 어댑터 | 상태 · Run · 게이트 · local 트래커 |
| `paths.specs_dir` | `{knowledge_dir}/specs` | L1 · L2 · L5 | |
| `paths.adr_dir` | `{knowledge_dir}/adr` | L5 | |
| `paths.cir_dir` | `{knowledge_dir}/cir` | L3(초안 위치 안내) · L5 | |
| `paths.worktree_root` | `~/work/{project}/_worktrees` | L3(작업 공간 준비) | 작업 공간을 저장소 밖 한 폴더 아래에 만들어 메인 체크아웃과 섞지 않는다 |
| `paths.authoring_rules` | `[]` | L2 · analyze | UTF-8 작성 규칙 파일 목록. 프로젝트 루트 기준 상대 경로나 절대 경로, 홈 경로를 쓴다. 개인 파일의 상대 경로 기준은 아래 검사 절을 따른다 |
| `tracker.public_forbidden` · `tracker.public_allow` | 각각 `[]` | 원격 쓰기 래퍼 | 줄에서 찾는 정규식과 예외 정규식. 예외는 시스템 경로, 추가 규칙, 명세 로컬 표기의 일치 부분 전체에만 적용한다 |
| `tracker.github.spec_labels` | `true` | 어댑터(github) | 명세와 단계 라벨을 읽고 쓴다 |
| `tracker.github.assignees` | `[]` | 어댑터(github) | 이슈와 PR 을 만들 때 지정할 계정 목록. `@me`는 실행 계정이다 |
| `tracker.github.project` | 없음 | 어댑터(github) | 소유자 `owner`, 양의 정수 `number`, 단일 선택 필드 `field`(기본 `Status`), 상태별 옵션 이름 `map`을 둔다. `open`은 필수, `in_progress`, `done`, `closed`는 선택이다 |
| `tracker.kind` | `local` | 모두 · 어댑터 | `local` · `github` |
| `tracker.hierarchy` | `["feature", "task"]` | L2 · analyze | 작업 항목 계층. 소문자 낱말, 겹치지 않음 |
| `tracker.items_dir` | 없음 | 어댑터(local) | local 트래커가 항목 파일을 두는 폴더. 비우면 어댑터가 `state_dir` 아래에 정한다 |
| `tracker.in_progress_label` | 없음 | 감독 | 진행 상태를 표시할 기존 라벨. 없으면 missing 을 반환한다 |
| `tracker.repo` | 없음 | 어댑터(github) | 원격 트래커의 저장소 식별자 |
| `orchestrator.kind` | `inline` | L4 · 어댑터 | `inline` · `orca` |
| `runtime.targets` | `["claude-code"]` | 설치 · 세션 · L3 | 설치 대상 `claude-code` · `codex`. 계층별 설정이 없으면 첫 값을 쓴다 |
| `runtime.layers` | `{}` | 세션 · 워커 · 단계 역할 | `design`(L1) · `plan`(L2) · `runner`(L3) · `role`(L3a) · `supervisor`(L4) · `record`(L5)의 기본 런타임. 팀과 개인 설정을 합친 뒤 각 값이 `runtime.targets`에 있어야 한다 |
| `stages.list` | `["analyze", "implement", "ship", "verify"]` | L3 | 러너가 띄울 역할과 순서 |
| `delivery.kind` | `pr` | ship · L4 | `pr` · `patch` · `push` |
| `delivery.ci_wait` | `snapshot` | ship | `snapshot`: 전달물을 만든 때의 CI 상태만 보고하고 끝낸다. `watch`: CI 가 끝날 때까지 기다린다. 기다리면 역할 세션이 오래 묶이고 컨텍스트를 쓰므로 기본은 `snapshot` 이다. 러너가 나중에 다시 본다 |
| `change_review.enabled` | `true` | ship | 전달물을 만든 뒤(그 뒤 push 마다 새 커밋만) 새 세션의 Claude 가 전달물을 리뷰하고, ship 이 지적을 전달물 기록(코멘트) 하나로 단다. 지적을 게이트로 올리지 않는다. 머지는 사람이 코멘트를 보고 한다. `false` 면 하지 않는다 |
| `change_review.runtime` | `claude-code` | ship | 전달물 리뷰를 돌릴 런타임. `runtime.targets` 에 없어도 된다(구현을 다른 런타임이 해도 Claude 가 리뷰한다). 그 런타임의 CLI 가 없거나 실패하면 전달물은 그대로 두고 보고에 `n/a` 로 남긴다 |
| `verify.kind` | `cli` | verify | `browser` · `cli` · `api` · `none` |
| `verify.mask_before_capture` | `true` | verify | 화면 캡처 전에 개인정보 칸을 가린다 |
| `[[checks]].name` | 없음 | L3 검사 게이트 | 검사 줄 이름 |
| `[[checks]].when` | 필수 | L3 · implement | 이 glob 에 맞는 파일이 바뀌면 검사를 돌린다 |
| `[[checks]].run` | 필수 | implement | 검사 명령. 쓰기 가드의 `checks.run` 대상이다 |
| `[[checks]].required` | 없음(false) | L3 검사 게이트 | true 면 `pass` 또는 이유 있는 `n/a` 가 있어야 게이트를 통과한다 |
| `[[checks]].produces` | 없음 | L3 · implement | 검사가 만드는 파생 파일 glob |
| `commands.<이름>` | `{}` | L3 · verify · 쓰기 가드 | 프로젝트 명령. 아래 명령 표 |
| `hooks.post_change` | `[]` | implement | 파일을 바꾼 뒤 돌리는 명령(형식 맞춤 등) |
| `implement.blocker_patterns` | `TODO` · `FIXME` · `XXX` · `.skip(` · `.only(` | implement | 끝내기 전에 바뀐 파일에서 찾는 미완성 표지(글자 그대로 찾는다). 남은 표지는 완료 증거가 아니라 블로커다. `[[checks]]` 배열과 이름이 겹치지 않게 `implement` 표에 둔다 |
| `routes.risk_areas` | `schema` · `auth` · `pii` · `external-call` · `api-contract` | L4 경로 판단 | 이 영역에 닿으면 `direct` 경로를 쓰지 않는다 |
| `routes.risk_paths.<영역>` | 없음 | L4 · 러너 | 영역마다 그 영역에 드는 경로 glob. 러너가 direct 경로 중 위험 영역에 닿았는지 판정한다 |
| `merge.method` | `rebase` | L4 merge 게이트 · ship | `rebase` · `squash` · `merge` |
| `merge.derived_paths` | `[]` | L3 머지 전 정렬 | 충돌 나면 기준 쪽을 받고 다시 만드는 파생 경로. 겹침 비교에서도 뺀다 |
| `merge.regenerate` | `""` | L3 머지 전 정렬 | 파생 경로를 다시 만드는 명령 |
| `auto_merge.enabled` | `false` | L4 | 머지는 되돌리기 비싼 행위라 사람이 기본으로 한다 |
| `auto_merge.safe_paths` | `[]` | L4 | 자동 머지를 허용하는 경로 glob |
| `security.checklist` | `""` | L4 security 게이트 | 보안 확인 질문문에 넣는 점검 항목 |
| `security.escalation` | `""` | L4 | `escalate` 판정 때 사람에게 보이는 안내. 개인정보를 쓰지 않는다 |
| `models.deep` · `models.standard` | `{}` | 런타임 어댑터 | 역할 등급 → 런타임별 모델 이름. 비우면 런타임 기본값 |
| `efforts.<역할>` | `{}` | 런타임 어댑터 | 역할 이름(`analyze` · `implement` · `review` · `ship` · `verify`) → 런타임별 노력 수준. 같은 등급 안에서도 역할마다 다르게 둘 수 있게 등급이 아니라 역할로 정한다. 비우면 역할을 띄운 세션의 노력 수준을 따른다 |
| `models.change-review` · `efforts.change-review` | `{ claude-code = "claude-opus-5-5" }` · `{ claude-code = "medium" }` | ship(전달물 리뷰) | 전달물 리뷰 세션의 모델과 노력 수준. L3a 단계 역할과 같은 계층의 설정이다. 키는 `change_review.runtime` 의 런타임 이름이다 |
| `models.<계층>` · `efforts.<계층>` | `{}` | 세션 · Orca 워커 | `design`(L1) · `plan`(L2) · `runner`(L3) · `supervisor`(L4) · `record`(L5) → 런타임별 모델 이름과 노력 수준. 비운 값은 런타임에 맡긴다 |
| `limits.judgment_slots` | `5` | L4 | 사람이 한 번에 맥락을 유지할 수 있는 판단 수에 맞춘다 |
| `limits.handoff_context_pct` | `40` | X(인계) | 컨텍스트가 길어지면 지시를 놓치는 일이 늘어난다. 5~95 |
| `limits.subagent_handoff_tokens` | `200000` | L3a(인계) | 역할의 사용량은 호출 수 × 컨텍스트 크기로 는다 |
| `limits.rollback_max` | `2` | L3 | 같은 실패가 세 번째 나면 구현이 아니라 요구사항 · 환경 문제일 가능성이 크다 |
| `limits.review_auto_triage` | `true` | L3 | 리뷰 지적 자동 판정(overview 9절)을 켠다 |
| `limits.review_followup_round` | `3` | L3 | 이 리뷰 회차부터 Minor · Nit 은 후속 후보로 넘겨 끝없는 리뷰를 막는다 |
| `limits.one_orchestrator_per_repo` | `true` | L4 | 한 저장소에 감독 하나만 돌린다 |
| `limits.report_max_lines` | `40` | L3a · L3 | 보고가 길면 러너 컨텍스트를 빨리 채운다(`stage-report/v1`) |
| `limits.handoff_max_per_stage_round` | `3` | L3 · L4(인계) | 같은 단계 · 회차의 인계 파일이 이 수에 이르면 더 인계하지 않고 `handoff-limit` 게이트로 묻는다. 단계가 너무 크다는 신호다 |
| `limits.handoff_chain_guard_minutes` | `20` | L4 · L3(인계) | 인계로 뜬 지 이 시간이 지나지 않은 세션은 다시 인계하지 않는다. 막 뜬 세션의 초과는 측정 오류일 가능성이 크다 |
| `limits.handoff_check_every` | `5` | 런타임 어댑터(인계 훅) | 인계 훅이 이 수의 도구 호출마다 한 번 컨텍스트를 잰다. 매 호출 재면 훅이 무거워진다. 1~100 |
| `limits.handoff_remind_every` | `10` | 런타임 어댑터(인계 훅) | 기준을 넘은 세션에 인계 알림을 다시 넣는 첫 호출 간격. 알릴 때마다 두 배로 는다. 매 호출 알리면 같은 지시가 컨텍스트를 채운다. 1~200 |
| `limits.gate_stale_days` | `2` | L4 인박스 | 이 일수 이상 기다린 게이트에 `stale` 표시를 붙인다(순서는 그대로) |
| `limits.stall_grace_min` | `20` | L4 생존 감시 | `dispatched` 러너의 마지막 활동이 이 분보다 오래되면 `STALLED` 로 본다. 역할 하나가 메시지 없이 일하는 시간보다 길게 둔다 |
| `limits.ask_grace_min` | `10` | L4 생존 감시 | 러너 질문에 게이트도 답도 없이 이 분이 지나면 `UNGATED_ASK` 로 본다 |
| `limits.watch_interval_s` | `300` | L4 생존 감시 | 감시 프로세스의 점검 간격(초). 감시 프로세스가 없는 inline 은 쓰지 않는다 |
| `limits.watch_max_min` | `115` | L4 생존 감시 | 감시 한 번의 최대 시간(분). 지나면 `timeout` 으로 끝나 감독을 깨운다 |
| `limits.split_files` | `12` | implement | 바뀔 파일이 이 수를 넘으면 작업을 나누자고 묻는다. 리뷰 한 번에 전체 맥락을 볼 수 있는 크기에 맞춘다 |
| `gates.due_soon_days` | `1` | L4 인박스 | 기한이 오늘 + 이 일수 안이면 순위 0 `due_soon`. 외부에 한 약속이 걸려 있어서 먼저 꺼낸다 |
| `eval.bindings` | `[]` | L5 `record-eval` | 게이트 eval 을 정기 실행할 호스트 바인딩 목록. 칸은 `id`(필수, 소문자 · 숫자 · `-`) · `mode`(필수, `gates` · `verifiers`) · `host`(필수, `<호스트 어댑터>:<대상>`) · `schedule`(`hourly` · `daily` · `weekdays` · `weekly`, 기본 `weekly`) · `time`(`HH:MM`, 기본 `18:00`) · `day`(0=일요일 ~ 6, weekly 면 필수) · `timezone` · `run_mode`(`inline` · `headless`, 기본 `inline`) · `runtime`(headless 일 때) · `deliver`(어댑터가 받는 값, 기본 `chat`) · `extra_prompt`(추가 지시 파일, 프로젝트 루트 기준) · `enabled`(기본 `true`). ID 가 겹치거나 호스트 어댑터가 없거나 weekly 에 요일이 없거나 `runtime` 이 `runtime.targets` 밖이면 `aw profile check` 가 거부한다([ADR 0034](../../../docs/adr/0034-gate-eval-and-host-bindings.md), [호스트 어댑터](../../../adapters/host/README.md)) |
| `time.zone` | `local` | X(기한 · 시각 표시) | `local`(시스템 시간대) · `UTC` · `Area/City` 꼴. 기한 판정의 오늘과 ledger 시각을 이 시간대로 정한다 |
| `vcs.base_branch` | `main` | L3 · ship · L4 | 작업 공간의 출발점이자 전달물의 대상 브랜치 |
| `vcs.remote` | `origin` | ship · 쓰기 가드 | push 를 허용하는 원격 하나 |
| `vcs.branch_pattern` | `{kind}/{key}-{slug}` | L3(작업 공간 준비) | 자리표시자 `{kind}` · `{key}`(상태 키, 소문자로 바꿈) · `{slug}`. `{key}` 는 필수다. `{kind}` 는 작업 항목 `kind` 를 `fix` 또는 `feat` 로 접은 값이다: `fix` 면 `fix`, 그 밖은 `feat`. 작업 항목이 없으면(direct · 게시 전) 요청 파일 머리(`ROUTE:` 줄 다음 줄)의 `KIND: fix\|feat` 를 쓰고, 그 줄도 없으면 `fix` 다 |
| `guard.policy` | `""` | 쓰기 래퍼 · 런타임 가드 | 프로젝트 정책 파일(`guard-policy/v1`). 비우면 기본 정책 |
| `guard.deny_commands` | `[]` | 쓰기 래퍼 · 런타임 가드 | 모든 역할에 금지하는 명령(앞부분 일치). 정책의 `common.deny_commands` 에 더한다 |
| `style.pack` | `ko-ste-lite` | X | 사람에게 보이는 글의 문체 팩 |
| `style.product_copy` | `false` | implement · verify | 작업 대상 제품의 화면 문구에도 문체 팩을 적용할지 |
| `style.product_ux_doc` | `""` | implement · verify | 프로젝트 UX 문서 경로. 있으면 화면 패턴은 그 문서를 따르고 문장만 팩으로 다듬는다 |

### 명령 (`commands.<이름>`)

값은 셸 명령 문자열이다. 부르는 쪽이 `{key}` · `{branch}` · `{workspace}` 자리표시자를 채운다. 아래 표 밖의 이름도 쓸 수 있다(`[[checks]].run` 등에서 부르는 프로젝트 명령).

| 이름 | 부르는 쪽 | 하는 일 |
| --- | --- | --- |
| `worktree_create` | L3 작업 공간 준비 · L4 접수 | `paths.worktree_root` 아래에 작업 공간을 만들고 준비한다. 비우면 러너가 VCS 기본 방법으로 만든다 |
| `env_up` | verify | 검증용 환경을 띄운다 |
| `env_status` | verify · L3 | 환경이 떠 있는지 본다. 러너는 끝낼 때 이 명령으로 내릴 환경이 있는지 본다 |
| `env_stop` | L3 | 데이터를 남기고 환경을 멈춘다. 러너가 verify 뒤 끝낼 때 부르고, 머지 · 닫힘 뒤에는 `env_down` 대신 이 명령을 먼저 쓴다 |
| `env_down` | L3(머지 · 닫힘 뒤) | 환경을 내리고 자원을 돌려준다. 러너가 `merged` · `closed` 처리에서 `env_stop` 이 없을 때만 부른다. 쓰기 가드가 역할(analyze · implement · ship · verify)에게 금지한다 |
| `cleanup` | L4(머지 확인 뒤) | 끝난 작업 공간 · 브랜치를 정리한다. 감독은 머지를 확인한 뒤에만 부르고, 명령이 정리할 수 있다고 한 것만 지운다 |
| `test` | implement | 전체 테스트를 돌린다 |

## 후보 키

inventory 에서 나왔지만 v1 에 넣지 않은 키다. 넣지 않은 이유는 실행 경로가 아직 쓰지 않거나, 한 프로젝트 · 도구에만 맞거나, 다른 키와 겹치기 때문이다. 쓰는 계약이 생기면 minor 로 더한다.

| 후보 키 | 하려던 일 | 넣지 않은 이유 |
| --- | --- | --- |
| `gates.timezone` · `locale.timezone` | 기한 판정 시간대 | `time.zone` 하나로 합쳤다 |
| `limits.review_minor_to_followup_after` | Minor · Nit 을 후속으로 돌리는 회차 | `limits.review_followup_round` 와 같은 값이다 |
| `limits.chain_guard_min` | 세션 연쇄 인계 방지 | `limits.handoff_chain_guard_minutes` 와 같은 값이다 |
| `delivery.base_branch` | 전달물 대상 브랜치 | `vcs.base_branch` 와 같은 값이다 |
| `commands.bootstrap` · `commands.worktree_bootstrap` | 작업 공간 준비 명령 | `commands.worktree_create` 와 같은 일이다 |
| `limits.handoff_finish_pct` | 인계 정리를 끝내야 하는 사용률 | 인계 측정 연산(`runtime/v1` `context_usage`)의 결과 꼴이 정해진 뒤 정한다 |
| `limits.handoff_unknown_window_tokens` · `limits.handoff_tokens_unknown_window` | 컨텍스트 창 크기를 모를 때의 인계 기준 | 창 크기를 읽는 방법이 런타임마다 달라 런타임 어댑터 설정이 맞다 |
| `limits.close_wait_s` | 감시 종료를 기다리는 시간 | 감시 프로세스를 띄우는 어댑터가 정한다 |
| `routes.<경로>.slots` · `routes.<경로>.worktree` · `routes.<경로>.branch_pattern` · `routes.design_proposal.shared_worktree` | 경로 전용 슬롯 · 공유 작업 공간 | UI 디자인 경로(v2)에만 쓴다([ADR 0007](../../../docs/adr/0007-ui-design-route-later.md)) |
| `design.ui_guide` · `design.tokens` · `verify.viewports` | 화면 가이드 · 디자인 토큰 · 캡처 화면 크기 | UI 디자인 경로(v2)와 함께 정한다 |
| `verify.light_paths` · `verify.mask_fields` · `verify.guide_docs` · `verify.seed_naming` · `verify.artifacts_dir` · `verify.migration_rollback` | verify 세부 동작 | verify 역할 문서가 정해진 뒤 실제로 쓰는 것만 더한다. `mask_fields` 는 `mask_before_capture` 가 어느 칸을 가릴지 정하는 값이라 우선순위가 높다 |
| `commands.login_account` · `commands.seed_import` · `commands.db_shell` | 환경 · 데이터 조작 명령 | `commands.<이름>` 은 열린 표라 지금도 쓸 수 있다. 계층이 이름으로 부를 때 표에 더한다 |
| `vcs.branch_kinds` | 작업 항목 종류 → 브랜치 머리 | `vcs.branch_pattern` 의 `{kind}` 로 충분한지 써 본 뒤 정한다 |
| `checks.blocker_patterns` | implement 가 끝내기 전에 찾는 미완성 표지(TODO 등) | `checks` 는 `[[checks]]` 배열이라 같은 이름의 표를 둘 수 없다. `implement.blocker_patterns` 로 넣었다 |
| `implement.fanout_threshold_files` · `implement.area_buckets` · `implement.bucket_order` · `implement.convention_sources` · `implement.bug_classes` · `implement.self_check` | implement 내부 분할 · 규칙 원본 | implement 역할 안의 방식이라 역할 문서가 정한다. 분할 문턱은 `limits.split_files` 로 넣었다 |
| `limits.review_handoff_max` | 리뷰 인계 상한 | `limits.handoff_max_per_stage_round` 가 같은 일을 한다 |
| `tracker.hierarchy_scope` · `tracker.hierarchy_enforce` · `tracker.kinds` · `tracker.domains` · `tracker.out_of_hierarchy` · `tracker.labels_forbidden` · `tracker.approver_labels` · `tracker.ticket_pattern` | 트래커 계층 · 라벨 · 보드 규칙 | 원격 트래커 어댑터마다 다르다. `tracker/v1` 어댑터 설정으로 둔다 |
| `work_item.diagram_tool` · `work_item.wireframe_sources` | 작업 항목 그림 · 화면 초안을 만드는 도구 · 원본 | `work-item/v1` 에 화면 초안 절(`screen_draft`)은 있지만, 그림을 만드는 도구 · 원본은 프로젝트마다 다르다. 써 본 뒤 정한다 |
| `delivery.templates` · `delivery.link_fields` · `delivery.commit_style` · `delivery.title_pattern` · `[[checks]].commit_message` | 전달물 본문 · 커밋 꼴 | ship 역할 문서와 트래커 어댑터가 정한 뒤 더한다 |
| `knowledge.commit` · `paths.evidence_sources` · `schedule.ledger_week` · `schedule.ledger_month` | 지식 저장소 커밋 여부 · 근거 출처 · 점검 주기 | L5 점검 주기 · 정체 출구 절차가 v1 범위 밖이다 |
| `limits.drift_spec_per_run` · `limits.ledger_week_max` · `limits.ledger_month_max` · `limits.ledger_scan_max` · `limits.anchor_noise_ratio` · `limits.ledger_stale_days` · `limits.proposed_stale_days` | drift 점검 대상 수 · 잡음 기준 | L5 대상 고르기 절차와 함께 정한다 |

## 개인 덮어쓰기

팀이 함께 쓰는 값은 `profile.toml` 에 두고 커밋한다. 사람마다 다른 값(모델, 개인 경로, 인계 기준)은 `profile.local.toml` 에 둔다. 개인 파일은 커밋하지 않는다(프로젝트 `.gitignore` 에 `.agent-workflow/profile.local.toml` 을 넣는다). [ADR 0011](../../../docs/adr/0011-personal-profile-override.md).

```toml
# .agent-workflow/profile.local.toml — version 줄을 쓰지 않는다
[runtime.layers]
runner = "codex" # 팀 runtime.targets에 두 런타임이 있는 경우
role = "claude-code"

[models]
deep = { claude-code = "opus" }
standard = { claude-code = "sonnet" }
design = { claude-code = "opus" }
runner = { claude-code = "sonnet", codex = "sample-model" }
supervisor = { claude-code = "opus" }

[efforts]
design = { claude-code = "high" }
runner = { claude-code = "medium", codex = "high" }
implement = { claude-code = "medium" }

[limits]
handoff_context_pct = 50
```

새 세션에 적용하려면 `aw runtime launch_session --layer <계층>`을 쓴다. `--runtime` → `runtime.layers.<계층>` → `runtime.targets`의 첫 값 순으로 런타임을 고른다. 모델과 effort는 고른 런타임의 값을 읽는다. 명령줄에 준 `--model` · `--effort`가 우선한다.

Orca 자동 워커는 `runner` 설정을 읽고, 작업의 `MODELS`에 지정된 등급에 모델이 있으면 그 모델이 우선한다. Orca에서 새 세션이나 워커의 effort를 지정할 때는 모델도 고른다. `inline` 러너는 감독과 세션을 공유한다. `role`은 단계 역할과 역할 정의 생성에 적용한다. 전달물 리뷰는 `change_review.runtime`을 따른다. [계층별 세션 열기](../../../docs/cli.md#계층별-세션-열기).

### 찾는 곳

아래 파일 중 있는 것을 모두 합친다. 아래쪽이 위쪽을 이긴다.

| 순서 | 파일 | 쓰는 경우 |
| --- | --- | --- |
| 1 | 메인 체크아웃의 `.agent-workflow/profile.local.toml` | 기본. profile 이 git 워크트리 안에 있어도 `git worktree list` 의 첫 항목으로 메인 체크아웃을 찾는다. 그래서 워크트리마다 개인 파일을 복사하지 않는다. 베어 저장소에서 만든 워크트리는 메인 체크아웃이 없어 이 위치를 건너뛴다 |
| 2 | 찾은 `profile.toml` 옆의 `profile.local.toml` | 워크트리 하나에서만 값을 바꿀 때. 메인 체크아웃이면 1 과 같은 파일이라 한 번만 합친다 |
| 3 | 환경 변수 `AW_PROFILE_LOCAL` 이 가리키는 파일 | 저장소 밖에 둘 때. 파일이 없으면 오류(종료 2)다 |

### 쓸 수 있는 키

개인 파일에는 아래 최상위 키만 쓴다. 다른 키(`guard` · `auto_merge` · `security` · `routes` · `merge` · `checks` · `vcs` · `style` 등)는 팀 정책이므로 위반이다. 위반이 있으면 `aw profile check` 가 실패하고, 다른 명령은 시작하지 않는다(종료 2).

| 키 | 개인 값으로 두는 이유 |
| --- | --- |
| `models` · `efforts` | 사람마다 쓸 수 있는 모델 · 요금제 · 사용량 한도가 다르다 |
| `paths` | 홈 폴더 · 지식 저장소 위치가 사람마다 다르다 |
| `limits` | 판단 슬롯 · 인계 기준 · 감시 주기는 사람의 작업 속도에 맞춘다 |
| `orchestrator` · `runtime` | 쓰는 도구가 사람마다 다르다 |
| `time` · `gates` | 시간대 · 기한 임박 기준 |
| `eval` | 정기 실행을 맡길 봇 · 스케줄러가 사람마다 다르다. 개인 파일의 `eval.bindings` 는 팀 목록을 대신한다 |

### 검사

- `paths.authoring_rules`는 팀 목록 뒤에 각 개인 파일의 목록을 순서대로 붙인다. 같은 경로는 처음만 읽는다. 계약, 팀 파일, 개인 파일 순으로 우선한다. 파일을 읽지 못하면 게시를 중단한다.
- 개인 파일의 `paths.authoring_rules` 상대 경로는 그 개인 파일을 기준으로 푼다. 개인 파일이 체크아웃의 `.agent-workflow/` 안에 있으면 그 체크아웃 루트가 기준이다. 그 밖에 있으면(`AW_PROFILE_LOCAL`) 그 파일이 있는 폴더가 기준이다. 그래서 워크트리에서도 메인 체크아웃의 개인 규칙 파일을 읽는다. 팀 profile 의 상대 경로는 지금 프로젝트 루트(워크트리면 워크트리) 기준이다.
- 분석과 명세 분해는 작성 규칙의 제목, 계층, 라벨, 본문 양식을 확인한다. 자동 적용할 제목 접두사와 라벨은 줄 처음에 `aw-title-prefix: [화면]`과 `aw-labels: ui,copy`처럼 쓴다. 각 키는 처음 나온 값만 쓰고 직접 넘긴 라벨과 합친다. 나머지 글은 역할이 읽는다. 규칙 파일에는 게시 권한이 없다.
- 개인 파일의 값 꼴은 팀 profile 과 합친 결과를 `schema.json` 으로 검사한다.
- `aw profile show` 는 합친 개인 파일 경로를 `PROFILE_LOCAL`(쉼표로 구분)로, `aw profile check` 는 `LOCAL` 로 보인다.

## 규칙

1. profile 은 사람이 쓴다. 에이전트는 profile 을 고치지 않고, 바꿀 값이 있으면 사람에게 제안한다.
2. 검증기는 사용자가 쓴 파일(기본값을 채우기 전)을 검사한다. 모르는 키, 허용 값 밖의 값, `version` 누락은 위반이다.
3. 소비자는 검사에 실패한 profile 로 시작하지 않는다. 위반 내용을 보이고 멈춘다.
4. 계층 문서 · 스킬에 프로젝트 값을 직접 쓰지 않는다. 필요한 값은 이 파일의 키로 읽는다.
5. profile 과 개인 덮어쓰기 파일에 개인정보를 쓰지 않는다(연락처는 그룹 이름이나 채널 이름으로 쓴다).
6. 키를 더하거나 기본값을 바꾸면 `schema.json` · `DEFAULTS` · 이 문서의 전체 키 표를 함께 고친다.

## 버전

- v1 에서 선택 키를 더하는 것은 호환된다. 키의 뜻 · 허용 값을 바꾸거나 키를 지우면 v2 다.
- `limits.review_rounds_before_followup` 는 첫 공개 전에 `limits.review_followup_round` 로 이름을 바꿨다. 옛 이름은 모르는 키로 거부한다.

## 예시

- 정상: `examples/valid/`
  - `minimal.toml` — `version` 만 쓴 최소 profile
  - `full.toml` — 로컬 프로젝트 설정
  - [publish.toml](examples/valid/publish.toml) — 원격 게시 정책과 보드 설정
- 위반: `examples/invalid/`
  - `unknown-key.toml` — 모르는 키(옛 이름 `review_rounds_before_followup`)
  - `bad-enum.toml` — `delivery.ci_wait` 값이 허용 값 밖이다
  - `missing-version.toml` — `version` 이 없다
  - `branch-pattern-without-key.toml` — 브랜치 꼴에 `{key}` 가 없다
