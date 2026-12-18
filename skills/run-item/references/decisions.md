# 결정 질문 · 카드 · 답 처리

사용자가 해당 질문의 권장안을 사전에 위임했다면 `aw gates delegated <key> <질문 파일> --question-id <ID> --basis-file <위임 근거 파일> --round <회차> --run-key <TASK>`로 기록한다. 위임 근거에는 범위와 이유만 남긴다. 기록은 기존 게이트를 풀지 않는다. 구현 승인 · 보안 · 머지의 판정 절차는 유지한다.

사람에게 묻는 일은 러너만 한다. 감독 아래에서 러너는 사람에게 직접 묻지 않고, 모든 질문을 backend `msg.ask`(inline: `aw msg ask`)로 감독에게 올린다. 감독이 질문 줄마다 게이트를 하나씩 만든다.

## 질문 묶기

1. 역할 보고의 `DECISIONS` 줄을 모두 한 번에 묻는다. 같은 보고의 결정을 두 번 나눠 묻지 않는다.
2. `R-n` 이 있으면 먼저 자동 판정으로 거른다([review-triage.md](review-triage.md)). 사람이 볼 `R` 과 `D` · `Q` 만 한 질문으로 묶는다.
3. 러너가 직접 만드는 질문은 decision/v1 의 [러너 표준 Q 줄](../../../contracts/decision/v1/README.md#러너가-만드는-표준-q-줄)을 쓴다. `aw report apply` 가 낸 `QUESTION=` 값을 그대로 쓴다.

| 상황 | 게이트 종류(카드 `--stage`) | 질문 줄 출처 |
| --- | --- | --- |
| 역할의 `D-n` · `Q-n` · `DESIGN` | `--stage <단계>` | 보고 `DECISIONS` 그대로 |
| 리뷰 지적 `R-n`(자동 판정 뒤) | `--stage ship` | `aw triage` 의 게이트 줄 그대로 |
| 되돌림 상한 | `rollback-limit` | `QUESTION=` |
| verify 생략 제안 | `verify-skip` | `QUESTION=`([verify.md](verify.md#verify-생략)) |
| 정렬 코드 충돌 | `align-conflict` | `QUESTION=`([align.md](align.md)) |
| 역할 인계 상한 | `handoff-limit` | `QUESTION=` |
| direct 경로 전환 | `input` | 아래 경로 전환 절 |

## 근거가 모자랄 때

카드는 사람이 작업 항목 · 전달물 · ledger 를 열지 않고 그 묶음을 판정하게 하는 글이다. 카드를 읽는 데 1분이 넘으면 질문이 덜 다듬어진 것이다. 그러면 사람은 판정 대신 질문을 좁혀 달라고 답할 수 있다. 아래 중 하나면 게이트로 보내기 전에 같은 역할 인스턴스에 `resume_role` 로 근거를 더 받는다.

- 선택지별 결과 칸이 `outcome: unstated` 인데 역할이 알 수 있는 결과다.
- 근거 칸이 비었거나 질문을 되풀이한다.
- 명세 · 작업 항목 · 설계 문서로 답이 나오는데 역할이 묻고 있다. 이때는 그 문서를 가리켜 역할이 스스로 정하게 한다.

감독은 선택지를 지어내지 않는다. 그래서 근거를 채우는 일은 게이트를 만들기 전에 러너가 한다.

## 카드와 질문 파일

1. 카드를 만든다: `aw card <key> --stage <단계 또는 kind> --done "<이 단계에서 끝낸 것: ARTIFACTS · CHECKS 요약>" --why "<명세 · 작업 항목 · 설계 문서로 답이 나오지 않는 이유>" --evidence <위치> [--evidence <위치>…] [--auto "<CARD auto_handled 줄>"] [--origin review|change-comment [--review-round <k>]] > <work_dir>/questions/<n>.md`. `--origin` 은 R 질문을 담은 카드에 준다. k 는 지적이 나온 리뷰 회차이고, 주지 않으면 상태의 `rollbacks.review + 1` 로 채운다.
   - `rollbacks` · `handoff` 칸은 상태에서 채워진다. 칸을 비우면 `unverified` 가 된다.
   - `auto_handled` 는 `R` 질문에만 쓴다. 자동 처리가 없으면 넣지 않는다.
   - 카드 칸의 꼴은 [gate/v1 카드](../../../contracts/gate/v1/README.md#카드)가 정한다. 카드는 질문마다 한 벌이다.
2. 카드 뒤에 질문 줄을 붙인다. 역할이 쓴 줄을 다시 쓰지 않는다. `R` 줄의 `[class/severity]` 머리를 지우거나 옮기지 않는다.
3. 보내기 전에 검사한다: `aw validate gate <질문 파일>`(카드와 그 뒤 결정 줄을 함께 본다). `R` 줄마다 질문 칸이 `[` 로 시작하는지 본다. 머리가 빠진 줄이 있으면 원래 보고에서 그 줄을 다시 옮긴다.
4. 보낸다: backend `msg.ask`(inline: `aw msg ask <TASK> <질문 파일>`). 출력 `QID=`.
5. ledger 는 `aw report apply` 가 이미 썼다. 러너가 만든 질문이면 `aw ledger add <key> --stage <단계> --status needs_decision --summary "<kind> 질문" --next "<kind> 게이트"` 를 쓴다.
6. 턴을 끝낸다. 폴링하지 않는다.

## 답을 기다릴 때

- 답이 늦게 와도, 오케스트레이터가 무응답이니 직접 정하라고 알려도, 러너는 결정 · 리뷰 지적 · 입력 부족 · 설계 판정을 스스로 정하지 않는다. 권장안으로 진행하지도 않는다. 턴을 끝낸 채 답을 기다린다. 근거: 사람은 인박스에서 정한 때에 몰아서 판정해 답이 몇 시간 뒤에 올 수 있다. 러너가 먼저 정하면 판정과 어긋난 작업을 되돌려야 한다.
- 열린 질문이 있으면 러너는 인계하지 않는다.

## 답 처리

답은 후속 메시지 `decision <답>`(`D-1: 2 / R-3: 1`)으로 한 번에 온다. 기동 명세의 `ANSWERS` 로 올 수도 있다.

1. 답을 질문한 역할 인스턴스(상태 `roles.<stage>`, 가장 최근 이름)에 `resume_role` 로 넘긴다. 새 인스턴스를 띄우지 않는다. 인스턴스가 없으면 `-h<m>` 이름으로 띄우고 `DECISIONS_ANSWERED` 를 넣는다.
2. 역할의 다음 보고를 [roles.md](roles.md#보고-처리) 표로 다시 처리한다.
3. 러너 표준 Q 의 답은 러너가 처리한다: rollback-limit([rollback.md](rollback.md#상한)), verify-skip([verify.md](verify.md#verify-생략)), align-conflict([align.md](align.md)), handoff-limit(1 → 같은 단계 역할을 새로 띄운다, 2 → `FAILED 작업 항목을 나눠야 한다 — <단계>`, 3 → `FAILED 인계 상한에서 중단`).
4. 결정의 기록 위치(sink)는 경로마다 다르다. 같은 결정을 두 곳 이상에 원본으로 두지 않는다([decision/v1 경로별 sink](../../../contracts/decision/v1/README.md#경로별-sink)).

| 결정이 생긴 곳 | 기록할 곳 | 러너가 할 일 |
| --- | --- | --- |
| standard analyze 의 `D` · `Q` | 작업 항목 결정 필요 표 | 같은 analyze 인스턴스에 답을 넘긴다. analyze 가 결정 칸을 채운다 |
| 구현 · 검증 중 `D` | 같은 표에 `D-n` 행 추가 | 아래 절 |
| direct 경로 | 분석 문서 `decisions` 절과 전달물 본문 | analyze(`MODE: direct`) · ship 이 쓴다 |
| 리뷰 판정 `R` | 전달물 본문 리뷰 기록 블록, 카드 `auto_handled` | ship 이 블록을 쓰고 러너가 카드를 쓴다 |
| 러너 표준 `Q` | ledger `summary`, 상태 | 러너가 쓴다 |

## 구현 · 검증 중 결정

implement · verify 가 승인된 계획과 다르게 해야 하거나 정책이 정해지지 않았다고 `D-n` 으로 보고하면:

1. `aw report apply` 가 `rollbacks.decision` 을 이미 1 올렸다. 상한이면 rollback-limit 질문이 먼저다.
2. 질문 줄 끝의 `[needs-spec-update]` 꼬리를 그대로 둔다. 명세는 L1 만 고친다.
3. 답이 오면 먼저 작업 항목에 기록한다. 새 analyze 인스턴스(`analyze-<item>-<decision + 1>`)를 `DECISION_ADD=@<파일>` 로 띄운다. 파일은 질문마다 두 줄이다: `D-n` 질문 줄(앞에 `- ` 없이), 그다음 `answer: D-n: <답> — <게이트 ID>`.
4. analyze 는 결정 필요 표식 블록에 행을 더하거나 고치고, 결정 칸을 채우고, 어긋나는 AC · 검증 방법을 같은 블록에서 맞춘다. 계획이 바뀌면 계획 기록과 `changes` 줄도 고친다. 분석 · 게시 · 새 계획은 하지 않는다.
5. analyze 가 `done` 이면 답을 원래 implement(또는 verify) 인스턴스에 `resume_role` 로 넘긴다.

## DESIGN 판정

analyze 가 `DESIGN` 줄 하나로 보고하면 `--stage analyze` 카드와 함께 묻는다.

- 답이 설계 먼저면: 답을 analyze 에 넘기지 않는다. 작업 항목을 게시하지 않는다. 작업 공간은 남긴다. 완료 보고를 `DESIGN` 과 `REASON=<DESIGN 줄 근거 칸 전문>` 으로 성공으로 끝낸다. 감독이 그 근거의 다음 명령으로 설계 세션을 띄운다.
- 답이 그대로 진행이면: 답을 같은 analyze 인스턴스에 넘긴다. analyze 는 다시 판정하지 않는다.

## 경로 전환 (direct)

direct 경로는 바뀔 곳이 `routes.risk_areas` 에 닿지 않고 새 정책 결정이 없을 때만 쓴다.

1. 러너는 analyze 보고의 분석 문서(고칠 위치)와 implement 보고의 `changed=` 를 `routes.risk_paths.<영역>` 글롭과 대조한다. analyze 가 새 정책 결정(`D-n`)을 올려도 같다.
2. 닿으면 decision/v1 표준 줄 `Q-1 | 작업 항목 경로로 전환 | 1) 바꾼다 / 2) 계속 | 1 | <닿는 곳 경로:줄> | …` 로 묻는다.
3. 답 1: `BLOCKED route-switch — <닿는 곳>` 으로 끝낸다. 감독이 같은 작업 공간 · 요청으로 standard 러너를 띄운다. 답 2: direct 로 계속한다.
