# github 트래커 어댑터 — tracker/v1 대응표

- 상태: 1단계 구현(analyze 연산과 `check_ac`, [ADR 0015](../../../docs/adr/0015-github-tracker-write-adapter.md)). 나머지 연산은 대응표만 있다
- 구현 위치: `adapter.py`(연산, `GithubTracker`), 공통 부분 `scripts/awf/tracker_base.py`, CLI `scripts/awf/cli/tracker.py`, 테스트 `tests/test_github_tracker.py`(가짜 gh `tests/fake_gh.py`, `tests/test_tracker_github.py` 가 discover 로 불러 돌린다)
- 계약: [tracker/v1](../../../contracts/tracker/v1/README.md). 본문 수정 규칙과 허용표: [guard-policy/v1](../../../contracts/guard-policy/v1/README.md)
- 확인한 판: gh 2.102.0. 이 문서의 플래그와 JSON 필드는 `gh <명령> --help` 로 확인했다

## 연결

- CLI 는 `gh` 다. 저장소는 profile `tracker.repo`(`owner/repo`)다. 비어 있으면 메인 체크아웃의 `origin` 주소에서 읽는다. 모든 명령에 `--repo <owner/repo>` 를 붙인다.
- `--repo` 를 붙이면 gh 2.102.0 은 저장소 밖에서도 동작한다(2026-12-11 `/tmp` 에서 확인). 그래서 래퍼는 `GIT_DIR` 을 붙이지 않는다.
- 래퍼가 부르는 gh 명령은 환경 변수 `AW_GH`(기본 `gh`)다. 테스트는 가짜 gh 를 가리킨다.
- 시작할 때 `gh auth status` 로 인증을 본다. 실패하면 감독은 멈추고 사람에게 알린다.

## ID

| tracker/v1 | github | 예 |
| --- | --- | --- |
| 작업 항목 ID | 이슈 번호(10진 문자열) | `123` |
| 전달물 ID | PR 번호 | `130` |
| 기록 ID | 댓글 ID. 댓글 주소 꼬리 `#issuecomment-<id>` 에서 읽는다 | `2510011223` |
| 갱신 표지 | 원격 본문의 해시(`sha256:` 앞 12자리). `updatedAt` 이 아니다(아래) | `sha256:3f9c0a1b77de` |
| `location` | 이슈 · PR · 댓글의 웹 주소 | |

- 이슈 번호와 댓글 ID 가 모두 숫자라 ID 모양으로 대상을 가리지 않는다. 작업 항목 연산의 ID 는 이슈 번호다. 기록은 `edit-comment <기록 ID>` 와 `pull <기록 ID> --target record` 로만 가리킨다.
- 이슈 번호가 PR 이면(REST 응답에 `pull_request` 가 있음) 1단계에서는 `ERROR=unsupported` 다.
- 갱신 표지를 본문 해시로 하는 이유: 이슈 `updatedAt` 은 댓글 · 라벨 · 보드 값이 바뀌어도 바뀐다. 계획 기록을 단 직후 본문을 밀면 본문이 그대로인데도 `3 conflict` 가 난다. 계약은 표지를 시각 또는 내용 해시로 허용한다.

## work-item/v1 필드 대응

github 이슈는 frontmatter 가 없다. 같은 필드를 이슈의 구조화 필드에 둔다.

| work-item/v1 | github |
| --- | --- |
| `id` · `title` | 번호 · 제목 |
| `kind` | 이슈 유형(`issueType`)이 있으면 그것, 없으면 라벨 `kind:<값>` |
| `status` | `open` = 열림, `in_progress` = 열림 + 진행 중 표시(라벨 또는 보드 값), `done` = 닫힘(`stateReason: COMPLETED`), `closed` = 닫힘(`NOT_PLANNED`) |
| `parent` | 상위 이슈(`parent` 필드, 하위 이슈 관계) |
| `depends_on` | 막힘 관계(`blockedBy`) |
| `labels` | 라벨 |
| `spec_ref` · `step` · `route` | 라벨 `spec:<SPEC-NNNN>` · `step:<S<n>>` · `route:<경로>` |

- 저장소에 없는 라벨을 붙이면 `gh issue create --label` 이 실패한다. 래퍼는 `gh label list` 로 먼저 보고, 없는 라벨은 빼고 `WARN` 으로 알린다. 라벨을 새로 만드는 것은 저장소 전체에 보이는 변경이라 사람이 정한다.

## 연산 대응표

| tracker/v1 연산 | gh 명령 | 메모 |
| --- | --- | --- |
| `create_item` | `gh issue create --repo <r> --title <t> --body-file <f> [--label <l>]… [--attach './<경로>#<대체 글>']…` | 출력 주소에서 번호를 읽어 `ITEM` · `LOCATION`. 상위 이슈는 만든 뒤 하위 이슈 관계로 잇는다 |
| `get_item` | `gh api repos/<r>/issues/<n>` | 위 필드 대응으로 항목 레코드를 만든다. `kind` 는 `type.name` 소문자, `parent` 는 `parent_issue_url` 꼬리. `depends_on` 은 1단계에서 채우지 않는다 |
| `pull_body`(item) | `gh api repos/<r>/issues/<n>` 의 `body` | 원본 사본 `<work_dir>/pulled/item-<n>.md`. `gh issue view --json body` 를 `--jq` 로 받으면 끝에 줄바꿈이 붙어 해시가 달라진다 |
| `pull_body`(change) | `gh pr view <n> --json body,updatedAt` | `<work_dir>/pulled/change-<n>.md` |
| `pull_body`(record) | `gh api repos/<r>/issues/comments/<id>` 의 `body` · `updated_at` | `<work_dir>/pulled/record-<id>.md` |
| `push_body`(item) | 원격 본문 받기 → 본문 가드 → 표지(해시) 비교 → `gh issue edit <n> --body-file <f> [--attach …]` → 다시 받아 원본 사본으로 | 표지가 다르면 `3 conflict` |
| `push_body`(change) | 같은 순서, `gh pr view` · `gh pr edit <n> --body-file <f> [--attach …]` | |
| `comment` | `gh issue comment <n> --body-file <f> [--attach …]` · PR 은 `gh pr comment <n> --body-file <f> [--attach …]` | 출력 주소 꼬리에서 `RECORD` 를 읽어 쓰기 기록에 적는다 |
| `edit_comment`(첨부 없음) | `gh api -X PATCH -F body=@<f> repos/<r>/issues/comments/<id>` | `-f body=@<f>` 는 `@<f>` 글자를 그대로 보낸다. `-F` 를 쓴다 |
| `edit_comment`(첨부 있음) | 1단계는 거부: `4 attach-edit-unsupported` | gh 로 첨부를 붙여 댓글을 고치는 방법은 `--edit-last` 뿐이다. 내 마지막 댓글인지 확인한 뒤 `--edit-last` 를 부르기 전에 같은 계정이 댓글을 달면 그 댓글을 덮는다. 호출자는 새 기록을 달고 `NOT_DONE` 에 적는다 |
| `check_ac` · `set_decision` | 래퍼 안에서 원격 본문 받기 → 줄 바꾸기 → 본문 규칙 검사 → 다시 받아 같은지 확인 → `gh issue edit` | 계약의 규칙(빈 칸만 채움, 이미 체크면 거부)을 래퍼가 지킨다. 다시 받은 본문이 다르면 `3 conflict` |
| `set_status` | 보드: `gh api graphql`(이슈의 `projectItems` 읽기) → 보드에 없으면 `gh project item-add` → `gh project item-edit --id <item> --project-id <p> --field-id <f> --single-select-option-id <o>`. 라벨: `gh label list` 로 있는지 보고 `gh issue edit <n> --add-label <진행 중 라벨>` | 이미 그 값이면 `MARK=already`. 라벨이 저장소에 없으면 `MARK=missing`(만들지 않는다). 보드 · 라벨 이름은 profile 에 둔다(아직 없는 키, 제안 `tracker.status_board.*` · `tracker.in_progress_label`) |
| `create_change` | 작업 공간 브랜치 확인 → 원격 push 확인 → `gh pr create --repo <r> --base <base> --head <branch> --title <t> --body-file <f> --assignee @me` | `RELATION` 은 본문의 연결 낱말로 정한다(아래) |
| `link` | `gh issue view <item> --json closedByPullRequestsReferences` 에 그 PR 이 있는가 | 있으면 `LINKED=yes`. `refs` 는 github 이 잇지 않으므로 `LINKED=no` |
| `change_status` | `gh pr view <n> --json state,mergedAt,mergeStateStatus,mergeable,headRefOid,headRefName,baseRefName,statusCheckRollup` | 값 대응은 아래. 머지 · 닫힘처럼 끝난 상태만 캐시하고, 열린 PR 은 부를 때마다 다시 읽는다 |
| `changed_files` | `gh api --paginate repos/<r>/pulls/<n>/files --jq '.[].filename'` | `gh pr view --json files` 는 100개에서 잘린다. `gh pr diff --name-only` 는 큰 diff 에서 실패한다 |
| `list_records` | `gh api --paginate --slurp repos/<r>/issues/<n>/comments` | PR 의 대화 댓글도 같은 경로로 읽는다. `own` 은 쓰기 기록 · state/v1 `record_ids` 에 있는가 |
| `merge` | `gh pr merge <n> --repo <r> --rebase\|--squash\|--merge --match-head-commit <expected_head>` | 방법은 profile `merge.method`. 머리가 다르면 gh 가 거부한다 → `3 head-moved` |

## 연결 낱말

| tracker/v1 `relation` | PR 본문 낱말 | 결과 |
| --- | --- | --- |
| `closes` | `Closes #<n>`(`Fixes #<n>` · `Resolves #<n>` 도 같다) | PR 이 기본 브랜치에 머지되면 이슈가 닫힌다. 이슈 Development 칸에 PR 이 붙는다 |
| `refs` | `Refs #<n>` | 이슈 타임라인에 언급만 남는다. 자동으로 잇지도 닫지도 않는다 |

- `create_change` 는 본문에 `Closes` · `Fixes` · `Resolves #<n>` 이 있으면 `RELATION=closes`, 아니면 `refs` 를 낸다.
- 작업 항목 없이(direct 경로) 부르면 본문에 연결 낱말을 넣지 않고 `RELATION=none` 을 낸다. 나중에 이슈가 생기면 `link` 로 잇는다([ADR 0009](../../../docs/adr/0009-change-without-work-item.md)).
- 기준 브랜치가 기본 브랜치가 아닌 PR(쌓인 PR)은 머지돼도 이슈를 닫지 않는다. `link` 로 확인하고, 연결되지 않으면 ship 이 `NEXT_INPUT` 에 "마지막 PR 에서 닫힘 연결 또는 웹에서 수동 연결" 을 적는다.

## 머지 상태 값

| `mergeStateStatus` | tracker/v1 `MERGEABLE` | 메모 |
| --- | --- | --- |
| `CLEAN` · `HAS_HOOKS` | `clean` | |
| `DIRTY` | `conflict` | |
| `BEHIND` | `behind` | 저장소가 최신 기준 브랜치를 요구할 때만 나온다 |
| `BLOCKED` · `UNSTABLE` · `DRAFT` | `blocked` | 필수 리뷰 · 실패한 검사 · 초안. 사람에게 넘긴다 |
| `UNKNOWN` | `unknown` | 아직 계산 중이다. 잠시 뒤 다시 읽는다 |

| `state` | tracker/v1 `STATE` |
| --- | --- |
| `OPEN` · `MERGED` · `CLOSED` | `open` · `merged` · `closed` |
| 명령 실패 | `unknown`(종료 코드 `1`) |

`statusCheckRollup` → `CHECKS`: 하나라도 실패(`FAILURE` · `ERROR` · `CANCELLED` · `TIMED_OUT`)면 `fail`, 하나라도 진행 중이면 `pending`, 모두 성공 · 건너뜀이면 `pass`, 목록이 비면 `none`.

## 쓰기 래퍼와 본문 가드

1. 역할 · 러너 · 감독은 `python3 scripts/aw.py tracker <연산>` 으로만 쓴다. 래퍼가 안에서 gh 쓰기 명령을 부른다.
2. 역할의 셸 명령에서 gh 쓰기는 가드가 막는다(guard-policy/v1 `tracker.write_direct`). 가드가 허용하는 gh 읽기 명령:
   - `gh issue view|list|status`, `gh pr view|list|checks|diff|status`, `gh run`, `gh repo view`, `gh label list`, `gh auth status`, `gh project` 읽기, `gh release`, `gh workflow`, `gh search`, `gh browse`, `gh status`, `gh config get|list`, `gh extension list`, `gh cache list`, `gh ruleset`.
   - `gh api` 는 메서드가 GET 이고 `-f` · `-F` · `--input` 이 없을 때만. `graphql` 은 질의에 `mutation` 이 없을 때만.
   - 그 밖의 gh 명령은 "모든 쓰기는 래퍼를 거친다" 는 이유로 거부한다.
3. 본문을 바꾸는 쓰기는 tracker/v1 쓰기 순서(범위 검사 → 받은 원본 확인 → 본문 가드 → 갱신 표지 비교 → 쓰기)를 밟는다. 갱신 표지는 `updatedAt` 이다.

## 첨부

- `--attach '<상대 경로>#<대체 글>'` 을 파일마다 준다(명령당 50개까지). 경로는 명령을 실행한 폴더 기준이다. 캡처 폴더에서 실행한다.
- 본문이 `![대체 글](./<파일>)` 로 그 파일을 가리키면 gh 가 그 참조를 올린 주소로 바꾼다. 가리키지 않은 첨부는 본문 끝에 붙는다.
- 그래서 첨부를 올린 뒤에는 원격 본문을 다시 받아 원본 사본으로 삼는다.
- 일부 첨부만 올라가도 이슈 · PR · 댓글은 바뀐다. gh 는 0 이 아닌 코드로 끝나지만 주소를 stdout 에 쓴다. 래퍼는 이때도 쓰기 기록 · 원본 사본을 갱신하고, 본문에 남은 `](./…)` 로컬 참조를 찾아 `5 attach-partial` · `MISSING=<파일 목록>` 을 낸다. 댓글이면 `RECORD` 도 낸다. 빠진 그림은 새 댓글로 다시 올린다.
- 목록 파일로 첨부 인자를 만들 때 끝 줄바꿈이 빠지면 마지막 파일이 빠진다. 인자는 배열로 만든다.

## 알려진 함정

1. **`-f` 와 `-F`**: `gh api -f body=@file` 은 파일 내용이 아니라 `@file` 글자를 보낸다. 파일 내용은 `-F body=@file` 이다.
2. **`--edit-last` 제약**: 첨부를 붙여 댓글을 고치는 방법은 `--edit-last` 뿐이고, 현재 사용자의 마지막 댓글만 고친다.
3. **목록 잘림**: `gh pr view --json files` 는 100개, `comments` 도 한 페이지만 준다. 목록은 `gh api --paginate` 로 읽는다.
4. **자동 연결 조건**: 이슈 Development 칸 연결은 PR 본문의 닫힘 낱말로만 자동이다. `Refs` 는 잇지 않는다.
5. **본문 그림 내려받기**: 이슈 본문의 첨부 그림 주소는 비공개 저장소에서 인증이 필요하다. `gh auth token` 을 헤더로 붙여 받고, HTTP 200 과 그림 시그니처(PNG · JPEG · GIF · WEBP)를 확인한다. 시그니처가 아니면 로그인 페이지를 받은 것이다.
6. **브랜치 이름 규칙**: 저장소 규칙(ruleset)이 브랜치 이름을 제한할 수 있다(예: 대문자 금지). push 가 거부되면 profile `vcs.branch_pattern` 을 그 규칙에 맞춘다.
7. **머리 SHA 조건**: 자동 머지는 `--match-head-commit` 없이 하지 않는다. 확인한 뒤 누가 push 했으면 다른 코드가 머지된다.
8. **조건부 쓰기 없음**: github 이슈 편집에는 조건부 쓰기(ETag)가 없다. 래퍼는 쓰기 직전에 원격을 받아 비교하지만, 비교와 `gh issue edit` 사이의 짧은 구간에 사람이 고친 본문은 덮일 수 있다. 또 쓴 직후 다시 받은 본문을 원본 사본으로 삼으므로, 쓰기와 다시 받기 사이에 사람이 표식 블록 안을 고치면 다음 push 가 그 수정을 충돌 없이 덮는다. 블록 밖 수정은 본문 가드가 `4` 로 막는다.

## 1단계 구현 범위

| 구현 | CLI |
| --- | --- |
| 읽기 | `aw tracker show <n> [--target record]` · `pull <n> [--target record]` · `records <n>` |
| 쓰기 | `push <n>`(item) · `decide` · `check-ac` · `comment` · `edit-comment` |
| `MARK=unsupported` | `status`(보드 · 라벨 값은 아직 profile 키가 없다) |
| `ERROR=unsupported`(종료 1) | `create` · `list` · `change-create` · `link` · `change-status` · `changed-files` · `merge`, PR 번호 대상 연산 |

- 작업 항목 소유: 키가 이슈 번호와 같다는 것만으로는 이 키의 항목으로 보지 않는다. 상태(state/v1)의 `item_id` 나 이 키의 `create_item` 쓰기 기록에 있어야 쓴다. `--key` 를 빠뜨린 호출이 사람 이슈에 쓰지 못하게 하려는 것이다(local 은 항목이 모두 에이전트 것이라 키 = 항목 ID 로 통과한다).
- 1단계는 analyze 가 기존 이슈에 블록을 더하고 계획 기록을 다는 일, verify 가 AC 를 체크하는 일을 막지 않으려는 범위다. github 트래커를 쓰는 프로젝트는 이슈를 사람이 따로 만드는 경우가 많아 `create_item` 을 뒤로 미뤘다.
- 2단계(ship 연산)는 이 대응표의 `create_change` 줄부터 구현한다. `health.py` · `decompose.py` 는 아직 local 트래커만 쓴다.
