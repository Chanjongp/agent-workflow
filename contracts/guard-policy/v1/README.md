# guard-policy/v1 — 역할이 할 수 있는 쓰기 행위

- 상태: v1 · 생산자: 이 저장소(`default.toml`), 프로젝트(`profile` 의 `guard.*`) · 소비자: 트래커 쓰기 래퍼, 런타임 가드(`runtime/v1` 의 `install_guard`)
- 검증기: `scripts/awf/contracts/guard_policy.py` (`schema.json` + 행위 어휘 · 표 사이 규칙)

## 목적

단계 역할은 한 단계만 해야 한다. implement 가 커밋 · push 를 하거나 ship 이 코드를 고치면 검사 게이트와 리뷰를 건너뛴 변경이 전달물에 들어간다. 역할이 트래커 본문을 통째로 덮어쓰면 사람이 쓴 줄이 사라진다. 이 계약은 역할마다 허용하는 행위를 한 표로 정하고, 쓰기 래퍼와 런타임 가드가 같은 표를 읽게 한다.

## 형식

- TOML 파일 하나. 기본 정책은 [`default.toml`](default.toml) 이다.
- 프로젝트는 두 가지로 바꾼다.
  1. `profile` 의 `guard.deny_commands`: 금지 명령을 더한다. 정책의 `common.deny_commands` 에 합쳐진다.
  2. `profile` 의 `guard.policy`: 프로젝트 정책 파일 경로. 비어 있으면 `default.toml` 을 쓴다. 프로젝트 정책도 이 계약을 통과해야 한다.
- 어느 쪽으로도 공통 금지(`common.deny`)는 풀 수 없다.

```toml
version = 1

[common]
deny = ["tracker.write_direct", "vcs.branch", "state.write"]
deny_commands = []

[roles.implement]
allow = ["vcs.read", "vcs.add", "vcs.restore", "vcs.rm_mv_apply", "checks.run", "fs.write"]
write_roots = ["workspace", "work_dir", "tmp"]

[tracker.write]
create_item = ["analyze"]

[tracker.limits]
create_item = "once"

[body]
allowed_changes = ["marker-block", "ac-check", "decision-fill", "decision-row-add"]

[exit_codes]
ok = 0
usage = 2
conflict = 3
out_of_scope = 4
attach_partial = 5
```

## 필드

| 키 | 필수 | 값 | 규칙 |
| --- | --- | --- | --- |
| `version` | 필수 | `1` | |
| `common.deny` | 필수 | 행위 목록 | `tracker.write_direct` · `vcs.branch` · `state.write` 를 모두 포함해야 한다 |
| `common.deny_commands` | 필수 | 명령 목록 | 모든 역할에 금지하는 명령(앞부분 일치). 아래 금지 명령 |
| `roles.<역할>.allow` | 필수 | 행위 목록 | 역할은 `analyze` · `implement` · `ship` · `verify` 네 개 모두 있어야 한다. `common.deny` 의 행위는 넣을 수 없다. 목록에 없는 행위는 금지다 |
| `roles.<역할>.write_roots` | 필수 | `workspace` · `work_dir` · `tmp` · `capture_dir` 중 | `fs.write` 를 쓸 수 있는 곳. 값이 있으면 `allow` 에 `fs.write` 가 있어야 한다 |
| `tracker.write.<연산>` | 필수 | 주체 목록 | 연산은 `tracker/v1` 쓰기 연산. 주체는 역할 네 개와 `runner` · `supervisor` · `planner`(L2 분해). 역할을 넣으면 그 역할의 `allow` 에 `tracker.write` 가 있어야 한다 |
| `tracker.limits.<연산>` | 선택 | `once` · `own` · `body-rules` · `auto-merge-only` | 아래 트래커 쓰기 허용표. `tracker.write` 에 있는 연산에만 쓴다 |
| `body.allowed_changes` | 필수 | 변경 종류 목록 | 아래 본문 수정 규칙. 기본보다 좁힐 수 있다 |
| `exit_codes.*` | 필수 | 정해진 값 | 아래 종료 코드. 값을 바꿀 수 없다 |

### 행위 어휘

| 행위 | 뜻 |
| --- | --- |
| `tracker.write` | `tracker/v1` 쓰기 연산을 쓰기 래퍼로 부른다. 어느 연산을 쓸 수 있는지는 `tracker.write` 표가 정한다 |
| `tracker.write_direct` | 쓰기 래퍼를 거치지 않고 트래커에 쓴다(트래커 도구를 직접 부른다) |
| `vcs.read` | 상태 · 이력 · 차이를 본다. 원격에서 받아 오되 작업 트리는 바꾸지 않는다. 브랜치 · 원격 · 설정 · 태그는 목록만 본다 |
| `vcs.add` | 경로를 하나씩 적어 커밋 대상에 더한다. 작업 트리 전체를 한꺼번에 더하는 꼴은 금지다(다른 세션의 변경이 섞인다) |
| `vcs.restore` | 파일을 마지막 커밋 상태로 되돌린다. 변경을 잠시 치운다(치운 변경을 꺼내 합치는 것은 제외). 변경은 남기고 커밋만 되돌린다 |
| `vcs.rm_mv_apply` | 추적 파일을 지우거나 옮긴다. patch 를 작업 트리에 적용한다 |
| `vcs.commit` | 커밋한다 |
| `vcs.push` | 상태의 항목 브랜치(`state/v1` 의 `branch`)를 기본 원격(`vcs.remote`)으로 보낸다. 강제 · 삭제 · 여러 참조 한꺼번에 보내기는 금지다 |
| `vcs.push_force_lease` | 원격이 마지막으로 본 값과 같을 때만 덮어쓰는 강제 push. 항목 브랜치로만. `vcs.push` 와 함께만 허용한다 |
| `vcs.rebase` | 대화형이 아닌 rebase |
| `vcs.branch` | 브랜치 만들기 · 바꾸기 · 지우기 · 이름 바꾸기, 병합, 당겨오기, 작업 트리를 버리는 되돌리기, 치운 변경 꺼내기, 작업 공간 추가 · 삭제 |
| `checks.run` | profile `[[checks]].run` 명령을 실행한다 |
| `fs.write` | 파일을 쓰고 지우고 옮긴다. `write_roots` 안에서만. 옮기기 · 링크는 원본 경로도 검사한다 |
| `state.write` | `state/v1` 파일을 쓴다 |

### 쓰기 루트 (`write_roots`)

| 값 | 위치 |
| --- | --- |
| `workspace` | 상태의 `workspace`(작업 공간) |
| `work_dir` | 상태의 `work_dir`(작업 항목 산출물 · 인계 파일) |
| `tmp` | 시스템 임시 경로 |
| `capture_dir` | 작업 공간 안의 캡처 폴더(버전 관리에서 빼 둔 곳). 런타임 어댑터가 실제 경로를 정한다 |

메인 체크아웃은 어느 역할의 쓰기 루트도 아니다.

## 역할 × 행위 허용표 (기본 정책)

○ 허용, ✗ 금지.

| 행위 | analyze | implement | ship | verify |
| --- | --- | --- | --- | --- |
| `tracker.write` | ○ | ✗ | ○ | ○ |
| `tracker.write_direct` | ✗ | ✗ | ✗ | ✗ |
| `vcs.read` | ○ | ○ | ○ | ○ |
| `vcs.add` | ✗ | ○ | ○ | ✗ |
| `vcs.restore` | ✗ | ○ | ○ | ✗ |
| `vcs.rm_mv_apply` | ✗ | ○ | ✗ | ✗ |
| `vcs.commit` | ✗ | ✗ | ○ | ✗ |
| `vcs.push` | ✗ | ✗ | ○ | ✗ |
| `vcs.push_force_lease` | ✗ | ✗ | ○ | ✗ |
| `vcs.rebase` | ✗ | ✗ | ○ | ✗ |
| `vcs.branch` | ✗ | ✗ | ✗ | ✗ |
| `checks.run` | ✗ | ○ | ✗ | ✗ |
| `fs.write` | ○ | ○ | ○ | ○ |
| `state.write` | ✗ | ✗ | ✗ | ✗ |
| 쓰기 루트 | `work_dir` · `tmp` | `workspace` · `work_dir` · `tmp` | `work_dir` · `tmp` | `capture_dir` · `work_dir` · `tmp` |

- 작업 트리를 바꾸는 VCS 행위(`vcs.add` · `vcs.restore` · `vcs.rm_mv_apply` · `vcs.commit` · `vcs.rebase` · `vcs.push*`)는 상태의 `workspace` 안에서만 허용한다.
- 브랜치 전환은 러너만 한다. 러너와 감독은 이 표의 대상이 아니다(책임 경계는 [overview](../../../docs/overview.md) 2절).

### 금지 명령

- 가드는 `common.deny_commands` 와 profile `guard.deny_commands` 를 합친 목록을 모든 역할에 금지한다. 명령 경계로 나눈 각 명령의 앞부분이 목록 항목과 같으면 거부한다.
- profile 에 `commands.env_down` 이 있으면 가드는 그 명령도 금지 목록에 더한다. 환경 반납은 머지 · 닫힘 뒤 러너가 한다(역할 넷이 아니라 이 표의 대상이 아니다). 공용 데이터 교체는 사람이 한다.

## 트래커 쓰기 허용표 (기본 정책)

`tracker/v1` 의 읽기 연산(`get_item` · `pull_body` · `change_status` · `changed_files` · `list_records`)은 모두에게 열려 있다. 쓰기 연산은 아래 표에 있는 주체만 쓴다.

| 연산 | 대상 | 주체 | 제한 |
| --- | --- | --- | --- |
| `create_item` | 새 작업 항목 | analyze · planner | `once`: analyze 는 상태의 `item_id` 가 비어 있을 때 1건이고, 하위 항목으로 나누지 않는다. planner(L2)는 명세 단계마다 1건을 만든다 |
| `push_body` | 작업 항목 · 전달물 본문 | analyze · ship · verify | `body-rules`: 아래 본문 수정 규칙 |
| `check_ac` | 작업 항목의 AC 체크 | verify | |
| `set_decision` | 결정 필요 표의 빈 결정 칸 채우기 | analyze | 비어 있던 칸만. 적힌 칸은 바꾸지 않는다 |
| `comment` | 새 기록(댓글) | analyze · ship · verify | 쓴 기록 ID 를 러너가 상태 `record_ids` 에 남긴다 |
| `edit_comment` | 기록 고치기 | analyze · ship · verify | `own`: 상태 `record_ids` 에 있는 기록만. 다른 사람의 기록은 고치지 않는다 |
| `create_change` | 새 전달물 | ship | `once`: 상태 키당 1건(상태의 `change_ref` 가 비어 있고 쓰기 기록에 이 키의 전달물이 없을 때). 작업 항목이 없는 direct 경로도 상태 키(`new-<slug>`)로 센다([ADR 0009](../../../docs/adr/0009-change-without-work-item.md)). 항목 브랜치 → 기준 브랜치(`vcs.base_branch`) |
| `link` | 전달물 ↔ 작업 항목 연결 | ship | |
| `set_status` | 작업 항목 상태 | supervisor | approval 판정 뒤 진행 중 표시 |
| `merge` | 전달물 머지 | supervisor | `auto-merge-only`: `auto_merge.enabled` 이고 자동 머지 조건을 모두 만족할 때만. 사람의 머지는 가드 밖이다 |

표 밖의 쓰기는 하지 않는다. 라벨 · 보드 변경(만들 때 붙이는 라벨은 제외), 닫기 · 다시 열기, 다른 작업 항목 · 전달물 쓰기가 여기에 든다. 이런 쓰기가 필요하면 역할이 `needs_decision` 으로 돌려준다.

## 본문 수정 규칙

쓰기 래퍼는 `push_body` 를 아래 순서로 한다.

1. 받기: 본문과 갱신 시각을 받는다. 받은 원본 사본을 `work_dir` 에 둔다.
2. 바꿀 줄만 바꾼다.
3. 비교: 받은 원본과 비교해 `body.allowed_changes` 의 변경만 있는지 본다. 그 밖 변경이 있으면 거부한다(종료 코드 4).
4. 갱신 시각 비교: 원격의 갱신 시각이 받은 값과 다르면 거부한다(종료 코드 3). 역할은 1번부터 다시 한다.
5. 밀기. 첨부가 있으면 원격 본문을 다시 받아 다음 비교의 원본으로 삼는다.

| 변경 종류 | 허용하는 변경 |
| --- | --- |
| `marker-block` | 표식 블록 안의 모든 변경. 새 표식 블록 더하기(앞뒤 빈 줄 2줄 이하) |
| `ac-check` | 블록 밖의 `- [ ] AC-nn` 을 `- [x] AC-nn` 으로 바꾸기 |
| `decision-fill` | 결정 필요 표 끝에 `decision` 열 더하기, 비어 있던 `decision` 칸 채우기 |
| `decision-row-add` | 결정 필요 표에 새 `D-n` 행 더하기 |

결정 필요 표에서 행 지우기, 적힌 칸 바꾸기, `D-n` 이 아닌 행 바꾸기는 어느 종류에도 들지 않는다.

### 표식 블록

- 여는 표식 `<!-- aw:begin:<name> -->`, 닫는 표식 `<!-- aw:end:<name> -->`. `<name>` 은 `[a-z0-9_-]+` 다.
- 각 표식은 한 줄을 혼자 쓴다. 블록은 겹치지 않고, 여는 표식마다 닫는 표식이 있다.
- 계획 기록은 첫 줄이 `<!-- aw:plan -->` 인 기록 하나다.
- 블록 이름(`decisions` 등)은 `work-item/v1` · `plan/v1` 이 정한다.
- 사람이 만든 작업 항목에는 블록이 없다. 역할은 결정 표가 필요하면 새 블록으로 더한다.

## 종료 코드

| 코드 | 키 | 뜻 |
| --- | --- | --- |
| 0 | `ok` | 허용 · 완료 |
| 2 | `usage` | 사용 오류(인자 · 상태 누락) |
| 3 | `conflict` | 받은 뒤 원격이 바뀌었다 |
| 4 | `out_of_scope` | 허용 범위 밖의 변경 · 연산 |
| 5 | `attach_partial` | 첨부 일부 실패. 본문은 바뀌었다 |

## 규칙

1. 쓰기 래퍼와 런타임 가드는 같은 정책(기본 정책 또는 `guard.policy`)을 읽고, `guard.deny_commands` 를 합친다.
2. 런타임 가드는 역할이 도는 동안만 동작한다. 허용할 때는 아무것도 내지 않고, 거부할 때만 사유 한 줄을 낸다. 사유를 전달하는 꼴은 런타임 어댑터가 정한다.
3. 가드는 상태 파일이 없으면 `fs.write` 와 작업 트리를 바꾸는 VCS 행위를 거부한다. 쓰기 루트와 항목 브랜치를 알 수 없기 때문이다.
4. 쓰기 래퍼는 `change_ref` 가 비어 있으면 전달물 쓰기(`create_change` 제외)를 거부한다. 다만 쓰기 기록(`tracker/v1` journal)에 이 키가 만든 전달물(`create_change` 줄)이 있으면 그 전달물 쓰기는 허용한다. ship 이 방금 만들어 러너가 아직 상태에 옮기지 않은 전달물이기 때문이다.
5. 역할 이름을 알 수 없는 세션(러너 · 감독 · 사람)에는 역할 허용표를 적용하지 않는다. 트래커 쓰기 허용표의 `runner` · `supervisor` 주체는 쓰기 래퍼가 적용한다.
6. 검증에 실패한 정책 파일은 쓰지 않는다. 소비자는 시작하지 않고 위반 내용을 보인다. 기본 정책으로 몰래 돌아가지 않는다.

## 버전

- v1 에서 행위 어휘 · 쓰기 루트 · 제한 값 · 변경 종류를 더하는 것은 호환된다(새 값은 기본 정책에서 금지로 시작한다). 공통 금지 · 종료 코드 · 행위의 뜻을 바꾸면 v2 다.

## 예시

- 기본 정책: [`default.toml`](default.toml) — 검증기를 통과한다.
- 정상: `examples/valid/`
  - `patch-delivery.toml` — 전달물이 patch 인 프로젝트. ship 이 push · rebase 를 하지 않고, 금지 명령을 하나 더한다
  - `narrow-body.toml` — 본문 수정을 표식 블록 · AC 체크로 좁히고 verify 의 트래커 쓰기를 AC 체크 하나로 줄였다
- 위반: `examples/invalid/`
  - `unknown-action.toml` — 행위 어휘 밖의 `vcs.merge`
  - `role-allows-common-deny.toml` — verify 가 공통 금지 `state.write` 를 허용한다
  - `tracker-op-without-wrapper.toml` — implement 에 트래커 기록 쓰기를 열었는데 `tracker.write` 가 없다
  - `exit-code-changed.toml` — 계약이 정한 종료 코드를 바꿨다
  - `missing-role.toml` — 역할 verify 의 허용표가 없다
  - `unknown-actor.toml` — 트래커 쓰기 주체에 정해진 주체(역할 넷 · `runner` · `supervisor` · `planner`) 밖의 이름이 있다
