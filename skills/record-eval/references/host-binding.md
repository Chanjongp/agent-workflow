# 호스트 바인딩

정기 실행을 어느 호스트(봇 · 스케줄러 등)가 맡을지 정하는 선언과 그 절차다. 인터페이스의 원본은 [adapters/host/README.md](../../../adapters/host/README.md) 와 ADR 0034 다.

## 원칙

1. 기능 본체(명령 · 스킬 · 스냅숏 · 후보 · 보고서)는 L5 에 있다. 호스트는 부르기만 한다. 그래서 호스트를 바꿔도 이력이 남는다.
2. 바인딩 선언이 원본이다. 호스트 쪽 설정은 선언에서 만든 결과다. 어느 설정이 어느 바인딩에서 나왔는지는 `state_dir/eval/host-state.json` 이 기억한다.
3. 호스트 쪽 ID 가 주 키다. 이름 표지(`aw-eval:<project>:<state_dir 해시>:<binding id>`)는 짝 잃은 설정을 찾을 때만 쓴다. 해시가 다른 표지(다른 사용자 · 체크아웃)는 건드리지 않는다.
4. 정기 실행은 바인딩마다 표지를 따로 두고 새 판정 게이트가 있을 때만 돈다(`aw eval gates --count-new --binding <id>`).
5. 사람이 호스트 화면에서 설정을 바꾸면 `plan` 이 `UPDATE`(호스트 쪽에서 바뀜)로 알리고, `apply` 가 선언대로 되돌린다.

## 선언

```toml
[[eval.bindings]]
id = "gates-weekly"              # 바인딩 ID. 호스트를 바꿔도 그대로 둔다
mode = "gates"                   # gates | verifiers
host = "<호스트 어댑터>:<대상>"    # 대상 꼴은 어댑터 README 를 본다
schedule = "weekly"              # hourly | daily | weekdays | weekly
time = "18:00"
day = 5                          # weekly 일 때 요일(0=일요일)
timezone = "Asia/Seoul"
run_mode = "inline"              # inline | headless
runtime = ""                     # headless 일 때만. 비우면 runtime.layers.record → targets 첫 값
deliver = "chat"                 # 어댑터가 받는 값만
extra_prompt = ""                # 이 바인딩 전용 추가 지시 파일(확장 지점)
enabled = true
```

## 바꾸기 · 늘리기

| 하고 싶은 일 | 바꾸는 것 |
| --- | --- |
| 대상(봇) A 에서 B 로 옮기기 | `host` 의 대상을 B 로 바꾸고 `apply --yes`. B 에 만들고 확인한 뒤 A 의 설정을 지운다(`REPLACE`) |
| 다른 종류의 호스트로 옮기기 | `host` 의 어댑터 이름을 바꾼다. 새 어댑터가 `CREATE`, 옛 어댑터가 `REMOVE` 를 낸다 |
| 호스트 둘에 나눠 맡기기 | 바인딩을 두 개 둔다. 예: 하나는 `gates` 주 1회, 다른 하나는 `verifiers` 월 1회 |
| 특정 호스트만의 후처리 | 그 바인딩의 `extra_prompt` 에 지시를 적는다 |
| 새 호스트 종류 | `adapters/host/<이름>/adapter.py` 를 더한다. core 는 바꾸지 않는다 |

## 절차

1. `aw eval bind plan` 의 줄을 사람에게 보인다.
2. 승인을 받는다. `REPLACE` · `REMOVE` · `ORPHAN` 은 호스트 쪽 설정과 그 실행 이력을 지운다고 알린다.
3. `aw eval bind apply --yes` 를 돌린다. `MANUAL=` 줄은 사람이 할 일이다. `FAILED=` 줄이 있으면 그 줄을 그대로 보이고 멈춘다.
4. `aw eval bind plan` 을 다시 돌려 `DRIFT=0` 을 확인한다. 중간 실패로 설정이 둘이 되면 `ORPHAN` 으로 보인다.
