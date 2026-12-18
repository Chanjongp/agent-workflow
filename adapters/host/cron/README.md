# 호스트 어댑터 cron

eval 바인딩을 crontab 줄로 바꿔 사람에게 준다. crontab 은 자동으로 고치지 않는다. 인터페이스는 [../README.md](../README.md) 다.

## 대상

`host = "cron"`. 대상은 없다. `deliver` 는 `none` 이나 `chat` 만 받는다. cron 은 결과를 보낼 곳이 없어 둘 다 보고서 파일만 남긴다.

## 동작

| 연산 | 결과 |
| --- | --- |
| `CREATE` | `MANUAL=crontab 에 넣는다: <줄>` |
| `UPDATE` | 옛 줄을 빼고 새 줄을 넣으라는 `MANUAL=` 두 줄 |
| `REMOVE` | `MANUAL=crontab 에서 뺀다: <줄>`. 꺼진 바인딩(`enabled = false`)도 줄을 뺀다 |

줄의 꼴: `<분> <시> * * <요일> <precheck> && <명령>`.

- `gates` 모드의 명령은 `<aw> --profile <p> eval gates --report` 다. LLM 이 필요 없다.
- `verifiers` 모드는 사람 화면이 없으므로 `run_mode` 와 상관없이 headless 로 돈다. 명령은 `<aw> --profile <p> runtime headless_run --runtime <런타임> --layer L5 --workspace <저장소> --prompt @<state_dir>/eval/prompts/<id>.md` 다. 프롬프트 파일은 `apply` 때 쓴다.
- 경로는 셸 인용한다. precheck 는 `--count-new --binding <id>` 라서 바인딩마다 따로 센다.
- verifiers 의 프롬프트 파일은 실행 모드를 inline 으로 쓴다. headless 세션 안에서 또 headless 를 띄우지 않는다. `models.record` · `efforts.record` 에 그 런타임의 값이 있으면 `--model` · `--effort` 로 넘긴다.
- `timezone` 을 적으면 시간대를 알리는 `MANUAL=` 줄을 하나 더 낸다. cron 이 다른 시간대면 시각을 직접 바꾼다.
