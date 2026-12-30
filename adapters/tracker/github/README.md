# github 트래커 어댑터 — tracker/v1 대응표

- 상태: 이슈 생성 · 갱신([ADR 0032](../../../docs/adr/0032-github-issue-creation.md))과 PR 출고를 지원한다([ADR 0031](../../../docs/adr/0031-workflow-handoffs.md))
- 구현 위치: `adapter.py`(연산, `GithubTracker`), 공통 부분 `scripts/awf/tracker_base.py`, CLI `scripts/awf/cli/tracker.py`, 테스트 `tests/test_github_tracker.py`(가짜 gh `tests/fake_gh.py`, `tests/test_tracker_github.py` 가 discover 로 불러 돌린다)
- 계약: [tracker/v1](../../../contracts/tracker/v1/README.md). 본문 수정 규칙과 허용표: [guard-policy/v1](../../../contracts/guard-policy/v1/README.md)
- 확인한 판: gh 2.102.0. 이 문서의 플래그와 JSON 필드는 `gh <명령> --help` 로 확인했다

## 연결

- CLI 는 `gh` 다. 저장소는 profile `tracker.repo`(`owner/repo`)다. 비어 있으면 메인 체크아웃의 `origin` 주소에서 읽는다. 저장소는 명령의 `--repo` 또는 API 대상에 지정한다.
- `--repo` 를 붙이면 gh 2.102.0 은 저장소 밖에서도 동작한다(2026-12-11 `/tmp` 에서 확인). 그래서 래퍼는 `GIT_DIR` 을 붙이지 않는다.
- 래퍼가 부르는 gh 명령은 환경 변수 `AW_GH`(기본 `gh`)다. 테스트는 가짜 gh 를 가리킨다.
- 어댑터는 gh 명령 하나를 최대 120초 기다린다. 이슈, 댓글, PR을 만들 때 시간이 지나거나 응답에서 대상의 번호와 주소를 확인할 수 없으면 `1 create-unknown`을 낸다. 조회 시간 초과는 `1 source`다.
- 이슈 생성은 요청 기록으로 중복 생성을 막는다. 댓글과 PR은 번호를 확인한 뒤에만 쓰기 기록을 남긴다. `create-unknown`이면 같은 요청을 반복하지 않는다. 댓글은 대상 이슈나 PR에서 본문과 작성자를 대조한다. PR은 작업 브랜치와 기준 브랜치로 찾아 머리 커밋을 확인한다. 원격에 없는 것이 확실할 때만 다시 만든다.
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
- 이슈 번호가 PR 이면(REST 응답에 `pull_request` 가 있음) 작업 항목 전용 연산은 거부한다.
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

- 저장소에 없는 라벨을 붙이면 `gh issue create --label` 이 실패한다. 래퍼는 저장소 라벨을 모든 페이지에서 읽고 없는 라벨과 쉼표를 포함한 라벨은 빼고 `WARN` 으로 알린다. 라벨을 새로 만드는 것은 저장소 전체에 보이는 변경이라 사람이 정한다.

## 연산 대응표

| tracker/v1 연산 | gh 명령 | 메모 |
| --- | --- | --- |
| `create_item` | `gh issue create --repo <r> --title <t> --body-file <f>` | 유형 · 라벨 · 상위 · 선행 · 첨부를 함께 지정한다. 출력 주소에서 번호를 읽는다 |
| `get_item` | `gh api repos/<r>/issues/<n>` | 위 필드 대응으로 항목 레코드를 만든다. `kind` 는 `type.name` 소문자, `parent` 는 `parent_issue_url` 꼬리. 선행 이슈가 있으면 `dependencies/blocked_by`에서 `depends_on`을 읽는다 |
| `pull_body`(item) | `gh api repos/<r>/issues/<n>` 의 `body` | 원본 사본 `<work_dir>/pulled/item-<n>.md`. `gh issue view --json body` 를 `--jq` 로 받으면 끝에 줄바꿈이 붙어 해시가 달라진다 |
| `pull_body`(change) | `gh api repos/<r>/issues/<n>` | `<work_dir>/pulled/change-<n>.md` |
| `pull_body`(record) | `gh api repos/<r>/issues/comments/<id>` 의 `body` · `updated_at` | `<work_dir>/pulled/record-<id>.md` |
| `push_body`(item) | 원격 본문 받기 → 본문 가드 → 표지(해시) 비교 → `gh issue edit <n> --body-file <f> [--attach …]` → 다시 받아 원본 사본으로 | 표지가 다르면 `3 conflict` |
| `push_body`(change) | 같은 순서, 원격 본문 조회 · `gh pr edit <n> --body-file <f> [--attach …]` | |
| `comment` | `gh issue comment <n> --body-file <f> [--attach …]` · PR 은 `gh pr comment <n> --body-file <f> [--attach …]` | 출력 주소 꼬리에서 `RECORD` 를 읽어 쓰기 기록에 적는다 |
| `edit_comment`(첨부 없음) | `gh api -X PATCH -F body=@<f> repos/<r>/issues/comments/<id>` | `-f body=@<f>` 는 `@<f>` 글자를 그대로 보낸다. `-F` 를 쓴다 |
| `edit_comment`(첨부 있음) | 거부: `4 attach-edit-unsupported` | gh 로 첨부를 붙여 댓글을 고치는 방법은 `--edit-last` 뿐이다. 내 마지막 댓글인지 확인한 뒤 `--edit-last` 를 부르기 전에 같은 계정이 댓글을 달면 그 댓글을 덮는다. 호출자는 새 기록을 달고 `NOT_DONE` 에 적는다 |
| `check_ac` · `set_decision` | 래퍼 안에서 원격 본문 받기 → 줄 바꾸기 → 본문 규칙 검사 → 다시 받아 같은지 확인 → `gh issue edit` | 계약의 규칙(빈 칸만 채움, 이미 체크면 거부)을 래퍼가 지킨다. 다시 받은 본문이 다르면 `3 conflict` |
| `set_status` | 이슈 REST 상태와 라벨, 보드 상태를 따로 조회하고 변경 | `MARK`와 `BOARD`, `WARN`을 확인한다 |
| `create_change` | 원격 ref 대조 후 `POST repos/<r>/pulls` → `POST repos/<r>/issues/<n>/assignees` | 키당 한 건이다. 기준 브랜치는 `vcs.base_branch`다. 담당자는 `tracker.github.assignees`를 따른다 |
| `link` | 본문 재조회 후 필요한 연결 줄만 추가한다 | `closes`는 `closedByPullRequestsReferences`도 확인한다. `refs`의 `LINKED=yes`는 본문 참조만 뜻한다 |
| `change_status` | `gh api graphql`로 PR과 마지막 커밋을 읽는다 | HEAD가 다르면 검사 결과는 `unknown`이다 |
| `changed_files` | PR 파일 REST 목록을 `--paginate --slurp`로 읽는다 | 총 파일 수와 중복, 조회 전후 기준과 머리 SHA를 확인한다 |
| `list_records` | `gh api --paginate --slurp repos/<r>/issues/<n>/comments` | PR 의 대화 댓글도 같은 경로로 읽는다. `own` 은 쓰기 기록 · state/v1 `record_ids` 에 있는가 |
| `merge` | 미지원 | 머지 뒤 상태만 조회한다 |

## 연결 낱말

| tracker/v1 `relation` | PR 본문 낱말 | 결과 |
| --- | --- | --- |
| `closes` | `Closes #<n>`(`Fixes #<n>` · `Resolves #<n>` 도 같다) | PR 이 기본 브랜치에 머지되면 이슈가 닫힌다. 이슈 Development 칸에 PR 이 붙는다 |
| `refs` | `Refs #<n>` | 이슈 타임라인에 언급만 남는다. 자동으로 잇지도 닫지도 않는다 |

- `create_change`는 `relation`에 맞는 연결 줄을 본문에 넣는다. 이슈를 지정하면 기본값은 `closes`다.
- 작업 항목 없이(direct 경로) 부르면 본문에 연결 낱말을 넣지 않고 `RELATION=none` 을 낸다. 나중에 이슈가 생기면 `link` 로 잇는다([ADR 0009](../../../docs/adr/0009-change-without-work-item.md)).
- 기준 브랜치가 기본 브랜치가 아닌 PR(쌓인 PR)은 머지돼도 이슈를 닫지 않는다. `link` 로 확인하고, 연결되지 않으면 ship 이 `NEXT_INPUT` 에 "마지막 PR 에서 닫힘 연결 또는 웹에서 수동 연결" 을 적는다.

## 보드와 담당자

[설정 예시](../../../contracts/profile/v1/examples/valid/publish.toml)와 [ADR 0033](../../../docs/adr/0033-tracker-publish-policy.md)을 따른다.

- `aw tracker preflight`는 보드 소유자와 번호, 단일 선택 필드와 옵션 이름을 조회한다. OAuth 범위가 보이면 쓰기 범위도 검사한다. 조회만으로 실제 쓰기 성공을 보장하지 않는다.
- 이슈를 만들기 전에 지정 가능한 계정을 끝까지 조회한다. `@me`는 실행 계정으로 바꾼다. 빠진 계정은 `assignee-missing`과 수로 알린다. 목록 조회 자체가 실패하면 생성하지 않는다.
- PR 도 같은 목록으로 담당자를 지정한다. PR 을 만든 뒤 지정하므로, 목록 조회나 지정이 실패해도 PR 을 다시 만들지 않고 `WARN=assignee-partial`로 알린다. 사람이 PR 화면에서 담당자를 직접 단다.
- `spec_labels = false`면 연결 라벨을 읽거나 올리지 않는다. 기존 라벨은 삭제하지 않는다. 상태와 명세에서 연결을 복구한다. 명세를 찾지 못하거나 로컬 표기 목록이 없으면 생성 때 `no-local-terms`를 알린다.
- [Projects API](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects)로 이슈를 추가한 뒤 상태를 따로 쓴다. 필드와 옵션은 이름으로 찾는다. 최초 배치는 빈 상태만 채운다. 누군가 바꾼 값이 있으면 보존한다.
- 생성 때 `board-partial`이면 이슈를 다시 만들지 않는다. 감독은 `aw tracker show <ID>`로 현재 상태를 먼저 확인한다. 여전히 열려 있고 배치가 빠졌으면 `aw tracker status <ID> open --board-only --key <KEY> --role supervisor`로 보충한다. 생성한 키를 쓴다. L2가 만든 항목의 키는 명세 ID다.
- 진행 라벨만 바뀌고 보드 쓰기가 실패했으면 같은 번호와 진행 상태로 다시 호출한다. `BOARD=unknown`이면 원격을 확인한다. `BOARD=missing`이면 설정과 기존 옵션을 확인한다. `MARK`만 보고 두 곳이 모두 바뀌었다고 판단하지 않는다. 이슈가 닫힌 뒤에는 원격 종료 사유에 맞는 상태만 동기화한다.

## 머지 상태 값

| `mergeStateStatus` | tracker/v1 `MERGEABLE` | 메모 |
| --- | --- | --- |
| `CLEAN` | `clean` | |
| `DIRTY` | `conflict` | |
| `BEHIND` | `behind` | 저장소가 최신 기준 브랜치를 요구할 때만 나온다 |
| `HAS_HOOKS` · `BLOCKED` · `UNSTABLE` · `DRAFT` | `blocked` | 필수 리뷰 · 실패한 검사 · 초안. 사람에게 넘긴다 |
| `UNKNOWN` | `unknown` | 아직 계산 중이다. 잠시 뒤 다시 읽는다 |

| `state` | tracker/v1 `STATE` |
| --- | --- |
| `OPEN` · `MERGED` · `CLOSED` | `open` · `merged` · `closed` |
| 명령 실패 | `unknown`(종료 코드 `1`) |

`statusCheckRollup.state`는 `SUCCESS`를 `pass`, `FAILURE` · `ERROR`를 `fail`, `PENDING` · `EXPECTED`를 `pending`으로 읽는다. 집계가 없으면 `none`이다.

## 쓰기 래퍼와 본문 가드

1. 역할 · 러너 · 감독은 `python3 scripts/aw.py tracker <연산>` 으로만 쓴다. 래퍼가 안에서 gh 쓰기 명령을 부른다.
2. 역할의 셸 명령에서 gh 쓰기는 가드가 막는다(guard-policy/v1 `tracker.write_direct`). 가드가 허용하는 gh 읽기 명령:
   - `gh issue view|list|status`, `gh pr view|list|checks|diff|status`, `gh run`, `gh repo view`, `gh label list`, `gh auth status`, `gh project` 읽기, `gh release`, `gh workflow`, `gh search`, `gh browse`, `gh status`, `gh config get|list`, `gh extension list`, `gh cache list`, `gh ruleset`.
   - `gh api` 는 메서드가 GET 이고 `-f` · `-F` · `--input` 이 없을 때만. `graphql` 은 질의에 `mutation` 이 없을 때만.
   - 그 밖의 gh 명령은 "모든 쓰기는 래퍼를 거친다" 는 이유로 거부한다.
3. 본문을 바꾸는 쓰기는 tracker/v1 쓰기 순서(범위 검사 → 받은 원본 확인 → 본문 가드 → 갱신 표지 비교 → 쓰기)를 밟는다. 갱신 표지는 본문 해시다.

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

## 이슈 생성과 재개

1. `aw tracker create`는 역할 · 상태 · 쓰기 기록 · 작업 항목 형식을 검사한다. `aw decompose`도 같은 어댑터를 쓴다. `--dry-run`은 게시하지 않는다.
2. 활성 이슈 유형 중 `kind`와 이름이 같은 유형이 있으면 `--type`을 쓴다. 없거나 조회할 수 없으면 기존 `kind:<값>` 라벨을 찾는다. 새 라벨을 만들지 않는다. `WARN`에 나온 라벨은 원격 필드에 남지 않는다.
3. 상위 이슈와 선행 이슈가 같은 저장소의 이슈인지 확인한다. 생성할 때 `--parent`와 `--blocked-by`로 연결하고 생성 후 원격 관계를 다시 읽는다.
4. `<state_dir>/tracker/journal/github/<key>/`에 요청 해시를 먼저 쓴다. 분석은 `analyze.json`, 명세 분해는 `<명세 ID>-parent.json`과 `<명세 ID>-<단계>.json`을 쓴다. 주소를 받으면 번호를 저장하고 쓰기 기록에 추가한다. 같은 상태 폴더를 쓰는 실행끼리 키 잠금을 공유한다.
5. `ITEM`이 있으면 기존 이슈를 먼저 확인한다. 관계 확인이 실패하면 관계를 바로잡고 같은 명세로 분해를 재개한다. 단, gh 가 이슈를 만든 뒤 0이 아닌 코드로 끝난 요청(`1 source` 이슈가 생성됐지만 명령이 실패함, 또는 `5 attach-partial`)은 생성 기록에 부분 실패로 남아 재개해도 같은 오류가 난다. 이슈의 유형 · 라벨 · 관계 · 첨부를 확인하고 바로잡은 뒤 `aw spec link <명세> --step <단계> --item <번호>`(상위 항목이면 `--parent <번호>`)로 잇고 분해를 재개한다. 해시가 달라졌으면 기존 이슈와 입력을 대조한다. `5 attach-partial`이면 누락한 첨부만 댓글로 보충한다. `MISSING=unknown`이면 원격 본문을 보고 빠진 파일을 확인한다.
6. `1 create-unknown`이면 자동 재시도를 막는다. 저장소에서 제목 · 본문 · 생성 시각을 대조한다. 생성됐다면 기존 번호로 분석을 잇거나 `aw spec link`로 연결한다. 미생성을 확인한 경우에만 실행을 멈춘 상태에서 해당 요청의 번호 없는 JSON 파일을 별도로 보관하고 원래 키로 다시 시도한다.

## 구현 범위

- 분석 요청과 명세 단계에서 이슈를 만든다. 이슈 번호를 `ITEM`, 웹 주소를 `LOCATION`으로 돌려준다.

- 기존 이슈에 분석 기록 · 결정 · AC를 반영하고 `status`로 상태를 바꾼다. 진행 중 표시는 기존 라벨이나 설정한 보드를 쓴다. 상태와 쓰기 기록에서 해당 키의 이슈인지 확인한다.
- `change-create`로 PR을 만들고 `link`로 연결한다. 작업 키와 브랜치, 로컬과 원격 HEAD를 확인한다. 자동 push를 하지 않는다. 생성 결과를 잃으면 원격 PR부터 확인한다.
- `pull` · `push`로 PR 본문의 리뷰 블록을 수정하고 `comment`로 리뷰 결과를 게시한다. `records`는 PR 대화 댓글까지 읽는다. PR 쓰기는 `change_ref` 또는 생성 기록으로 소유를 확인한다.
- `change-status` · `changed-files`는 원격을 읽는다. `health`는 읽지 못한 전달물을 `CHANGE_UNCHECKED`로 알린다.
- 전체 목록과 머지는 지원하지 않는다.
