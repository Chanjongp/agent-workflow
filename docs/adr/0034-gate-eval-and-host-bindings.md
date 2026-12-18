# 0034 판정된 게이트로 자동 판정 정책을 재생하고, 정기 실행은 교체할 수 있는 호스트 바인딩으로 붙인다

- 상태: 승인 · 2026-12-18

## 맥락

사람에게 오는 게이트가 많다. 리뷰 지적(`R-n`)은 자동 판정([overview 9절](../overview.md#9-리뷰-지적-자동-판정))을 거치지만, 판정 표를 바꿀 근거가 감으로 정해졌다. 한 프로젝트의 Run 하나에서 판정된 R 게이트 29개를 보면 다음과 같았다.

- 27개는 규칙 4(고칠 안이 2개 이상)로 게이트가 됐다.
- 29개 모두 사람이 권장을 골랐다.
- 29개 모두 회차(`round`)가 비어 있었다.

지금 정책 칸으로는 규칙 4 를 나눌 수 없다. 같은 종류의 지적이 여러 작업 항목에서 되풀이되어도, 그 지적을 검증기(lint · 테스트 · 검사)로 바꿀 후보를 찾는 장치가 없다.

이 일을 정기적으로 돌릴 곳(봇 · 스케줄러)은 사용자마다 다르고 바뀔 수 있다. 특정 봇 안에 기능을 넣으면 봇을 바꿀 때 기능과 이력도 옮겨야 한다.

## 결정

### 재생과 후보 (core)

1. `runner.TriagePolicy` 로 판정 상수를 정책 값으로 뺀다. 기본값은 지금 표와 같다. 새 칸 `multi_plan_auto`(`분류/심각도` · `분류/*` 목록)는 규칙 4 를 나눈다. 목록에 있는 지적은 고칠 안이 2개 이상이어도 권장이 있고 결과가 정해져 있으면 규칙 5~8 로 넘어간다. 러너는 기본값만 쓴다. 정책을 바꾸는 일은 이 ADR 의 범위가 아니다.
2. `aw eval` 명령을 더한다.

   | 명령 | 하는 일 | 주요 출력 키 |
   | --- | --- | --- |
   | `gates [--run] [--since] [--from-stdin --source] [--by] [--policy] [--report] [--count-new] [--json]` | 판정된 게이트를 읽어 스냅숏을 갱신하고, 묶음별 권장 따름 비율 · 95% Wilson 하한과 정책 재생 결과를 낸다 | `ROWS` · `FULL` · `PARTIAL` · `READ` · `EXCLUDED` · `INVALID` · `ADDED` · `CHANGED` · `BASE_AUTO` · `ROUND_SENSITIVE` · `POLICY_AUTO` · `POLICY_CORRECT` · `POLICY_WRONG` · `POLICY_FREE` · `SNAPSHOT` · `RESULT` · `REPORT` · `GROUP` 줄 · `NEW` · `SINCE`(`--count-new [--binding <id>]`, 있으면 종료 0 · 없으면 1) |
   | `pool [--min-count] [--min-items] [--since] [--json]` | 사람이 반영으로 끝낸 R 지적과 자동 반영 기록을 분류별로 묶는다. 무시나 그대로 두기 꼴 선택지를 고른 답은 반영으로 보지 않는다 | `GROUPS` · `POOL` · `GROUP` · `REF` 줄 |
   | `show <ref>…` | 참조의 원문을 원본(백엔드)에서 읽어 표준 출력으로만 낸다 | `REF` · `QUESTION` · `OPTIONS` · `RECOMMEND` · `RESOLUTION` · `UNREADABLE` |
   | `candidates add <file>` | 검증기 후보를 검사하고 ID(`VC-<yymmdd>-<n>`)를 붙여 기록한다. 같은 주제의 열린 후보는 합친다 | `ADDED` · `MERGED` · `CANDIDATES` |
   | `bind plan\|apply [--yes]` | 호스트 바인딩을 호스트 쪽 설정과 맞춘다(아래) | `WARN` · 연산 줄 · `DRIFT` · `BINDINGS` · `MANUAL` · `FAILED` · `APPLIED` · `HOST_STATE` |

3. 데이터 원칙: 스냅숏(`state_dir/eval/gates.jsonl`)에는 참조와 파생 특징(분류 · 심각도 · 선택지 수 · 무시 선택지 번호 · 그대로 두기 꼴 선택지 번호 · 권장 번호 · 고른 번호와 얻은 방법 · 회차 · 출처 · 시각)만 둔다. 질문 · 답 원문은 저장하지 않는다. 재생은 원문 대신 자리표시 선택지로 판정 함수를 부른다. 원문은 `show` 로 원본에서만 읽는다. 원본 기록이 사라져도 집계는 스냅숏으로 이어진다.
4. 스냅숏에서 빼는 것: 판정되지 않은 게이트, 다른 Run 으로 옮긴(`moved -> …`) 게이트. 표준 입력은 gate/v1 레코드만 받고 검사에 실패한 행은 `INVALID` 로 센다. 표준 입력의 행은 옛 기록으로 보고 다시 읽을 수 없다(`readable=false`).
   - 결과 칸: 백엔드는 `outcome: unstated` 를 빈 값으로 저장하므로, 백엔드 게이트의 빈 결과는 미정이다. 옛 기록의 빈 결과는 모름이라 재생에서 뺀다.
   - 답: 백엔드는 선택지 글과 같은 답을 이미 번호로 바꾼다. 선택지 앞부분 일치는 옛 기록에만 쓰고, 선택지 글 바로 뒤가 낱말 경계일 때만 맞다고 본다. 번호 없는 자유 글 답은 권장을 따르지 않은 답으로 센다.
5. 재생의 맞음 기준: 자동 반영은 사람이 권장(무시 아님)을 고른 것, 자동 무시는 무시를 고른 것이다. 후속으로 늦춘 지적을 사람이 반영했으면 틀림이 아니라 늦춤으로 센다. 자유 글 답은 따로 센다. R 행의 회차는 `review_round`, 출처는 `origin` 칸에서 읽는다([0035](0035-review-gate-round-and-origin.md)). 회차가 없는 R 행은 1회차로 재생하고, 후속 회차에서 판정이 달라지는 행 수(`ROUND_SENSITIVE`)를 낸다. 사람 코멘트에서 온 R(출처 `change-comment`)은 재생에서 뺀다. 출처 칸이 없으면 작업 항목에 코멘트 후속이 0번일 때 `review`, 아니면 `unknown` 이다.
6. 확장 스킬 `record-eval` 이 `gates` · `verifiers` · `bind` 모드 절차를 맡는다. 검증기 후보를 묶는 LLM 단계는 부른 세션이 직접 하거나(inline), `runtime/v1 headless_run` 의 새 세션에 맡긴다(headless). headless 런타임은 [0029](0029-layer-runtimes.md) 순서(`--runtime` → `runtime.layers.record` → `runtime.targets` 첫 값)를 따르고, 모델 · effort 는 `models.record` · `efforts.record` 를 넘긴다. 새 런타임 값은 만들지 않는다.

### 호스트 바인딩

7. profile/v1 에 `eval.bindings` 를 더한다(기본 빈 목록). 바인딩은 `id` · `mode`(gates · verifiers) · `host`(`<어댑터>:<대상>`) · `schedule`(hourly · daily · weekdays · weekly) · `time` · `day` · `timezone` · `run_mode` · `runtime` · `deliver` · `extra_prompt` · `enabled` 다. 봇 이름은 개인 값이라 `eval` 을 개인 profile 에 쓸 수 있는 칸(`LOCAL_SECTIONS`)에 더한다. 개인 파일의 목록은 팀 목록을 대신한다. `aw profile check` 는 ID 중복, 설치되지 않은 호스트 어댑터, 요일 없는 weekly 를 거부한다.
8. 어댑터 종류 `host` 를 더한다. 계약은 만들지 않는다. 계약은 계층 사이의 형식인데 호스트 바인딩은 그렇지 않다. 설계 원본 어댑터와 같은 방식으로, 인터페이스(`DELIVER` · `plan` · `apply`)는 [adapters/host/README.md](../../adapters/host/README.md) 에 두고 공통 테스트로 지킨다. 처음 어댑터는 봇 자동화(`orca-bot`)와 crontab 줄 출력(`cron`)이다.
9. 바인딩 선언이 원본이다. 어느 호스트 설정이 어느 바인딩에서 나왔는지는 `state_dir/eval/host-state.json` 이 기억한다. 주 키는 호스트 쪽 ID 다. 이름 표지(`aw-eval:<project>:<binding id>`)는 짝 잃은 설정(`ORPHAN`)을 찾을 때만 쓴다. 적용 직후 호스트가 저장한 값을 남기고 다음 `plan` 에서 비교해, 사람이 호스트 화면에서 바꾼 것을 `UPDATE` 로 알린다.
10. `apply` 는 `--yes` 가 있을 때만 바꾼다. 만들기 · 바꾸기를 먼저, 지우기를 나중에 적용한다. 대상이 바뀌면 새 대상에 만들고 확인한 뒤 옛 설정을 지운다(`REPLACE`). 어댑터가 할 수 없는 일은 `MANUAL=` 줄로 사람에게 준다.
11. 호스트에 보내는 프롬프트는 core 의 공통 틀(표지 · 스킬 파일 절대 경로 · 모드 · 실행 모드 · `aw` 절대 경로와 `--profile`)에 바인딩의 `extra_prompt` 를 덧붙인 것이다. 경로는 셸 인용하고, 워크트리에서 불러도 메인 체크아웃의 profile 과 루트를 쓴다. `AW_PROFILE_LOCAL` 이 있으면 호스트에서는 보이지 않는다고 `WARN` 으로 알린다.
12. 정기 실행의 precheck 는 `aw eval gates --count-new --binding <id>` 다. 바인딩마다 표지(마지막으로 센 판정 시각, `state_dir/eval/markers/<id>`)가 따로 있어, 한 바인딩이 스냅숏을 갱신해도 다른 바인딩의 실행을 막지 않는다. 0 으로 끝나면 표지를 옮긴다.
13. 표지 이름은 `aw-eval:<project>:<state_dir 해시 6자>:<binding id>` 다. 같은 프로젝트 이름을 쓰는 다른 사용자 · 체크아웃의 설정을 짝 잃은 설정으로 지우지 않기 위해서다.
14. 적용 실패: 같은 apply 에서 어떤 바인딩의 만들기가 실패하면 그 바인딩의 지우기는 하지 않는다. 대상 교체에서 옛 설정 지우기가 실패하면 새 항목은 저장하고, 남은 옛 설정은 다음 `plan` 의 `ORPHAN` 으로 보인다. 지울 설정이 이미 없으면 지운 것으로 본다.

## 결과

- 정책을 바꾸기 전에 과거 판정으로 "줄어드는 게이트 수"와 "틀림 수"를 함께 볼 수 있다. 권장 따름 비율은 정답률이 아니라는 한계는 보고서에 적는다.
- 이미 자동 처리된 분류에는 사람 판정이 없다(선택 편향). 이 세트는 자동 처리를 넓히는 판단에만 쓴다.
- 앞으로 쌓일 데이터의 질을 높이려면 R 게이트에 리뷰 회차를 채우고 코멘트 출처를 표지로 남겨야 한다. gate/v1 의 `round` 는 approval · security 게이트를 다시 만든 회차라 쓰지 않고, 새 칸 `review_round` · `origin` 을 더했다([0035](0035-review-gate-round-and-origin.md)).
- 기능 본체와 이력이 L5 에 있으므로 정기 실행 호스트를 바꿔도 이력이 남는다. 봇 자동화를 지우고 다시 만들면 그 자동화의 호스트 쪽 실행 이력은 지워진다.
- 새 profile 키는 기본값이 있어 직전 릴리스 profile 이 그대로 통과한다.

## 검토한 대안

- 특정 봇의 스킬로 만든다: 봇을 바꾸면 기능과 이력을 옮겨야 하고, 다른 프로젝트 · 런타임에서 다시 쓰기 어렵다.
- 별도 도구가 agent-workflow 상태를 읽기만 한다: 판정 함수 · 게이트 형식 · 런타임 선택을 따라가는 코드가 따로 생긴다.
- 호스트 바인딩을 새 계약(`host/v1`)으로 둔다: 계약의 정의(계층 사이 형식)와 맞지 않고, 계약 수가 바뀌어 문서 여러 곳을 고쳐야 한다.
- 바인딩 없이 호스트별 기동 문서만 둔다: 호스트를 바꿀 때 옛 설정이 남을 수 있고, 사람이 바꾼 설정을 찾지 못한다.
- 이름 표지를 주 키로 쓴다: 사람이 호스트 화면에서 이름을 바꾸면 찾지 못한다.
- 스냅숏에 원문을 함께 저장한다: 작업용 사본이 생긴다. 원문은 원본에서만 읽는다.
