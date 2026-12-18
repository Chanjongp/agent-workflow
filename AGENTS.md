# AGENTS.md — agent-workflow 저장소 지시

이 저장소는 계층형 에이전트 워크플로(설계 → 계획 → 실행 → 감독 → 기록)의 문서와 구현, 진행 상태를 보는 Orca 보드를 담는다.

## 먼저 읽을 것

1. [README.md](README.md) — 한눈에 보기
2. [docs/overview.md](docs/overview.md) — 계층 · 경로 · 흐름 · 가로 공통 규칙
3. [contracts/README.md](contracts/README.md) — 계약 16개 색인과 작성 기준

## 폴더

| 폴더 | 담는 것 |
| --- | --- |
| `contracts/<이름>/v1/` | 계약 문서 · 정상/위반 예시 · (JSON · TOML 계약) schema |
| `skills/` | 계층 스킬(Agent Skills 형식: `SKILL.md` 에 `name` · `description`) |
| `roles/` | 단계 역할 정의(런타임 중립). 런타임 어댑터가 런타임 형식으로 생성한다 |
| `adapters/` | 오케스트레이터 · 런타임 · 트래커 · 설계 원본 · 호스트(eval 바인딩) 어댑터. 도구 전용 명령과 플래그는 이 폴더와 Orca 보드 구현에 쓴다 |
| `styles/` | style pack(사람에게 보이는 표시 문자열과 쓰기 규칙) |
| `templates/` | 명세 · ADR · CIR · 작업 항목 · profile 템플릿 |
| `scripts/` | 표준 라이브러리 Python 구현(`awf` 패키지)과 CLI |
| `examples/sample-project/` | 종단 확인용 작은 프로젝트 |
| `examples/sample-board/` | 보드 설치 뒤 열어 보는 합성 상태 |
| `docs/` | 개요 · 이 저장소의 ADR · 조사 · 검증 기록 |
| `.orca-plugin/` | orca 보드 플러그인(Run · 워커 · 게이트, 작업 항목별 층). profile 로 대상 프로젝트를 정한다([ADR 0014](docs/adr/0014-orca-board-plugin.md)) |

## 규칙

1. 문서 본문은 한국어로 쓴다. [styles/ko-ste-lite/WRITING.md](styles/ko-ste-lite/WRITING.md) 를 따른다. 낫표를 쓰지 않는다.
2. 계약 안의 기계 표지(키 · 상태 값 · ID · 선택지 번호)는 ASCII 만 쓴다.
3. 특정 회사 · 제품 · 업무 도메인의 이름, 사람 이름, 내부 경로를 쓰지 않는다. 예시는 가상의 작은 제품(로그인 문구, 할 일 앱, 주문 내보내기)으로 쓴다.
4. 프로젝트마다 다른 값은 `profile/v1` 키로 만든다. 스킬 · 계약에 값을 박지 않는다.
5. 워크플로 구현은 Python 표준 라이브러리를 쓴다. 공식 판은 3.13, 최소 판은 3.11 이고, 3.11 에서 도는 문법과 모듈만 쓴다([ADR 0020](docs/adr/0020-python-support-and-ci.md)). Orca 보드는 Orca SDK와 TypeScript를 쓴다.
6. 계약을 바꾸면 그 계약의 README · 예시 · 검증기를 같이 바꾼다. 필드 추가는 v1 안에서, 의미 변경 · 삭제는 v2 폴더로.
7. 이 저장소의 설계 결정은 [docs/adr/](docs/adr/README.md) 에 남긴다.

## 확인

```sh
python3.13 -m unittest discover -s tests       # 계약 예시 · 스킬 형식 · 구현 · 호환성 테스트
python3.13 scripts/validate.py <계약> <파일>    # 계약 하나 검증
python3.13 scripts/check-terms.py --terms <금지어 파일> [--adapter-terms <파일>] [--hashed <sha256 파일>] [--baseline <기준선 파일>]
```

금지어 목록은 이 저장소 밖에 둔다(검사할 말 자체를 저장소에 남기지 않기 위해서다). 목록이 없으면 `check-terms.py` 는 건너뛴다.
기여 규칙(층 · 검사 · 릴리스)은 [CONTRIBUTING.md](CONTRIBUTING.md) 에 있다. CI 는 위 첫 두 검사를 3.11 · 3.12 · 3.13 에서 돌린다.

이미 알고 두기로 한 지적은 기준선 파일(`--baseline`, 역시 저장소 밖)에 두고 새 지적만 본다. 기준선은 `--write-baseline <파일>` 로 만들고, 넣기 전에 그 지적을 둘지 사람이 확인한다.
