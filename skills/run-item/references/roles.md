# 역할 띄우기와 보고 처리

러너는 단계마다 역할(L3a) 인스턴스 하나를 새 컨텍스트로 띄우고, 역할의 마지막 보고 블록(stage-report/v1)만 읽고 다음 행동을 정한다.

## 입력 줄 만들기

1. `aw role-input <key> <역할> [KEY=VALUE…] > <work_dir>/inputs/<인스턴스>.txt` 로 입력 블록을 만든다.
   - 상태 · profile 로 채우는 키는 [docs/cli.md 러너 도구](../../../docs/cli.md#러너-도구-l3) 표에 있다.
   - `KEY=@<파일>` 은 여러 줄 값을 파일에서 읽는다(첫 줄 값, 나머지 이어지는 줄). `ROLLBACK_INPUT` · `DECISION_ADD` · `CHECKS_GATE` 에 쓴다.
   - `KEY=` 는 자동으로 채운 키를 뺀다.
   - 검증에 실패하면 종료 2 다. 역할을 띄우지 않고 입력을 고친다.
2. 프롬프트는 이 입력 블록뿐이다. 번호 · 경로 · 입력만 채우고 역할 규칙을 다시 쓰지 않는다. 규칙의 원본은 역할 정의(`roles/<역할>.md`)와 그 스킬이다. 역할 정의 파일은 고치지 않는다.
3. 띄운 역할은 저장소 밖 규칙을 저절로 읽지 않는다. 역할이 따라야 할 문서는 입력 줄의 경로로 넘긴다(`DESIGN_DOC` · `COPY_RULES` · `APPROVED_PLAN` · `ANALYSIS`).
4. 인계 블록은 `CONTEXT_HANDOFF` 줄이다(자동). 이어받을 역할 인계 파일이 있으면 `RESUME_FROM=<경로>` 를 더한다.

러너가 더 넣는 키:

| 역할 | 키 | 넣는 때 |
| --- | --- | --- |
| analyze | `MODE=analyze-first` | standard 의 첫 analyze. direct 는 `MODE: direct` 가 자동이다 |
| analyze | `ITEM_RULES` | `paths.authoring_rules`가 있으면 `aw role-input`이 경로 목록을 JSON으로 넣는다 |
| analyze | `DESIGN_DOC` · `DESIGN_JUDGMENT=yes` | 기동 명세에 있을 때 |
| analyze | `PLAN_REVISION=<내용> — record <plan_ref>` | 계획 수정인데 analyze 인스턴스가 없을 때 |
| analyze | `DECISION_ADD=@<파일>` | 구현 · 검증 중 정한 결정을 기록할 때([decisions.md](decisions.md#구현--검증-중-결정)) |
| implement | `ROLLBACK_INPUT=@<파일>` | 되돌림 · 후속 수정 · 파생 다시 만들기([rollback.md](rollback.md)). 후속 수정 · 파생 다시 만들기는 `--followup <comment\|security\|regenerate>` 도 준다(인계 파일 회차) |
| implement | `DESIGN_DOC=<경로> (step S<n>)` | 설계 문서 단계가 있을 때([start-resume.md](start-resume.md#설계-문서-단계)) |
| ship | `--followup <comment\|security\|rebase>` | 후속 재리뷰일 때. `REVIEW_ROUND` 를 `<k><c\|s\|r><j>` 로 채운다. 기본값은 `rollbacks.review + 1` |
| ship | (자동) `MODE: align` · `PRE_REBASE_SHA` | 머지 전 정렬. 상태 stage 가 `align` 이고 `pre_rebase_sha` 가 있으면 채운다. 정렬 ship 은 `CHECKS_GATE` 가 없어도 된다([align.md](align.md)) |
| ship | `CHECKS_GATE=skipped — <이유>` | 사람이 검사 건너뛰기를 골랐을 때. 그 밖에는 검사 게이트 파일에서 자동으로 채운다 |
| verify | `RERUN_SCOPE` · `PREVIOUS_RUN` | run 2 이상([verify.md](verify.md#재실행-범위)) |
| 모든 역할 | `DECISIONS_ANSWERED=<답>` | 질문한 인스턴스가 없어 새로 띄울 때 |
| 모든 역할(direct) | `ANALYSIS=<경로>` | 기동 명세에 `ANALYSIS` 가 있고 자동 값(`<work_dir>/analysis.md`)과 다를 때 |

ship 입력에는 `REVIEW_ROUND` 와 `REVIEW_MODELS` 가 늘 들어간다(자동). ship 을 처음 띄울 때, 인계 뒤, 세션이 닫혀 다시 띄울 때, 러너 인계 뒤 모두 같다. 근거: 리뷰 등급 줄이 빠지면 리뷰 역할이 ship 의 등급을 따라가 첫 리뷰까지 낮은 등급으로 돈다. 리뷰 지적의 분류 머리 · 리뷰 기록 블록 · 파생 경로 별도 커밋은 stage-ship 의 기본 동작이라 러너가 따로 줄을 넣지 않는다.

## 인스턴스 이름

- 꼴: `<stage>-<item>-<round>[-h<m>]`([runtime/v1 역할 인스턴스 이름 규칙](../../../contracts/runtime/v1/README.md#역할-인스턴스-이름-규칙)).
  - `<item>` 은 상태 키 소문자다(`w-0012`, `new-fix-login-copy`).
  - `<round>`: analyze = `rollbacks.decision + 1`, implement = `rollbacks.checks + rollbacks.review + rollbacks.verify + 1`, ship = 1, verify = run 번호.
  - 후속 · 정렬로 띄우는 implement 는 되돌림으로 세지 않으므로 회차가 오르지 않는다. 이름이 겹치지 않게 지금 implement 회차 `k` 뒤에 후속 접미사를 붙인다([handoff/v1 후속 회차](../../../contracts/handoff/v1/README.md#후속-회차)): 코멘트 반영 `c<j>`, 보안 수정 `s<j>`, 파생 다시 만들기 `g<j>`, rebase delta `r<j>`(j 는 상태 `followups_count` 의 `comment` · `security` · `regenerate` · `rebase`). 예: `implement-w-0012-2s1`, `implement-w-0012-2g1`. 띄우기 전에 `aw state incr <key> followups_count.<종류>` 로 `j` 를 올리고, 입력은 `aw role-input <key> implement --followup <종류> …` 로 만든다. 이 명령이 인계 경로(`CONTEXT_HANDOFF`)를 같은 회차로 채운다(`aw handoff path <key> --scope role:implement --followup <종류>` 와 같은 값).
  - 인계로 이은 `m` 번째 인스턴스는 `-h<m>` 을 붙인다.
- 근거: 인계 · 재시작 뒤에도 이름이 겹치지 않는다. 역할 인계 파일 이름(`<stage>-<round>-h<m>.md`)과 같은 값이라 인계 파일에서 이름을 바로 만든다.
- 띄운 뒤 `aw state set <key> roles.<stage>=<이름>` 을 쓴다. 결정 답 · 반영 지시 · 후속 메시지는 늘 이 이름(가장 최근 이름)으로 보낸다.

## 띄우기

1. `aw profile show --json`에서 단계 역할의 런타임을 확인한다. `runtime.layers.role`이 없으면 `runtime.targets`의 첫 값을 쓴다. 기동 명세 `MODELS` 의 역할 등급이 먼저고, 없으면 역할 정의의 `tier` 다. runtime/v1 `model_for` 로 모델을 정하고 `spawn_role` 호출 때 고정한다. 역할 정의는 등급만 갖고 모델은 상속으로 둔다. 인계 · 재시도로 다시 띄울 때도 같은 등급 · 모델을 쓴다.
2. `check_role`을 지원하면 `aw runtime check_role --role <역할> --workspace <작업 공간>`으로 먼저 정의를 확인한다. runtime/v1 `spawn_role`(`role` · `instance` · `input` · `tier` · `workspace`)로 띄운다. 작업 공간 경로는 절대 경로로 준다. 러너와 역할의 런타임이 같고 어댑터가 `tool` 호출을 지원하면 해당 도구를 쓴다. 그 밖에는 `aw runtime spawn_role`을 쓴다. 러너의 런타임을 인자로 넘기지 않는다. [runtime/v1 어댑터 대응](../../../contracts/runtime/v1/README.md#어댑터-대응).
3. 역할이 끝날 때까지 포그라운드로 기다린다. 기다리는 동안 다른 일을 하지 않는다.
4. 역할의 마지막 메시지(`OUTPUT`)를 `<work_dir>/reports/<인스턴스>-<n>.md` 로 저장한다.
5. `spawn_role` 이 `2 no-role` 이면 멈추고 역할 정의 설치(runtime/v1 `install_guard`)를 안내한다. `GUARD=unsupported` 면 입력 블록 뒤 사람 글로 쓰기 범위를 묶고, ledger 에 가드 없음을 남긴다.

같은 인스턴스에 이어 보낼 때(결정 답 · 빠진 줄 요청 · 반영 지시 · 후속):

1. runtime/v1 `resume_role`(`instance` = 상태 `roles.<stage>`, `message`)을 부른다. 처음 띄운 방법을 유지한다. 별도 세션은 `aw runtime resume_role`로 재개한다. 기본 런타임을 바꿔도 기존 인스턴스를 따른다.
2. `RESUMED=no`(세션이 닫힘)면 이름에 `-h<m>` 을 붙인 새 인스턴스를 `spawn_role` 로 띄운다. 역할 인계 파일이 있으면 `RESUME_FROM`, 받은 답이 있으면 `DECISIONS_ANSWERED` 를 넣는다. ship 을 다시 띄우면 지금 상태를 되돌림 뒤 입력으로 주고, 같은 등급을 쓴다.

## 보고 처리

1. `aw report apply <key> <보고 파일> --stage <역할> --run-key <TASK>` 를 부른다. 이 명령이 보고를 검증하고, 상태와 ledger 한 줄을 쓰고, `NEXT` 를 낸다. 머지 전 정렬 중이면 `--mode align` 을 붙인다([align.md](align.md#6-다시-할-것-next)).
2. 보고의 `WRITES` 에 기록(`record`)이 있으면 그 ID 를 `aw state append <key> record_ids.<item|change> <ID>` 로 남긴다. 쓰기 가드는 이 목록에 있는 기록만 고치게 한다.
3. 아래 표대로 다음 행동을 한다.

| 보고 | `report apply` 가 하는 일 | 러너가 할 일 |
| --- | --- | --- |
| `done` | 산출물 값(`item` · `plan_record` · `change` · `verified`)을 상태에 옮기고 다음 단계를 낸다 | `NEXT` 단계로 간다 |
| `needs_decision` | `R-n` 이 있으면 `NEXT=triage`, 아니면 `NEXT=gate`. implement · verify 의 `D-n` 은 `rollbacks.decision` 을 올린다 | [review-triage.md](review-triage.md) 또는 [decisions.md](decisions.md) |
| `blocked` | `NEXT=stop`, `DISPATCH=BLOCKED environment — …`. ship 의 `code conflict:` 는 `NEXT=gate` `KIND=align-conflict` | 되돌리지 않는다. 러너 인계 파일을 쓰고 완료 보고로 끝낸다([finish.md](finish.md)) |
| `failed` | 되돌림 키를 올리고 `ROLLBACK_INPUT_FILE` 을 쓴다. 상한을 넘으면 `NEXT=gate` `KIND=rollback-limit`. analyze 실패는 `NEXT=stop`(`FAILED`) | [rollback.md](rollback.md) |
| 인계 두 줄 | 인계 파일을 검사하고 상태 `handoffs` 에 더한다. 연쇄 가드를 센다 | `NEXT=<단계>` 와 `RESUME_FROM` 이면 같은 단계 역할을 `-h<m>` 이름으로 새로 띄운다(입력 = 원래 입력 + `RESUME_FROM`). `NEXT=gate` `KIND=handoff-limit` 이면 질문한다 |
| 꼴 틀림 · 잘림 · 산출물 키 없음 | 단계 · 되돌림 · ledger 를 쓰지 않고 `NEXT=reask`, 종료 1(상태의 `reasks.<단계>` 횟수만 올린다) | 같은 인스턴스에 `resume_role` 로 빠진 줄(`MISSING`)만 다시 받는다. 인계 파일이 없다고 나오면 그 역할에 한 번 쓰게 한다. 빠진 값을 지어 넣지 않는다 |

- `failed` 보고의 `NEXT_INPUT` 에는 실패 시나리오 · 재현 · 원인 또는 오류 출력이 있다. 러너는 이 줄을 되돌림 입력으로 그대로 옮긴다.
- 보고를 처리할 때마다 러너 자신의 컨텍스트를 잰다([finish.md 러너 인계](finish.md#러너-인계)).
- 더 알아야 할 것이 있으면 diff · 로그 · 본문 전문을 읽지 않고, 같은 인스턴스에 요약을 더 받는다.
