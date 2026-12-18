# 호스트 어댑터 (eval 바인딩)

호스트 어댑터는 profile 의 `eval.bindings` 선언을 호스트 쪽 설정(봇 자동화, crontab 줄 등)으로 맞춘다. 결정은 [ADR 0034](../../docs/adr/0034-gate-eval-and-host-bindings.md) 다.

호스트 어댑터는 계약 없는 어댑터 종류다. 계약은 계층 사이에서 주고받는 형식인데, 호스트 바인딩은 계층 사이의 형식이 아니다. 설계 원본 어댑터와 같은 방식이다. 인터페이스는 이 문서가 정하고, `tests/test_hostbind.py` 의 공통 테스트가 지킨다.

## 고르는 법

바인딩의 `host = "<어댑터 이름>:<대상>"` 에서 어댑터 이름으로 `adapters/host/<이름>/adapter.py` 를 불러온다. 대상의 꼴은 어댑터마다 다르다.

| 어댑터 | 대상 | 하는 일 |
| --- | --- | --- |
| [orca-bot](orca-bot/README.md) | `<봇 이름>[@<연결 서버>]` | 봇 자동화를 만들고 · 바꾸고 · 지운다 |
| [cron](cron/README.md) | 없음 | crontab 에 넣거나 뺄 줄을 사람에게 준다 |

## 인터페이스

모듈은 다음을 제공한다.

| 이름 | 꼴 | 뜻 |
| --- | --- | --- |
| `DELIVER` | `set[str]` | 이 어댑터가 받는 `deliver` 값 |
| `plan(ctx, bindings, state)` | `list[dict]` | 바꿀 것. 아무것도 바꾸지 않는다 |
| `apply(ctx, action)` | `dict` | `plan` 이 낸 연산 하나를 적용한다 |

`plan` 의 입력:

- `bindings`: 이 어댑터를 고른 바인딩 목록. 기본값이 채워져 있다.
- `state`: `host-state.json` 중 이 어댑터의 항목(바인딩 ID → 항목).
- `ctx`: core 가 만든 문맥. `marker(id)`(`aw-eval:<project>:<state_dir 해시>:<id>`, `marker("")` 는 이 사용자의 표지 접두어) · `prompt(binding)` · `precheck(binding)` · `command(binding)` · `write_prompt(binding)` · `spec_hash(binding, *parts)` · `run(argv)`(명령 실행기, 테스트에서 가짜로 바꾼다) · `project` · `profile_path` · `project_root`(둘 다 메인 체크아웃 기준) · `aw` · `warnings`.

`plan` 이 내는 연산 하나는 `{"op", "binding", "target", "detail", …}` 이다. `target` 은 사람에게 보일 대상 이름이다. `op` 는 다음 중 하나다.

| op | 뜻 |
| --- | --- |
| `CREATE` | 호스트 쪽 설정을 만든다 |
| `UPDATE` | 같은 대상 안에서 바꾼다. 바인딩이 바뀌었거나 호스트 쪽에서 사람이 바꿨을 때 |
| `REPLACE` | 대상이 바뀌었다. 새 대상에 만들고 확인한 뒤 옛 설정을 지운다 |
| `REMOVE` | 바인딩이 없어졌다. 호스트 쪽 설정을 지운다 |
| `ORPHAN` | 이름 표지는 있는데 `host-state.json` 에 없는 설정. 지운다 |
| `KEEP` | 바꿀 것이 없다 |

`apply` 는 `{"ok": bool, "entry": dict | None, "manual": [str], "error": str}` 를 돌려준다.

- `entry` 는 `host-state.json` 에 저장할 항목이다. 호스트 쪽 ID 와, 적용 직후 호스트가 저장한 값(`applied`)을 담는다. `None` 이면 항목을 지운다.
- `manual` 은 어댑터가 할 수 없어 사람이 할 일이다. core 가 `MANUAL=` 줄로 보인다.

core 는 만들기 · 바꾸기를 먼저, 지우기를 나중에 적용한다. 그래서 호스트 종류를 옮길 때 새 설정이 먼저 생긴다. 같은 바인딩의 만들기가 실패하면 그 바인딩의 지우기는 하지 않는다.

## 새 어댑터를 더할 때

1. `adapters/host/<이름>/adapter.py` 와 `README.md` 를 만든다. 도구 전용 명령 · 플래그는 이 폴더 안에만 쓴다.
2. 호스트 쪽 ID 를 주 키로 쓴다. 이름은 사람이 바꿀 수 있으므로 짝 잃은 설정을 찾을 때만 쓴다. 짝 잃은 설정은 `marker("")` 접두어가 같은 것만 본다.
3. 지울 설정이 이미 없으면 성공으로 본다. 대상 교체에서 옛 설정 지우기가 실패해도 새 항목은 `entry` 로 돌려준다.
4. 적용 직후 호스트가 저장한 값을 `applied` 로 남기고, 다음 `plan` 에서 지금 값과 비교한다.
5. `tests/test_hostbind.py` 의 공통 테스트를 통과시키고, 가짜 실행기로 만들기 · 바꾸기 · 대상 교체 · 지우기 · 사람이 바꾼 설정 찾기를 테스트한다.
