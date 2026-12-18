# 계약 색인

계약은 계층 사이에서 주고받는 형식이다. 각 계약은 `contracts/<이름>/v1/` 에 둔다.

```text
contracts/<이름>/v1/
├── README.md              # 목적 · 생산자 → 소비자 · 형식 · 필드 · 규칙 · 버전
├── examples/valid/        # 검증기를 통과해야 하는 예시
├── examples/invalid/      # 검증기가 거부해야 하는 예시(파일 첫 줄 주석에 거부 이유)
└── schema.json            # JSON 꼴 계약만
```

검증: `python3 scripts/validate.py <이름> <파일>`. 검증기는 `scripts/awf/contracts/<이름>.py` 다(실행 경로가 쓰는 계약만). `tests/test_contract_examples.py` 가 모든 예시를 돌린다.

## 공통 규칙

1. **버전**: 필드 추가는 minor(같은 `v1`), 의미 변경 · 삭제는 새 major(`v2` 폴더). 소비자는 아는 major 만 받는다. 모르는 선택 필드는 무시한다.
2. **기계 표지는 ASCII**: 키 이름, 상태 값, ID, 선택지 번호, 분류 머리. 사람이 읽는 값(질문 글, 요약)은 어떤 언어든 된다.
3. **절 키**: 마크다운 계약의 절은 ASCII 절 키로 정의한다. 제목은 활성 style pack 의 표시 문자열(`styles/<팩>/pack.toml` 의 `[sections.<계약>]`)이나 절 키 그대로 쓴다. 제목 앞 번호(`1.`)는 무시한다.
4. **표 열**: 표 열도 열 키로 정의하고, 머리 글자는 팩의 표시 문자열이나 열 키를 쓴다.
5. **줄 키 꼴**: 한 줄 하나의 `KEY: value` 는 대문자 키, `KEY=value` 는 스크립트 출력 키다.
6. **개인정보 금지**: 어떤 계약에도 사람 이름 · 연락처 · 식별번호 · 계좌를 쓰지 않는다.
7. **표식 블록**: 트래커 본문에서 에이전트가 고칠 수 있는 곳은 `<!-- aw:begin:<name> -->` ~ `<!-- aw:end:<name> -->` 사이뿐이다. 계획 기록은 첫 줄 `<!-- aw:plan -->`.

## 계약 16개

| 계약 | 꼴 | 생산자 → 소비자 | 검증기 |
| --- | --- | --- | --- |
| [spec](spec/v1/README.md) | 마크다운 + frontmatter | L1 → L2 · L3 · L5 | ○ |
| [work-item](work-item/v1/README.md) | 마크다운 + frontmatter(local) | L2 · analyze → 러너 · 역할 | ○ |
| [plan](plan/v1/README.md) | 마크다운 | analyze → L4(approval) → implement · verify | ○ |
| [role-input](role-input/v1/README.md) | `KEY: value` 줄 | 러너 → 역할 | ○ |
| [stage-report](stage-report/v1/README.md) | `KEY: value` 블록 | 역할 → 러너 | ○ |
| [decision](decision/v1/README.md) | 파이프 줄 · 표 | 역할 · 러너 · L1 · L2 → 러너 → L4 | ○ |
| [gate](gate/v1/README.md) | JSON 레코드 + 텍스트 카드 | 러너(card) · L4 ↔ 사람 | ○ |
| [dispatch](dispatch/v1/README.md) | `KEY: value` · 첫 줄 상태어 | L4 ↔ 러너 | ○ |
| [state](state/v1/README.md) | JSON | 러너(쓰기) · 역할(읽기) | ○ |
| [handoff](handoff/v1/README.md) | 마크다운 | 모든 세션 | ○ |
| [ledger](ledger/v1/README.md) | 마크다운 표 · frontmatter 칸 | 러너 · L5 | ○ |
| [guard-policy](guard-policy/v1/README.md) | TOML | profile → 쓰기 래퍼 · 런타임 가드 | ○ |
| [profile](profile/v1/README.md) | TOML | 사람 → 모든 계층 | ○ |
| [backend](backend/v1/README.md) | 연산 목록 | L4 · 러너 ↔ 오케스트레이터 어댑터 | 문서 |
| [runtime](runtime/v1/README.md) | 연산 목록 | 러너 · L4 ↔ 런타임 어댑터 | 문서 |
| [tracker](tracker/v1/README.md) | 연산 목록 | 역할 · 러너 · L4 ↔ 트래커 어댑터 | 문서 |

## 계약별 핵심 (작성 기준)

### spec/v1

- frontmatter 필수: `id`(`SPEC-NNNN`) · `title` · `status`(`draft` · `approved` · `superseded` · `withdrawn`) · `revisions`(목록, 항목 꼴 `YYYY-MM-DD <무엇을> — <왜>`). `approved` 상태면 `approved`(날짜) 필수.
- frontmatter 선택: `domain` · `source`(`egm` · `markdown-prd` · `manual`) · `source_ref` · `work_dir` · 연결 필드 `parent` · `items`(작업 항목 ID 목록) · `followups` · `adr` · `cir` · `supersedes` · `superseded_by`. 연결 필드는 ID 만 쓴다. drift 칸 `code_sync` · `code_checked` · `code_ref` · `code_note` 는 L5 만 쓴다.
- 필수 절 키: `problem` · `goals` · `non_goals` · `acceptance` · `steps` · `boundaries` · `decisions` · `alternatives`. 선택 절 키: `overview` · `terms` · `flows` · `tech_plan` · `nfr` · `risks` · `decided`.
- `acceptance`: `AC-nn` 로 시작하는 줄. 관찰할 수 있는 결과로 쓴다. ID 는 겹치지 않는다.
- `steps` 표 열 키: `step`(`S<n>`) · `outcome` · `ac`(AC ID 목록) · `depends`(단계 ID 목록 또는 `-`) · `item`(작업 항목 ID 또는 비움). 모든 AC 는 어느 단계에 속한다. 단계 ↔ 작업 항목 대응의 원본은 이 표다.
- `decisions` 표: `decision/v1` 의 표 꼴 + 선택 열 `owner`(정할 사람의 역할, 사람 이름 아님).
- 금지: 진행 상태(체크박스 `- [x]`, 상태 열), 파일 단위 구현 상세.
- 저장: `<specs_dir>/[<domain>/]SPEC-NNNN-<slug>.md`, 색인 `<specs_dir>/_index.md`(`next_spec: NNNN` + 표). 원래 작업 폴더의 사본 자리에는 `MOVED.md`(새 경로 · 날짜 · 이유)를 남긴다.

### work-item/v1

- local 트래커 파일은 frontmatter 를 쓴다. 다른 트래커는 같은 필드를 트래커의 구조화 필드(라벨 · 관계 · 사용자 필드)에 둔다.
- frontmatter: `id` · `kind`(`tracker.hierarchy` 의 한 값, 또는 `fix` 같은 계층 밖 종류) · `title` · `status`(`open` · `in_progress` · `done` · `closed`) · 선택 `parent` · `spec_ref` · `step` · `labels` · `depends_on` · `route`.
- 필수 절 키: `problem`(문제와 기대 결과) · `solution`(예상 해결책: 고칠 위치, 새로 만들 것 · 재사용할 것) · `acceptance`(`- [ ] AC-nn …`) · `verification`(`AC-nn → SC-nn | test | review` 줄과 검증 시나리오) · `decisions`(표식 블록 `decisions` 안의 결정 필요 표, 없으면 `없음` 한 줄).
- 선택 절 키: `scope`(포함 · 제외) · `repro`(결함: 현재 동작 · 기대 동작 · 재현) · `evidence`(근거) · `done_scope`(완료 범위) · `screen_draft`(화면 초안, 그림은 표식 블록 `screen-draft` 안).
- 검증 시나리오 꼴: `SC-nn / AC-nn` 제목 + 사전 조건 · 절차 · 기대 결과 · 확인 수단(`ui` · `store` · `both`) · 판정(`pass` · `fail` · `not_run` · `n/a`).
- 결정 필요 표는 `decision/v1` 표 꼴에 `decision` 열(답 + 출처)을 더한다. 막는 결정이 모두 정해져야 analyze 가 `done` 이다.
- 본문에 지식 저장소 경로를 쓰지 않는다. 명세 연결은 `spec_ref` · `step` 으로만 한다.

### plan/v1

- analyze 가 쓴다. `<work_dir>/plan.md` 하나에 절 키 `plan` 과 `tasks` 를 둔다. 트래커에는 첫 줄 `<!-- aw:plan -->` 인 기록 하나로 게시한다.
- `plan` 절: 고칠 위치 · 재사용할 것 · 접근 · 위험과 대안 · 테스트 계획.
- `tasks` 절: `- [ ] T-nn: <행동> (AC-nn[, AC-nn])` 줄. 모든 AC 는 적어도 한 `T-nn` 에 걸린다. 작업 항목에 없는 AC 를 가리키면 안 된다.
- 선택 절 `changes`: `- change YYYY-MM-DD: <한 줄>`(계획 수정 이력), `- verify run-<n> YYYY-MM-DD: <T 목록> — <기록 위치>`.
- 명세 경로를 쓰지 않는다. implement 는 명세를 `role-input` 의 `DESIGN_DOC` 로 받는다.

### role-input/v1

- 러너가 역할을 띄울 때 프롬프트 맨 앞에 두는 `KEY: value` 줄 묶음. 첫 줄 `ROLE: <analyze|implement|ship|verify>`.
- 공통 필수: `ROLE` · `ITEM`(키) · `STATE`(상태 파일 경로) · `WORK_DIR` · `REPORT: stage-report/v1`.
- 역할별 필수: analyze `INPUT`(요청 파일 경로 또는 항목 ID) · implement `WORKSPACE` · `BRANCH` · ship `WORKSPACE` · `BRANCH` · `CHECKS_GATE`(정렬 `MODE: align` 은 빼도 된다) · verify `WORKSPACE` · `CHANGE` · `EXPECTED_HEAD` · `RUN`.
- 선택: `TITLE` · `ITEM_RULES` · `MODE`(analyze `analyze-first` · `direct`, ship `align`) · `PRE_REBASE_SHA`(정렬 ship) · `DESIGN_DOC`(`<경로> (step S<n>)`) · `DESIGN_JUDGMENT: yes` · `APPROVED_PLAN` · `PLAN_REVISION` · `DECISIONS_ANSWERED`(`D-1: 2 / D-2: 1`) · `DECISION_ADD` · `ROLLBACK_INPUT` · `REVIEW_ROUND`(`<k>` 또는 후속 회차 `<k>c|s|g|r<j>`) · `REVIEW_MODELS` · `RERUN_SCOPE`(`all` · `none` · AC 목록 + 근거) · `PREVIOUS_RUN` · `PLAN_RECORD` · `RESUME_FROM`(인계 파일) · `CONTEXT_HANDOFF`(인계 기준).
- 모르는 키는 역할이 무시한다. 값에 개인정보를 넣지 않는다.

### stage-report/v1

- 역할 최종 메시지의 마지막 블록. `limits.report_max_lines`(기본 40) 줄 이내.
- 키 순서: `STATUS` · `STAGE` · `ARTIFACTS` · `CHECKS` · `WRITES` · `NOT_DONE` · `DECISIONS` · `NEXT_INPUT`. 키 줄 다음의 `- ` 또는 두 칸 들여쓴 줄은 그 키의 값이다.
- `STATUS`: `done`(다 됨) · `needs_decision`(사람 답 필요, `DECISIONS` 필수) · `blocked`(환경 · 권한 문제, 이유 · 해결 주체 필요) · `failed`(제품 결함 · 검사 실패, 재현 · 원인 필요). 부분 완료는 `done` 이 아니다.
- `CHECKS`: 줄마다 `<검사 이름 또는 명령> — <pass|fail|n/a> [— 이유]`. 실행한 것만 쓴다.
- ship `ARTIFACTS` 의 `ci` 값: `pass` · `fail` · `pending` · `none`(CI 없음). 정렬이면 `old` · `conflicts` · `range_diff`.
- `WRITES`: 트래커에 쓴 것 `<대상> · <body|record|change> · <위치>` 또는 `none`. 러너가 ledger 로 옮긴다.
- `DECISIONS`: `decision/v1` 질문 줄. `DESIGN` 은 혼자.
- 인계로 끝날 때는 블록 대신 두 줄: `HANDOFF <경로>` · `CONTEXT_PCT=<값>`. `needs_decision` 이 있으면 인계로 끝내지 않는다.

### decision/v1

- 질문 줄: `ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과`.
  - `ID`: `D-n` · `Q-n` · `R-n` · `DESIGN`(예약: `UI-n`).
  - 선택지: `1) <안> / 2) <안>` 2~4개. 권장: 번호 하나. 선택지별 결과: `1 → <결과> / 2 → <결과>`(화면 · 데이터 · 일정 · 되돌림 비용 중 바뀌는 것 한 구절, 모르면 `outcome: unstated`).
  - `R-n` 질문 칸 머리: `[<class>/<severity>] <path>:<line> — <요약>`. class: `security` · `policy` · `scope` · `defect` · `design` · `performance` · `test` · `convention` · `docs` · `format` · `nit`. severity: `Major` · `Minor` · `Nit`. 머리가 없으면 `[unclassified]` 로 다룬다. 선택지 꼴: 안 하나 `1) 반영 / 2) 무시`, 안 여럿 `1) <안 A> / 2) <안 B> / 3) 무시`.
  - `DESIGN` 근거 칸: `<근거> → <다음 명령>`. 근거에 설계 적용 기준(`A` 저장 구조 · `B` 모듈 경계 · `C` ADR 후보) 또는 단계 수.
  - 꼬리 표지: 명세와 다르게 정하는 `D-n` 은 질문 끝에 `[needs-spec-update]`.
- 답: `ID: n` 을 ` / ` 로 잇는다(`D-1: 2 / D-2: 1`). 선택지 밖 답은 번호 대신 글을 그대로 쓴다.
- 기록 꼴(sink): 결정 필요 표 `ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과 | decision`, decision 칸 `<답> — <출처>`.
- 경로별 sink: standard → 작업 항목 결정 표(표식 블록) · 계획 수정, direct → 분석 문서 `decisions` 절 + 전달물 본문, design → 명세 `decisions` · `decided` 절(L1 이 씀), 리뷰 판정 → 전달물 본문 리뷰 기록 블록.

### gate/v1

- 레코드(JSON): `id` · `kind` · `item` · `stage` · `qid`(같은 질문 묶음) · `question`(전문) · `options`(목록) · `recommend` · `card` · `due` · `created_at` · `status`(`pending` · `resolved`) · `resolution` · `resolved_at` · `source`(`worker` · `supervisor`).
- `kind`: 워커 질문 `decision`(D) · `input`(Q) · `review`(R) · `design`(DESIGN) · `verify-skip` · `rollback-limit` · `align-conflict` · `handoff-limit`, 감독 게이트 `environment` · `stall` · `approval` · `security` · `merge`. 예약 `ui-pick` · `ui-capture`.
- 고정 선택지: approval `approve / revise-plan / hold`, environment `fix-myself / skip / abort`, verify-skip `skip / run`, stall `relaunch / inspect / abort`, security `ok / needs-fix / escalate`, merge `merged / hold / apply-review / align`, handoff-limit `continue / split-item / abort`, rollback-limit `once-more / stop`.
- 카드(텍스트): 첫 줄 `STAGE: <stage 또는 kind> <item>`, 다음 `CARD done | …` · `CARD why_ask | …` · `CARD evidence | <경로 · 위치 목록 또는 none>` · `CARD rollbacks | <0 아닌 키=회차 목록 또는 0> · handoff <n>`, 선택 `CARD auto_handled | <R 목록>` · `CARD review | round=<회차> · origin=<출처>`(R 질문 카드, 게이트의 `review_round` · `origin` 으로 옮김). 빈 값은 `unverified`. 카드가 없으면 인박스는 `card: missing` 으로 보인다.
- 인박스 순위: `0 due_soon`(기한이 `gates.due_soon_days` 안) → `1 worker_waiting` → `2 human_check`. 같은 순위는 기한 → 만든 시각.
- 중복 방지: 만들기 전에 같은 `qid` + 질문 ID 의 pending 게이트를 찾는다.

### dispatch/v1

- 감독 ↔ 러너 채널. 세 가지 메시지.
  1. 기동 명세(감독 → 러너): `KEY: value` 줄. 필수 `ROUTE` · `KEY` · `TASK`. 선택 `ITEM` · `TITLE` · `REQUEST_FILE` · `WORKSPACE` · `BRANCH` · `WORK_DIR` · `DESIGN_DOC` · `DESIGN_JUDGMENT` · `APPROVED_PLAN` · `RESUME_FROM` · `EXEMPT` · `MODELS` · `ANALYSIS`(direct 분석 문서).
  2. 후속 메시지(감독 → 러너): 첫 줄 `<종류> [값]`. 종류: `decision`(판정 답) · `comments <위치>` · `security-fix <내용>` · `env-resolved` · `checks-skipped <이유>` · `align` · `merged` · `closed` · `plan-revision <내용>`.
  3. 완료 보고(러너 → 감독): 첫 줄 상태어 `DONE [plan|comments|fix|rebase|merged|closed]` · `BLOCKED <이유>` · `FAILED <이유>` · `DESIGN` · `HANDOFF <경로>`. 뒤 줄 `KEY=value`: `HEAD` · `CHANGE` · `RANGE_DIFF=same|changed` · `CONFLICTS` · `WORKTREE_CLEAN=yes|no` · `FOLLOWUPS` · `LEDGER` · `REASON`.

### state/v1

- 파일: `<state_dir>/items/<key>.json`. 키는 작업 항목 ID 또는 `new-<slug>`. 런타임 세션 ID 는 키가 아니라 기록(`sessions`)이다.
- 필수: `version`(1) · `key` · `route` · `stage` · `status` · `created_at` · `updated_at` · `rollbacks`.
- `stage`: `intake` · `analyze` · `approval` · `workspace` · `implement` · `checks` · `ship` · `verify` · `security` · `align` · `merge` · `done`. `status`: `active` · `waiting` · `blocked` · `done` · `failed` · `closed`.
- `rollbacks`: `checks` · `review` · `verify` · `decision` 정수(기본 0).
- 선택: `item_id` · `item_title` · `owner`(`run_key` · `since`) · `request_file` · `spec_ref` · `step` · `workspace` · `branch` · `work_dir` · `change_ref` · `link_relation` · `record_ids`(`item` · `change` 목록) · `plan_ref` · `review_round` · `followups` · `followups_count`(`comment` · `security` · `regenerate` · `rebase`) · `verify_run` · `verify_last_sha` · `verified_sha` · `pre_rebase_sha` · `ui_change` · `roles`(단계 → 최근 인스턴스 이름) · `handoffs` · `sessions` · `ledger` · `finished_at`.
- 쓰기는 러너만, 임시 파일 → 교체로 원자적으로 쓴다. 역할은 읽기만 한다.

### handoff/v1

- 첫 줄: `# handoff — <scope> <key> (context <pct>%)`. scope: `role:<stage>` · `runner` · `supervisor`.
- 역할 · 러너 절 키: `goal` · `done` · `remaining`(순서) · `changed_files`(표: file · state(`done` · `in_progress` · `revert`) · note) · `constraints`(정해진 결정 · 제약) · `blocked`(막힘 · 미확인) · `first_action`.
- 감독 절 키: `in_progress`(표: item · stage · task · exempt · spec_ref · memo) · `align_queue` · `waiting` · `user_said` · `next`. 백엔드에 있는 것은 적지 않는다.
- 위치: 역할 `<work_dir>/handoffs/<stage>-<round>-h<m>.md`, 러너 `<state_dir>/handoffs/<key>/runner-w<m>.md`, 감독 `<state_dir>/runs/<run>/handoff.md`. 되돌림으로 세지 않는 재실행의 `<round>` 는 후속 회차 `<k>c<j>`(코멘트) · `<k>s<j>`(보안) · `<k>g<j>`(파생 재생성) · `<k>r<j>`(rebase delta), `j` = `followups_count.<종류>`.
- 연쇄 인계 가드: 역할은 같은 `<stage>-<round>-` 파일 수(`limits.handoff_max_per_stage_round`), 러너 · 감독은 이 세션을 띄운 인계 파일의 수정 시각부터 `limits.handoff_chain_guard_minutes`(`aw handoff path` 의 `CHAIN_GUARD`).
- 이어받는 쪽: 먼저 읽고, 끝난 것을 다시 하지 않고, `first_action` 부터. 실제 상태가 다르면 실제 상태를 믿고 보고한다.
- 개인정보 금지.

### ledger/v1

- 단계 기록: `<work_dir>/ledger.md` 의 표 `| time | stage | status | summary | writes | next |`. 러너가 역할 보고마다 한 줄 더한다. 특수 요약: `verify n/a — <이유>` · `checks skipped — <이유>`.
- drift 판정 6종(L5): `synced` · `pending` · `ledger-behind` · `code-drift` · `retire` · `unverifiable`. 순위 `code-drift` > `ledger-behind` > `retire` > `pending` > `unverifiable` > `synced`. `synced` · `pending` · `unverifiable` 은 바로 기록하고 나머지는 사람이 고른다.
- 명세 · ADR 의 drift 칸: `code_sync`(판정) · `code_checked`(날짜) · `code_ref`(기준 커밋) · `code_note`(한 줄).

### guard-policy/v1

- TOML. 기본 정책 `contracts/guard-policy/v1/default.toml`, profile 의 `guard.*` 로 덮어쓴다.
- 행위 어휘: `tracker.write`(래퍼) · `tracker.write_direct` · `vcs.read` · `vcs.add` · `vcs.restore` · `vcs.rm_mv_apply` · `vcs.commit` · `vcs.push` · `vcs.push_force_lease` · `vcs.rebase` · `vcs.branch` · `checks.run` · `fs.write` · `state.write`.
- 역할별 `allow` 목록과 `write_roots`(`workspace` · `work_dir` · `tmp` · `capture_dir`). 모든 역할 공통 금지: `tracker.write_direct` · `vcs.branch` · `state.write` · `guard.deny_commands`.
- 본문 수정 규칙: 받기(본문 + 갱신 시각, 원본 사본 저장) → 바꿀 줄만 → 원본과 비교(허용: 표식 블록 안 · AC 체크 · 비어 있던 결정 칸 채우기 · `D-n` 행 추가) → 갱신 시각 비교 → 밀기. 종료 코드 `0` 허용 · `2` 사용 오류 · `3` 충돌 · `4` 범위 위반 · `5` 첨부 일부 실패.

### profile/v1

- `<프로젝트>/.agent-workflow/profile.toml`. 스키마 `schema.json`, 기본값은 `scripts/awf/profile.py` 의 `DEFAULTS`.

### backend/v1 · runtime/v1 · tracker/v1

- 연산 목록 계약이다. 각 README 는 연산마다 입력 · 출력 · 필수/선택 · inline(또는 claude-code · local) 구현 위치 · 문서 어댑터 대응(orca · codex · github)을 표로 둔다.
- backend: Run(`open` · `use` · `current` · `list_open` · `open_counts`) · Task(`create` · `update` · `list`, 구조화 필드 `item` · `stage` · `exempt` · `due` · `handoff_n` · `retry_of` · `status` · `result`) · 워커(`start` · `release` · `list` · `show` · `read`) · 메시지(`ask` · `reply` · `send` · `inbox` · `worker_done`) · 게이트(`create` · `list` · `resolve` · `move`) · 코디네이터 세대 번호.
- runtime: 필수 `headless_run` · `spawn_role` · `resume_role` · `launch_session` · `model_for`. 선택 `context_usage` · `session_state` · `close_session` · `tool_available` · `install_guard`.
- tracker: `create_item` · `get_item` · `pull_body` · `push_body` · `comment` · `edit_comment` · `check_ac` · `set_status` · `create_change` · `change_status`(open · merged · closed, mergeable: clean · conflict · behind) · `changed_files` · `link` · `merge`(사람 또는 자동 머지만).
