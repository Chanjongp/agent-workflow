---
name: record-cir
description: 기록 층(L5) 변경 의도 기록. 구현이 끝난 변경을 CIR(Change Intent Record)로 남길지 세 조건(코드만 보면 드러나지 않는 의도 · 뒤의 독자가 다시 시도할 만한 버린 대안 · 잘못 고르면 생기는 실제 문제)으로 판정하고, 의도 · 행동(GIVEN/WHEN/THEN) · 제약 · 결정 초안을 제안해 사람이 확인한 것만 aw record cir 로 등록한다. 사용자가 겪는 규칙(화면 흐름 · 업무 절차 · 계산 규칙)도 CIR 의 행동 절로 남기고, 수락 · 대체 · 현재 유효 의도 표 갱신도 맡는다. 머지 뒤 감독이 CIR 후보를 알렸을 때, 사람이 이 변경을 왜 이렇게 했는지 남기자고 할 때, drift 판정이 대체 초안을 요구할 때 쓴다. 저장 구조 · 모듈 경계 결정은 record-adr, 싸게 되돌릴 것은 작업 항목이다.
---

# record-cir — 변경 의도 기록 (L5)

변경 의도 기록(CIR)은 한 변경이 **왜 그렇게** 만들어졌는지 남긴 불변 기록이다. git 은 무엇이 언제 바뀌었는지, ADR 은 구조를 왜 골랐는지 남긴다. CIR 은 그 사이, 에이전트에게 준 목표 · 제약 · 버린 대안을 남긴다. 그 정보는 대화에만 있다가 세션이 끝나면 사라지기 때문이다. CIR 은 대화 자체가 아니라 대화를 줄여 남긴 것이다.

불변 · 번호 · 대체 규약은 결정 기록과 같다([../record-adr/references/records.md](../record-adr/references/records.md)). 번호 · 상태 · 대체 · 표 갱신은 `aw record cir` 가 하고, 판정 · 근거 · 초안은 이 스킬이 한다.

## 언제 쓰나

| 호출 | 하는 일 |
| --- | --- |
| 새 기록 | 판정 → 근거 → 초안 → 확인 → 등록 |
| 머지 뒤 후보 | 감독이 알린 작업 항목 · 전달물로 새 기록 절차를 한다. 머지된 최종 상태(후속 리뷰 반영 포함)를 근거로 쓴다 |
| 수락 | 제안 기록을 수락으로 바꾸고 현재 유효 의도 표에 올린다 |
| 대체 | 기능을 다시 만들면 새 기록으로 대체한다 |
| 목록 | 상태별 목록, 현재 유효 의도 표 |

쓰지 않는 때:

- 되돌릴 때 저장 구조 · 데이터 이관 · 모듈 경계를 되돌린다 → `record-adr`. CIR 의 제약 절에서 ADR 번호를 인용한다. 경계: [../record-adr/references/records.md](../record-adr/references/records.md#adr-과-cir-의-경계).
- 사소한 변경, 의도가 코드에 드러나는 변경, 탐색 중인 변경 → 기록하지 않는다. CIR 이 많다고 더 명확해지지 않는다.
- 문구 · 버튼 배치처럼 싸게 되돌릴 것 → 작업 항목.

## 입력

- 변경 하나(작업 항목 ID · 전달물 ID)와 그 근거(작업 항목 결정 표 `D-n` · 전달물의 리뷰 기록 `R-n` · 분석 문서 · 계획 · 검증 기록 · 회의 기록), 또는 `CIR-NNNN`.
- profile 키: `paths.cir_dir`(기록 · 색인 `_index.md`) · `paths.work_dir` · `tracker.kind` · `time.zone`.
- 기록 모델과 effort 를 적용할 새 세션은 [계층별 세션 열기](../../docs/cli.md#계층별-세션-열기)의 `--layer record` 로 시작한다.

## 절차 — 새 기록

1. 판정 게이트를 돌린다. 세 질문에 모두 예여야 한다.
   1. 코드만 보면 드러나지 않는 의도나 제약이 있는가. 사용자가 겪는 규칙을 바꾸면 예다.
   2. 뒤의 독자(사람 · 다음 세션의 에이전트)가 다시 시도할 만한 합리적인 대안을 실제로 버렸는가.
   3. 잘못 고르면 실제 문제가 생기는가(사용자 규칙이 깨짐 · 재작업 · 이해관계자 재합의).
2. 하나라도 아니면 파일을 만들지 않고 한 줄만 낸다: `CIR 아님 — <이유> → <갈 곳 제안>`.
3. 방향을 정한 역할(`decided_by`)을 확인한다. 사람 이름이 아니라 역할(예: 운영 담당 · 리뷰어)로 쓴다. 비우지 않는다. 근거: 의도를 뒤집을 때 누구와 다시 이야기해야 하는지가 결정적이다. 모르면 묻는다.
4. 근거를 모은다([공통 규칙](../record-adr/references/records.md#근거-모으기)). 작업 항목의 결정 표(`D-n` 답)와 리뷰 기록(게이트로 판정한 `R-n`)이 결정 절의 1차 근거다. 대화 원문 · 프롬프트 · 실행 로그는 옮기지 않는다.
5. `aw record cir list` 와 색인의 현재 유효 의도 표로 같은 의도나 뒤집을 의도가 있는지 본다. 뒤집으면 대체 절차로 간다.
6. 초안을 쓴다. 틀은 [templates/knowledge/cir.md](../../templates/knowledge/cir.md), 절마다 쓰는 법은 [공통 규칙](../record-adr/references/records.md#초안-쓰기) 이다.
   - 의도: 구현이 아니라 목표. 작업 항목 · 전달물 · 명세 번호를 건다.
   - 행동: `GIVEN … WHEN … THEN …` 시나리오. 영향 없음(건드리지 않아야 하는 것)도 쓴다. 작업 항목 AC · 검증 시나리오(SC)에서 가져오고 지어내지 않는다.
   - 제약: `MUST` · `SHOULD` · `MAY`. 구조 결정은 ADR 번호로 인용한다.
   - 결정: 채택 · 버림과 이유. 가장 정확히 써야 하는 절이다.
7. 초안 전문을 사람에게 보이고 확인받는다. 확인 없이 파일을 만들지 않는다. 근거: 사람이 확인하지 않은 에이전트 초안은 의도 기록이 아니라 일어난 일의 요약이다.
8. 확인받은 초안으로 등록한다. 초안 파일에는 절(의도 · 행동 · 제약 · 결정)만 둔다. 판정 세 근거와 `decided_by` 는 플래그로 넘기고 파일에 쓰지 않는다. 첫 `##` 앞의 글은 본문에 그대로 남기 때문이다.

   ```sh
   aw record cir new --title "<의도 한 줄>" \
     --why-intent "<드러나지 않는 의도 · 제약>" --why-alternatives "<버린 대안>" --why-costly "<잘못 고른 비용>" \
     --decided-by "<역할>" [--domain <도메인>] --slug <의도 내용 slug> --draft <초안 파일>
   ```

9. 출력 `CIR` · `PATH` · `INDEX` 를 확인한다. 명세에서 나온 변경이면 `design-intake` 에 알려 명세 `cir` 칸에 번호를 넣게 한다. 초안 파일은 `<work_dir>/cir-draft.md` 에 두고, 등록 뒤 첫 줄에 `MOVED: CIR-NNNN` 을 쓴다.

## 절차 — 수락 · 대체

1. 수락: `aw record cir accept <CIR>`. 상태 절 · `status` · 색인과 현재 유효 의도 표가 바뀐다.
2. 대체: 판정 질문은 결정 기록과 같다(이전 의도를 그대로 따르면 틀리는가). 새 기록을 먼저 만들고 `aw record cir supersede <옛> <새> --reason "<옛 의도의 무엇을 뒤집는다 — 무엇이 바뀌었나>"` 를 돌린다. 이 명령이 양쪽 기록(새 기록은 의도 절 첫 줄), 색인 두 행, 현재 유효 의도 표를 한 번에 고친다.
3. 대체할 때 방향을 정한 역할과 다시 합의해야 하는지 결과 줄에 함께 쓴다.
4. 현재 유효 의도 표는 `accepted` 인 CIR 만 담는 스냅샷이다. 상태가 바뀔 때마다 다시 쓴다. 근거: 이 표가 "지금 유효한 사용자 규칙 · 제약이 무엇인가"를 묻는 곳이다. 다음 세션의 에이전트도 이 표로 이미 버린 대안과 아직 유효한 제약을 확인한다.

폐기는 `record-drift` 의 `retire` 후속에서만 한다([공통 규칙](../record-adr/references/records.md#폐기)). 확인받으면 `aw record cir deprecate <CIR> --reason "<폐기 이유>"` 를 돌린다. 이 명령이 상태 절 · `status` · 색인 행을 고치고 현재 유효 의도 표에서 그 행을 뺀다. 판정자가 더는 판정할 수 없을 때는 [정체 출구](../record-drift/references/stale-exit.md#판정자-이탈)를 따른다.

## 출력

- 기록: `<cir_dir>/[<domain>/]CIR-NNNN-<slug>.md`, 색인 `<cir_dir>/_index.md`(현재 유효 의도 표 · 전체 표).
- 결과 줄: 경로(상태) · 정한 역할 · 근거 목록 · 반영한 곳 · 확인 필요 줄. 비워 둔 칸이 있으면 한 줄로 알린다.
- 게이트에서 걸렀으면 파일 없이 한 줄.

## 하지 않는 것

- 확인 없이 기록을 만들지 않는다. 방향을 대신 정하지 않는다.
- 머지 전에 CIR 을 등록하지 않는다. 리뷰 반영 뒤 의도가 바뀔 수 있다. 구현 전에는 쓰지 않는다. 구현 전의 설계는 명세(`spec/v1`)와 ADR 의 몫이다.
- `decided_by` 를 비우거나 사람 이름으로 쓰지 않는다.
- 등록한 본문을 사후에 고치지 않는다. 오타 · 죽은 링크 수선까지만 한다.
- 대안 · 시나리오를 지어내지 않는다. 근거가 없으면 미확인으로 쓰고 묻는다.
- 대화 원문 · 프롬프트 · 실행 로그를 옮기지 않는다. 행동 절을 테스트 대신으로 쓰지 않는다.
- 트래커 · 채팅에 CIR 사본을 만들지 않는다. 게시 규칙은 [공통 규칙](../record-adr/references/records.md#게시).
- drift 칸(`code_*`)을 쓰지 않는다. `record-drift` 만 쓴다.

## 참조

- 명령 `aw` 와 찾는 법: [docs/cli.md](../../docs/cli.md#aw-찾기)
- [../record-adr/references/records.md](../record-adr/references/records.md) — ADR · CIR 공통 규칙
- `record-drift` — CIR 행동 절과 코드 대조, 정체 출구
- 틀: [templates/knowledge/cir.md](../../templates/knowledge/cir.md) · [templates/knowledge/cir-index.md](../../templates/knowledge/cir-index.md)
- 계약: [ledger/v1](../../contracts/ledger/v1/README.md)(drift 칸)
- 출처: Bryan Liles, "Change Intent Records" (https://blog.bryanl.dev/posts/change-intent-records/)
