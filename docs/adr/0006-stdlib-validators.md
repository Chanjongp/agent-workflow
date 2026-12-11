# 0006 검증기는 표준 라이브러리 Python

- 상태: 승인 · 2026-12-09

## 맥락

계약 검증기는 어느 프로젝트에서나 설치 없이 돌아야 한다. 계약 일부는 JSON(상태 · 설정)이고, 일부는 마크다운(명세 · 작업 항목 · 계획 · 보고)이다.

## 결정

1. 검증기는 Python 3.11 표준 라이브러리만 쓴다.
2. JSON 꼴 계약은 `schema.json` 을 두고, JSON Schema 의 작은 부분집합(`scripts/awf/schema.py`)으로 검사한다.
3. 마크다운 꼴 계약은 계약마다 규칙 검사기(`scripts/awf/contracts/<이름>.py`)를 둔다. 절 키 · 표 열 · ID 꼴 · 상호 참조를 본다.
4. frontmatter 는 YAML 의 작은 부분집합만 쓴다(`scripts/awf/frontmatter.py`).

## 결과

- 외부 JSON Schema 도구로도 `schema.json` 을 읽을 수 있다. 부분집합 밖 키워드는 쓰지 않는다.
- 검증기가 실행 경로에서 쓰는 계약(`spec` · `work-item` · `plan` · `stage-report` · `decision` · `state` · `profile` · `handoff` · `gate`)만 구현한다.

## 검토한 대안

- jsonschema · PyYAML 의존: 설치가 필요하다.
