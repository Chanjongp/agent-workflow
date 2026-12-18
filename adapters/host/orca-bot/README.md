# 호스트 어댑터 orca-bot

eval 바인딩을 Orca 봇 자동화로 맞춘다. 인터페이스는 [../README.md](../README.md) 다.

## 대상

`host = "orca-bot:<봇 이름>[@<연결 서버>]"`. 봇 이름은 `orca bot list` 의 이름이나 ID 다. 연결 서버를 쓰면 모든 명령에 `--environment <연결 서버>` 를 붙인다.

## 동작

| 연산 | Orca 명령 |
| --- | --- |
| `CREATE` | `orca automations create --bot <봇> --name aw-eval:<project>:<state_dir 해시>:<id> --trigger <schedule> [--time] [--day] [--timezone] --prompt <프롬프트> --precheck '<aw> --profile <p> eval gates --count-new --binding <id>' --results-to chat\|none --enabled\|--disabled` → `automations show` 로 확인 |
| `UPDATE` | `orca automations edit <id> …`(같은 플래그). ID 와 실행 이력이 남는다 |
| `REPLACE` | 새 봇에 `create` → `show` 로 확인 → 옛 자동화 `remove`. `edit` 에는 봇을 바꾸는 플래그가 없다. 옛 자동화 지우기가 실패해도 새 항목은 저장하고, 옛 자동화는 다음 `plan` 의 `ORPHAN` 으로 보인다 |
| `REMOVE` · `ORPHAN` | `automations list` 에 있으면 `orca automations remove <id>`, 이미 없으면 지운 것으로 본다. 그 자동화의 실행 이력도 지워진다 |

- `deliver`: `chat`(봇 대화로 결과) · `item`(프롬프트 끝에 봇 item 에 보고서 경로를 남기라는 지시를 붙임) · `none`(결과를 보내지 않음).
- precheck 는 새 판정 게이트가 없으면 1 로 끝나 실행을 건너뛴다.
- `applied` 는 `show` 결과의 봇 ID · RRULE · 시간대 · 프롬프트 해시 · precheck · 켜짐 · 결과 위치 · 이름이다. 다음 `plan` 은 이 값과 `automations list` 의 지금 값을 비교한다. cron 문자열과 RRULE 을 직접 비교하지 않는다.

## 확인할 것

- 봇 대화 밖 터미널에서 `orca automations create --bot` 이 되는지는 Orca 판마다 다를 수 있다. 첫 적용 전에 `aw eval bind plan` 을 보고, 실패하면 `FAILED=` 줄의 Orca 오류를 그대로 본다.
- `automations list` 는 연결한 다른 서버의 자동화를 보이지 않는다. 연결 서버의 바인딩은 대상에 `@<연결 서버>` 를 적는다.
- `edit` 로는 이미 정한 시간대를 지울 수 없다. 바인딩에서 `timezone` 을 지워도 자동화의 시간대는 남는다. 지우려면 바인딩 ID 를 바꿔 새로 만든다.
