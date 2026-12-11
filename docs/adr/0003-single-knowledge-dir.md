# 0003 지식 저장소는 `knowledge_dir` 하나

- 상태: 승인 · 2026-12-09

## 맥락

설계 명세 · ADR · CIR 은 코드 저장소 밖에 오래 남아야 한다. 계층마다 경로를 따로 받으면 설정이 늘고, 명세에서 ADR 로 가는 상대 링크가 깨진다.

## 결정

`paths.knowledge_dir` 하나를 받고 그 아래 `specs/` · `adr/` · `cir/` 를 기본 위치로 쓴다. 필요하면 `paths.specs_dir` · `adr_dir` · `cir_dir` 로 하나씩 덮어쓴다.

## 결과

- 템플릿은 `templates/knowledge/` 에 두고 처음 쓸 때 `knowledge_dir` 에 복사한다.
- 작업 산출물(`work_dir`)과 상태(`state_dir`)는 지식이 아니므로 따로 둔다.

## 검토한 대안

- 계층별 경로만: 유연하지만 기본 구성이 길어진다.
