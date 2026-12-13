# 전달물 리뷰 (change review)

전달물(PR)을 만들고 작업 항목과 이은 뒤, 새 세션의 Claude 가 전달물 전체를 다시 리뷰하고 ship 이 지적을 전달물 기록(코멘트) 하나로 단다. 사람은 이 코멘트를 보고 머지한다.

근거: 절차 5번의 리뷰는 커밋 전 작업 트리를 보고 지적을 게이트로 돌린다. 전달물 리뷰는 사람이 머지하기 직전에 보는 자리(전달물)에 독립된 두 번째 의견을 남긴다. 구현 런타임과 상관없이 Claude 가 리뷰하므로 다른 모델의 눈으로 한 번 더 본다.

## 언제 하나

| 때 | 리뷰 범위 |
| --- | --- |
| 전달물을 처음 만들고 연결을 확인한 뒤(절차 13번) | 기준 브랜치(`vcs.base_branch`)와 갈라진 점부터 HEAD 까지 |
| 그 뒤 이 인스턴스가 추가 커밋 · push 를 했을 때(코멘트 반영 · 보안 수정 · CI · verify 되돌림 · 정렬 뒤) | 마지막으로 리뷰한 HEAD(`<work_dir>/change-review/last-head`)부터 HEAD 까지. 파일이 없거나 그 커밋이 HEAD 의 조상이 아니면(정렬로 바뀌었다) 처음 범위 |

- profile `change_review.enabled` 가 `false` 면 하지 않는다. `CHECKS` 에 `change-review — n/a — 꺼짐(profile)` 을 쓴다.
- 범위에 커밋이 없으면(같은 HEAD 를 이미 리뷰했다) 하지 않는다. `CHECKS` 에 `change-review — n/a — <HEAD 7자리> 이미 리뷰함` 을 쓴다.
- 정렬 뒤 `range_diff=same` 이면 내용이 같으므로 하지 않는다. last-head 만 새 HEAD 로 바꾼다.

## 모델과 effort

`aw profile show --json` 에서 읽는다. 런타임 이름 `<rt>` 는 `change_review.runtime`(기본 `claude-code`)이다.

| 값 | profile 키 | 기본 |
| --- | --- | --- |
| 모델 | `models.change-review.<rt>` | `claude-opus-5-5` |
| effort | `efforts.change-review.<rt>` | `medium` |

L3a 단계 역할과 같은 계층의 설정이다. 개인 파일(`profile.local.toml`)에서 바꿀 수 있다.

## 절차

1. 리뷰 폴더 `<work_dir>/change-review/` 를 만든다. 회차 `<n>` 은 그 폴더의 `prompt-*.md` 개수 + 1 이다.
2. 범위를 정하고 diff 를 `<work_dir>/change-review/round-<n>.diff` 에 쓴다. 작업 공간 절대 경로로 이동해 `git diff <시작>..HEAD` 로 만든다.
3. 리뷰 전 작업 공간 상태를 기억한다: HEAD 와 `git status --porcelain` 출력.
4. 프롬프트를 `<work_dir>/change-review/prompt-<n>.md` 에 쓴다(아래 프롬프트). diff 는 프롬프트 안에 넣는다. 리뷰 세션은 작업 공간에서 돌고, 작업 공간 밖 파일을 읽지 못할 수 있기 때문이다. diff 가 400 KB 를 넘으면 diff 대신 바뀐 파일 목록과 범위를 넣고, 작업 공간의 파일을 직접 읽으라고 쓴다.
5. 돌린다.

   ```sh
   aw runtime headless_run --key <ITEM> --layer L3a --runtime <rt> --workspace <WORKSPACE> --prompt @<work_dir>/change-review/prompt-<n>.md \
     --model <모델> --effort <effort> --name change-review-<n> --out-dir <work_dir>/change-review
   ```

   모델이나 effort 가 비었으면 그 인자를 빼고 런타임 기본값에 맡긴다.
6. 작업 공간이 그대로인지 본다. HEAD 나 `git status --porcelain` 이 3번과 다르면 코멘트를 달지 않는다. 고치지도 되돌리지도 않고 `STATUS: blocked`, `CHECKS` 에 `change-review — fail — 리뷰 세션이 작업 공간을 바꿨다`, `NEXT_INPUT` 에 바뀐 파일 목록을 쓴다.
7. `EXIT` 가 0 이 아니거나 `ERROR` 가 있거나 `OUTPUT` 이 없으면 코멘트를 달지 않는다. 전달물은 그대로 두고 `CHECKS` 에 `change-review — n/a — <ERROR 또는 이유>` 를 쓴다. 다른 STATUS 는 바꾸지 않는다. 근거: 전달물 리뷰는 머지 전 참고 의견이다. 리뷰 도구가 없다고 전달을 막지 않는다.
8. `OUTPUT` 파일을 읽어 코멘트 본문을 `<work_dir>/change-review/comment-<n>.md` 에 쓴다(아래 코멘트 꼴). 지적 줄 꼴이 아닌 줄은 버리고 `NOT_DONE` 에 버린 줄 수를 쓴다.
9. 단다: `aw tracker comment <CHANGE> <work_dir>/change-review/comment-<n>.md --role ship --key <ITEM>`. 실패하면 `CHECKS` 에 `change-review — n/a — 코멘트 실패: <ERROR>` 를 쓴다.
10. 리뷰한 HEAD 를 `<work_dir>/change-review/last-head` 에 쓴다.

## 프롬프트

```text
너는 전달물 리뷰어다. 아래 변경을 리뷰하고 지적만 돌려준다.

- 코드 · 트래커 · 상태 · VCS 를 바꾸지 않는다. 파일을 만들거나 고치지 않는다. 읽기만 한다.
- 전달물: <CHANGE 위치>. 범위: <시작 7자리>..<HEAD 7자리>(커밋 <k>개).
- 작업 항목: <항목 ID>. 수용 기준 · 범위 · 결정: <요약 또는 direct 분석 문서 요약>.
- 규칙 원본: <저장소 진입 문서 경로>와 그 문서가 가리키는 코딩 규칙 문서. 작업 공간에서 읽는다.
- 결함 · 보안 · 수용 기준 누락 · 범위 밖 변경을 먼저 본다. 서식 취향은 Nit 로만 쓴다.
- 지적마다 한 줄: `<경로:줄> — <요약> · <근거> · <Major|Minor|Nit>`. 위치가 없으면 경로 자리에 `-`.
- 지적이 없으면 `지적 없음` 한 줄만 쓴다.

<diff 또는 바뀐 파일 목록>
```

## 코멘트 꼴

```text
<!-- aw:change-review -->
## Claude 전달물 리뷰

- 범위: `a1b2c3d..e4f5a6b` (커밋 3개)
- 모델: `claude-opus-5-5` · effort `medium`
- 지적: Major 1 · Minor 1 · Nit 0

| 심각도 | 위치 | 지적 | 근거 |
| --- | --- | --- | --- |
| Major | `src/todo/export.py:42` | 빈 목록이면 헤더만 쓰지 않고 오류가 난다 | 수용 기준 AC-2 |
| Minor | `src/todo/export.py:10` | 같은 날짜 형식 함수가 두 곳에 있다 | 코딩 규칙 재사용 우선 |

반영하려면 merge 게이트에서 `apply-review` 를 고르거나 `comments <전달물>` 을 감독에 보낸다.
```

- 지적이 없으면 표 대신 `지적 없음` 한 줄을 쓴다.
- 첫 줄 표지 `<!-- aw:change-review -->` 로 이 기록을 찾는다. 기록은 회차마다 새로 단다. 앞 기록을 고치지 않는다.
- 개인정보 · 지식 저장소 경로를 쓰지 않는다(공통 규칙 7).

## 보고

| 키 | 싣는 것 |
| --- | --- |
| `ARTIFACTS` | `change_review=<RECORD>` · `change_review_major=<m>` |
| `CHECKS` | `change-review — pass — <HEAD 7자리>: Major m · Minor n · Nit k`. 리뷰를 돌려 코멘트를 달았으면 지적이 있어도 `pass` 다. 지적은 게이트가 아니다 |
| `WRITES` | `<CHANGE> · comment · <LOCATION>` |

## 지적을 반영할 때

ship 은 전달물 리뷰의 지적을 `R-n` 으로 돌려주지 않는다. 사람이 반영하기로 하면 감독의 리뷰 코멘트 전달(`apply-review` · `comments`)로 이 인스턴스에 `전달물 리뷰 코멘트 위치` 메시지가 온다. 그때 표지 `<!-- aw:change-review -->` 기록의 지적도 사람의 코멘트와 같이 `R-n` 으로 분류해 게이트로 올린다.
