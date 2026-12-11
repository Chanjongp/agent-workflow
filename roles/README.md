# 단계 역할 정의 (L3a)

역할은 한 단계만 하는 에이전트다. 러너(L3)가 `runtime/v1` 의 `spawn_role` 로 띄운다. 이 폴더의 정의는 런타임 중립이고, 런타임 어댑터가 런타임 형식으로 생성한다(Claude Code: `aw agents gen --runtime claude-code --target <프로젝트>`).

## 파일 형식

`roles/<역할>.md` — frontmatter + 본문(역할의 짧은 지시). 절차는 스킬(`skill` 필드)에 있다.

| 필드 | 필수 | 값 |
| --- | --- | --- |
| `name` | ○ | 파일 이름과 같다: `analyze` · `implement` · `ship` · `verify` |
| `description` | ○ | 언제 띄우는가 한 문장 |
| `stage` | ○ | `stage-report/v1` 의 `STAGE` 값 |
| `tier` | ○ | `deep` · `standard` — 모델 등급. 실제 모델은 profile `models.<tier>.<런타임>` |
| `skill` | ○ | 이 역할이 따르는 스킬 폴더 이름(`stage-<역할>`) |
| `capabilities` | ○ | 아래 능력 어휘 목록. 런타임 어댑터가 도구 허용 목록으로 바꾼다 |
| `guard_role` | | `guard-policy/v1` 의 역할 이름(기본 = `name`) |

## 능력 어휘

| 능력 | 뜻 | 가드(`guard-policy/v1`)와의 관계 |
| --- | --- | --- |
| `read` | 파일 읽기 · 찾기 | 제한 없음 |
| `edit` | 파일 만들기 · 고치기 | `write_roots` 안만 |
| `shell` | 셸 명령 | 행위로 분류해 역할 허용표로 판정 |
| `tracker` | 트래커 쓰기 래퍼(`aw tracker …`) | `tracker.write` 허용 역할만 |
| `browser` | 브라우저로 화면 확인(verify 의 시나리오, implement 의 화면 초안 대조) | `verify.kind = "browser"` 일 때만 생성 |
| `web` | 외부 문서 읽기 전용 검색 | 검색어에 내부 자료 · 개인정보 금지 |
| `spawn` | 하위 역할 · 리뷰어를 새 컨텍스트로 띄우기(runtime/v1 `spawn_role`) | 하위 역할은 읽고 보고만 한다(코드 · 트래커를 쓰지 않는다). 하위 역할에 가드를 붙이는 법은 런타임 어댑터가 정한다. ship(리뷰어) · analyze(준비도 리뷰어)만 쓴다 |

## 역할 4개

| 역할 | 등급 | 하는 일 | 하지 않는 것 |
| --- | --- | --- | --- |
| `analyze` | deep | 요청을 작업 항목으로 쓰고, 막는 결정을 묻고, 계획을 쓴다 | 코드 수정, 하위 항목 분해, 다른 항목 쓰기 |
| `implement` | deep | 계획대로 고치고 범위별 검사를 돌린다 | 커밋 · push, 트래커 쓰기, 리뷰 호출 |
| `ship` | standard | 새 컨텍스트 리뷰어를 띄워 리뷰를 받고 지적을 분류하고, 커밋 · 전달물을 만든다 | 코드 수정, 직접 리뷰, 새 브랜치, 강제 push(lease 제외) |
| `verify` | standard | 수용 기준을 검증 시나리오로 확인하고 기록한다 | 코드 수정, 환경 반납, AC 체크 밖 본문 수정 |
| `review` | deep | ship 의 하위 리뷰어. diff 를 읽고 `[class/severity]` 지적을 돌려준다(`stage-report` 를 쓰지 않는다) | 코드 · 트래커 · 상태 수정, VCS 쓰기 |
