---
name: record-eval
description: 기록 층(L5) 게이트 eval. 사람이 판정한 게이트로 리뷰 지적 자동 판정 정책을 다시 돌려 보고(gates 모드), 여러 작업 항목에서 반복된 리뷰 지적을 lint · 테스트 · 검사 · 작성 규칙 같은 검증기 후보로 묶는다(verifiers 모드). 정책 · profile · 저장소는 바꾸지 않고 보고서와 후보만 만든다. 정기 실행을 봇이나 다른 호스트에 붙이고, 바꾸고, 늘리는 바인딩(bind 모드)도 맡는다. 사람에게 오는 게이트가 많아 자동 판정 범위를 다시 정할 때, 반복 지적을 검증기로 바꿀 후보를 찾을 때, 정기 실행 호스트를 정하거나 바꿀 때 쓴다.
---

# record-eval — 게이트 eval · 검증기 후보 (L5)

사람이 판정한 게이트는 자동 판정 정책을 고칠 근거다. 이 스킬은 그 근거를 숫자로 만든다. 그리고 같은 지적이 여러 작업 항목에서 되풀이되면, 사람이 매번 판정하는 대신 검증기가 먼저 잡도록 후보를 낸다. 명령 · 레코드 칸 · 데이터 원칙의 원본은 [ADR 0034](../../docs/adr/0034-gate-eval-and-host-bindings.md) 다.

## 원칙

1. 읽고 보고만 한다. 판정 정책 · profile · 저장소 · 트래커를 바꾸지 않는다. 정책을 바꿀지, 후보를 채택할지는 사람이 정한다.
2. 원문을 저장하지 않는다. 스냅숏(`state_dir/eval/gates.jsonl`)에는 참조와 파생 특징만 있다. 원문이 필요하면 `aw eval show <ref>` 로 원본에서 읽는다. 읽은 원문을 파일에 옮겨 쓰지 않는다.
3. 권장 따름 비율은 정답률이 아니다. 사람이 권장을 그대로 따른 비율이다. 보고서에서도 이 이름으로 부른다.
4. 후보와 보고서에 사람 이름 · 연락처 · 고객사 이름을 쓰지 않는다. 규칙 설명, 코드 식별자, 게이트 참조만 쓴다.
5. 프로젝트 밖 폴더(봇 폴더 등)에서 부르면 모든 `aw` 에 `--profile <profile 경로>` 를 붙인다. 바인딩이 만든 프롬프트에는 이 경로가 들어 있다.

## 모드

| 모드 | 하는 일 | 결과 |
| --- | --- | --- |
| `gates` | 스냅숏을 갱신하고, 묶음별 권장 따름 비율과 정책 재생 결과를 낸다 | `state_dir/eval/reports/<날짜>-gates.md` |
| `verifiers` | 반복된 리뷰 지적을 주제로 묶어 검증기 후보를 낸다 | `candidates.jsonl` 갱신 · `reports/<날짜>-verifiers.md` |
| `bind` | 정기 실행 바인딩을 호스트 쪽 설정과 맞춘다 | 호스트 쪽 자동화 · `host-state.json` |

실행 모드는 `inline`(기본, 부른 세션이 직접 묶는다)과 `headless`(새 세션에 맡긴다) 둘이다. `gates` 모드는 LLM 이 필요 없어 실행 모드와 상관없다.

## gates 모드

1. `aw eval gates --report` 를 돌린다. 출력의 `ROWS` · `FULL` · `PARTIAL` · `EXCLUDED` · `BASE_AUTO` · `ROUND_SENSITIVE` 와 `GROUP` 줄을 읽는다.
2. 기준을 넘는 묶음을 고른다. 기준은 `n ≥ 20` 이고 95% Wilson 하한 `≥ 0.8` 이다. 모두 따랐어도 하한은 `n/(n+3.84)` 라서 `n` 이 작으면 닿지 않는다.
3. 고른 묶음이 R 지적이면 정책 파일을 만든다. 예: `multi_plan_auto = ["<분류>/<심각도>"]`. 정책 파일 칸은 `strict_classes` · `low_severity` · `followup_round` · `multi_plan_auto` 뿐이다.
4. `aw eval gates --policy <파일> --report` 로 재생한다. `POLICY_AUTO`(줄어드는 게이트) · `POLICY_WRONG`(사람 판정과 다른 수) · `POLICY_ROUND_SENSITIVE` 를 읽는다.
5. 보고서 끝에 해석을 덧붙인다. 담을 것: 후보 정책별 줄어드는 게이트 수와 틀림 수, 기준에 못 미친 묶음과 필요한 표본 수, 한계(선택 편향 · 회차 없음 · 출처 모름 · 출처별 정책 차이).
6. 기준을 넘는 묶음이 없으면 "아직 제안 없음"과 필요한 표본 수만 적는다.

옛 기록을 한 번 넣을 때는 gate/v1 레코드 목록을 표준 입력으로 준다: `<변환 명령> | aw eval gates --from-stdin --source <이름>`. 표준 입력의 행은 다시 읽을 수 없어(`readable=false`) 수로만 쓴다. 옛 형식을 gate/v1 로 바꾸는 변환기는 저장소 밖에 둔다.

## verifiers 모드

1. 스냅숏이 오늘 갱신되지 않았으면 `aw eval gates` 를 먼저 돌린다.
2. `aw eval pool` 로 후보 풀을 만든다. 묶음마다 `REF=` 줄이 원문을 다시 읽을 수 있는 참조다. 자동 반영 기록(`auto`)과 다시 읽을 수 없는 행(`unreadable`)은 수로만 쓴다.
3. 실행 모드에 따라 묶는다.
   - inline: 묶음마다 `aw eval show <REF…>` 로 원문을 읽고, 이 세션에서 주제로 묶는다.
   - headless: [references/headless-prompt.md](references/headless-prompt.md) 의 지시에 풀 파일 경로를 넣어 지시 파일을 만든다. 원문은 지시 파일에 넣지 않는다. 런타임은 `--runtime` → profile `runtime.layers.record` → `runtime.targets` 첫 값 순서로 고른다. `aw profile show --json` 의 `models.record` · `efforts.record` 가 있으면 넘긴다. `aw runtime headless_run --runtime <값> --layer L5 --workspace <저장소> --prompt @<지시 파일> --out-dir <임시 폴더>` 로 돌린다. 끝나면 임시 폴더를 지우고 지웠다고 보고한다.
4. 주제마다 검증기 종류를 고른다: `lint` · `test` · `check`(profile `[[checks]]`) · `guard` · `authoring-rule` · `none`. `none` 은 검증기로 만들 수 없어 게이트로 둔다는 뜻이다. 놓을 곳, 줄어들 게이트 수, 비용(S · M · L), 근거 참조를 적는다. 형식은 [references/candidate.schema.json](references/candidate.schema.json) 이다.
5. 후보 파일을 쓰고 `aw eval candidates add <파일>` 로 기록한다. 같은 주제의 열린 후보는 합쳐진다. 후보 파일은 기록한 뒤 지운다.
6. 보고서 `state_dir/eval/reports/<날짜>-verifiers.md` 를 쓴다. 채택된 지난 후보가 있으면 그 주제의 새 참조 수를 함께 적는다(효과 확인).

채택한 후보는 보통 작업 항목 하나(direct 경로)로 구현한다. 이 스킬은 작업 항목을 만들지 않는다.

## bind 모드

정기 실행을 봇이나 다른 호스트에 붙이고, 바꾸고, 늘린다. 절차와 예는 [references/host-binding.md](references/host-binding.md) 다.

1. profile 의 `eval.bindings` 를 읽는다. 봇 이름처럼 개인 값이면 `profile.local.toml` 에 둔다.
2. `aw eval bind plan` 으로 바꿀 것을 사람에게 보인다. 연산은 `CREATE` · `UPDATE` · `REPLACE` · `REMOVE` · `ORPHAN` · `KEEP` 이다.
3. 사람이 승인하면 `aw eval bind apply --yes` 를 돌린다. `REPLACE` · `REMOVE` 는 옛 자동화의 실행 이력도 지운다고 승인 문구에 적는다.
4. `MANUAL=` 줄은 사람이 할 일이다(예: crontab 에 넣을 줄). 그대로 보인다.
5. 다시 `aw eval bind plan` 을 돌려 `DRIFT=0` 을 확인한다.

## 보고 형식

마지막 메시지는 다음 줄로 끝낸다. 호스트가 이 줄을 결과로 받는다.

```
MODE=gates|verifiers|bind
REPORT=<보고서 경로 또는 빈 값>
SUMMARY=<한 줄 요약>
NEXT=<사람이 판정할 것, 없으면 none>
```
