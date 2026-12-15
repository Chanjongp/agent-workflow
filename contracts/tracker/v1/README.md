# tracker/v1 — 역할 · 러너 · 감독과 트래커 어댑터 사이의 연산

- 상태: v1 · 생산자: 트래커 어댑터(`local` 구현, `github` 이슈 생성 · 갱신과 PR 출고 지원) · 소비자: L3a 역할(analyze · ship · verify), L3 러너, L4 감독, L2 계획
- 검증기: 문서만. 연산 목록 계약이라 예시 파일과 검증기를 두지 않는다. 쓰기 연산이 지키는 본문 수정 규칙은 [guard-policy/v1](../../guard-policy/v1/README.md)이 정한다

## 목적

작업 항목 · 전달물 · 기록은 트래커에 있고, 사람과 에이전트가 같은 본문을 함께 고친다. 에이전트가 트래커 명령으로 본문을 바로 덮어쓰면 그 사이 사람이 쓴 줄이 사라진다. 이 계약은 트래커를 읽고 쓰는 연산을 정하고, 모든 쓰기가 같은 길(쓰기 래퍼)을 지나게 한다. 쓰기 래퍼는 받은 원본과 비교해 허용한 줄만 바꾸고, 그 사이 원격이 바뀌었으면 쓰지 않는다. 어댑터는 연산을 자기 트래커의 명령이나 파일로 바꾼다.

## 용어

| 용어 | 뜻 |
| --- | --- |
| 작업 항목(item) | work-item/v1 하나. local 트래커 ID 는 `W-NNNN` |
| 전달물(change) | 머지할 변경 하나(profile `delivery.kind`: `pr` · `patch` · `push`). local 트래커 ID 는 `C-NNNN` |
| 기록(record) | 작업 항목이나 전달물에 덧붙이는 글 하나(댓글). 계획 기록 · 검증 결과 기록이 여기에 든다 |
| 본문(body) | 작업 항목 · 전달물의 본래 글. 메타 필드(상태 · 라벨)는 본문이 아니다 |
| 갱신 표지(`UPDATED_AT`) | 본문을 받을 때 같이 받는 값. 같은지만 비교한다. 시각일 수도 있고 내용 해시일 수도 있다 |
| 원본 사본 | `pull_body` 가 남기는 받은 본문 파일. 본문 가드가 비교 기준으로 쓴다 |
| 쓰기 기록(journal) | 쓰기 래퍼가 성공한 쓰기마다 한 줄씩 더하는 파일. 이 키가 쓴 것을 가린다 |
| 연결(relation) | 전달물과 작업 항목의 관계. `closes`(머지되면 항목을 닫는다) · `refs`(참조만) |

## 형식

### 호출 꼴

- 어댑터는 연산을 CLI 로 낸다: `aw tracker <명령> … --key <상태 키> --role <역할>`. 연산 ↔ 명령 대응은 [docs/cli.md](../../../docs/cli.md) 와 [local 어댑터 문서](../../../adapters/tracker/local/README.md#cli)에 있다. profile `tracker.kind` 가 어댑터를 고른다.
- 쓰기 연산은 `key`(state/v1 키)와 `role`(`analyze` · `implement` · `ship` · `verify` · `runner` · `supervisor` · `planner` · `human`)이 필수다. 래퍼는 이 둘로 쓰기 범위를 검사하고 쓰기 기록을 남긴다. 읽기 연산은 둘 다 선택이다.
- 입력 이름의 `_` 는 CLI 에서 `-` 로 쓴다. 여러 줄 입력(`body`)은 값 대신 `@<파일 경로>` 를 받는다. 목록 입력(`labels` · `ids` · `attachments`)은 같은 입력을 여러 번 준다.
- 출력은 backend/v1 과 같다. 값 몇 개는 `KEY=value` 줄, 레코드 · 목록은 JSON 하나다.

### 종료 코드

[guard-policy/v1](../../guard-policy/v1/README.md) 본문 수정 규칙의 종료 코드에 `1` 을 더한 표다. 뜻은 [backend/v1 종료 코드](../../backend/v1/README.md#종료-코드)와 같다.

| 코드 | 뜻 | 이 계약의 예 |
| --- | --- | --- |
| `0` | 허용 · 성공 | |
| `1` | 원천 오류: 트래커를 읽거나 쓰지 못했다(인증 · 네트워크 · 응답 꼴) | `ERROR=source` |
| `2` | 사용 오류: 입력이 빠졌거나, 없는 ID 거나, 받은 원본이 없다 | `ERROR=not-found` · `not-pulled` · `invalid-item` · `public-leak` |
| `3` | 충돌: 받은 뒤 원격이 바뀌었다. 또는 대상 상태가 기대와 다르다 | `ERROR=conflict` · `decided` · `head-moved` |
| `4` | 범위 위반: 허용하지 않은 변경 · 대상이다 | `ERROR=body-guard` · `not-own-record` · `item-exists` |
| `5` | 일부 실패: 본문은 바뀌었고 첨부 일부가 올라가지 않았다 | `ERROR=attach-partial` · `MISSING=<파일 목록>` |

### 예

```text
$ aw tracker pull W-0012 --key W-0012 --out /home/u/work/todo/w-0012/edit.md
BODY=/home/u/work/todo/w-0012/edit.md
UPDATED_AT=sha256:3f9c0a1b77de
$ aw tracker check-ac W-0012 AC-01 SC-01 --key W-0012 --role verify
CHECKED=AC-01,SC-01
UPDATED_AT=sha256:a01e44c0b9f2
$ aw tracker push W-0012 /home/u/work/todo/w-0012/edit.md --key W-0012 --role verify \
    --base-updated sha256:3f9c0a1b77de
ERROR=conflict
REASON=받은 뒤 원격 본문이 바뀌었다. 다시 받아 바꿀 줄만 얹는다
```

## 필드

### 항목 레코드(`get_item` 출력)

work-item/v1 frontmatter 필드(`id` · `kind` · `title` · `status` · `parent` · `spec_ref` · `step` · `labels` · `depends_on` · `route`)에 아래 셋을 더한 JSON 객체다. 트래커가 frontmatter 를 쓰지 않으면 어댑터가 같은 필드를 트래커의 구조화 필드(라벨 · 관계 · 사용자 필드)에서 읽어 채운다.

| 키 | 값 |
| --- | --- |
| `updated_at` | 갱신 표지 |
| `location` | 사람이 여는 위치(웹 주소 또는 파일 경로) |
| `body` | 본문 전문 |

### 기록 레코드(`list_records` 출력)

| 키 | 필수 | 값 |
| --- | --- | --- |
| `id` | ○ | 기록 ID. local 은 `REC-NNNN` |
| `target` | ○ | 항목 ID 또는 전달물 ID |
| `own` | ○ | `true` 면 호출한 `key` 의 쓰기 기록에 있다 |
| `created_at` · `updated_at` | ○ | 시각 · 갱신 표지 |
| `first_line` | ○ | 본문 첫 줄. 계획 기록은 `<!-- aw:plan -->` 이다 |
| `location` | ○ | 사람이 여는 위치 |
| `body` | 선택 | `full=true` 일 때만 |

### 쓰기 기록 줄

위치: `<state_dir>/tracker/journal/<key>.jsonl`. 쓰기 래퍼가 쓰기에 성공할 때마다 JSON 한 줄을 더한다. 역할은 상태 파일을 쓰지 않으므로, 이 키가 만든 항목 · 전달물 · 기록은 쓰기 기록으로 가린다. 러너는 역할 보고의 `WRITES` 와 이 파일을 대조해 state/v1 `record_ids` · `item_id` · `change_ref` 를 채운다.

| 키 | 값 |
| --- | --- |
| `time` | 시각 |
| `key` · `role` | 입력 |
| `op` | 연산 이름 |
| `target` · `id` | 쓴 대상(`item` · `change` · `record`)과 그 ID |
| `location` | 위치 |

### 첨부

`attachments` 의 값 꼴은 `<작업 폴더 기준 상대 경로>#<대체 글>` 이다. 본문이 같은 상대 경로를 그림으로 가리키면(`![대체 글](./sc01.png)`) 어댑터가 그 참조를 올린 위치로 바꾼다. 가리키지 않은 첨부는 본문 끝에 더한다.

## 원격 게시

- `preflight`는 작성 규칙 파일과 설정한 보드의 조회 가능 여부를 확인한다. `create --dry-run`은 생성 입력을 검사해 제목과 라벨을 적용한 `meta`, `body`, `warnings`를 JSON으로 돌려준다. 이때 원격 요청과 쓰기 기록은 없다.
- 제목, 본문, 직접 넘긴 라벨, 첨부 파일 이름과 대체 글은 보내기 전에 검사한다. 새 글 전체와 기존 글에서 추가하거나 바꾼 줄을 검사한다. 본문 가드와 충돌 검사는 그대로 적용한다. 변경 없는 사람 줄과 체크만 바꾼 문장은 보존한다.
- 개인정보, 지식 저장소 경로, 명세 ID, 홈과 작업 경로(`RULE=local-path`), 시스템 경로(`RULE=system-path`), 명세의 로컬 표기와 프로젝트 금지 표현을 확인한다. 자동 생성한 연결 라벨에만 명세 ID를 허용한다. 이미지 자체는 판독하지 않는다.
- `tracker.public_allow`로 풀 수 있는 것은 시스템 경로(`/etc/` · `/var/` · `/usr/` 등), 로컬 표기, 금지 표현뿐이다. 일치한 부분 전체가 예외 정규식과 맞아야 통과한다. 개인정보, 지식 저장소 경로, 명세 ID, 홈과 작업 경로는 예외가 없다.
- 위반하면 쓰지 않고 종료 2로 `ERROR=public-leak`과 `FIELD`, `LINE`, `RULE`을 돌려준다. 일치한 원문은 출력하지 않는다. 원문을 그대로 재시도하지 않는다. 계약에 맞게 고칠 수 없으면 보고한다.
- 생성 때 명세가 연결되면 쓰기 기록에 선택 필드 `spec_ref`와 `step`을 남길 수 있다. 러너가 상태를 쓰기 전 같은 키로 계획을 게시할 때도 같은 규칙을 적용한다.
- 생성 직후에만 어댑터가 초기 보드 값을 채운다. 뒤에는 감독이 `set_status`를 쓴다. 보드 실패는 생성한 항목의 번호와 `WARN=board-partial`로 알린다. 감독이 `status --board-only`를 쓰면 현재 이슈 상태가 입력과 다를 때 충돌로 멈추고, 같을 때만 보드를 보충한다. 상태 변경에서는 `MARK`와 함께 `ISSUE`, `BOARD`, `WARN`을 확인한다. 여러 경고는 가운데점으로 잇는다. [GitHub 복구 절차](../../../adapters/tracker/github/README.md#보드와-담당자)를 따른다.

## 연산

필수 열: ○ 필수 · △ 선택. 선택 연산이 없는 어댑터에서 호출자가 하는 일은 실패 때 열에 적는다. 호출자 열은 기본 허용이고, 최종 허용은 guard-policy/v1 허용표가 정한다.

### 쓰기

모든 쓰기 연산은 쓰기 래퍼 안에서 아래 순서를 밟는다. `push_body` 는 2~4 를 모두 한다. `check_ac` · `set_decision` 은 래퍼가 안에서 받은 원본을 기준으로 3~4 를 한다. 기록 · 항목 · 전달물을 새로 만드는 연산은 1 과 5 만 한다.

1. 범위 검사: `role` 이 이 연산을 할 수 있고, 대상이 이 `key` 의 것인지 본다. 아니면 `4`. 이 `key` 의 것이란 다음 둘 중 하나에 있는 것이다.
   - state/v1: 항목은 `item_id`, 전달물은 `change_ref`, 기록은 `record_ids`
   - 쓰기 기록: 이 `key` 의 `create_item` · `create_change` · `comment` 줄. 역할이 방금 만들어 러너가 아직 상태에 옮기지 않은 것도 쓰게 하려는 것이다
2. 받은 원본 확인: 원본 사본이 없으면 `2 not-pulled`.
3. 본문 가드: 원본 사본과 새 본문을 guard-policy/v1 본문 수정 규칙으로 비교한다. 허용 변경 밖이면 `4 body-guard` 와 위반 줄 목록.
4. 갱신 표지 비교: 지금 원격의 표지가 받은 값과 다르면 `3 conflict`. 호출자는 다시 받아 바꿀 줄만 얹는다.
5. 쓰고, 쓰기 기록 한 줄을 더하고, 원본 사본과 표지를 새 값으로 바꾼다. 첨부가 있었으면 원격 본문을 다시 받아 원본 사본으로 삼는다.

| 연산 | 필수 | 호출자 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- | --- |
| `create_item` | ○ | analyze · planner | `kind` · `title` · `body`, 선택 `labels` · `parent` · `spec_ref` · `step` · `depends_on` · `route` · `attachments` | `ITEM` · `LOCATION` | 작업 항목 하나를 만든다. analyze 는 키당 한 건이고, state/v1 `item_id` 가 비어 있을 때만 만든다. planner(L2)는 명세 단계마다 한 건 만든다 | `4 item-exists`: 이 키에 이미 항목이 있다. `5`: 항목은 만들어졌다. 빠진 첨부는 `comment` 로 다시 올린다 |
| `push_body` | ○ | analyze · ship · verify | `target`(`item` · `change`) · `id` · `body`, 선택 `attachments` | `UPDATED_AT` | 본문을 바꾼다. 허용 변경: 표식 블록 안 전부와 새 블록 추가, 블록 밖 AC 체크, 결정 표의 빈 결정 칸 채우기와 `D-n` 행 추가 | `3 conflict` · `4 body-guard` · `5`(위 순서). 같은 본문으로 다시 부르지 않는다 |
| `comment` | ○ | analyze · ship · verify | `target`(`item` · `change`) · `id` · `body`, 선택 `attachments` | `RECORD` · `LOCATION` | 기록 하나를 더한다. 계획 기록은 첫 줄 `<!-- aw:plan -->` 이다 | `5`: 기록은 남았다. 빠진 첨부는 `edit_comment` 로 보충한다 |
| `edit_comment` | ○ | analyze · ship · verify | `record` · `body`, 선택 `attachments` | `RECORD` · `UPDATED_AT` | 이 키가 쓴 기록 하나를 고친다 | `4 not-own-record`: 쓰기 기록에도 state/v1 `record_ids` 에도 없다. 남의 기록은 고치지 않고 새 기록을 단다 |
| `check_ac` | ○ | verify | `item` · `ids`(`AC-nn` · `SC-nn`) | `CHECKED`(쉼표 목록) · `UPDATED_AT` | 블록 밖이든 안이든 `- [ ] <ID>` 줄을 `- [x] <ID>` 로 바꾼다. 안에서 받기 → 바꾸기 → 밀기를 한다 | `2 not-found`: 그 ID 의 체크 줄이 없다. `3 already-checked`: 이미 체크됐다. 남은 ID 는 처리하지 않는다 |
| `set_decision` | ○ | analyze | `item` · `id`(`D-n`) · `answer` · `source` | `DECISION` · `UPDATED_AT` | 결정 표의 그 `D-n` 행에서 비어 있는 `decision` 칸을 `<답> — <출처>` 로 채운다. 표에 `decision` 열이 없으면 머리 · 구분선 · 모든 행 끝에 열을 더한다. 칸 안의 세로 막대는 전각으로, 줄바꿈은 공백으로 바꾼다 | `2 not-found`: `D-n` 행이 없다. `3 decided`: 칸에 이미 값이 있다. 바꾸려면 사람에게 돌려준다 |
| `set_status` | △ | supervisor | `item` · `status`(work-item/v1 값) | `MARK`(`set` · `already` · `missing` · `unsupported`) | 작업 항목 상태를 바꾼다. 감독은 구현 승인 직후 `in_progress` 로 한 번 부른다 | `missing`: 트래커에 그 상태를 나타낼 수단(라벨 · 보드 값)이 없다. 만들지 않고 사람에게 알린다. 연산이 없으면 감독은 이 단계를 건너뛰고 ledger 에 남긴다 |
| `create_change` | ○ | ship | `title` · `body` · `branch` · `base`, 선택 `item` · `relation`(`item` 이 있을 때만, 기본 `closes`) | `CHANGE` · `LOCATION` · `RELATION`(`closes` · `refs` · `none`) | 전달물 하나를 만든다. 상태 키당 한 건이다. `branch` 는 state/v1 `branch`, `base` 는 기준 브랜치로 고정한다. 작업 공간의 지금 브랜치가 `branch` 여야 하고, 트래커가 원격 브랜치를 요구하면 먼저 push 되어 있어야 한다. 작업 항목이 없는 direct 경로는 `item` 없이 `key`(`new-<slug>`)로 만들고, 연결 없이(`RELATION=none`) 본문에 분석 문서 요약을 싣는다. 나중에 항목이 생기면 `link` 로 잇는다([ADR 0009](../../../docs/adr/0009-change-without-work-item.md)) | `4 change-exists`: 이 키에 이미 전달물이 있다. `3 branch-mismatch`: 작업 공간 브랜치가 다르다. `3 not-pushed`. `2 usage`: `item` 없이 `relation` 을 줬다 |
| `link` | △ | ship | `change` · `item` · `relation` | `LINKED`(`yes` · `no`) · `RELATION` | 전달물과 작업 항목을 잇고, 이어졌는지 확인한다. `refs` 면 머지해도 항목이 닫히지 않는다 | `LINKED=no`: ship 은 `NEXT_INPUT` 에 연결 안 됨과 사람이 할 일을 적는다. 연산이 없으면 `create_change` 의 `relation` 으로만 잇는다 |
| `merge` | △ | human · supervisor(자동 머지일 때만) | `change` · `expected_head`, 선택 `method`(profile `merge.method`) | `MERGED`(`yes`) · `MERGE_SHA` | 전달물을 기준 브랜치에 머지한다. `relation` 이 `closes` 면 항목을 `done` 으로 바꾼다 | `3 head-moved`: 전달물 머리가 `expected_head` 와 다르다. `3 not-mergeable`: `MERGEABLE` 이 `clean` 이 아니다. 연산이 없으면 사람이 트래커에서 머지하고 감독은 `change_status` 로 확인한다 |

### 읽기

| 연산 | 필수 | 호출자 | 입력 | 출력 | 의미 | 실패 때 |
| --- | --- | --- | --- | --- | --- | --- |
| `get_item` | ○ | 모두 | `item` | JSON 객체(항목 레코드) | 작업 항목의 필드와 본문 | `2 not-found`. `1`: 읽지 못했다. 역할은 `blocked`(환경)로 보고한다 |
| `pull_body` | ○ | 쓰기 전 모두 | `target`(`item` · `change` · `record`) · `id`, 선택 `work_dir` | `BODY`(원본 사본 경로) · `UPDATED_AT` | 본문을 받아 원본 사본을 `<work_dir>/pulled/<target>-<id>.md` 에 남긴다. 다음 쓰기는 이 사본과 표지를 기준으로 한다 | `2 not-found` · `1` |
| `change_status` | ○ | L4 · 러너 · ship · 생존 감시 | `change` | `STATE`(`open` · `merged` · `closed` · `unknown`) · `MERGEABLE`(아래 표) · `HEAD` · `BRANCH` · `BASE` · `MERGED_AT` · 선택 `CHECKS`(`pass` · `fail` · `pending` · `none` · `unknown`) | 전달물의 상태 · 머지 가능 상태 · 머리 SHA · 검사 결과 | `1` 이면 `STATE=unknown` 을 낸다. 감독은 판단 슬롯을 셀 때 `unknown` 을 찬 것으로 센다. 머지 확인은 `merged` 를 본 뒤에만 기록한다 |
| `changed_files` | ○ | L4(정렬 대기열) · verify | `change` | JSON 배열(경로) | 전달물이 바꾼 파일 전부 | 트래커가 목록을 나눠 주면 어댑터가 끝까지 읽는다. 끝까지 읽지 못하면 `1` 이다. 잘린 목록을 성공으로 돌려주지 않는다 |
| `list_records` | ○ | 모두 | `target`(`item` · `change`) · `id`, 선택 `full`(`false` 기본) | JSON 배열(기록 레코드), 오래된 것부터 | 기록 목록. 계획 기록 찾기, 이 키가 쓴 마지막 기록 찾기에 쓴다 | `1` |

`MERGEABLE`:

| 값 | 뜻 | 감독이 할 일 |
| --- | --- | --- |
| `clean` | 지금 머지할 수 있다 | merge 게이트를 만든다 |
| `conflict` | 기준 브랜치와 충돌한다 | 러너에 머지 전 정렬(`align`)을 보낸다 |
| `behind` | 충돌은 없지만 기준 브랜치보다 뒤처졌고, 트래커가 최신 기준을 요구한다 | 러너에 머지 전 정렬을 보낸다 |
| `blocked` | 필수 검사 · 리뷰 같은 트래커 조건이 남았다 | 사람에게 넘긴다(merge 게이트) |
| `unknown` | 트래커가 아직 계산하지 않았거나 읽지 못했다 | 잠시 뒤 다시 읽는다. 계속 `unknown` 이면 사람에게 넘긴다 |

## 어댑터 대응

세부: [local](../../../adapters/tracker/local/README.md) · [github](../../../adapters/tracker/github/README.md).

| 연산 | local(구현) | github([지원 범위](../../../adapters/tracker/github/README.md#구현-범위)) |
| --- | --- | --- |
| `create_item` | `<state_dir>/tracker/items/W-NNNN.md` 를 새로 쓴다 | 이슈를 만들고 번호와 주소를 돌려준다. [재개 절차](../../../adapters/tracker/github/README.md#이슈-생성과-재개)를 따른다 |
| `push_body` · `pull_body` | 항목 · 전달물 파일의 frontmatter 아래 본문. 갱신 표지는 파일 내용 해시 | 대응. 갱신 표지는 원격 본문 해시(이슈 갱신 시각은 댓글에도 바뀐다) |
| `comment` · `edit_comment` · `list_records` | `<state_dir>/tracker/records/REC-NNNN.md` | 대응. 첨부를 추가할 때는 새 기록을 단다 |
| `check_ac` · `set_decision` | 받기 → 바꾸기 → 밀기를 한 잠금 안에서 한다 | 쓰기 래퍼 안에서 받기 → 바꾸기 → 밀기 |
| `set_status` | 항목 frontmatter `status` | 기존 진행 라벨과 이슈 상태, 설정한 보드 값 |
| `create_change` · `link` | `<state_dir>/tracker/changes/C-NNNN.md` | 대응. 연결은 본문의 연결 낱말로 한다 |
| `change_status` · `changed_files` | 로컬 git 으로 계산한다 | 대응. 바뀐 파일은 페이지를 끝까지 읽는다 |
| `merge` | 로컬 git 으로 기준 브랜치를 옮긴다 | 미지원. 사람이 머지한 뒤 상태를 읽는다 |

## 규칙

1. **쓰기는 이 연산으로만**: 역할 · 러너 · 감독은 트래커를 이 연산으로만 쓴다. 트래커 명령으로 바로 쓰는 것은 guard-policy/v1 `tracker.write_direct` 로 막힌다. 래퍼가 거부하면 우회하지 않고 보고한다.
2. **사람 줄 보존**: 본문은 표식 블록(`<!-- aw:begin:<name> -->` ~ `<!-- aw:end:<name> -->`) 안만 에이전트가 자유롭게 고친다. 블록 밖은 AC 체크와 결정 칸 채우기, `D-n` 행 추가만 한다. 블록 이름: 작업 항목은 `ac` · `verify` · `decisions`, 전달물은 `review` · `test`.
3. **키당 한도**: 한 키는 작업 항목 하나(analyze), 전달물 하나(ship)를 만든다. 전달물은 작업 항목이 없어도 상태 키로 센다. 기록은 몇 개든 단다. 다른 키의 항목 · 전달물에 쓰지 않는다.
4. **하지 않는 쓰기**: 역할은 하위 항목 분해(L2 만), 기존 라벨 · 상태 바꾸기(감독의 `set_status` 만), 닫기 · 다시 열기, 머지를 하지 않는다. 필요하면 `needs_decision` 으로 돌려준다.
5. **결정은 표 칸으로**: 결정을 기록할 때 기록(댓글)을 새로 달지 않고 `set_decision` 으로 결정 표 칸을 채운다. 이미 적힌 칸은 바꾸지 않는다.
6. **첨부 뒤 다시 받기**: 첨부를 올리면 트래커가 본문의 참조를 바꾼다. 래퍼는 원격 본문을 다시 받아 다음 비교 기준으로 삼는다. 올리지 못한 로컬 참조가 본문에 남으면 `5` 와 `MISSING` 을 낸다.
7. **목록은 끝까지**: 목록을 돌려주는 읽기는 트래커가 나눠 주는 페이지를 끝까지 읽는다.
8. **머지는 확인 뒤 기록**: 감독은 `change_status` 가 `merged` 를 돌려준 뒤에만 머지 완료를 기록한다.
9. **본문에 지식 저장소 경로를 쓰지 않는다**: 명세 연결은 항목의 `spec_ref` · `step` 으로만 한다(work-item/v1).
10. **개인정보 금지**: 본문 · 기록 · 첨부 대체 글 · 쓰기 기록에 사람 이름 · 연락처 · 식별번호 · 계좌를 쓰지 않는다. 화면 캡처는 올리기 전에 개인정보 칸을 가린다(`verify.mask_before_capture`).
11. **모르는 필드**: 소비자는 모르는 출력 키와 레코드 필드를 무시한다.

## 버전

- v1 에서 선택 연산 · 선택 입력 · 출력 키 · `MERGEABLE` 값을 더하는 것은 호환된다.
- 종료 코드의 뜻, 본문 수정 순서, 필수 연산을 바꾸면 v2 다.

## 예시

연산 목록 계약이라 `examples/` 를 두지 않는다. 호출 예는 형식 절에 있다. 트래커별 명령은 어댑터 문서에 있다.
