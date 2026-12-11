# 경로 판단 · 판단 슬롯

감독은 요청마다 경로 하나를 고르고, 판단 슬롯 안에서만 사람의 판단이 필요한 항목을 진행한다. 경로별 흐름은 [docs/overview.md](../../../docs/overview.md) 3 · 4절이 정한다.

## 경로 고르기

아래 순서에서 처음 맞는 줄로 고른다.

| 순서 | 조건 | 경로 |
| --- | --- | --- |
| 1 | 사람이 `direct` 를 붙였다. 또는 작업 항목 없이 처리하라고 했다 | `direct` |
| 2 | 사람이 `item` 을 붙였다. 또는 기존 작업 항목 ID 를 줬다 | `standard`(간단해 보여도 analyze 부터) |
| 3 | 명세 경로를 줬다 | 아래 design 경로와 명세 입력 |
| 4 | 사람이 `design` 을 붙였다. 또는 설계(명세 작성 · 개정)부터 하라고 했다 | [사람이 처음부터 설계를 고를 때](#사람이-처음부터-설계를-고를-때) |
| 5 | 경로 지정이 없고, 감독이 요청 원문 · 첨부 캡처만 보고 간단한 수정으로 판단했다 | `direct` |
| 6 | 그 밖, 또는 판단이 서지 않는다 | `standard` |

- 사람의 경로 지정은 감독 판단보다 먼저다.
- 간단한 수정은 아래를 모두 만족하는 요청이다.
  1. 문구 수정, 기존 동작을 편하게 하는 사용성 개선, 원인과 기대 결과가 요청에 드러난 작은 결함(표시 오류 포함) 중 하나다.
  2. 원하는 결과가 요청에 이미 있다. 새 정책이나 새 화면 흐름을 정할 일이 없다.
  3. 고칠 곳이 한두 곳이다.
  4. `routes.risk_areas`(기본 `schema` · `auth` · `pii` · `external-call` · `api-contract`)에 닿지 않을 것으로 보인다.
- 감독은 코드를 읽고 경로를 고르지 않는다. 판단 근거는 요청 원문과 첨부뿐이다.
- 단계 하나만 필요한 요청(작업 항목만 쓰기, 검증만 하기)은 러너를 띄우지 않는다. 그 단계 스킬을 쓰라고 알린다.
- 화면 시안 · 레이아웃 · 시각 개선 요청은 v2 의 `ui-design` 경로 몫이다. v1 에서는 `standard` 로 받는다(아래 ui-design).

### ROUTE 줄

감독은 고른 경로와 이유를 요청 파일 첫 줄에 쓴다. 러너는 이 줄로 direct 조건 점검 여부를 정한다.

```text
ROUTE: direct — 사람 지정
ROUTE: direct — 감독 판단: 문구 수정, 위험 영역 밖
ROUTE: standard — 기본
```

### 감독이 direct 를 골랐을 때

1. 근거 한 구와 바꾸는 법을 한 줄로 알린다. 예: `direct 로 진행한다(문구 수정, 위험 영역 밖). item 이라고 하면 analyze 부터 한다.`
2. 사람이 바꾸라고 하면 direct 러너 Task 를 `aw task update <task> status=completed result="route-switch — 사람 지시"` 로 닫는다.
3. 같은 작업 공간 · 요청 파일로 `ROUTE: standard` analyze 러너를 띄운다. 요청 파일 첫 줄을 새 경로로 고친다.
4. 러너가 답을 기다리는 중이면 2 를 하지 않는다. 그 질문의 게이트를 풀 때 사람의 말을 판정으로 받는다.

러너가 `BLOCKED route-switch` 로 끝나면(direct 경로가 위험 영역에 닿았다) 감독은 묻지 않고 같은 작업 공간 · 요청으로 `ROUTE: standard` 러너를 띄운다(dispatch/v1).

## direct 경로의 차이

- direct 는 analyze 러너와 approval 게이트를 건너뛴다. 러너 하나가 analyze(분석 문서) → implement → checks → ship → verify 를 잇는다. 근거: 간단한 수정을 이렇게 처리했을 때 건너뛴 단계 때문에 생긴 문제가 없었다.
- 작업 항목이 없다. 그 요청의 Task · 게이트 · 인계 폴더는 모두 상태 키 `new-<slug>` 를 쓴다. 근거: direct 러너 여럿이 섞이지 않게 한다.
- 전달물이 생기면 security · merge 게이트 질문에 전달물 ID 를 함께 쓴다.
- 범위와 수용 기준의 원본은 작업 항목이 아니라 분석 문서 `<work_dir>/analysis.md` 다. 역할은 검증 결과를 작업 항목 대신 전달물 기록에 남긴다(`run-item` · 단계 스킬 몫).
- 러너가 끝난 뒤는 standard 실행 러너와 같다: security → 머지 전 정렬 → merge. `auto_merge.enabled` 가 켜져 있으면 자동 머지 점검을 먼저 한다([merge.md](merge.md#자동-머지)).
- 판단 슬롯은 `new-<slug>` 를 작업 항목 ID 처럼 묶어 센다.

## design 경로와 명세 입력

### analyze 가 설계 먼저를 물을 때

1. analyze 러너가 `DESIGN` 질문을 올리면 `design` 게이트를 만든다([gates.md](gates.md#질문-분류)). 답은 `DESIGN: <n>` 이다.
2. 사람이 설계 먼저를 고르면 러너는 작업 항목을 게시하지 않고 `DESIGN` 완료 보고(`REASON=<근거> → <다음 명령>`)로 끝난다. analyze Task 는 `completed` · `design-stop` 으로 닫힌다.
3. 감독은 기동 명세 `ROUTE: design` 을 쓴다(`DESIGN_BASIS` = `REASON`, `REQUEST_FILE` · `WORK_DIR` · `WORKSPACE`).
4. `aw runtime launch_session --layer design` 으로 L1 설계 세션(`design-intake` 스킬)을 띄운다. 영수증은 `<work_dir>/design-session.json` 이다.
5. Task 하나에 설계 세션은 한 번만 띄운다. 영수증이 있으면 `already` 와 기존 세션을 알린다. 다시 띄우기는 사람이 요청할 때만 하고, 옛 영수증을 시각을 붙인 이름으로 옮긴 뒤 띄운다.
6. 감독은 설계 문서를 읽거나 고치지 않는다. 설계 변경은 설계 세션의 몫이다.

### 사람이 처음부터 설계를 고를 때

analyze 러너를 띄우지 않고 설계 세션을 바로 띄운다. `ROUTE: design` 기동 명세는 `TASK` 줄이 필수인데 `aw task create --stage` 에는 `design` 단계가 없다. 그래서 analyze Task 를 만들어 기동 명세를 담고, 설계 세션을 띄운 뒤 `design-stop` 으로 닫는다.

1. 요청 파일을 `<work_dir>/request.md` 에 쓴다.
2. 기동 명세를 쓴다. `ROUTE: design — 사람 지시: <요지>` · `KEY` · `DESIGN_BASIS: <사람이 고른 이유> → <design-intake 다음 명령>` · `REQUEST_FILE` · `WORK_DIR` · `WORKSPACE`. `TASK` 줄은 비워 둔다.
3. `aw task create --item <KEY> --stage analyze --title "<설계 요지>" --spec <기동 명세> --op-key <KEY>-design-<n>` 로 Task 를 만든다. aw 가 `TASK` 줄을 넣고 dispatch/v1 로 검증한다.
4. 위 [analyze 가 설계 먼저를 물을 때](#analyze-가-설계-먼저를-물을-때) 4 · 5 번대로 `launch_session` 을 부른다(영수증 `<work_dir>/design-session.json`).
5. 띄웠으면 `aw task update <task> status=completed result="design-stop — 사람이 설계 세션을 고름(analyze 건너뜀), 설계 세션 <NEW_SESSION>"` 으로 닫는다. 닫은 Task 는 result 를 다시 고칠 수 없으므로 세션 ID 를 받은 뒤에 닫는다.
6. 띄우지 못했으면(`LAUNCHED=no`) Task 를 `status=failed` 로 닫고 사람에게 `MANUAL` · `ERROR` 를 알린다. `ready` 로 두면 감독이 다음 배정에서 이 Task 를 analyze 러너로 띄울 수 있다.

### 명세 경로를 받을 때

1. 경로가 있는지만 확인한다. 본문은 읽지 않는다.
2. `aw decompose <SPEC> --dry-run` 으로 단계 수를 본다.
3. 단계가 둘 이상이면 `plan-decompose` 스킬(L2)로 작업 항목을 나누게 한다. 나뉜 항목은 `<항목 ID> design=<명세 경로>` 로 하나씩 접수한다.
4. 단계가 하나(`REASON=single-step`)면 `standard` analyze 러너를 `DESIGN_DOC: <경로> (step S1)` 로 띄운다.
5. `<항목 ID> design=<명세 경로>` 는 `standard` analyze 러너를 `DESIGN_DOC: <경로> (step <항목의 step>)` 로 띄운다. 단계는 작업 항목의 `step` 필드에서 읽는다.
6. 명세에서 시작한 항목의 analyze 가 끝났는데 명세 단계 표에 항목 ID 가 없으면, 사람에게 `aw spec link <SPEC> --step S<n> --item <ID>` 를 알린다. 감독은 명세를 고치지 않는다.

## ui-design (v2 예약)

v1 에서는 고르지 않는다([ADR 0007](../../../docs/adr/0007-ui-design-route-later.md)). 공유 작업 공간 하나를 쓰는 경로가 생기면, 그 경로는 판단 슬롯 대신 경로 전용 슬롯으로 센다. 그 요청의 전달물이 머지 · 닫힘 되고 러너가 공유 작업 공간을 브랜치 없는 상태로 돌릴 때까지 슬롯은 찬 것으로 본다. 세부는 v2 에서 정한다.

## 판단 슬롯

판단 슬롯은 사람이 동시에 붙잡는 판단 흐름 수를 제한한다. 러너 수나 작업 공간 수가 아니고, 작업 공간 환경의 슬롯과도 다르다. 상한은 `limits.judgment_slots`(기본 5)다. 근거: 사람이 한 번에 맥락을 유지할 수 있는 판단 수에 맞춘다.

### 세는 법

- 감독은 손으로 세지 않고 `aw slots` 의 `USED` · `LIMIT` · `FREE` · `WAITING` · `ITEMS` 를 쓴다. 인박스 첫 줄 `SLOTS` 도 같은 값이다.
- 진행 중 항목은 다음 중 하나다.
  1. 그 항목의 가장 최근 러너 Task(`analyze` · `run` · `direct`)가 `ready` · `dispatched` · `blocked` 다. 인계 · 재시도로 대체된 옛 Task 는 세지 않는다. `blocked` 는 슬롯을 쓰는 게이트를 기다릴 때(또는 기다리는 게이트가 없을 때)만 센다.
  2. 슬롯을 쓰는 kind 의 게이트가 pending 이다([gate/v1](../../../contracts/gate/v1/README.md#게이트-종류) 판단 슬롯 열).
  3. 예외 항목은 1 을 세지 않고, 2 는 판단 게이트(`decision` · `input` · `review` · `design`)만 센다. 예외 항목도 사람이 판단할 질문이 걸린 동안은 슬롯을 쓴다.
- approval · security · merge · verify-skip 게이트만 남은 항목은 세지 않는다. 근거: 질문이 고정문이라 새 맥락이 필요 없고, 기다리는 러너도 없다. 이 게이트는 인박스에서 사람 확인 순위로 꺼낸다.
- 새 요청은 상태 키 `new-<slug>` 로 Task 와 게이트를 묶어 한 번만 센다.

### 슬롯과 관계없이 띄우는 것

- 승인된 실행 러너. approval 을 기다리는 항목은 슬롯을 쓰지 않는다. 근거: 승인 대기가 길어도 새 요구사항 분석이 막히지 않게 한다. 승인되면 러너가 슬롯을 다시 쓰므로 잠시 상한을 넘을 수 있다.
- 인계 · 재시도로 다시 띄우는 러너. 이미 그 항목의 것이다.
- 예외 항목(아래).

### 대기 Task

1. 슬롯이 다 찼으면 작업 공간을 만들지 않는다.
2. 대기 명세를 쓴다: 요청 파일(요청 원문 · 사람 지시), 기동 명세(항목 ID · 설계 문서 · 경로).
3. `aw task create --item <key> --stage <analyze|direct> --status pending --title "<제목>" --spec <파일>` 로 대기 Task 를 만든다.
4. 한 줄 알린다. 예: `판단 슬롯 5/5 — task-0012 대기. 빈자리가 나면 띄운다.`
5. 사람이 순서를 바꾸면 대기 순서만 바꾼다. 진행 중 항목을 밀어내지 않는다. 바뀐 순서는 감독 인계 파일의 `waiting` 절에 적는다.

### 빈자리 채우기

- 빈자리는 approval · security 로 넘어감, 중단, 끝남으로 생긴다.
- 감독은 이벤트를 처리할 때마다 턴을 끝내기 전에 `aw slots` 를 본다. `FREE` 가 0 보다 크고 `WAITING` 이 있으면 가장 먼저 만든 대기 Task(사람이 순서를 바꿨으면 그 순서)부터 띄운다.
- 띄우는 법: 새 Task 를 `ready` 로 만들어 접수 4 단계(작업 공간)부터 한다. 옛 대기 Task 는 `aw task update <task> status=completed result=released` 로 닫는다.

## 예외 (exempt)

- 예외 기준: 간단한 작업(바뀔 파일이 적고, 정할 것이 없고, 화면 흐름이 바뀌지 않음) 또는 배치 작업(같은 절차를 여러 대상에 반복).
- 사람이 `exempt` 를 붙였거나 요청만으로 기준이 분명할 때만 예외로 둔다. 애매하면 두지 않는다.
- 감독이 판단해 예외로 두었으면 한 줄 알린다. 사람이 아니라고 하면 다음 Task 부터 예외를 뗀다.
- 예외 항목은 대기 없이 바로 띄운다(`aw task create --exempt`, 기동 명세 `EXEMPT: yes`). 판단 게이트가 걸린 동안은 슬롯을 쓴다(세는 법 3). 접수 때 작업 공간도 만든다. 환경 자원이 모자라 러너가 막히면 environment 게이트로 다룬다.
- analyze 보고에서 범위가 기준보다 크거나, 예외 러너가 `D-n` · `Q-n` 을 물으면, 다음 Task 부터 예외를 뗀다. Task 필드는 만든 뒤 바꿀 수 없기 때문이다. 이때 슬롯이 잠시 상한을 넘을 수 있고, 그동안 대기 Task 를 띄우지 않는다.
- 예외 표지는 게이트로 옮기지 않는다(gate/v1).

## 기한 (due)

- 사람이 기한을 말할 때만 단다. 감독은 기한을 짐작해 달지 않는다.
- 기한은 그 항목의 다음 Task 부터 `--due` 로 단다. 만든 Task 는 고칠 수 없다. 항목의 기한은 가장 최근 Task 의 기한이다(늦추거나 지운 값이 이긴다).
- 게이트는 걸린 Task 의 기한을 받는다. 인박스는 이 기한으로 `due_soon` 순위(`gates.due_soon_days`)를 정한다.
