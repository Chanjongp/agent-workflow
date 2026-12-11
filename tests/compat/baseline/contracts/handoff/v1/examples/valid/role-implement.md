<!-- reason: implement 역할이 컨텍스트 기준에 이르러 쓴 인계 파일(한국어 절 제목) -->
# handoff — role:implement W-0012 (context 41%)

## 목표

AC-01 · AC-02 를 만족하는 내보내기 버튼과 CSV 생성 함수가 있고, `python3 -m unittest` 가 통과한다.

## 끝난 것

- `src/export/csv.py:12-58` 에 `build_rows()` 를 만들었다.
- `tests/test_export.py` 에 빈 목록 · 한 건 · 100건 사례를 더했다. 세 사례 모두 통과한다.

## 남은 것

1. `src/export/button.py` 에서 주문이 0건이면 버튼을 누를 수 없게 한다(D-3 답 2).
2. 버튼 아래 안내 한 줄을 넣는다. 문구는 COPY_RULES 를 따른다.
3. `python3 -m unittest` 를 다시 돌리고 CHECKS 를 쓴다.

## 바꾼 파일

| 파일 | 상태 | 메모 |
| --- | --- | --- |
| src/export/csv.py | done | 열 순서는 계획의 T-02 를 따른다 |
| src/export/button.py | in_progress | 비활성 분기만 남았다 |
| src/export/legacy.py | revert | 계획 밖 수정이라 되돌린다 |

## 정해진 결정과 제약

- D-3: 주문이 0건이면 버튼을 숨기지 않고 누를 수 없게 둔다(gate-0009).
- 커밋 · push 를 하지 않는다(implement 범위).

## 막힌 것과 미확인

- 100건 넘는 내보내기의 처리 시간은 재지 않았다.

## 첫 행동

`src/export/button.py` 의 `render()` 를 열고 주문 수 0 분기를 더한다.
