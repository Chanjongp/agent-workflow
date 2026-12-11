# 0015 github 트래커 쓰기 어댑터 1단계를 구현한다

- 상태: 승인 · 2026-12-11 · [0001](0001-scope-one-executable-path.md) 결정 중 트래커를 local 하나로 정한 부분을 github 1단계 연산에 한해 일부 대체한다

## 맥락

[0001](0001-scope-one-executable-path.md) 은 실행 가능한 트래커를 local 하나로 정했다. github 은 대응표 문서(`adapters/tracker/github/README.md`)만 있었다. 실제로 쓰는 프로젝트가 `tracker.kind = "github"` 로 등록돼 있어서, analyze 가 기존 이슈에 표식 블록을 더하고 계획 기록(첫 줄 `<!-- aw:plan -->` 댓글)을 다는 쓰기를 `aw tracker` 로 할 수 없었다. 역할이 트래커 CLI 쓰기 명령을 직접 부르면 가드(`tracker.write_direct`)에 막히고, 막지 않으면 본문 가드 없이 사람 줄을 덮을 수 있다. 실제로 그 프로젝트의 analyze 하나가 이 이유로 environment 게이트에서 멈췄다.

## 결정

1. github 트래커 어댑터를 `adapters/tracker/github/adapter.py` 에 구현한다. 1단계는 analyze 연산(`get_item` · `pull_body` · `push_body`(item) · `set_decision` · `comment` · `edit_comment` · `list_records`)과 verify 의 `check_ac` 다.
2. 어댑터 공통 부분(범위 검사 · 쓰기 기록 · 원본 사본 · 본문 가드 호출 · AC 체크와 결정 칸 채우기의 줄 바꾸기)은 `scripts/awf/tracker_base.py` 로 나눈다. local 과 github 이 같은 쓰기 순서를 쓴다. CLI 는 `open_tracker(prof)` 로 어댑터를 고른다.
3. 갱신 표지는 원격 본문의 해시로 한다. 이슈 `updatedAt` 은 댓글 · 라벨 변경에도 바뀌어, 계획 기록을 단 직후의 push 가 거짓 충돌이 된다.
4. 이슈 번호와 댓글 ID 가 모두 숫자라, 기록은 `edit-comment` 와 `pull --target record` 로만 가리킨다.
5. ship 연산(`create_change` · `link` · `change_status` · `changed_files` · `merge`)과 `create_item` · 목록은 2단계로 미룬다. 1단계에서는 `ERROR=unsupported`(종료 1)를 내고, `set_status` 는 계약대로 `MARK=unsupported` 를 낸다.

## 결과

- github 프로젝트에서 analyze 는 기존 이슈에 블록 · 결정 · 계획 기록을 쓰기 래퍼로 게시하고, verify 는 AC 를 체크한다. 본문 가드와 쓰기 기록이 local 과 같게 적용된다.
- github 이슈 편집에는 조건부 쓰기가 없다. 쓰기 직전 비교와 실제 쓰기 사이의 짧은 구간에 사람이 고친 본문은 덮일 수 있다. 어댑터 README 알려진 함정에 적었다.
- 테스트는 어댑터 폴더의 가짜 트래커 CLI(`adapters/tracker/github/tests/`)로 돈다. 실제 출력과 다르면 어댑터 README 에 적고 가짜 CLI 를 맞춘다.
- `health.py` · `decompose.py` 는 아직 local 트래커만 쓴다.

## 검토한 대안

- 역할이 트래커 CLI 명령을 대응표대로 직접 조립: 가드가 그 쓰기를 막는다. 막지 않으면 본문 가드 · 쓰기 기록 없이 사람 줄을 덮을 수 있다.
- 갱신 표지로 `updatedAt` 사용: 계약 대응표의 원래 안이다. 댓글 하나로도 표지가 바뀌어 analyze 가 계획 기록을 단 뒤 본문을 미는 순서가 늘 충돌한다.
- 전체 연산을 한 번에 구현: 지금 막힌 것은 analyze 다. ship 연산은 PR · 머지처럼 되돌리기 어려운 쓰기라 실제 Run 에서 1단계를 써 본 뒤 구현한다.
