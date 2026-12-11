# ledger/v1 — 단계 기록과 drift 판정 기록

- 상태: v1 · 생산자: L3 러너(단계 기록), L5 기록(drift 결과 · drift 칸) · 소비자: L3 러너(재개), L4 감독, L5 기록, L1 설계(drift 결과), 사람
- 검증기: `scripts/awf/contracts/ledger.py` — 파일에 있는 것만 검사한다(단계 기록 표 · drift 결과 표 · drift 칸). 셋 다 없으면 위반이다.

## 목적

러너는 역할 보고마다 무엇이 끝났고 무엇을 썼는지 남겨야 재개할 때 이어 갈 곳을 정할 수 있다. L5 는 명세 · ADR · CIR 이 코드와 어긋났는지 같은 판정 어휘로 남겨야 L1 이 무엇을 고칠지 고를 수 있다. 이 계약이 없으면 단계 기록의 열과 값이 세션마다 달라지고, 같은 어긋남을 사람마다 다른 말로 기록해 후속 행동이 갈린다.

## 형식

ledger 는 세 꼴이다.

| 꼴 | 위치 | 쓰는 쪽 |
| --- | --- | --- |
| 단계 기록 표 | `<work_dir>/ledger.md` | L3 러너 |
| drift 결과 표 | `<work_dir>/drift-<YYYY-MM-DD>.md`(점검 보고서) | L5 `record-drift` |
| drift 칸 | 명세 · ADR · CIR 의 frontmatter | L5 만 |

단계 기록(`ledger.md`):

```markdown
# ledger — W-0004 로그인 실패 안내 문구

- item: W-0004
- workspace: /work/sample/_worktrees/w-0004
- branch: task/w-0004-login-copy
- change: C-0002 (closes)
- verified_sha: 3f2a91c

| time | stage | status | summary | writes | next |
| --- | --- | --- | --- | --- | --- |
| 2026-12-09 10:20 | analyze | needs_decision | D-1 · D-2 질문 | W-0004 · body · local:items/W-0004.md | 결정 게이트 |
| 2026-12-09 14:30 | verify | done | verify n/a — 화면 변경 없이 문구 상수만 바뀌었다 | - | security 게이트 |
```

drift 결과 표:

```markdown
| doc | decision | verdict | rationale | trace | action | recorded |
| --- | --- | --- | --- | --- | --- | --- |
| ADR-0005 | 결정 2 | ledger-behind | src/export/csv.py:40 | W-0021 결정 표 D-2 | 대체 초안을 쓴다 | chosen |
```

drift 칸:

```yaml
code_sync: ledger-behind
code_checked: 2026-12-09
code_ref: 9c1d2e3f4a5
code_note: "결정 2 ledger-behind W-0021 D-2 · 결정 3 pending W-0022"
```

## 필드

### 단계 기록 표

러너는 역할 보고를 받을 때마다, 그리고 러너가 직접 하는 단계(작업 공간 준비 · 검사 게이트 · 머지 전 정렬)를 끝낼 때마다 한 줄을 더한다. 머리 목록(`- item:` 등)은 선택이고, 러너는 줄을 더할 때 `change` · `verified_sha` 를 최신 값으로 맞춘다.

| 열 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `time` | 필수 | `YYYY-MM-DD HH:MM` 또는 `MM-DD HH:MM` | `time.zone` 기준 시각 |
| `stage` | 필수 | `state/v1` 단계 값 | 표시 문자열 머리 `단계` 는 열 키 `step` 으로 읽히므로, 시각 열이 있는 표에서는 `step` 을 `stage` 로 받는다 |
| `status` | 필수 | `start` · `done` · `needs_decision` · `blocked` · `failed` | `stage-report/v1` 의 STATUS 값에 `start`(기록 시작 줄)를 더했다 |
| `summary` | 필수 | 한 줄 | 특수 요약 두 가지는 아래 꼴을 지킨다 |
| `writes` | 필수 | `<대상> · <body\|record\|change> · <위치>` 를 `; ` 로 이음, 또는 `none` · `-` | 역할 보고의 `WRITES` 를 옮긴다 |
| `next` | 필수 | 한 줄 | 다음 행동 |

- 칸을 비우지 않는다. 값이 없으면 `-` 를 쓴다. 칸 안의 세로 막대는 `\|` 로 쓰고, 줄바꿈은 공백으로 바꾼다.
- 특수 요약:
  - `verify n/a — <이유>`: verify 를 하지 않기로 한 줄. `stage` 는 `verify` 다.
  - `checks skipped — <이유>`: 검사 게이트를 건너뛴 줄. `stage` 는 `checks` 다.

### drift 결과 표

| 열 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `doc` | 필수 | `SPEC-NNNN` · `ADR-NNNN` · `CIR-NNNN` | 점검한 문서 |
| `verdict` | 필수 | 판정 6종 | 아래 판정 표 |
| `rationale` | 필수 | `<path>:<line>` 목록 또는 `none` | 판정의 코드 근거 |
| `trace` | 필수 | 결정 흔적 또는 `none` · `unverified` | 작업 항목 결정 표 · 전달물 · 회의 기록처럼 결정이 바뀐 흔적. `ledger-behind` 는 흔적이 있어야 하고, `code-drift` 는 `none` 또는 `unverified`(흔적 미확인) 다 |
| `action` | 필수 | 한 줄 | 제안 행동. 수정은 제안만 한다 |
| `decision` | 선택 | 문서 안 결정 번호 | ADR · CIR 의 어느 결정인지 |
| `step` | 선택 | `S<n>` | 명세의 어느 단계인지 |
| `diff` | 선택 | 한 줄 | 명세와 코드(또는 작업 항목 AC)가 어떻게 다른지 |
| `recorded` | 선택 | `auto` · `chosen` · `held` | 바로 기록함 · 사람이 골라 기록함 · 고르지 않아 보류(다음 점검으로 이월) |

### drift 칸 (frontmatter)

L5 만 쓴다. 문서 본문은 고치지 않는다.

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `code_sync` | 점검했으면 필수 | 판정 6종 | 문서에 결정이 여럿이면 가장 나쁜 판정 하나. 비어 있으면 미점검이고, 그때는 다른 drift 칸도 쓰지 않는다 |
| `code_checked` | `code_sync` 가 있으면 필수 | `YYYY-MM-DD` | 점검한 날 |
| `code_ref` | `code_sync` 가 있으면 필수 | 커밋 SHA(16진수 7~40자) | 판정에 쓴 기준 커밋 |
| `code_note` | `synced` 가 아니면 필수 | 한 줄 | 반영되지 않은 결정마다 `결정 <n> <판정> <근거 ID>` 를 ` · ` 로 잇는다. `synced` 라도 좁혀 구현했으면 좁힌 범위를 쓴다. `#` 로 시작하면 따옴표로 감싼다 |
| `code_anchors` | 선택 | 식별자 목록 또는 `[none]` | 코드에서 찾을 이름. 결정 · 정책 · 결과 절이 채택한 이름만 넣는다. 찾을 이름이 없는 업무 규칙 문서는 `[none]` 이다 |
| `code_live` | 선택 | `true` · `false` | 일부만 대체된 문서가 승계한 규칙을 아직 판정 대상으로 둘 때 `true` |

## drift 판정 6종

| 판정 | 뜻(ADR · CIR) | 명세에서의 뜻 | 기록 | 후속 제안 |
| --- | --- | --- | --- | --- |
| `synced` | 코드가 결정대로다. 같은 방향으로 범위만 좁게 구현한 것도 `synced` 다 | 착수한 단계가 명세대로다 | 바로 | 없음. 제안 상태 문서면 수락 후보 |
| `pending` | 아직 구현하지 않았거나 일부만 구현했다 | 착수 전 단계나 열린 전달물만 있는 단계가 남았다 | 바로 | `code_note` 에 남은 단계와 작업 항목. 연결된 항목이 없으면 항목 후보 |
| `ledger-behind` | 결정 흔적을 거쳐 코드가 달라졌다. 지금 규칙은 코드다 | 같다 | 사람 선택 | 문서를 고친다(ADR · CIR 은 대체 초안, 명세는 L1 의 돌아오는 절차) |
| `code-drift` | 흔적 없이 코드가 달라졌다. 지금 규칙은 문서다 | 같다 | 사람 선택 | 코드를 고친다. 새 요청으로 감독에 넘기고 L5 는 작업 항목을 만들지 않는다 |
| `retire` | 기능이 사라졌거나 문서 전체가 범위 밖이다 | 같다 | 사람 선택 | 대체 또는 폐기. 폐기 전에 판정할 사람을 먼저 보인다 |
| `unverifiable` | 코드로 확인할 수 없는 운영 절차 · 업무 규칙만 남았다 | 같다 | 바로 | 판정할 사람에게 확인 요청 |

### 순위

`code-drift` > `ledger-behind` > `retire` > `pending` > `unverifiable` > `synced` (왼쪽이 더 나쁘다).

한 문서에 결정이 여럿이면 `code_sync` 에는 가장 나쁜 판정 하나를 쓰고, `code_note` 에는 `synced` 가 아닌 결정을 모두 쓴다. 후속 행동은 결정마다 고른다.

### 즉시 기록 대 사람 선택

1. L5 는 결과 표를 먼저 사람에게 보인다.
2. `synced` · `pending` · `unverifiable` 은 바로 drift 칸에 기록한다(`recorded: auto`).
3. `ledger-behind` · `code-drift` · `retire` 는 사람이 고른 것만 기록한다(`recorded: chosen`). 고르지 않은 것은 보류로 남기고 다음 점검으로 이월한다(`recorded: held`).
4. L5 는 나쁜 판정 후보(`ledger-behind` · `code-drift` · `retire`)를 보이기 전에 근거 중 한 곳 이상을 직접 열어 확인한다.

## 규칙

1. 단계 기록은 러너만 쓴다. 역할은 `WRITES` 로 보고하고, 러너가 ledger 로 옮긴다.
2. 단계 기록은 덧붙이기만 한다. 지난 줄을 고치거나 지우지 않는다.
3. drift 판정은 L5 만 한다. 다른 층이 어긋남을 보면 `[needs-spec-update]` 표지로 사람에게 알린다.
4. L5 는 명세 · ADR · CIR 본문을 고치지 않는다. drift 칸만 쓰고, 그 밖 frontmatter 줄과 본문 바이트를 그대로 둔다. 판정이 틀렸으면 다시 기록한다.
5. `ledger-behind` 와 `code-drift` 는 결정 흔적으로 가른다. 흔적을 찾지 못한 것과 흔적이 없는 것은 다르다. 찾지 못했으면 `trace` 에 `unverified` 를 쓰고 사람에게 묻는다. 추측으로 가르지 않는다.
6. 명세 점검의 코드 기준: 머지된 전달물은 기준 브랜치, 열린 전달물은 그 전달물의 head 다. 열린 전달물은 그것이 맡은 단계만 본다. 운영 반영 여부는 판정하지 않는다.
7. drift 결과를 트래커 · 채팅에 올리지 않는다. 결과는 작업 폴더의 점검 보고서와 drift 칸에만 둔다.
8. 열린 판정을 대장에 표시할 때 `ledger-behind`(문서가 뒤처짐 — 대체 전까지 그 문장을 근거로 인용하지 않는다)와 `code-drift`(코드가 벗어남 — 문서를 근거로 인용해도 된다)를 섞지 않는다.
9. ledger 에 개인정보를 쓰지 않는다.
10. 소비자는 검증에 실패한 ledger 를 재개 근거로 쓰지 않고, 실제 상태(트래커 · 작업 공간)를 확인한다.

## 버전

- v1 에서 선택 열 · 선택 drift 칸을 더하는 것은 호환된다. 필수 열, 판정 6종의 뜻과 순위를 바꾸면 v2 다.

## 예시

- 정상: `examples/valid/`
  - `stage-ledger.md` — standard 경로 한 항목의 단계 기록, `checks skipped` · `verify n/a` 줄 포함
  - `stage-ledger-display-headers.md` — 활성 style pack 표시 문자열로 쓴 열 머리
  - `drift-result-table.md` — 바로 기록 · 사람 선택 · 보류가 섞인 drift 결과 표
  - `drift-fields.md` — ADR frontmatter 의 drift 칸
- 위반: `examples/invalid/`
  - `bad-verdict.md` — 판정 값이 6종 밖이다
  - `ledger-behind-without-trace.md` — `ledger-behind` 인데 결정 흔적이 없다
  - `auto-recorded-code-drift.md` — `code-drift` 를 사람 선택 없이 바로 기록했다
  - `bad-stage-row.md` — 단계 · 상태 값이 계약 밖이고 `writes` 칸이 비었다
  - `verify-na-without-reason.md` — `verify n/a` 에 이유가 없고 단계가 다르다
  - `drift-fields-missing-ref.md` — `code_sync` 가 있는데 기준 커밋과 근거 한 줄이 없다
