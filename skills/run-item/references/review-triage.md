# 리뷰 지적 자동 판정과 반영

ship 이 리뷰를 받고 지적(`R-n`)을 `needs_decision` 으로 돌려주면, 러너는 묻기 전에 지적마다 처리 방식을 나눈다. 판정 표의 원본은 [overview 9절](../../../docs/overview.md#9-리뷰-지적-자동-판정)이다. 근거: 리뷰 게이트 대부분이 권장안대로 판정됐고, 서식 · 정렬 같은 지적까지 사람에게 올라가 리뷰 되돌림이 길게 이어졌다.

## 판정 기준

- 자동 판정의 기준은 분류 · 심각도가 아니라 고칠 안이 하나로 명확한가다. 권장이 반영이고 안이 하나면 `defect` · `design` · `performance` 의 Major 도 묻지 않고 반영한다. 권장이 무시인 Minor · Nit 은 묻지 않고 무시한다.
- 예외는 셋이다.
  - `security` 는 안이 하나여도 게이트다.
  - `policy` · `scope` 는 사용자가 보는 동작이나 변경 범위를 정하는 선택이라 언제나 게이트다.
  - 리뷰 회차가 `limits.review_followup_round` 이상이면 Minor · Nit 은 후속 후보로 넘기고 Major 는 게이트로 올린다. 되돌림 고리를 막기 위해서다. 근거: 회차가 쌓이면 Minor · Nit 을 반영하는 이득보다 되돌림을 한 번 더 도는 비용이 크다. 그래서 `review` 키는 되돌림 상한 질문 대신 이 심각도 규칙을 쓴다.
- 고칠 안이 둘 이상인지는 선택지 칸으로 본다. 선택지가 `1) 반영 / 2) 무시` 둘이어도 권장이 없거나 선택지별 결과에 미정(`outcome: unstated`)이 있으면 게이트다.
- 자동 판정은 ship 리뷰 역할의 지적에만 쓴다. 사람이 단 전달물 리뷰 코멘트([followups.md](followups.md#comments))와 ship 이 같은 보고에 돌려준 `D`(보안 분류, 작업 항목을 닫을지 참조만 할지)는 모두 게이트다.
- `limits.review_auto_triage` 가 꺼져 있으면 모든 지적이 게이트다.

## 절차

1. `aw report apply` 가 `NEXT=triage` 를 냈다.
2. `aw triage <key> <ship 보고 파일>` 를 부른다. 출력: 지적마다 판정 근거 줄, `ROUND=` · `GATE=` · `AUTO_APPLY=` · `AUTO_IGNORE=` · `FOLLOWUP=` · `REASK=` · `NEXT=`, `CARD auto_handled` 줄, 게이트로 올릴 질문 줄 원문.
3. `NEXT` 로 나눈다.

| `NEXT` | 러너 행동 |
| --- | --- |
| `reask` | 가장 최근 ship 인스턴스에 `resume_role` 로 보낸다: `R-<목록> 에 분류 머리가 없다. 분류 표로 머리를 붙인 DECISIONS 만 다시 보고한다. 다른 것은 바꾸지 않고 커밋 · push 하지 않는다.` 다시 온 보고로 `aw triage <key> <새 보고> --reasked` 를 부른다. 그래도 머리가 없는 줄은 `[unclassified]` 로 게이트에 간다 |
| `gate` | 게이트 줄과 `D` 만 묻는다(아래 묻기). 자동 처리분은 답이 온 뒤 사람 판정분과 함께 한 번에 넘긴다(되돌림 1회) |
| `implement` | 묻지 않는다. 자동 반영분을 바로 반영한다(아래 반영) |
| `verify` · `security` | 묻지 않는다. 후속 후보 · 자동 무시뿐이면 반영 없음 메시지(아래)로 기록만 시키고 진행한다 |

4. 후속 후보(`FOLLOWUP=`)는 반영하지 않고 묻지 않는다. 지적마다 질문 칸을 상태에 남긴다: `aw state append <key> followups "<R 줄 질문 칸>"`. ship 은 전달물 본문 리뷰 기록 블록에 `followup — round <k>` 로 적고 한 줄을 붙인다: 이 전달물에서 고치지 않았다, 필요하면 후속 작업 항목으로 올린다. ship done 보고의 `ARTIFACTS` 에 `followups=<k> — <기록 위치>` 가 오면 러너는 완료 보고 `FOLLOWUPS=` 로 옮긴다. 감독은 그 줄을 security 카드와 머지 보고에 옮긴다.

## 묻기

1. 카드: `aw card <key> --stage ship --done "리뷰 <k>회차: Major m · Minor n, 자동 처리 <수>" --why "<안이 둘 이상 · 보안 · 정책 · 범위 · 회차 상한 중 해당 이유>" --evidence <전달물 ID> --auto "<triage 의 CARD auto_handled 줄>" --review-round <triage 의 ROUND> --origin review`. 자동 처리가 없으면 `--auto` 를 빼고 `auto_handled` 줄을 쓰지 않는다. `--review-round` · `--origin` 은 카드에 `CARD review` 줄을 남기고, 게이트를 만들 때 `review_round` · `origin` 칸으로 옮겨진다(게이트 eval 의 재료, ADR 0035).
2. 질문 줄: `aw triage` 가 낸 게이트 줄을 고치지 않고 붙인다. ship 의 `D` 줄도 같은 질문에 묶는다. 머리를 지우거나 괄호로 바꾸거나 질문 끝으로 옮기지 않는다. 근거: 머리가 없으면 판정자가 심각도를 못 보고, 자동 판정 범위를 다시 정할 때 대상을 셀 수 없다.
3. 검사 · 보내기 · 턴 끝내기는 [decisions.md](decisions.md#카드와-질문-파일)와 같다.
4. 답은 `R-1: 1 / R-3: 2` 꼴로 온다. `auto_handled` 의 `R` 은 답에 없다.
5. 회차가 `limits.review_followup_round` 이상인 Major 를 사람이 반영으로 판정하면 그 판정이 그 회차의 승인이다. `review` 키는 되돌림 상한 질문을 따로 하지 않는다.

## 반영

반영할 지적은 자동 반영분 + 사람이 반영을 고른 것이다.

1. 반영할 것이 있으면 `aw state incr <key> rollbacks.review` 를 부른다.
2. 되돌림 입력 파일을 쓴다: 첫 줄 `review — <R 목록>`, 다음 줄부터 반영할 `R` 줄 원문. 안이 여럿인 지적은 사람이 고른 안을 줄 끝에 `— 고른 안 <n>` 으로 붙인다.
3. 새 implement 를 `ROLLBACK_INPUT=@<파일>` 로 띄운다. 작성과 리뷰를 나누기 위해 ship 에게 고치게 하지 않는다.
4. implement 보고를 검사 게이트로 확인한다([rollback.md](rollback.md#검사-게이트-checks)).
5. 같은 ship 인스턴스에 `resume_role` 로 반영 완료 메시지를 보낸다.

```text
REVIEW_ROUND: <rollbacks.review + 1>
CHECKS_GATE: <checks-gate.txt 내용>
- R-1 [defect/Major] — applied — auto
- R-2 [convention/Minor] — ignored — auto
- R-3 [design/Major] — applied — <게이트 ID>
- R-4 [docs/Minor] — followup — round <k>
위 판정을 리뷰 기록 블록에 적는다. 반영분 delta 만 리뷰 인스턴스 하나(REVIEW_MODELS 의 delta 등급)로 다시 리뷰한 뒤 커밋 · push · 전달물로 간다.
```

6. 반영할 것이 없으면 반영 없음 메시지를 보낸다: 같은 `REVIEW_ROUND` 줄과 판정 줄, 그리고 `반영할 지적이 없다. 기록만 하고 진행한다.`
7. 기록 블록의 줄 꼴과 출처 값(`auto` · 게이트 ID · `round <k>`)은 [decision/v1 리뷰 기록 블록](../../../contracts/decision/v1/README.md#리뷰-기록-블록)이 정한다. 자동 처리한 `R` 에도 분류 · 심각도를 붙인다. 사람은 머지 전에 자동 처리분을 훑고, 자동 판정 범위를 다시 정할 때 이 기록을 쓴다.
8. ship 의 다음 보고를 [roles.md](roles.md#보고-처리) 표로 처리한다. 새 지적이 오면 이 절차를 다시 한다.

## ship 인스턴스가 없을 때

`resume_role` 이 `RESUMED=no` 면 같은 등급으로 `ship-<item>-1-h<m>` 을 띄운다. 입력은 `aw role-input <key> ship` 의 기본값(리뷰 회차 · 리뷰 등급 포함)이고, 빈 줄 뒤 사람 글로 반영 완료 메시지를 붙인다.
