# 검사 게이트 · 되돌림 · 상한

되돌림은 감독의 새 작업이 아니라 러너 안에서 새 implement 인스턴스로 돈다. 회차의 원본은 상태 `rollbacks.<키>` 이고 러너만 센다. 상태 파일에 남으므로 인계 뒤에도 회차가 이어진다. 감독은 회차를 세지 않는다.

## 검사 게이트 (`checks`)

검사 명령은 implement 가 직접 돌린다. implement 가 `done` 이면 러너는 사람을 세우지 않고 보고의 `CHECKS` 만 본다.

1. `aw state set <key> stage=checks` 를 쓴다.
2. `aw checks gate <key> <implement 보고> [--changed <파일 목록>]` 를 부른다. 바뀐 파일은 보고 `ARTIFACTS` 의 `changed=` 를 쓴다. 이 명령은 profile `[[checks]]` 의 `when` 이 바뀐 파일에 맞는 필수 검사 줄이 있는지 본다.
3. `GATE=pass`: `<work_dir>/checks-gate.txt` 가 생긴다. ship 입력의 `CHECKS_GATE` 는 이 파일에서 자동으로 채워진다. `aw ledger add <key> --stage checks --status done --summary "checks pass" --next ship` 뒤 ship 으로 간다.
4. `GATE=fail`(필수 줄 없음, 이유 없는 `n/a`, `fail`): 되돌린다.
   1. `aw state incr <key> rollbacks.checks` 를 부른다. `OVER=yes`(종료 1)면 아래 상한 절로 간다.
   2. 출력 `ROLLBACK_INPUT=` 값과 빠진 명령 · 오류 끝부분을 파일에 쓴다(첫 줄 `checks — <요약>`). 바뀌지 않은 파일의 오류는 넣지 않는다.
   3. 새 implement 를 `ROLLBACK_INPUT=@<파일>` 로 띄운다. 다시 검사 게이트로 온다.
5. `GATE=blocked`(필수 검사를 환경 때문에 돌릴 수 없다): 되돌리지 않는다. 막힌 검사 이름과 출력 끝을 싣고 러너 인계 파일을 쓴 뒤 `BLOCKED environment — 검사를 돌릴 수 없다: <검사>` 로 끝낸다. 감독의 environment 게이트에서 사람이 건너뛰기를 고르면 `checks-skipped` 후속이 온다([followups.md](followups.md#checks-skipped)). 근거: CI 가 같은 검사를 돌린다.
6. implement 보고가 `blocked`(환경)여도 같다. 되돌려도 풀리지 않으므로 BLOCKED 로 끝낸다.

같은 검사 설정으로 기준과 변경본의 진단을 얻었으면 `aw checks compare <기준 진단> <현재 진단> --baseline-root <기준 소스> --current-root <현재 소스>`로 비교한다. 진단 한 줄에 경로 · 행 · 오류를 넣고 요약 줄은 뺀다. 기존 · 신규 수와 검사 자체의 결과를 따로 적는다. 신규 0건도 검사 실패를 통과로 바꾸지 않는다.

## 되돌림 표

| 신호 | 키 | 되돌아가는 길 | 올리는 곳 |
| --- | --- | --- | --- |
| 검사 게이트 `fail` | `checks` | 새 implement → 검사 게이트 | `aw state incr` |
| implement `failed`(고치지 못한 검사 실패) | `checks` | 새 implement → 검사 게이트 | `aw report apply` |
| ship `failed`(CI 실패) | `checks` | 새 implement(실패 작업 이름 · 로그 끝) → 검사 게이트 → 같은 ship 에 추가 커밋 · push | `aw report apply` |
| 리뷰 지적 반영 | `review` | 새 implement → 검사 게이트 → 같은 ship(delta 재리뷰) | `aw state incr`([review-triage.md](review-triage.md)) |
| verify `failed`(제품 결함) | `verify` | 새 implement → 검사 게이트 → 같은 ship 에 추가 커밋 · push → verify 다음 run | `aw report apply` |
| implement · verify 의 `D-n`(정책 미결정 · 요구사항 모호) | `decision` | 결정 게이트 → 새 analyze 가 결정 표에 기록 → 원래 implement 에 답 | `aw report apply`([decisions.md](decisions.md#구현--검증-중-결정)) |
| 환경 문제(부트스트랩 · 환경 자리 · 데이터 · 의존 변경 요청) | 없음 | 되돌리지 않는다. `BLOCKED environment` | — |

- 되돌림 입력은 `aw report apply` 의 `ROLLBACK_INPUT_FILE` 을 그대로 쓴다. 러너가 직접 만들 때는 첫 줄 `<종류> — <요약>`, 다음 줄부터 상세다([role-input/v1 되돌림 입력 종류](../../../contracts/role-input/v1/README.md#되돌림-입력-종류-rollback_input)).
- 되돌림 입력에는 그 회차의 신호(리뷰 지적 표, 실패 SC · 재현 · 원인 추정, 검사 오류 출력 중 하나)만 넣는다. implement 는 입력이 가리키는 것만 고친다.
- 되돌림마다 새 implement 인스턴스를 띄운다. 회차가 올라 이름이 바뀐다([roles.md](roles.md#인스턴스-이름)).
- 반영한 implement 회차도 검사 명령을 다시 돌린다. 러너는 같은 검사 게이트로 확인한다.
- verify 실패 뒤 implement 가 끝나면 ship 은 같은 인스턴스가 추가 커밋 · push 를 한다. 그다음 새 HEAD 로 verify 다음 run 을 한다([verify.md](verify.md)).

## 상한

- 같은 키(`review` 제외)의 회차가 `limits.rollback_max + 1` 에 이르면 되돌리지 않고 멈춘다. 근거(`limits.rollback_max` 기본 2): 같은 실패가 세 번째 나면 구현이 아니라 요구사항 · 환경 문제일 가능성이 크다.
- `aw report apply` 가 상한을 넘기면 `NEXT=gate` `KIND=rollback-limit` 와 `QUESTION=` 줄을 낸다. `aw state incr` 가 `OVER=yes` 면 러너가 같은 꼴의 줄을 쓴다([decision/v1 러너 표준 Q 줄](../../../contracts/decision/v1/README.md#러너가-만드는-표준-q-줄)).
- 질문은 카드와 함께 올린다: `aw card <key> --stage rollback-limit --done … --why "같은 실패가 상한을 넘었다" --evidence <되돌림 입력 파일>`([decisions.md](decisions.md)).
- 답 `Q-1: 1`(한 번 더): 같은 되돌림을 한 번 더 한다. 답 `Q-1: 2`(중단): ledger 를 쓰고 `FAILED <키> 되돌림 상한 — <직전 실패 요약>` 으로 끝낸다.
- `review` 키는 상한 질문을 하지 않는다. 리뷰 회차가 `limits.review_followup_round` 이상이면 Minor · Nit 은 후속 후보로 넘기고 Major 만 게이트로 올린다([review-triage.md](review-triage.md)).
- `analyze` 의 `failed` 는 되돌리지 않는다. `FAILED` 로 끝낸다.
