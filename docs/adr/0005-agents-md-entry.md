# 0005 진입 문서는 AGENTS.md

- 상태: 승인 · 2026-12-09

## 맥락

여러 런타임이 공통으로 읽는 지시 파일은 AGENTS.md 다. Claude Code 는 자기 지시 파일(CLAUDE.md)을 우선한다.

0단계 런타임 조사에서 확인한 것:

- Claude Code 는 시작 폴더와 그 위에 `CLAUDE.md` · `.claude/CLAUDE.md` · `CLAUDE.local.md` 가 하나도 없을 때만 AGENTS.md 를 읽는다(문서 + 실측).
- import 없는 CLAUDE.md 가 있으면 AGENTS.md 를 읽지 않는다(실측).
- `CLAUDE.md` 에 `@AGENTS.md` 한 줄을 두면 AGENTS.md 를 한 번만 읽는다(문서 + 실측).

## 결정

1. 저장소 지시는 `AGENTS.md` 에 쓴다.
2. `CLAUDE.md` 는 `@AGENTS.md` 한 줄만 둔다. 사용자 환경이나 상위 폴더에 CLAUDE.md 가 생겨도 AGENTS.md 가 읽히게 하기 위해서다.
3. 이 워크플로를 쓰는 대상 프로젝트에도 같은 규칙을 권한다: CLAUDE.md 가 있으면 첫 줄을 `@AGENTS.md` 로 쓴다.

## 결과

- 지시가 한 파일에만 있어 런타임마다 문서를 나누지 않는다.
- CLAUDE.md 를 지워도 지금 환경에서는 동작한다. 지우지 않는 이유는 2번이다.

## 검토한 대안

- AGENTS.md 만: 지금 환경에서 동작하지만, 상위 폴더에 CLAUDE.md 가 생기면 조용히 읽히지 않는다.
