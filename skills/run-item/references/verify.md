# verify 띄우기 · 재실행 범위 · 생략

## verify 띄우기

1. 검증 도구를 확인한다. `verify.kind` 가 `browser` 면 runtime/v1 `tool_available`(`browser`)을 부른다. `AVAILABLE=no` 면 verify 를 띄우지 않고 러너 인계 파일을 쓴 뒤 `BLOCKED environment — 검증 도구가 연결되어 있지 않다` 로 끝낸다. `HINT` 를 설명에 붙인다.
2. run 번호를 정한다: `n = 상태 verify_run + 1`(비었으면 1).
3. run 2 이상이면 재실행 범위를 먼저 계산한다(아래 절). 계산은 앞 run 의 기대 HEAD(지금 `verify_last_sha`)를 쓰므로 값을 바꾸기 전에 한다.
4. 기대 HEAD 를 적는다: `aw state set <key> verify_run=<n> verify_last_sha=<ship 보고의 head>`. 1회차를 포함한 모든 run 을 띄우기 직전에 쓴다.
5. `aw role-input <key> verify [RERUN_SCOPE=<값>] [PREVIOUS_RUN=<앞 run 기록 위치>]` 로 입력을 만든다. `CHANGE` · `EXPECTED_HEAD` · `RUN` · `PLAN_RECORD` 는 상태에서 자동으로 채워진다. direct 경로는 `ANALYSIS`(분석 문서의 검증 시나리오)가 자동이다.
6. `verify-<item>-<n>` 으로 띄운다. verify 는 결과를 기록한 뒤 계획 기록의 작업 체크리스트에서 구현이 끝난 `T-nn` 을 체크한다.
7. 보고를 `aw report apply` 로 처리한다.

| verify 보고 | 러너 행동 |
| --- | --- |
| `done` | `verified_sha` 가 상태에 들어간다. 끝내기로 간다([finish.md](finish.md#실행-러너의-끝)) |
| `failed`(제품 결함) | 실패 SC · 재현 · 원인 추정을 되돌림 입력으로 새 implement(`rollbacks.verify` +1) → 검사 게이트 → 같은 ship 에 추가 커밋 · push → 새 HEAD 로 verify 다음 run([rollback.md](rollback.md)) |
| `blocked`(서버 · 도구 · 데이터 · HEAD 불일치) | 되돌리지 않는다. 준비 실패를 제품 실패로 바꾸지 않는다. 러너 인계 파일을 쓰고 `BLOCKED environment — …` 로 끝낸다 |
| `needs_decision`(기대 결과가 정책상 정해지지 않았다) | `D-n` 으로 묻는다. 결정 처리는 구현 중 결정과 같다([decisions.md](decisions.md#구현--검증-중-결정)) |

## 재실행 범위

run 2 이상에는 `RERUN_SCOPE` 와 `PREVIOUS_RUN` 을 넣는다. 근거: 바뀐 범위와 관계없는 AC 까지 다시 돌리면 검증 비용이 수정 크기와 관계없이 커진다. 규칙의 원본은 [role-input/v1 재실행 범위](../../../contracts/role-input/v1/README.md#재실행-범위-rerun_scope)다.

1. 앞 run 뒤 바뀐 파일: `git -C <ws> diff --name-only <verify_last_sha> HEAD`.
2. 이 전달물이 바꾼 파일: `git -C <ws> diff --name-only $(git -C <ws> merge-base HEAD <vcs.remote>/<vcs.base_branch>) HEAD`.
3. 두 목록에 모두 있는 파일만 남긴다. rebase 로 들어온 기준 브랜치 변경을 빼기 위해서다.
4. 남은 파일이 닿는 화면 · 동작의 AC 와 앞 run 에서 실패한 SC 의 AC 를 고른다. 어떤 AC 에 닿는지는 계획(`plan/v1` 의 `T-nn` ↔ AC)과 implement 보고로 정한다. 값: `AC-02, AC-05 — <근거>`.
5. 남은 파일이 테스트 · 문서 · 파생 경로(`merge.derived_paths`)뿐이면 `none — <근거>` 다. verify 는 회귀 한 건만 돌린다.
6. 앞 run 의 HEAD 가 없거나, 계산이 실패하거나, 닿는 AC 를 정할 수 없으면 `all` 이다.

## verify 생략

1. ship `done` 보고의 `NEXT_INPUT` 이 `verify n/a — <이유>`(화면 변경 없음)면 `aw report apply` 가 `NEXT=gate` `KIND=verify-skip` `QUESTION=` 을 낸다.
2. `aw card <key> --stage verify-skip --done "<전달물 · HEAD · CI>" --why "verify 생략은 사람이 정한다" --evidence <전달물 ID>` 뒤에 `QUESTION` 줄을 붙여 묻는다(권장 생략).
3. 답 `Q-1: 1`(생략): `aw ledger add <key> --stage verify --status done --summary "verify n/a — <이유>" --next "security 게이트"`. `verified_sha` 는 비운 채로 끝내기로 간다. 완료 보고에 `VERIFIED=skipped — <이유>` 를 쓴다.
4. 답 `Q-1: 2`(실행): 위 verify 띄우기를 한다.
5. 자동 머지를 위해 verify 를 생략하지 않는다. 생략이 필요하면 평소처럼 질문을 올린다. 생략되면 감독이 사람 머지로 돌린다(`VERIFIED=skipped`).
