# local 트래커 어댑터 — 설계

- 상태: 구현. 실행 경로 하나에 들어간다([ADR 0001](../../../docs/adr/0001-scope-one-executable-path.md))
- 계약: [tracker/v1](../../../contracts/tracker/v1/README.md). 본문 수정 규칙: [guard-policy/v1](../../../contracts/guard-policy/v1/README.md)
- 구현 위치: `scripts/awf/tracker_local.py`(연산), `scripts/awf/bodyguard.py`(본문 비교), `scripts/awf/fsutil.py`(원자적 쓰기 · 잠금 · ID 할당, inline 과 같이 씀), `scripts/awf/cli/tracker.py`(CLI), 테스트 `tests/test_tracker_local.py` · `tests/test_bodyguard.py`

## 무엇을 하는가

트래커 서비스 없이 작업 항목 · 전달물 · 기록을 마크다운 파일로 둔다. 전달물의 머지는 로컬 git 으로 한다. 작업 항목 파일은 work-item/v1 의 local 꼴(frontmatter + 본문)이라 검증기로 바로 검사할 수 있다.

## 파일 배치

```text
<state_dir>/tracker/
├── .seq/                     # 종류별 마지막 번호. item · change · record
├── items/W-0012.md           # 작업 항목(work-item/v1 local 꼴)
├── changes/C-0004.md         # 전달물
├── records/REC-0031.md       # 기록(댓글)
├── files/W-0012/sc01.png     # 첨부. 대상 ID 별 폴더
└── journal/W-0012.jsonl      # 쓰기 기록. 상태 키별 파일(new-<slug>.jsonl 도 된다)
```

- `state_dir` 는 profile `paths.state_dir` 를 펼친 값이다. profile `tracker.items_dir` 가 있으면 `items/` 대신 그 폴더를 쓴다.
- 원본 사본은 트래커 폴더가 아니라 작업 폴더에 둔다: `<work_dir>/pulled/<target>-<id>.md`(본문) · `<work_dir>/pulled/<target>-<id>.json`(`{"updated_at": …, "pulled_at": …}`). `work_dir` 는 입력 `work_dir` → state/v1 `<state_dir>/items/<key>.json` 의 `work_dir` 순서로 찾는다. 둘 다 없으면 `2`.
- `LOCATION` 은 파일의 절대 경로다.

## 파일 꼴

### 작업 항목 `items/W-NNNN.md`

work-item/v1 local 꼴 그대로다. 트래커가 frontmatter 에 키를 더하지 않는다. 그래야 work-item/v1 검증기를 그대로 통과한다.

```markdown
---
id: W-0012
kind: task
title: 할 일 앱 완료 버튼 문구를 바꾼다
status: open
labels: [copy]
---
## 문제와 기대 결과
…
```

### 전달물 `changes/C-NNNN.md`

이 어댑터만 쓰는 꼴이다.

```markdown
---
id: C-0004
item: W-0012
key: W-0012
title: 완료 버튼 문구 변경
branch: w-0012-done-button-copy
base: main
relation: closes
status: open
created_at: 2026-12-09T14:00:00+09:00
merged_at:
merge_sha:
head:
merge_base:
---
<전달물 본문. 리뷰 기록 블록 <!-- aw:begin:review --> 등>
```

- `status`: `open` · `merged` · `closed`. `head` · `merge_base` 는 머지할 때 적는다. 브랜치를 지운 뒤에도 바뀐 파일 목록을 다시 계산하기 위해서다.

### 기록 `records/REC-NNNN.md`

```markdown
---
id: REC-0031
target: W-0012
key: W-0012
role: analyze
created_at: 2026-12-09T13:10:00+09:00
---
<!-- aw:plan -->
## 구현 계획
…
```

- 기록 ID 는 `REC-NNNN` 이다. 결정 질문 ID `R-n`(리뷰 지적)과 섞이지 않게 접두를 다르게 둔다.

### 쓰기 기록 `journal/<key>.jsonl`

tracker/v1 쓰기 기록 줄 꼴이다. 한 줄 더하기는 `O_APPEND` 로 연 파일에 줄 하나를 한 번의 `write` 로 쓴다(줄 길이가 짧아 섞이지 않는다). 그래도 같은 키의 쓰기는 대상 파일 잠금 안에서 일어나므로 순서가 섞이지 않는다.

## 갱신 표지

`UPDATED_AT` 은 본문(frontmatter 아래) 바이트의 SHA-256 앞 12자리에 `sha256:` 을 붙인 값이다(`sha256:3f9c0a1b77de`). frontmatter 를 표지에 넣지 않는다. 그래서 감독이 `set_status` 로 상태를 바꿔도, 그 사이 본문을 받은 역할의 `push_body` 는 충돌하지 않는다.

## 잠금 · 원자적 쓰기 · ID 할당

[inline 설계](../../orchestrator/inline/README.md#원자적-쓰기--잠금--id-할당)의 `fsutil` 을 그대로 쓴다.

- 대상 파일 하나를 바꾸는 연산은 그 파일의 잠금(`<파일>.lock`) 안에서 읽고 → 검사하고 → 원자적으로 쓴다.
- `merge` 는 전달물 잠금 → 항목 잠금 순서로 잡는다.
- ID: `next_id(<state_dir>/tracker, "item" | "change" | "record")` → `W-NNNN` · `C-NNNN` · `REC-NNNN`. 새 파일은 `O_EXCL` 로 만들어 같은 ID 를 덮지 않는다.

## 범위 검사

쓰기 연산은 처음에 아래를 본다. 하나라도 어긋나면 `4` 다.

1. `role` 에 guard-policy/v1 `tracker.write` 가 허용되어 있고, tracker/v1 연산 표의 호출자 열에 그 역할이 있다(`human` 은 `merge` 만).
2. 대상이 이 `key` 의 것이다. 항목은 `key` 자체(상태 키가 항목 ID 인 경우), state/v1 `item_id`, 쓰기 기록의 `create_item` 줄 중 하나와 같아야 한다(`not-own-item`). 전달물은 frontmatter `key` 가 같고, state/v1 `change_ref` 이거나 쓰기 기록의 `create_change` 줄에 있어야 한다(`not-own-change` · `no-change-ref`, guard-policy/v1 규칙 4). 기록 수정은 frontmatter `key` 가 같고 state/v1 `record_ids` 나 쓰기 기록의 `comment` 줄에 있어야 한다(`not-own-record`).
3. 키당 한도: `create_item`(analyze)은 이 키에 항목이 없을 때만(`item-exists`), `create_change` 는 이 키의 전달물이 없을 때만(`change-exists`). planner(L2)의 `create_item` 은 한도가 없다(명세 단계마다 한 건).

## 연산별 동작

| 연산 | 동작 |
| --- | --- |
| `create_item` | 범위 검사 → 본문을 work-item/v1 검증기로 검사(위반이면 `2` 와 목록) → ID 할당 → `items/W-NNNN.md` 를 `status: open` 으로 쓴다 → 첨부 처리 → 쓰기 기록 |
| `get_item` | `awf.frontmatter` 로 나눠 frontmatter 필드 + `updated_at` · `location` · `body` 를 JSON 으로 낸다 |
| `pull_body` | 대상 파일을 읽어 본문만 원본 사본으로 쓰고, 표지와 받은 본문을 사본 옆 JSON(`updated_at` · `pulled_at` · `body`)에 쓴다. 역할이 사본 `.md` 를 그 자리에서 고쳐도 본문 가드는 JSON 의 `body` 와 비교한다. 잠그지 않는다(파일이 통째로 바뀌므로) |
| `push_body` | tracker/v1 쓰기 순서 1~5. 본문 가드는 guard-policy/v1 구현이 내는 본문 비교 함수를 원본 사본과 새 본문으로 부른다. 쓸 때 frontmatter 는 지금 파일의 것을 그대로 둔다 |
| `comment` | 범위 검사 → ID 할당 → `records/REC-NNNN.md`(`target` · `key` · `role` · `created_at`) → 첨부 → 쓰기 기록 |
| `edit_comment` | 기록 잠금 → frontmatter `key` 가 이 키가 아니면 `4 not-own-record` → 본문만 바꾼다 → 쓰기 기록 |
| `check_ac` | 항목 잠금 → 본문에서 ID 마다 `^\s*[-*]\s+\[ \]\s+(\*\*)?<ID>\b` 줄을 찾는다. 하나라도 없으면 `2 not-found`, 이미 `[x]` 면 `3 already-checked`, 이때는 아무것도 쓰지 않는다 → `[ ]` 를 `[x]` 로 → 본문 가드 → 쓰기 → 쓰기 기록. 역할의 원본 사본은 바꾸지 않는다(그 역할이 받은 뒤 밀면 `3 conflict` 다) |
| `set_decision` | 항목 잠금 → `D-n` 행이 있는 표를 찾는다(없으면 `2 not-found`) → 마지막 머리 칸이 `decision` 열(열 키 또는 활성 팩 표시 문자열)이 아니면 머리 · 구분선 · 모든 행 끝에 열을 더한다 → 그 행의 결정 칸이 비어 있지 않으면 `3 decided` → `<답> — <출처>` 를 쓴다(세로 막대는 전각 `｜`, 줄바꿈은 공백) → 본문 가드 → 쓰기 → 쓰기 기록 |
| `set_status` | 항목 잠금 → frontmatter `status` 가 이미 그 값이면 `MARK=already` → 바꾸고 `MARK=set`. 값은 work-item/v1 `status` 넷 중 하나. local 은 `missing` · `unsupported` 를 내지 않는다 |
| `create_change` | 범위 검사(상태 키당 한 건) → `git -C <workspace> rev-parse --abbrev-ref HEAD` 가 `branch` 가 아니면 `3 branch-mismatch` → `changes/C-NNNN.md` 를 `status: open` 으로 쓴다 → 쓰기 기록. 원격이 없으므로 push 확인은 하지 않는다. 작업 항목 없이(direct 경로) 부르면 frontmatter `item` · `relation` 을 비우고 `RELATION=none` 을 낸다. 나중에 `link` 가 채운다 |
| `link` | 전달물 잠금 → `item` · `relation` 을 쓴다 → `LINKED=yes` |
| `change_status` | 아래 git 계산 |
| `changed_files` | 열린 전달물: `git diff --name-only <base>...<branch>`. 머지된 전달물: `git diff --name-only <merge_base> <head>` |
| `list_records` | `records/*.md` 중 `target` 이 같은 것을 `created_at` · ID 순으로. `own` 은 frontmatter `key` 가 호출한 키와 같은가 |
| `merge` | 아래 git 머지 |

### 첨부

1. `attachments` 마다 `<상대 경로>#<대체 글>` 을 나눈다. 상대 경로는 호출한 폴더 기준이다.
2. 파일을 `files/<대상 ID>/<파일 이름>` 으로 복사한다. 이름이 겹치면 `-2` · `-3` 을 붙인다.
3. 본문의 `](./<상대 경로>)` 를 대상 파일 기준 상대 경로(`](../files/<대상 ID>/<파일 이름>)`)로 바꾼다. 본문이 가리키지 않은 첨부는 본문 끝에 `![<대체 글>](…)` 로 더한다.
4. 복사하지 못한 파일이 있으면 본문은 쓰고 `5 attach-partial` · `MISSING=<파일 목록>` 을 낸다.

### `change_status` git 계산

저장소는 profile 이 있는 프로젝트 루트(메인 체크아웃)다.

1. `STATE` 는 frontmatter `status` 다. `MERGED_AT` 도 frontmatter 에서 읽는다. `CHECKS` 는 늘 `none` 이다(local 에는 CI 가 없다).
2. `merged` · `closed` 면 `HEAD` 는 frontmatter `head`, `MERGEABLE=unknown` 으로 끝낸다.
3. `HEAD = git rev-parse refs/heads/<branch>`, `BASE` 는 `base`. 브랜치가 없으면 `MERGEABLE=unknown`.
4. `git merge-tree --write-tree --name-only <base> <branch>` 가 종료 코드 1 이면 `conflict`. git 이 이 옵션을 모르면(2.38 미만) `unknown`.
5. 충돌이 없고 `git merge-base --is-ancestor <base> <branch>` 가 실패하고 profile `merge.method` 가 `rebase` 면 `behind`. rebase 머지는 앞으로 감기(fast-forward)만 하기 때문이다.
6. 그 밖은 `clean`.

### `merge` git 머지

1. 전달물 잠금 → 항목 잠금.
2. `STATE` 가 `open` 이 아니면 `3`. `HEAD` 가 `expected_head` 와 다르면 `3 head-moved`. `MERGEABLE` 이 `clean` 이 아니면 `3 not-mergeable`.
3. `git worktree list --porcelain` 에서 `base` 를 체크아웃한 작업 공간 W 를 찾는다.
4. W 가 있으면: `git -C W status --porcelain --untracked-files=no` 이 비어 있지 않으면 `3 dirty-base`. 추적하지 않는 파일은 앞으로 감기 머지를 막지 않으므로 보지 않는다. 비었으면 방법에 따라 W 에서 머지한다.

   | `merge.method` | 명령(W 안) |
   | --- | --- |
   | `rebase` | `git merge --ff-only <branch>` |
   | `squash` | `git merge --squash <branch>` 뒤 `git commit -m "<title> (C-NNNN)"` |
   | `merge` | `git merge --no-ff -m "<title> (C-NNNN)" <branch>` |

5. W 가 없으면 작업 트리 없이 참조만 옮긴다. 옛 값을 조건으로 거는 `update-ref` 라서 그 사이 누가 기준 브랜치를 옮겼으면 실패한다(`3 conflict`).

   | `merge.method` | 명령 |
   | --- | --- |
   | `rebase` | `git update-ref refs/heads/<base> <HEAD> <기준 SHA>` |
   | `squash` | `tree=$(git merge-tree --write-tree <base> <branch>)` → `git commit-tree $tree -p <base> -m …` → `update-ref` |
   | `merge` | 같은 tree 로 `git commit-tree $tree -p <base> -p <branch> -m …` → `update-ref` |

6. 전달물 frontmatter 에 `status: merged` · `merged_at` · `merge_sha` · `head` · `merge_base` 를 쓴다. `relation` 이 `closes` 면 항목 `status` 를 `done` 으로 바꾼다. 쓰기 기록을 더한다.
7. 출력 `MERGED=yes` · `MERGE_SHA`.

- 호출자는 사람(`--role human`)이거나 `auto_merge.enabled` 인 감독이다. 역할은 guard-policy/v1 로 막혀 부를 수 없다.

## CLI

명령 이름 · 인자 · 출력 키의 원본은 [docs/cli.md](../../../docs/cli.md) 의 트래커 절이다. 연산과 명령의 대응:

| 연산 | 명령 |
| --- | --- |
| `create_item` · `get_item` · `list_records` | `aw tracker create` · `aw tracker show <ID>` · `aw tracker records <ID>` |
| `pull_body` · `push_body` | `aw tracker pull <ID>` · `aw tracker push <ID> <본문 파일>` |
| `comment` · `edit_comment` | `aw tracker comment <ID> <파일>` · `aw tracker edit-comment <record> <파일>` |
| `check_ac` · `set_decision` · `set_status` | `aw tracker check-ac <ID> AC-01…` · `aw tracker decide <ID> D-n <답>` · `aw tracker status <ID> <status>` |
| `create_change` · `link` | `aw tracker change-create [<ID>] --key <상태 키>` · `aw tracker link <C> <ID>` |
| `change_status` · `changed_files` · `merge` | `aw tracker change-status <C>` · `aw tracker changed-files <C>` · `aw tracker merge <C>` |

- 쓰기 명령은 `--key`(기본: 환경 변수 `AW_KEY`, 항목 대상이면 항목 ID)와 `--role` 을 받는다.
- 출력 · 종료 코드는 tracker/v1 형식 절을 따른다.

## 구현 때 확인할 것

1. 원본 사본을 받은 뒤 다른 프로세스가 본문을 바꾸면 `push_body` 가 `3 conflict` 인지, 상태만 바뀌면 통과하는지 테스트한다.
2. 블록 밖 사람 줄을 지운 본문을 `push_body` 하면 `4 body-guard` 와 위반 줄 목록이 나오는지 테스트한다.
3. `set_decision` 이 결정 열을 더할 때 사람이 쓴 다른 열 값을 바꾸지 않는지, 이미 적힌 칸이면 `3 decided` 인지 테스트한다.
4. 다른 키의 기록을 `edit_comment` 하면 `4 not-own-record` 인지 테스트한다.
5. 임시 git 저장소에서 `change_status` 의 `clean` · `conflict` · `behind` 와, `merge` 의 세 방법 · `head-moved` · `dirty-base` 를 테스트한다.
6. 만든 항목 파일이 work-item/v1 검증기를 통과하는지 테스트한다.
