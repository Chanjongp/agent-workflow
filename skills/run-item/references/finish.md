# 끝내기 · 완료 보고 · 러너 인계

## 완료 보고 보내기

완료 보고는 러너 턴의 마지막 행동이다. 꼴은 [dispatch/v1 완료 보고](../../../contracts/dispatch/v1/README.md#3-완료-보고)가 정한다.

이 작업 전용 러너이고 런타임이 세션 집계를 지원하면 `aw usage <key> --capture L3`로 지금까지의 누적치를 기록한다. 측정 실패는 완료 보고를 막지 않는다.

1. 본문을 파일 `<work_dir>/dispatch/<n>.md` 에 쓴다: 첫 줄 상태어, 다음 `KEY=value` 줄, 그 뒤 마지막 역할 보고 블록(`STATUS:` 줄부터) 전문.
2. 검사한다: `aw validate dispatch <파일>`. 모르는 키는 거부된다.
3. `aw msg done <TASK> <파일>`로 보낸다. 기동 기록이 여러 개면 `--from <기동한 워커 ID>`를 준다. 응답을 잃으면 같은 워커와 파일로 다시 확인한다. `done-unknown`이면 기존 편지함을 확인하고 새 워커를 띄우지 않는다.
4. 보낸 뒤 다른 명령을 부르지 않고 턴을 끝낸다.

| 끝난 일 | 첫 줄 | 뒤 줄 |
| --- | --- | --- |
| analyze 러너(계획까지) | `DONE` | `LEDGER=` + analyze 보고 블록 |
| 계획 수정 후속 | `DONE plan` | analyze 보고 블록 |
| 실행 러너(verify 또는 생략 확정까지) | `DONE` | `HEAD=` · `CHANGE=` · `VERIFIED=` · 선택 `FOLLOWUPS=` · `CHANGE_REVIEW=` · `LEDGER=` + 마지막 역할 보고 블록 |
| 후속 comments · security-fix | `DONE comments` · `DONE fix` | `HEAD=` + 마지막 역할 보고 블록 |
| 정렬 | `DONE rebase` | `HEAD=` · `RANGE_DIFF=` · `CONFLICTS=` |
| 머지 · 닫힘 | `DONE merged` · `DONE closed` | `WORKTREE_CLEAN=` · 선택 `DETACHED=` |
| 설계 먼저 판정 | `DESIGN` | `REASON=<DESIGN 줄 근거 칸 전문>` |
| 사람이 풀어야 함 | `BLOCKED <environment\|align-conflict\|route-switch> — <설명>` | `LEDGER=` |
| 되돌릴 수 없음 · 사람이 중단 | `FAILED <이유>` | `LEDGER=` |
| 러너 인계 | `HANDOFF <러너 인계 파일>` | `CONTEXT_PCT=` |

- `aw report apply` 의 `DISPATCH=` 값이 있으면 첫 줄로 그 값을 쓴다. 처음 analyze 의 `done` 은 `DONE`, 계획 수정 뒤 `done` 은 `DONE plan` 으로 나온다(ledger 에 앞선 analyze done 줄이 있는지로 가른다). 머지 전 정렬이 끝나면 `DONE rebase` 다.
- direct 경로의 끝은 실행 러너와 같다. 분석 문서는 상태 `work_dir` 의 분석 문서이고, 감독은 상태로 그 위치를 안다.
- `BLOCKED` 로 끝내기 전에 러너 인계 파일을 쓴다(아래 러너 인계 절, 측정과 관계없이). 감독이 사람 해결 뒤 `RESUME_FROM` 과 `FOLLOWUP` 으로 러너를 다시 띄우기 때문이다.
- `BLOCKED` · `FAILED` 는 되돌리지 않는다. 먼저 ledger 를 쓰고 보낸다.
- `CHANGE_REVIEW=<기록> major=<m>` 은 마지막 ship의 `aw report apply` 출력에서 그대로 옮긴다. 원본은 `ARTIFACTS` 의 `change_review` · `change_review_major` 를 옮긴 것이다(stage-ship references/change-review.md). 전달물 리뷰를 하지 않았으면 ship 의 `change-review` 검사 줄을 `CHANGE_REVIEW=n/a — <이유>` 로 옮긴다.

## 실행 러너의 끝

verify 가 `done` 이거나 verify 생략이 확정되면:

1. 실행 환경을 내린다(아래 절). 묻지 않는다. 작업 공간 폴더와 브랜치는 남긴다.
2. `verified_sha` 를 확인한다. verify `done` 이면 `aw report apply` 가 이미 썼다. 생략이면 비운 채로 둔다.
3. `aw state set <key> stage=security status=waiting` 을 쓴다(`aw report apply` 가 이미 썼으면 건너뛴다).
4. ledger 를 확인한다(`aw ledger show <key>`). 마지막 줄이 이 끝을 적지 않았으면 `aw ledger add` 로 더한다.
5. 완료 보고 `DONE` 을 보낸다. 상태는 닫지 않는다. 상태는 `merged` · `closed` 후속에서 닫는다.

## 실행 환경 내리기

환경이 떠 있는지는 `commands.env_status` 로 본다. 떠 있지 않으면 할 일이 없다.

| 때 | 부르는 명령 | 없을 때 |
| --- | --- | --- |
| 실행 러너의 끝(verify 뒤) | `commands.env_stop`(데이터를 남기는 정지) | 내리지 않고 완료 보고 앞 ledger 줄에 환경이 떠 있다고 남긴다. 리뷰 반영 · 보안 수정에서 다시 쓴다 |
| `merged` · `closed` 처리 | `commands.env_stop` 이 있으면 그것, 없으면 `commands.env_down`(환경 반납) | 둘 다 없으면 ledger 에 남긴다 |

- `commands.env_down` 은 러너만 부른다. 역할(analyze · implement · ship · verify)에게는 쓰기 가드가 막는다. 공용 데이터 교체는 사람이 한다.

## 러너 인계

러너는 역할 보고를 처리한 직후, 질문이나 완료 보고를 보내기 전에 자기 컨텍스트를 잰다([handoff/v1 인계 시점](../../../contracts/handoff/v1/README.md#인계-시점)).

런타임 어댑터에 인계 훅이 있으면(어느 세션을 러너로 알아보는지는 어댑터 README 에 있다) 훅이 도구 호출 몇 번마다 재고, 기준을 넘으면 `[aw-handoff]` 지시를 문맥에 넣는다. 그 지시를 받으면 1번 측정 결과가 `HANDOFF=yes` 인 것과 같이 3번부터 한다. 지금 역할 보고 처리를 끝낸 뒤에 한다. 훅이 있어도 아래 1번 측정은 그대로 한다(훅은 빠뜨린 측정을 메우는 장치다).

1. `aw context-usage --target self` 를 부른다(runtime/v1 `context_usage`). 측정에 실패하면(`HANDOFF=unknown`) 계속 일하고 보고에 남긴다.
2. `HANDOFF=no` 면 계속한다.
3. `HANDOFF=yes` 면 인계 파일을 쓰기 전에 `aw handoff path <key> --scope runner` 를 부른다. `CHAIN_GUARD=yes`(인계로 뜬 지 `limits.handoff_chain_guard_minutes` 가 지나지 않음)면 측정을 의심한다. 인계하지 않고, 사용률 · 창 크기 출처(`WINDOW_SOURCE`) · 뜬 지 몇 분인지(`SESSION_AGE_MIN`)를 보고에 남기고 계속한다. 근거: 막 뜬 세션이 곧바로 다시 인계하면 세션이 끝없이 뜬다.
4. 열린 질문이 있으면 답을 받을 때까지 인계하지 않는다.
5. 일을 남긴 채 멈춘 역할 인스턴스가 있으면 그 역할에 먼저 `resume_role` 로 인계 파일을 쓰고 `HANDOFF` 로 끝내라고 시킨다. 새 러너는 옛 러너의 역할에 메시지를 보낼 수 없기 때문이다.
6. 세션 단위 가드를 확인한다: 인계 파일을 쓸 수 있다, 상태 `owner` 가 이 실행이다, 이 세션이 이미 인계한 적이 없다.
7. 3번에서 받은 `HANDOFF_PATH`(`<state_dir>/handoffs/<key>/runner-w<m>.md`)에 쓴다. 새 인계 파일을 쓴 뒤 다시 부르면 그 파일을 이 세션이 뜬 시각으로 읽으므로 다시 부르지 않는다.
8. 인계 파일을 쓴다([handoff/v1 역할 · 러너 절](../../../contracts/handoff/v1/README.md#역할--러너-절)). `remaining` 에 꼭 적는다:
   - 지금 단계와 회차, 떠 있는 역할 인스턴스 이름과 그 역할의 인계 파일 경로.
   - 전달물 ID 와 HEAD, verify run 번호.
   - 머지 전 정렬 중이면 다시 시작할 단계 번호와 `pre_rebase_sha`.
   - 끝나지 않은 후속 메시지의 종류와 값.
   - 되돌림 회차는 상태에 있으므로 옮기지 않는다. 개인정보를 쓰지 않는다.
9. `aw handoff check <파일>` 로 검사한다.
10. `aw state append <key> handoffs <경로>` 를 쓴다.
11. 완료 보고 `HANDOFF <경로>` 와 `CONTEXT_PCT=<값>` 을 보낸다. 감독이 같은 단계 러너를 `RESUME_FROM` 으로 새로 띄우고, 새 러너는 역할 인계 파일로 이어받기 역할을 띄운다.

## 감독 없이 돌릴 때의 끝

사람이 러너를 직접 돌렸으면 완료 보고 대신 사람에게 끝 보고를 한 번 보인다.

- 작업 항목 위치, 전달물 위치, 검증 기록 위치(또는 verify 생략과 이유).
- 체크된 AC 목록.
- 남은 일: 보안 확인, 머지, 작업 항목 연결 확인, 머지 뒤 작업 공간 정리. 후속 후보가 있으면 그 수와 기록 위치.
