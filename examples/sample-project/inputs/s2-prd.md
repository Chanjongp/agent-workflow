# PRD: 할 일 내보내기

## Background

사용자는 할 일 목록을 다른 도구(스프레드시트)로 옮기고 싶어 한다. 지금은 JSON 파일을 직접 열어야 한다.

## Goals

- 할 일 목록을 CSV 파일로 내보낸다.
- 완료한 할 일을 뺄 수 있다.

## Non-goals

- CSV 를 다시 읽어 들이는 기능.
- 엑셀 형식(xlsx).

## Requirements

1. `TodoStore.export_csv(path, include_done=True)` 가 `id,title,done` 머리 행과 할 일마다 한 행을 쓴다.
2. 제목에 쉼표 · 따옴표가 있어도 CSV 규칙대로 감싼다.
3. 할 일이 없으면 머리 행만 쓴다.

## Acceptance criteria

- 할 일 2개를 내보내면 CSV 파일에 머리 행과 2행이 있다.
- `include_done=False` 면 완료한 할 일이 빠진다.
- 제목 `a,b "c"` 가 CSV 에서 원래 값으로 다시 읽힌다.

## Milestones

- M1: 내보내기 함수와 테스트.

## Open questions

- 날짜 열(만든 시각)을 넣을까? 지금 저장 형식에는 만든 시각이 없다.
