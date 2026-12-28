# 계획 · 계획 수정 · 결정 추가

계획의 꼴은 [plan/v1](../../../contracts/plan/v1/README.md) 이 정한다. 이 문서는 analyze 가 계획을 쓰고, 고치고, 구현 중 정한 결정을 작업 항목에 적는 순서다.

## 세 문서의 몫

| 문서 | 맡는 것 | 쓰지 않는 것 |
| --- | --- | --- |
| 작업 항목 본문 | 무엇 · 왜: 문제 · 범위 · AC · 검증 · 결정 | 파일 목록, 구현 순서 |
| `plan` 절 | 어떻게: 고칠 위치 · 재사용할 것과 새로 만들 것 · 접근 · 위험과 대안 · 테스트 계획 | AC 문장(ID 로만 가리킨다) |
| `tasks` 절 | 순서: `- [ ] T-nn: <행동 하나> (AC-nn)` | 이유 · 설명 |

세 문서는 내용이 겹치지 않는다. 범위와 수용 기준의 원본은 작업 항목 본문이다.

## 새 의존성 판단

코드를 조금만 써서 안전하게 해결할 수 있으면 새 의존성을 추가하지 않는다. 새 의존성이 필요할 때만 기존 수단의 한계를 `plan` 절의 접근(direct 경로는 분석 문서의 예상 해결책)에 적는다.

## 계획 쓰기

1. `<work_dir>/plan.md` 를 쓴다. 첫 내용 줄은 `작업 항목 구현 계획 — 범위 · 수용 기준은 작업 항목 본문이 원본이다.` 다.
2. 명세로 시작했으면 둘째 줄에 이 항목이 맡는 단계를 쓴다(`SPEC-0003 S2`). 명세 경로는 쓰지 않는다. 팀이 그 파일을 열 수 없고, implement 는 명세를 `DESIGN_DOC` 로 받는다.
3. `plan` 절에 다섯 항목(고칠 위치 `경로:줄`, 새로 만들 것 · 재사용할 것, 접근, 위험과 대안, 테스트 계획)을 쓴다. 다른 단계의 일은 넣지 않는다.
4. `tasks` 절에 작업 줄을 쓴다. 작업 하나에는 검증할 수 있는 행동 하나를 둔다.
5. 모든 AC 가 어느 `T-nn` 에 걸렸는지 본다. 걸리지 않은 AC 가 있으면 작업을 더한다. 작업 항목에 없는 AC 를 가리키지 않는다.
6. `aw tracker pull <항목 ID> --key <ITEM> --out <work_dir>/item-check.md` 로 게시한 본문을 받고, `aw validate plan <work_dir>/plan.md --against <work_dir>/item-check.md` 로 꼴과 AC 대응(모든 AC 가 `T-nn` 에 걸리고, 없는 AC 를 가리키지 않음)을 함께 확인한다. 원격 트래커 본문처럼 frontmatter 가 없는 본문은 `aw validate work-item <파일> --body-only` 로 본문 꼴을 먼저 확인한다.
7. 게시용 파일을 만든다: 첫 줄 `<!-- aw:plan -->`, 그 아래 `plan.md` 내용(원격이면 명세 ID 줄을 뺀다), 끝에 안내 한 줄 `구현은 승인 뒤 시작한다. 계획이 바뀌면 이 기록을 고치고 변경 줄을 남긴다.`
8. `aw tracker comment <항목 ID> <게시용 파일> --key <ITEM> --role analyze` 로 기록 하나를 단다. 출력의 `RECORD=` 가 계획 기록 ID 다.
9. 보고 `ARTIFACTS` 에 `plan=<work_dir>/plan.md` · `plan_record=<RECORD>` 를 쓴다. 둘이 없으면 러너가 같은 인스턴스에서 빠진 줄을 다시 받는다.
10. `NEXT_INPUT` 에 `approval — <계획 한 줄 요약> · 위험 <k>건` 을 쓴다. 감독은 이 줄과 `CHECKS` 의 점검표 줄을 approval 카드로 보인다. 작업 공간은 이미 있으므로 이름을 제안하지 않는다.

## 계획 수정 (`PLAN_REVISION`)

approval 게이트에서 사람이 `revise-plan` 을 골랐거나 구현 중 결정이 계획을 바꿨을 때 온다. 값 꼴은 `<수정 내용> [— record <계획 기록 위치>]` 다.

1. 분석과 게시를 건너뛴다. 이 일만 한다.
2. `<work_dir>/plan.md` 의 `plan` · `tasks` 를 고친다. `changes` 절 맨 아래에 `- change YYYY-MM-DD: <한 줄>` 을 더한다(날짜는 profile `time.zone` 기준).
3. `aw validate plan <work_dir>/plan.md --against <작업 항목 본문 사본>` 으로 확인한다(사본은 위 계획 쓰기 6번처럼 받는다).
4. 계획 기록을 찾는다: 입력의 `record` 값, 없으면 `aw tracker records <항목 ID> --key <ITEM>` 에서 첫 줄이 `<!-- aw:plan -->` 인 기록.
5. 원격 게시본은 명세 ID 줄을 뺀다. 같은 기록을 고친다: `aw tracker edit-comment <기록 ID> <게시용 파일> --key <ITEM> --role analyze`. 새 기록을 달지 않는다.
6. `NEXT_INPUT` 에 `approval — 계획 수정 반영` 을 쓴다.

## 결정 추가 (`DECISION_ADD`)

구현 · 검증 중 사람이 정한 결정을 작업 항목에 적는다. 러너가 답을 받은 뒤 새 analyze 를 띄워 이 일을 시킨다. 이어지는 줄은 `D-n` 질문 줄과 `answer: D-n: <답> — <출처>` 줄이다. 결정의 원본은 작업 항목 결정 표이고, 기록(댓글)이 아니다.

1. 분석 · 게시 · 계획 새로 쓰기를 하지 않는다.
2. 본문을 받는다: `aw tracker pull <항목 ID> --key <ITEM> --out <work_dir>/item-edit.md`.
3. `decisions` 표식 블록에 그 `D-n` 행이 없으면 질문 줄의 여섯 칸으로 행을 더한다. 표식 블록이 없으면 새 블록을 더한다.
4. 결정 칸을 `<답> — <출처>` 로 채운다. 결정과 어긋나는 AC · 검증 방법을 같은 표식 블록 안에서 맞춘다. 행이 이미 있으면 빈 결정 칸만 채운다(`aw tracker decide` 로도 된다).
5. `aw tracker push <항목 ID> <work_dir>/item-edit.md --key <ITEM> --role analyze` 로 올린다. 종료 3 이면 2번부터 다시 하고, 종료 4 면 고친 줄이 허용 범위 밖이라는 뜻이므로 보고한다.
6. 결정이 계획을 바꾸면 계획 수정 절의 2~5번을 한다.
7. 결정이 화면을 바꾸면 화면 초안 확정본을 고친다([screen-draft.md](screen-draft.md)).
8. `done` 으로 보고한다. `ARTIFACTS` 에 `item=` 과 바꾼 블록(`blocks=decisions,verify`)을 쓰고, `WRITES` 에 본문 · 기록 수정을 쓴다.

## 결정 칸 규칙

- 이미 적힌 결정 칸은 고치지 않는다. 바꿔야 하면 사람에게 돌려준다(`aw tracker decide` 가 종료 3 `decided` 를 낸다).
- 결정을 따로 기록(댓글)으로 남기지 않는다. 결정 표 칸이 원본이다.
- 명세와 다르게 정한 결정이면 그 `D-n` 질문 끝에 `[needs-spec-update]` 가 붙어 있다. 명세는 고치지 않는다.
