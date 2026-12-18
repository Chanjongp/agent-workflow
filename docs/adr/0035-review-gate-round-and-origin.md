# 0035 R 게이트에 리뷰 회차와 출처를 남긴다

- 상태: 승인 · 2026-12-18

## 맥락

[0034](0034-gate-eval-and-host-bindings.md)의 게이트 eval 은 사람이 판정한 R 게이트로 자동 판정 정책을 다시 돌린다. 자동 판정 표의 규칙 2 · 7 은 리뷰 회차에 기대고, 사람이 전달물에 단 코멘트에서 온 R 은 자동 판정 대상이 아니다. 그런데 R 게이트 레코드에는 회차도 출처도 없다.

- gate/v1 의 `round` 는 approval · security 게이트를 다시 만든 회차다. 감독 게이트의 중복 판정 키(`item` + `kind` + `round`)에도 쓰인다. 같은 칸에 리뷰 회차를 넣으면 뜻이 겹친다.
- R 게이트는 감독이 러너의 질문 메시지로 만든다. 감독은 리뷰 회차와 출처를 모른다. 러너는 안다(`aw triage` 의 `ROUND`, 코멘트 후속의 `REVIEW_ROUND`).

## 결정

1. gate/v1 레코드에 선택 칸 `review_round`(1 이상 정수)와 `origin`(`review` · `change-comment`)을 더한다. 두 칸은 review 게이트에만 쓴다. 다른 kind 에 있으면 위반이다. 칸 추가라 v1 안에서 바꾼다. 없는 레코드는 그대로 유효하다.
2. 카드에 선택 줄 `CARD review | round=<회차> · origin=review|change-comment` 를 더한다. R 질문을 담은 카드에 쓰고(R · D 를 한 질문으로 묶어도 된다), 칸 순서는 `auto_handled` 뒤다. 모르면 `unverified` 를 쓰거나 줄을 쓰지 않는다. review 게이트만 이 줄을 칸으로 옮긴다.
3. 러너가 카드에 줄을 남긴다. `aw card` 에 `--origin` 과 선택 `--review-round` 를 더한다. 회차를 주지 않으면 상태의 `rollbacks.review + 1` 로 채운다. 이 값은 triage 의 `ROUND` 와 후속 `REVIEW_ROUND` 의 앞 숫자를 구하는 식과 같다.
   - 리뷰 자동 판정 뒤 남은 지적: `--review-round <triage 의 ROUND> --origin review`
   - 전달물 코멘트 후속: `--origin change-comment`
4. `aw gates create`(`build_gates`)는 review 게이트를 만들 때 카드의 `CARD review` 줄을 읽어 두 칸을 채운다. 감독 절차는 바뀌지 않는다. 카드를 그대로 넘기기 때문이다.
5. 게이트 eval 은 R 행의 회차를 `review_round` 에서, 출처를 `origin` 에서 읽는다. R 이 아닌 행은 지금처럼 `round` 를 읽는다. `aw gates history` 도 두 칸을 함께 낸다.

## 결과

- 앞으로 만드는 R 게이트는 회차와 출처를 지닌다. 게이트 eval 이 회차에 기대는 규칙(2 · 7)을 재생하고, 사람 코멘트에서 온 지적을 재생에서 뺄 수 있다.
- 이미 만든 R 게이트에는 두 칸이 없다. 게이트 eval 은 그 행을 지금처럼 회차 모름 · 출처 추정으로 다룬다.
- 러너가 표지를 빠뜨리면 두 칸이 비어 있을 뿐 게이트는 그대로 만들어진다. 표지가 틀린 꼴이면 카드 검증에서 걸린다.
- 두 백엔드(inline · orca)는 게이트 칸 목록으로 저장하므로 함께 바뀐다.

## 검토한 대안

- `round` 의 뜻을 review 게이트까지 넓힌다: 감독 게이트의 중복 판정 키와 뜻이 겹치고, 같은 칸을 kind 마다 다르게 읽어야 한다.
- 감독이 `aw gates create` 에 회차와 출처를 넘긴다: 감독은 그 값을 모른다. 러너에게 다시 물어야 해서 메시지가 늘어난다.
- 카드 `rollbacks` 의 `review=<n>` 에서 회차를 추정한다: 카드를 만든 시점과 되돌림을 센 시점이 어긋날 수 있다. 출처는 추정할 수 없다.
