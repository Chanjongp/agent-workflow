# 기여 규칙

이 문서는 변경을 보내기 전에 지킬 것을 모은다. 저장소의 작성 규칙은 [AGENTS.md](AGENTS.md) 를 따른다.

## 준비

- Python 3.13(공식 판). 최소 지원 판은 3.11 이다([ADR 0020](docs/adr/0020-python-support-and-ci.md)). 코드는 3.11 에서 도는 문법과 표준 라이브러리만 쓴다.
- Git.
- Orca 보드(`.orca-plugin/`)를 고칠 때만: Orca 데스크톱 · Orca CLI · Node.js.

## 무엇을 바꾸는가 — 세 층

이 저장소의 내용은 세 층이다([ADR 0019](docs/adr/0019-distribution-and-core-boundary.md)). 바꾸려는 것이 어느 층인지 먼저 정한다.

| 층 | 대상 | 바꾸는 규칙 |
| --- | --- | --- |
| core | `contracts/` 의 계약(문서 · schema · 예시)과 `scripts/awf/contracts/` 검증기 · profile/v1 의 키와 기본값 · `docs/overview.md` 의 계층 · 경로 · 게이트 · 가로 공통 규칙 · 스킬 이름과 역할 이름(`skills/` · `roles/`) · 기록 형식(`templates/knowledge/`) · `aw` 명령 이름과 출력 키 · 어댑터 인터페이스(`backend_base.py` · `tracker_base.py`) · 지원 Python 최소 판 | 의미를 바꾸거나 지우려면 이 저장소의 ADR 을 먼저 쓴다. 계약은 필드 추가는 `v1` 안에서, 의미 변경과 삭제는 `v2` 폴더로 |
| 확장 | `adapters/<종류>/<이름>/` · `styles/<팩>/` · 새 스킬 · `templates/work-item.md` · `examples/` · `.orca-plugin/` | ADR 없이 더할 수 있다. 아래 확장 조건을 지킨다 |
| 사용자 값 | `profile.toml` · `profile.local.toml` · `knowledge_dir` 의 명세 · ADR · CIR · `state_dir` 의 상태 | 대상 프로젝트와 사용자 경로에만 둔다. 이 저장소에 두지 않는다. 업데이트가 쓰거나 지우지 않는다 |

스킬과 역할은 이름 · 입력 · 출력이 core 다. 본문 절차는 이름 · 입력 · 출력을 그대로 두는 한 ADR 없이 고친다.

### 확장 조건

- 자기 종류의 계약을 만족한다. 오케스트레이터는 backend/v1, 런타임은 runtime/v1, 트래커는 tracker/v1, style pack 은 `pack.toml` 형식이다.
- 도구 전용 명령 · 플래그 · 변수 이름은 확장 폴더 안에만 쓴다.
- 의존 방향은 확장 → core 다. core 는 특정 확장을 부르지 않는다. 어댑터는 profile 의 종류 값으로 고른다.
- 테스트를 같이 넣는다.

### core 를 바꿀 때 사용자 값과 맞추기

- 새 profile 키에는 기본값을 둔다. 직전 릴리스의 profile 은 새 코드에서 검사를 통과해야 한다.
- 기록 형식을 바꿔도 직전 형식의 기록을 계속 읽는다. 옛 기록을 자동으로 고쳐 쓰지 않는다.
- 상태 파일 형식을 바꾸면 옮기는 명령이나 절차를 같은 릴리스에 넣는다.

## 검사

PR 을 열기 전에 저장소 루트에서 돌린다. CI 도 같은 검사를 3.11 · 3.12 · 3.13 에서 돌린다.

```sh
python3.13 -m unittest discover -s tests
python3.13 scripts/validate.py state examples/sample-board/state/items/*.json
```

- `tests/test_compat.py` 는 호환성 테스트다. 직전 릴리스의 계약 정상 예시 · 샘플 profile · 샘플 보드 상태(`tests/compat/baseline/`)가 지금 코드에서 통과하는지 본다. 여기서 실패하면 core 를 깨는 변경이다.
- 의도한 깨는 변경이면 기준선을 고치지 않는다. ADR 을 쓰고, CHANGELOG 에 옮기는 방법을 쓰고, PR 본문에 걸린 검사를 적는다.
- 금지어 목록이 있으면 [금지어 검사](AGENTS.md#확인)도 돌린다. 목록은 저장소 밖에 둔다.

### Orca 보드

CI 는 보드 검사를 돌리지 않는다(Orca CLI 가 필요하다). `.orca-plugin/` 을 바꾼 PR 은 [보드 개발 문서](.orca-plugin/README.md#개발)의 검사를 로컬에서 돌리고 결과를 PR 본문에 쓴다.

## 릴리스

워크플로와 보드는 버전과 태그를 따로 쓴다(워크플로 `v<x.y.z>`, 보드 `board-v<x.y.z>`).

1. CHANGELOG 에 바뀐 것과, core 를 깨는 변경이면 옮기는 방법을 쓴다.
2. 워크플로 릴리스면 두 플러그인 매니페스트(`.claude-plugin/plugin.json` · `.codex-plugin/plugin.json`)의 `version` 을 같은 값으로 올린다. 보드 릴리스면 `.orca-plugin/orca-plugin.json` 의 `version` 을 올린다.
3. 태그를 붙인다.
4. 워크플로 릴리스면 그 태그로 호환성 기준선을 다시 만들어 커밋한다.

   ```sh
   python3.13 scripts/compat-snapshot.py v<x.y.z>
   ```

## PR 본문

- 바뀐 것 · 확인한 방법 · 확인하지 못한 것을 나눠 쓴다.
- core 를 바꿨으면 ADR 번호를 쓴다.
- 보드를 바꿨으면 로컬 보드 검사 결과를 쓴다.
