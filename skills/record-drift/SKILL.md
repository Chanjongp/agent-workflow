---
name: record-drift
description: 기록 층(L5) drift 판정. 명세(spec/v1) · 결정 기록(ADR) · 변경 의도 기록(CIR)이 코드와 어긋났는지 기준 커밋의 읽기 전용 사본으로 대조하고, ledger/v1 판정 6종(synced · pending · ledger-behind · code-drift · retire · unverifiable)으로 결과 표를 먼저 보인다. synced · pending · unverifiable 은 바로, ledger-behind · code-drift · retire 는 사람이 고른 것만 문서의 drift 칸에 기록하고, 후속을 design-intake · 감독 · record-adr · record-cir 로 넘긴다. 명세 하나 · 주기 점검 · 병합 전 전달물 점검 · 원장 주간 · 월간 점검, 열린 판정 목록, 오래 머문 기록 정리(정체 출구)에 쓴다.
---

# record-drift — 명세 · 원장과 코드 대조 (L5)

명세와 원장(ADR · CIR)은 결정 시점을 얼린 글이라 코드가 바뀌어도 따라오지 않는다. 이 스킬은 그 틈을 찾아 문서마다 판정 하나를 내리고 다음 행동을 제안한다. drift 판정은 이 스킬만 한다. 판정 어휘 · 순위 · 기록 꼴의 원본은 [ledger/v1](../../contracts/ledger/v1/README.md) 이다.

## 언제 쓰나

| 대상 | 모드 | 고르는 문서 | drift 칸 기록 | 상태 파일 |
| --- | --- | --- | --- | --- |
| 명세 | 하나 | 그 명세. 병합된 전달물과 열린 전달물 모두 | 예 | 아니오 |
| 명세 | 주기 | 지난 점검 뒤 기준 브랜치 커밋이 건드린 명세 | 예 | 예 |
| 명세 | 전달물 하나 | 병합 전 전달물이 맡은 명세. 차이는 그 전달물에 반영할 후보로만 보인다 | 아니오 | 아니오 |
| 원장 | 주간 | 지난 점검 뒤 커밋이 건드린 기록 | 예 | 예 |
| 원장 | 월간 | 주간 대상 + 전체 기계 대조 + 점검 순서, 끝에 정체 출구 | 예 | 예 |
| 원장 | 단건 | 기록 하나. 열린 판정이 있어도 전체를 다시 판정한다 | 예 | 아니오 |
| 둘 다 | 열린 판정 목록 | 판정하지 않고 열린 판정만 보인다 | 아니오 | 아니오 |

대상 고르기의 세부는 [references/selection.md](references/selection.md) 다.

## 원칙

1. 문서 본문을 고치지 않는다. 판정은 frontmatter 의 drift 칸에만 쓴다. 본문을 고칠지는 사람이 정하고, 고치는 일은 `design-intake`(명세) · `record-adr` · `record-cir`(대체) 가 한다.
2. 결정 상태(`status`)와 코드 반영(`code_sync`)은 다른 축이다. drift 칸은 고칠 수 있는 스냅샷이고, 본문 불변 규칙은 그대로다.
3. 코드 기준: 병합된 전달물은 기준 브랜치, 열린 전달물은 그 전달물의 head 다. 열린 전달물은 그것이 맡은 단계만 본다. 운영 반영 여부는 판정하지 않는다.
4. 명세는 무엇을 만들어야 하는가의 원본이고 작업 항목은 파생본이다. 그래서 코드 ↔ 명세 차이와 함께 작업 항목 AC ↔ 명세 수용 기준 차이도 본다.
5. 진행 상태는 명세에 없다. 작업 항목 닫힘 · 병합은 트래커에서 매번 읽는다.
6. 기계 대조는 후보만 고른다. 판정은 결정문과 코드를 읽고 내린다. 식별자가 코드에 없다는 사실만으로 판정하지 않는다. 대안 · 철회안의 이름일 수 있다.
7. 트래커 · 채팅은 읽기만 한다. 결과를 트래커 · 채팅에 올리지 않는다.

## 입력

- 모드와 대상(`SPEC-NNNN` · `ADR-NNNN` · `CIR-NNNN` · 전달물 ID).
- profile 키: `vcs.remote` · `vcs.base_branch` · `paths.work_dir` · `paths.state_dir` · `paths.specs_dir` · `paths.adr_dir` · `paths.cir_dir` · `tracker.kind` · `time.zone`.
- 기록 모델과 effort 를 적용할 새 세션은 [계층별 세션 열기](../../docs/cli.md#계층별-세션-열기)의 `--layer record` 로 시작한다.

## 절차

1. 모드와 대상을 고른다([references/selection.md](references/selection.md)). 열린 판정 목록 모드면 `aw drift list --open` 으로 목록만 보이고 끝낸다.
2. 점검 폴더를 정한다: `aw profile show --slug drift-<YYYY-MM-DD>` 의 작업 폴더. 지식 저장소 안에 만들지 않는다. 근거: 지식 저장소를 읽는 도구가 보고서를 문서로 중복해 읽는다.
3. 이전 실행이 남긴 코드 사본이 있으면 먼저 지운다.
4. 기준을 정한다. `vcs.remote` 에서 `vcs.base_branch` 를 받아 그 SHA 를 기준으로 쓴다. 받기가 실패하면 로컬 기준 브랜치로 진행하고, 결과에 받기 실패와 기준 SHA 를 적는다.
5. 대상이 0건이면 판정을 건너뛴다. 주기 모드는 상태 파일만 저장한다. 원장 월간이면 정체 출구로 간다.
6. 명세면 대조 표(항목 · 상태 · 단계 · 전달물 · 전달물 상태 · base · head SHA)를 만든다([references/selection.md](references/selection.md#명세의-대조-표)).
7. 읽기 전용 코드 사본을 만든다. 병합분 하나, 열린 전달물마다 하나다. 메인 체크아웃 작업 트리는 낡았을 수 있어 읽지 않는다. 사본을 못 만들면 판정을 건너뛰고 대조 표 · 기계 대조만 보고하며, 상태 파일을 저장하지 않는다.
8. 대조 역할 하나를 새 컨텍스트로 띄운다(runtime/v1 `headless_run`). `aw profile show --json` 에서 이 런타임의 `models.record` · `efforts.record` 값을 읽어 있으면 `model` · `effort` 로 넘긴다. 결과는 점검 폴더의 파일로 받는다. 지시 꼴은 [references/verdicts.md](references/verdicts.md#대조-역할).
9. 대조 역할의 결과를 그대로 믿지 않는다. 나쁜 판정 후보(`ledger-behind` · `code-drift` · `retire`)는 근거를 한 곳 이상 직접 열어 확인한 뒤 보인다.
10. 결과 표를 먼저 사람에게 보이고 `<점검 폴더>/drift-<YYYY-MM-DD>.md` 에 쓴다(ledger/v1 drift 결과 표). `aw validate ledger <파일>` 로 검사한다.
11. 문서마다 `aw drift verdict <결정별 판정…>` 로 문서 판정 하나와 `RECORD=auto|choose` 를 얻는다.
12. `RECORD=auto`(`synced` · `pending` · `unverifiable`, 닫힘 확인 결과)는 바로 기록한다(`recorded: auto`).
13. `RECORD=choose`(`ledger-behind` · `code-drift` · `retire`)는 사람이 고른 것만 기록한다(`recorded: chosen`). 고르지 않은 것은 보류(`recorded: held`)로 남기고 다음 점검으로 이월한다.
14. drift 칸을 쓴다: `aw drift record <문서> --verdict <판정> --ref <기준 SHA> [--note "<결정 n 판정 근거 ID · …>"] [--anchors a,b|none] [--live true|false]`. 이 명령이 `code_sync` · `code_checked`(오늘) · `code_ref` · `code_note`(필요하면 `code_anchors` · `code_live`)만 고치고, drift 칸 밖의 frontmatter 줄과 본문 바이트가 그대로인지 확인한 뒤 ledger/v1 drift 칸 검사를 통과해야 쓴다. 대체 · 폐기된 문서는 거부한다(판정을 얼린다). 전달물 모드는 쓰지 않는다.
15. 고른 판정의 후속을 넘긴다(아래 표).
16. 열린 판정을 색인에 표시한다([references/verdicts.md](references/verdicts.md#색인-표시)).
17. 주기 모드만 상태 파일을 저장한다.
18. 만든 코드 사본과 임시 참조를 모두 지운다.
19. 결과 요약을 낸다([references/verdicts.md](references/verdicts.md#결과-요약)). 건너뛴 단계와 미확인으로 남긴 문서는 무엇을 못 찾았는지 한 줄씩 적는다. 날짜는 시스템 현재 날짜다.

## 후속

후속은 사람이 고른 판정만 한다. 수정은 제안만 하고, 이 스킬은 명세 · 원장 본문 · 작업 항목 · 전달물에 쓰지 않는다.

| 판정 | 명세 | ADR · CIR |
| --- | --- | --- |
| `ledger-behind` | 명세를 고친다. `design-intake` 의 명세 갱신 절(고칠 문장을 먼저 보이고 확인받는다). 끝나면 다시 점검해 `synced` 로 닫는다 | 대체 초안을 쓰고 보여 확인받은 뒤 `record-adr` · `record-cir` 로 등록한다. CIR 이면 판정자와 다시 합의해야 하는지 함께 쓴다. 쓰지 않으면 열린 판정으로 남는다 |
| `code-drift` | 코드를 고친다. 새 요청으로 감독에 안내하고 작업 항목을 만들지 않는다 | 같다. 코드를 고치는 작업은 그 원장을 목표 동작으로 인용해도 된다 |
| `retire` | 대체 또는 철회(`withdrawn`)를 `design-intake` 에 제안한다 | 판정자를 먼저 보이고 확인받으면 폐기한다([records.md](../record-adr/references/records.md#폐기)) |
| `pending` | `code_note` 에 남은 단계와 항목을 쓴다. 연결된 항목이 없으면 항목 후보로 알린다 | 같다 |
| `synced` | 없음 | 제안 상태 기록이면 수락 후보로 알린다 |
| `unverifiable` | 판정할 사람에게 확인을 요청한다 | 같다 |

- 명세의 차이가 결정 기록과도 걸리면 그 ID 를 원장 점검 후보로 넘긴다. 원장 점검은 그 후보를 다음 대상에 넣는다.
- 원장 점검은 명세를 대조하지 않는다. 명세 대조는 명세 모드가 한다(같은 판정 어휘 · 같은 쓰기 규칙).

## 출력

- 점검 보고서 `<점검 폴더>/drift-<YYYY-MM-DD>.md`(ledger/v1 drift 결과 표 + 근거 목록).
- 문서 frontmatter 의 drift 칸(전달물 · 목록 모드 제외).
- 색인의 열린 판정 표시, 주기 모드의 상태 파일.
- 결과 요약(사람에게).

## 하지 않는 것

- 명세 · 원장 본문을 확인 없이 고치지 않는다. 원장 본문은 고치지 않는다. 판정이 틀렸으면 다시 기록한다.
- 대체 · 폐기 · 작업 항목 · 코드 수정을 확인 없이 만들지 않는다.
- 트래커 · 전달물에 쓰지 않는다. 댓글도 달지 않는다.
- 작업 폴더에 남은 승인 전 명세 초안은 점검하지 않는다.
- 흔적을 추측으로 가르지 않는다. 찾지 못했으면 `trace: unverified` 로 묻는다.

## 참조

- 명령 `aw` 와 찾는 법: [docs/cli.md](../../docs/cli.md#aw-찾기)
- [references/selection.md](references/selection.md) — 모드별 대상 고르기, 대조 표, 상태 파일
- [references/verdicts.md](references/verdicts.md) — 판정 가르기, 대조 역할 지시, 색인 표시, 결과 요약
- [references/stale-exit.md](references/stale-exit.md) — 정체 출구(오래된 제안 · 예약 번호 · 부분 대체 · 판정자 이탈)
- 계약: [ledger/v1](../../contracts/ledger/v1/README.md) · [spec/v1](../../contracts/spec/v1/README.md) · [tracker/v1](../../contracts/tracker/v1/README.md)
