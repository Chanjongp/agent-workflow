# 커밋 · 전달물 · 연결 · 보안 분류 · CI

순서는 늘 같다: 커밋 → 보내기(push 또는 patch) → 전달물 생성 → 연결 확인 → 전달물 리뷰([change-review.md](change-review.md)) → CI 확인. 저장소 진입 문서에 전달물 지침(제목 꼴 · 템플릿 · 언어)이 있으면 그 지침을 먼저 따른다.

## 커밋

1. 바뀐 파일을 성격으로 나눈다.
   - 여러 곳이 쓰는 공용 구성 요소의 변경은 그 변경만 따로 커밋한다.
   - 파일 단위로 성격(기능 · 결함 수정 · 테스트 · 문서)이 다른 변경을 나눈다. 한 파일에 여러 성격이 섞였으면 한 커밋에 넣고 메시지에 밝힌다.
   - 파생 경로(profile `merge.derived_paths`)와 `hooks.post_change` 가 만든 파생 문서는 코드 커밋과 섞지 않고 별도 커밋 하나로 둔다. 근거: 머지 전 정렬의 충돌이 그 커밋에만 모이고 코드 커밋 비교가 쉬워진다.
   - 저장 구조 변경(마이그레이션)과 생성 파일(`[[checks]].produces`)은 맨 뒤 별도 커밋이다. 파생 경로 커밋은 그 바로 앞에 둔다.
2. 스테이징은 경로를 하나씩 적는다. 작업 트리 전체를 한꺼번에 더하지 않는다. 다른 세션의 변경이 섞인다.
3. 커밋 메시지 제목은 바뀐 것을 정확히 요약한 한 줄이다. 결함 수정이면 무엇을 고쳤는지, 기능이면 무엇을 더했는지 쓴다. 언어 · 접두어는 저장소 지침을 따른다.
4. 커밋마다 파일 목록(`git show --stat`)을 보고 의도한 파일만 들어갔는지 확인한다.

## 전달물 꼴 (`delivery.kind`)

| 값 | 보내기 | 전달물 |
| --- | --- | --- |
| `pr` | 항목 브랜치를 upstream 을 지정해 `vcs.remote` 로 push | 리뷰 요청 전달물. 기준 브랜치는 `vcs.base_branch` |
| `push` | 항목 브랜치를 push | 추적용 전달물 기록 |
| `patch` | push 하지 않는다. 기준 브랜치 이후 커밋을 patch 파일로 `<work_dir>/patch/` 에 만든다 | 본문에 patch 경로를 적은 전달물 기록 |

- 강제 push 는 머지 전 정렬 뒤에만, lease 확인 꼴(`--force-with-lease`)로만 한다.
- 쌓인 전달물을 만들지 않는다. 기준 브랜치는 고정이다.
- 어느 꼴이든 전달물은 `aw tracker change-create` 로 하나만 만든다(키당 한 건). 이미 있으면(종료 4 `change-exists`) 새로 만들지 않고 그 전달물을 쓴다.

## 전달물 본문

`<work_dir>/change-body.md` 에 아래 절을 쓴다. 저장소에 전달물 템플릿이 있으면 그 템플릿 절에 맞춰 채운다.

1. 요약: 무엇을 왜 바꿨는지. 끝에 화면 초안 다른 점 표가 있으면 `### 화면 초안과 다른 점` 아래 그대로 옮긴다(`<work_dir>/screen-draft-diff.md`). 표가 없거나 `없음` 이면 넣지 않는다. 되돌림 뒤 표가 바뀌면 본문 표도 맞춘다.
2. 범위: 작업 항목 완료 범위와 연결 방식. 외부 참조 링크는 작업 항목 본문에 있을 때만 쓴다.
3. 테스트: 표식 블록 `test` 로 감싼다. implement 의 테스트 · 검사 결과, 검사 게이트 결과(`pass` 또는 `skipped — <이유>`), 검증이 필요한 범위를 쓴다. 검증 결과는 verify 가 끝난 뒤 기록으로 단다고 적는다. verify 가 이 블록을 고칠 수 있다.
4. 보안 확인: 아래 보안 분류 결과.
5. 리뷰 기록: 아래 리뷰 기록 블록.

direct 경로(작업 항목 없음)는 작업 항목 링크를 쓰지 않는다. 분석 문서에서 원인 · 재현 · 바뀌는 범위 · 결정 · 검증 시나리오를 가져와 본문에 쓴다. 결정의 sink 가 전달물 본문이기 때문이다. 전달물은 항목 ID 없이 `aw tracker change-create --key <ITEM> …` 로 만들고 연결하지 않는다([ADR 0009](../../../docs/adr/0009-change-without-work-item.md)). 나중에 작업 항목이 생기면 `aw tracker link` 로 잇는다.

## 연결 방식

- 묻지 않는다. 이 전달물의 머지로 작업 항목의 완료 범위를 전부 채우면 `closes`, 아니면 `refs` 다.
- 애매하면 `refs` 를 고르고 `CHECKS` 에 `link — n/a — <이유>` 를 쓴다.
- `aw tracker link` 로 이어졌는지 확인한다. 보고 `ARTIFACTS` 에 `link=close` 또는 `link=ref` 를 쓴다.

## 보안 분류

1. profile `security.checklist` 의 점검 항목마다 diff 를 비춰 보고 서술로 판정한다. 템플릿의 보안 체크박스는 체크하지 않고 사람이 확인하게 남긴다.
2. 모두 해당 없으면 본문 보안 절에 항목 특이사항 없음을 쓴다. `CHECKS` 는 `security-class — n/a — none: <이유>` 다.
3. 해당하는 항목이 있으면 항목마다 경고 표시와, 무엇이 걸리는지, 필요한 조치를 쓴다. 본문 맨 위에 보안 확인 필요 한 줄을 쓴다. `CHECKS` 는 `security-class — n/a — review-needed: <항목 목록>` 이다.
4. 판정이 애매하면 정하지 않고 `D-n` 으로 돌려준다(언제나 게이트).
5. 보안 판정(ok · needs-fix)은 사람이 security 게이트에서 한다. 이 분류는 그 판정의 근거다.

## 리뷰 기록 블록

전달물 본문 끝에 둔다. 러너가 자동 처리한 지적도 남긴다.

```text
## 리뷰 기록

<!-- aw:begin:review -->
- R-1 [defect/Major] — applied — auto
- R-2 [convention/Minor] — ignored — auto
- R-3 [design/Major] — applied — gate-0012
- R-4 [docs/Minor] — followup — round 3
<!-- aw:end:review -->
```

- 판정 값은 `applied` · `ignored` · `followup`, 출처는 `auto` · 게이트 ID · `round <k>` 다(decision/v1 리뷰 기록 블록).
- 지적이 없으면 블록 안에 `리뷰 통과` 한 줄을 쓴다.
- 후속 후보(`followup`)가 있으면 보고 `ARTIFACTS` 에 `followups=<k> — <전달물>#review` 를 쓴다.
- 전달물을 만든 뒤 목록이 바뀌면 본문을 받아 이 블록만 고쳐 올린다.

## CI

1. 전달물을 만든 뒤 `aw tracker change-status <CHANGE>` 의 `CHECKS` 를 읽는다.
2. profile `delivery.ci_wait` 가 `snapshot` 이면 지금 상태만 보고하고 끝낸다. 근거: 기다리면 역할 세션이 오래 묶이고 컨텍스트를 쓴다. 러너가 나중에 다시 본다.
3. `watch` 면 `pending` 이 끝날 때까지 간격을 두고 다시 읽는다.
4. `fail` 이면 고치지 않는다. 실패한 작업 이름과 로그 끝부분을 쓰고 `failed` 로 보고한다. 러너가 `checks` 되돌림으로 implement 에 넘긴다.
5. 트래커에 CI 가 없으면(`CHECKS=none`) `CHECKS` 에 `ci — n/a — CI 없음` 을 쓰고 `ARTIFACTS` 에 `ci=none` 을 쓴다. 돌지 않은 CI 를 `ci=pass` 로 쓰지 않는다.
