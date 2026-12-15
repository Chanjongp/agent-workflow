# role-input/v1 — 러너가 역할을 띄울 때 넘기는 입력 줄

- 상태: v1 · 생산자: L3 실행 러너 · 소비자: L3a 단계 역할(analyze · implement · ship · verify)
- 검증기: `scripts/awf/contracts/role_input.py`

## 목적

역할은 새 컨텍스트로 뜬다. 역할은 대화 기록 없이 이 입력 줄 · 상태 파일 · 인계 파일만으로 일을 시작하고 이어 가야 한다.
입력 꼴이 정해져 있지 않으면 러너마다 다른 문장으로 입력을 넘기고, 역할은 빠진 입력을 추측한다.
이 계약은 역할마다 받아야 할 키와 값의 꼴을 정한다. 규칙은 역할 정의가 갖고, 입력 줄은 ID · 경로 · 값만 나른다.

## 형식

- 러너는 역할 프롬프트 맨 앞에 `KEY: value` 줄 묶음을 둔다. 첫 줄은 `ROLE: <역할>` 이다.
- 블록은 첫 빈 줄에서 끝난다. 빈 줄 뒤에는 사람 글을 붙일 수 있다. 검증기는 빈 줄 뒤를 보지 않는다.
- 키 하나는 한 줄이다. `CHECKS_GATE` · `ROLLBACK_INPUT` · `DECISION_ADD` 만 아래에 이어지는 줄(`- ` 로 시작)을 받는다.
- 키 순서는 자유다. 같은 키를 두 번 쓰지 않는다.

```text
ROLE: implement
ITEM: W-0004
STATE: /state/sample/items/W-0004.json
WORK_DIR: /work/sample/W-0004
REPORT: stage-report/v1
WORKSPACE: /work/sample/W-0004/ws
BRANCH: feat/w-0004-login-copy
APPROVED_PLAN: /work/sample/W-0004/plan.md
ROLLBACK_INPUT: verify — SC-02 실패
- 재현: 비밀번호 칸을 비우고 로그인 버튼을 누른다
CONTEXT_HANDOFF: pct=40 tokens=200000 file=/work/sample/W-0004/handoffs/implement-2-h1.md
```

## 역할별 필수 · 선택 키

● 필수 · ○ 선택 · 빈 칸은 그 역할에 쓰지 않는 키다. 쓰지 않는 키를 넣으면 검증기가 거부한다.

| 키 | analyze | implement | ship | verify |
| --- | --- | --- | --- | --- |
| `ROLE` · `ITEM` · `STATE` · `WORK_DIR` · `REPORT` | ● | ● | ● | ● |
| `INPUT` | ● | | | |
| `WORKSPACE` | ○ | ● | ● | ● |
| `BRANCH` | | ● | ● | ○ |
| `CHECKS_GATE` | | | ● (정렬 제외) | |
| `CHANGE` · `EXPECTED_HEAD` · `RUN` | | | | ● |
| `TITLE` · `ANALYSIS` · `DECISIONS_ANSWERED` · `RESUME_FROM` · `CONTEXT_HANDOFF` | ○ | ○ | ○ | ○ |
| `MODE` | ○ | | ○ | |
| `DESIGN_JUDGMENT` · `PLAN_REVISION` · `DECISION_ADD` | ○ | | | |
| `PRE_REBASE_SHA` | | | ○ | |
| `ITEM_RULES` | ○ | | | |
| `DESIGN_DOC` | ○ | ○ | | |
| `APPROVED_PLAN` · `ROLLBACK_INPUT` · `COPY_RULES` | | ○ | | |
| `REVIEW_ROUND` · `REVIEW_MODELS` | | | ○ | |
| `PLAN_RECORD` · `RERUN_SCOPE` · `PREVIOUS_RUN` | | | | ○ |

## 필드

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `ROLE` | 모두 | `analyze` · `implement` · `ship` · `verify` | 첫 줄이다 |
| `ITEM` | 모두 | 상태 키: 작업 항목 ID 또는 `new-<slug>` | state/v1 의 `key` 와 같다. 공백 없음 |
| `STATE` | 모두 | 상태 파일 경로 `<state_dir>/items/<key>.json` | 역할은 읽기만 한다 |
| `WORK_DIR` | 모두 | 작업 폴더 경로 | 역할 산출물과 역할 인계 파일을 이 폴더에 쓴다 |
| `REPORT` | 모두 | `stage-report/v1` | 역할이 돌려줄 보고 계약. 다른 값이면 거부한다 |
| `INPUT` | analyze | 요청 파일 경로 또는 작업 항목 ID | |
| `WORKSPACE` | implement · ship · verify | 작업 공간(worktree) 경로 | analyze 에 주면 analyze 는 코드를 읽기만 한다 |
| `BRANCH` | implement · ship | 브랜치 이름 | 공백 없음. verify 에는 선택 |
| `CHECKS_GATE` | ship(`MODE: align` 제외) | 첫 값 `pass` 또는 `skipped — <이유>`. 이어지는 줄은 implement 보고의 `CHECKS` 줄 그대로 | 이어지는 줄 꼴은 `<검사> — pass\|fail\|n/a [— 이유]`. `skipped` 는 사람이 검사를 건너뛰라고 판정한 경우다. 머지 전 정렬은 검사 게이트를 다시 거치지 않아 없어도 된다 |
| `CHANGE` | verify | 전달물 ID | 공백 없음 |
| `EXPECTED_HEAD` | verify | 커밋 해시(16진수 7~40자) | 작업 공간 HEAD 가 다르면 verify 는 `blocked` 로 보고한다 |
| `RUN` | verify | 1 이상의 정수 | 2 이상이면 `RERUN_SCOPE` 와 `PREVIOUS_RUN` 이 있어야 한다 |
| `TITLE` | 선택 | 작업 제목 한 줄 | |
| `ANALYSIS` | 선택 | 분석 문서 경로 | direct 경로에서 작업 항목 본문 대신 읽는다. `MODE: direct` 면 analyze 가 이 경로에 분석 문서를 쓰므로 필수다 |
| `DECISIONS_ANSWERED` | 선택 | `D-1: 2 / D-2: 1` | decision/v1 답 꼴. 질문한 인스턴스가 없어 역할을 새로 띄울 때 받은 답을 넣는다 |
| `RESUME_FROM` | 선택 | 이어받을 인계 파일 경로 | handoff/v1 의 이어받기 규칙을 따른다 |
| `CONTEXT_HANDOFF` | 선택 | `pct=<n> tokens=<n> file=<경로>` | 인계 기준(`limits.handoff_context_pct` · `limits.subagent_handoff_tokens`)과 이번에 쓸 인계 파일 경로 |
| `MODE` | 선택 | analyze: `analyze-first` · `direct`. ship: `align` | `analyze-first`: 작업 항목 게시 뒤 계획까지 쓰고 approval 게이트를 기다린다. `direct`: 작업 항목을 게시하지 않고 `ANALYSIS` 에 분석 문서를 쓴다. `align`: ship 이 머지 전 정렬(rebase · 커밋 · push · patch-id 비교)을 한다. 러너는 상태 stage 가 `align` 일 때 넣는다 |
| `PRE_REBASE_SHA` | 선택 | 커밋 해시(16진수 7~40자) | `MODE: align` 이면 필수, 그 밖에는 쓰지 않는다. rebase 직전 HEAD(상태 `pre_rebase_sha`)다. ship 은 작업 공간 HEAD 가 이 값과 다르면 `blocked` 로 보고하고, rebase 전후 patch-id 비교의 기준으로 쓴다 |
| `ITEM_RULES` | analyze 선택 | 경로 문자열을 담은 한 줄 JSON 배열 | 팀 파일부터 읽고 계약과 충돌하는 지시를 무시한다 |
| `DESIGN_DOC` | 선택 | `<경로> (step S<n>)` | implement 는 이 항목 몫 `(step S<n>)` 을 꼭 붙인다. analyze 는 단계를 모를 때 경로만 쓴다 |
| `DESIGN_JUDGMENT` | 선택 | `yes` | analyze 가 설계 판정(`full` · `none`)을 한다. `full` 이면 `DESIGN` 줄 하나로 보고한다 |
| `PLAN_REVISION` | 선택 | `<수정 내용> [— record <계획 기록 위치>]` | 있으면 analyze 는 분석 · 게시를 건너뛰고 계획만 고친다 |
| `DECISION_ADD` | 선택 | 이어지는 줄: `D-n` 질문 줄과 `answer: D-n: <답> — <출처>` 줄 | 구현 중 정한 결정을 작업 항목 결정 표에 적게 한다. 질문 줄마다 answer 줄이 하나 있다 |
| `APPROVED_PLAN` | 선택 | 계획 파일 경로 또는 계획 기록 위치 | direct 경로에서는 쓰지 않고 `ANALYSIS` 를 쓴다 |
| `ROLLBACK_INPUT` | 선택 | 첫 값 `<종류> [— <요약>]`, 이어지는 줄은 상세 | 종류는 아래 되돌림 입력 표. `R-n` · `D-n` 줄은 decision/v1 꼴이어야 한다 |
| `COPY_RULES` | 선택 | style pack 이름 또는 제품 UX 문서 경로 | 사용자에게 보이는 문구(라벨 · 버튼 · 안내 · 오류)를 바꿀 때 따른다. profile `style.product_copy` 가 켜져 있으면 러너가 넣는다 |
| `REVIEW_ROUND` | 선택 | `<k>` 또는 `<k>c<j>` · `<k>s<j>` · `<k>g<j>` · `<k>r<j>` | 아래 리뷰 회차 규칙. 없으면 ship 은 1 로 본다 |
| `REVIEW_MODELS` | 선택 | `first <등급> / delta <등급>` | 등급은 profile `models` 의 키다. 없으면 ship 은 profile 기본 등급을 쓴다 |
| `PLAN_RECORD` | 선택 | 트래커의 계획 기록 위치 | verify 는 구현이 끝난 `T-nn` 을 이 기록에서 체크한다 |
| `RERUN_SCOPE` | 선택 | `all` · `none [— <근거>]` · `AC-01, AC-03 — <근거>` | 아래 재실행 범위 규칙 |
| `PREVIOUS_RUN` | 선택 | 앞 run 의 기록 위치 | 앞 run 에서 통과한 SC 를 인용할 때 쓴다 |

### 되돌림 입력 종류 (`ROLLBACK_INPUT`)

| 종류 | 계기 | 세는 곳 | 이어지는 줄 |
| --- | --- | --- | --- |
| `checks` | 검사 게이트 실패(필수 검사 줄 없음 · `fail`), CI 실패 | `rollbacks.checks` | 빠진 검사 이름 또는 오류 끝부분, CI 작업 이름 |
| `review` | 반영할 리뷰 지적(자동 반영 + 사람이 반영을 고른 것) | `rollbacks.review` | 반영할 `R-n` 줄 |
| `verify` | verify `failed`(제품 결함) | `rollbacks.verify` | 실패 SC · 재현 · 원인 추정 |
| `security-fix` | 후속 메시지 `security-fix` | `followups_count.security` | 수정 요청 내용 |
| `comments` | 후속 메시지 `comments`(전달물 리뷰 코멘트 반영) | `followups_count.comment` | 반영할 `R-n` 줄 |
| `regenerate` | 머지 전 정렬에서 파생 경로를 다시 만든다 | `followups_count.regenerate`(되돌림 아님) | 다시 만들 경로와 `merge.regenerate` 명령 |

### 리뷰 회차 (`REVIEW_ROUND`)

- `k` = `rollbacks.review + 1`. 리뷰 반영으로 새 implement 를 띄울 때마다 1 씩 는다.
- 후속 작업 뒤 재리뷰는 `k` 뒤에 접미사를 붙인다: 코멘트 반영 `c<j>`, 보안 수정 `s<j>`, 사람이 충돌을 합친 정렬 뒤 delta 리뷰 `r<j>`. `j` 는 상태 `followups_count` 의 `comment` · `security` · `rebase` 값이다(1부터). 접미사 꼴은 [handoff/v1 후속 회차](../../handoff/v1/README.md#후속-회차)가 정하고, 파생 재생성 `g<j>` 도 같은 꼴이다(재생성은 리뷰를 다시 하지 않으므로 리뷰 회차에는 보통 나오지 않는다).
- 러너는 `aw role-input <key> ship --followup <comment|security|rebase>` 로 이 값을 상태에서 계산해 넣는다.
- ship 은 이 값으로 리뷰 인스턴스 이름과 리뷰 인계 파일 이름(`review-<회차>-h<m>.md`)을 정한다. 그래서 ship 이 다시 떠도 이름이 겹치지 않는다.

### 재실행 범위 (`RERUN_SCOPE`)

러너는 verify 2회차부터 범위를 계산해 넣는다.

1. 앞 run 의 HEAD(`verify_last_sha`) 이후 바뀐 파일을 구한다.
2. 그중 이 전달물이 바꾼 파일만 남긴다. 기준 브랜치에서 rebase 로 들어온 변경을 빼기 위해서다.
3. 남은 파일이 닿는 화면 · 동작의 AC 와, 앞 run 에서 실패한 SC 의 AC 를 고른다. 값은 `AC-02, AC-05 — <근거>` 다.
4. 남은 파일이 테스트 · 문서 · 파생 경로(`merge.derived_paths`)뿐이면 `none — <근거>` 다. verify 는 회귀 한 건만 돌린다.
5. 앞 run 의 HEAD 가 없거나, 계산이 실패하거나, 닿는 AC 를 정할 수 없으면 `all` 이다.

## 단계 계약

역할마다 받는 것, 내는 것, 끝났다고 말할 조건, 보고 STATUS 를 고르는 기준이다. 보고 꼴은 stage-report/v1 이 정한다.

| 역할 | 입력 | 출력 | 완료 조건(done) | needs_decision | blocked | failed | 하지 않는 것 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| analyze | `INPUT`. 선택 `ITEM_RULES` · `DESIGN_DOC` · `DESIGN_JUDGMENT` · `MODE` · `PLAN_REVISION` · `DECISION_ADD` | 작업 항목(게시) 또는 분석 문서(direct), 결정 필요 표, `plan/v1`(계획 파일 + 계획 기록) | 작업 항목이나 분석 문서가 있다. AC 마다 ID 가 있다. 막는 `D-n` 이 모두 정해졌다. 모든 AC 가 `T-nn` 에 걸린다 | 정책 · 요구사항 `D-n`, 입력 부족 `Q-n`(상위 항목을 모름 포함), 설계 먼저 `DESIGN` | 트래커 · 저장소를 읽거나 쓸 수 없다 | 쓰지 않는다. 판단할 근거가 없으면 `Q-n` 으로 묻는다 | 코드 수정, 다른 작업 항목 쓰기, 하위 항목 분해, 작업 항목 닫기 |
| implement | `WORKSPACE` · `BRANCH`. 선택 `APPROVED_PLAN` · `DESIGN_DOC`(단계 몫) · `ROLLBACK_INPUT` · `COPY_RULES` · `ANALYSIS` | 바꾼 파일, 테스트, 바뀐 범위에 맞는 검사 결과(`CHECKS`), 미완성 표지 검색 결과 | 관련 테스트와 범위별 필수 검사(profile `[[checks]]`)가 통과한다. 미완성 표지(남겨 둔 TODO, 건너뛴 테스트 같은 표지)가 없다 | 승인된 계획과 다르게 해야 한다, 정책이 모호하다(`D-n`), 범위 상한을 넘어 나눠야 한다 | 환경 때문에 검사를 돌릴 수 없다 | 이 역할 안에서 고치지 못한 검사 실패(명령 · 오류 끝부분) | 커밋 · push · 트래커 쓰기 · 리뷰 부르기 |
| ship | `WORKSPACE` · `BRANCH` · `CHECKS_GATE`. 선택 `REVIEW_ROUND` · `REVIEW_MODELS` · `ANALYSIS` · `MODE: align` · `PRE_REBASE_SHA` | 리뷰 지적(`R-n`), 커밋, 전달물, HEAD, CI 결과, 작업 항목 연결 방식, 보안 분류, 리뷰 기록 블록. 정렬이면 rebase 뒤 HEAD · 기준 쪽을 받은 파일, 커밋 · push 뒤 `range_diff` | 전달물이 생기고 작업 항목과의 연결을 확인했다. 정렬이면 맡은 걸음(rebase 또는 커밋 · push · 비교)을 끝냈다 | 리뷰 지적 `R-n`(러너가 자동 판정한다), 연결 방식을 정할 수 없다 | push · 전달물 생성 권한이 없다, 정렬 중 코드 충돌(`code conflict: <파일>`) | CI 실패(작업 이름 · 로그 끝부분) | 코드 수정, 새 브랜치, 다른 브랜치 push, lease 없는 강제 push |
| verify | `WORKSPACE` · `CHANGE` · `EXPECTED_HEAD` · `RUN`. 선택 `PLAN_RECORD` · `RERUN_SCOPE` · `PREVIOUS_RUN` · `ANALYSIS` | SC/AC 판정, 검증 기록, 체크한 AC · `T-nn`, 검증한 HEAD | AC 마다 판정을 기록했다. 통과한 AC 를 체크했다. 끝난 `T-nn` 을 체크했다 | 기대 결과가 정책상 정해지지 않았다(`D-n`) | 검증 도구 없음, 서버 기동 실패, HEAD 불일치, 데이터를 준비할 수 없음(판정은 `not_run`) | 제품 결함(실패 SC · 재현 · 원인 추정) | 코드 수정, AC 체크 밖의 본문 수정, 계획 기록의 체크 밖 수정, 실행 환경 내리기(러너 몫) |

러너가 역할 없이 직접 하는 단계는 둘이다. 이 두 단계는 role-input 을 쓰지 않는다.

- 작업 공간 준비(`workspace`): profile 의 작업 공간 명령으로 작업 공간 · 브랜치를 만들고 상태에 적는다. 실패하면 러너가 `BLOCKED environment` 로 끝낸다.
- 검사 게이트(`checks`): implement 보고의 `CHECKS` 를 바뀐 범위의 필수 검사 줄과 대조한다. 줄이 없거나 `fail` 이면 implement 로 되돌린다(`ROLLBACK_INPUT: checks`). 환경 때문에 돌릴 수 없으면 감독에게 묻는다.

## 규칙

1. 러너는 역할을 띄울 때마다(처음 · 인계 뒤 · 세션이 닫혀 다시 띄울 때) 이 블록을 새로 만든다. 규칙 문장을 프롬프트에 다시 쓰지 않는다.
2. 러너는 ship 을 띄울 때 `REVIEW_ROUND` 와 `REVIEW_MODELS` 를 늘 넣는다. 등급 줄이 빠지면 리뷰 역할이 ship 의 등급을 따라가 첫 리뷰가 낮은 등급으로 돈다.
3. 러너는 verify 를 띄우기 직전에 `EXPECTED_HEAD` 를 상태 `verify_last_sha` 에 적는다. 2회차부터는 재실행 범위를 먼저 계산한 뒤 이 값을 바꾼다.
4. 값에 개인정보(사람 이름 · 연락처 · 식별번호 · 계좌)를 넣지 않는다. 검증기는 이메일 · 휴대폰 번호 · 식별번호 꼴을 거부한다.
5. 역할은 첫 줄이 `ROLE` 이 아니거나 필수 키가 빠졌으면 값을 지어내지 않는다. 역할은 `needs_decision` 과 `Q-n` 으로 빠진 입력을 묻는다.
6. 역할은 모르는 키를 무시한다. 그 역할에 쓰지 않는 키를 받으면 무시하고 보고 `NOT_DONE` 에 한 줄 남긴다.
7. `RESUME_FROM` 이 있으면 역할은 인계 파일을 먼저 읽고 `first_action` 부터 한다(handoff/v1).
8. `CONTEXT_HANDOFF` 가 있으면 역할은 작업 단위를 끝낼 때마다 컨텍스트를 잰다. 런타임 어댑터에 인계 훅이 있으면 역할은 스스로 재지 않고, 훅이 넣는 인계 지시를 잰 결과와 같이 다룬다. 기준을 넘으면 `file` 경로에 인계 파일을 쓰고 stage-report 의 인계 종료 두 줄로 끝낸다.
9. 역할은 상태 파일을 쓰지 않는다. 상태 쓰기는 러너만 한다.

## 버전

- v1 에서 선택 키를 더하는 것은 호환된다. 역할은 모르는 키를 무시한다.
- 필수 키를 더하거나, 키의 뜻 · 값 꼴을 바꾸면 v2 다.
- `REPORT` 값은 역할이 돌려줄 보고 계약의 major 다. stage-report 가 v2 가 되면 러너는 역할이 아는 major 를 넣는다.

## 예시

- 정상: `examples/valid/`
  - `analyze-first.md` — standard 경로에서 요청 파일로 시작하는 analyze. 빈 줄 뒤 사람 글이 있다.
  - `analyze-decision-add.md` — 구현 중 정한 결정을 결정 표에 적게 하는 새 analyze.
  - `implement-verify-rollback.md` — verify 실패로 되돌아온 implement(설계 단계 몫 · 되돌림 입력 · 문구 규칙).
  - `ship-review-round.md` — 검사 게이트를 통과한 뒤 리뷰 2회차 ship.
  - `ship-align.md` — 머지 전 정렬 ship(`MODE: align` · `PRE_REBASE_SHA`, 검사 게이트 줄 없음).
  - `verify-run2-direct.md` — direct 경로의 verify 2회차(분석 문서 · 재실행 범위 · 인계 이어받기).
- 위반: `examples/invalid/`
  - `missing-role-key.md` — verify 필수 키 `EXPECTED_HEAD` 가 없다.
  - `unknown-role.md` — `ROLE` 값이 역할 4개 밖이다.
  - `misplaced-key.md` — ship 전용 키 `CHECKS_GATE` 를 implement 에 넣었다.
  - `run2-without-scope.md` — verify 2회차인데 `RERUN_SCOPE` · `PREVIOUS_RUN` 이 없다.
  - `bad-answer.md` — `DECISIONS_ANSWERED` 꼴이 `ID: n` 이 아니다.
  - `report-version.md` — 첫 줄이 `ROLE` 이 아니고 `REPORT` 가 `stage-report/v1` 이 아니다.
  - `pii.md` — `TITLE` 에 휴대폰 번호 꼴이 있다.
  - `align-without-sha.md` — ship `MODE: align` 인데 `PRE_REBASE_SHA` 가 없다.
