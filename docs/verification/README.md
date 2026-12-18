# 검증 가이드

샘플 보드로 첫 실행을 확인한 뒤 워크플로와 플러그인의 자동 검사를 각각 실행한다.

## 샘플 보드

1. [설치와 샘플 열기](../../.orca-plugin/README.md#설치와-샘플-열기)에 따라 폴더에서 플러그인을 설치한다.
2. 프로젝트 설정을 비운 상태에서 명령 팔레트의 보드 열기를 실행한다. 프로젝트를 지정하라는 안내가 표시되는지 확인한다.
3. 샘플 보드를 열고 여섯 계층에 진행 중인 요청이 한 건씩 표시되는지 확인한다. L1과 L2의 초안은 샘플 보드 파일의 `manual`에서 온다.
4. L3 실행 러너에 `W-0002`의 `checks`가, L3a 단계 역할에 `W-0001`의 `implement`가 보이는지 확인한다. `W-0002`의 제목을 펼치고 새로고침해도 남은 단계가 보이는지 확인한다.
5. 판정 대기 버튼을 눌러 L4 감독에서 `gate-0001`과 `gate-0002`를 확인한다. L5 기록에서 `SPEC-0001`과 연결한 `ADR-0001` · `CIR-0001`을 확인한다.
6. Orca Run을 누르면 inline 안내가 나온다. 계층별 현황으로 돌아오면 L5 기록이 선택되어 있다. 전체 계층을 눌러 처음 화면으로 돌아간다.
7. 감독 현황을 누른다. 감독 세션 줄에 원본 없음 안내가, `W-0001` 러너 섹션에 단계 `implement · active`와 ledger 5줄, 메시지 4개(답 대기 1개), 게이트 `gate-0002`가 보이는지 확인한다. 러너 터미널에는 원본 없음 안내가 보인다.
8. 탭 보기를 누르면 `W-0001` 탭 하나와 대기 수 1이 보인다. 새로고침해도 탭 보기가 유지되는지 확인한다. 섹션 보기로 돌아간다.
9. 샘플 탭을 닫는다. 검사용으로만 설치한 플러그인은 제거한다.

`orca plugin check`는 커스텀 에디터의 코드와 가져오기를 정적으로 검사한다. 실제 Orca 데스크톱에서의 설치 · 열기 · 제거 결과는 위 절차로 확인한다.

## 자동 검사

저장소 루트에서 실행한다.

```sh
python3.13 -m unittest discover -s tests
python3.13 scripts/validate.py state examples/sample-board/state/items/*.json
python3.13 scripts/validate.py spec examples/sample-board/specs/SPEC-*.md
python3.13 scripts/validate.py gate examples/sample-board/state/runs/*/gates/*.json
python3.13 scripts/validate.py ledger examples/sample-board/work/*/ledger.md
```

플러그인 검사 절차는 [보드 개발 문서](../../.orca-plugin/README.md#개발)를 따른다.

## 워크플로 예제

1. [sample-project](../../examples/sample-project/README.md)를 임시 폴더에 복사한다. 임시 폴더에서 `git init`을 실행한다.
2. profile에 있는 `paths` 값을 임시 폴더 아래로 지정한다.
3. [워크플로 연결하기](../../README.md#워크플로-연결하기)에 따라 스킬과 역할을 연결한다.
4. 샘플 프로젝트에서 `python3.13 -m unittest discover -s tests`를 실행한다.
5. Claude Code에서 `supervise`를 열고 `inputs/s3-request.md`를 요청으로 전달한다. 결정 질문에 답한 뒤 작업 항목과 계획이 만들어지는지 확인한다.

## 공개할 파일 점검

- 공개할 소스와 현재 Git 인덱스를 각각 확인한다. 작업 중에 바뀐 파일이 있으면 검사한 버전이 첫 커밋에 담기는지 확인한다.
- 개인 profile, 실제 상태와 터미널 캡처를 공개 대상에서 제외한다. 그림과 예시 데이터는 화면에 보이는 내용과 원본 파일을 함께 확인한다.
- 내부 이름의 금지어 목록은 저장소 밖에 둔다. 목록이 있으면 [금지어 검사 명령](../../AGENTS.md#확인)을 공개 후보에 실행한다.
- 공개 전에 프로젝트 코드의 권리자와 [라이선스 문구](../../LICENSE), [외부 자산 고지](../../THIRD_PARTY_NOTICES.md)를 확인한다.

## 플러그인 설치 확인

런타임 판이 바뀌거나 매니페스트를 고치면 다시 확인한다. 기록은 [ADR 0021](../adr/0021-plugin-manifests-and-aw-location.md) 의 세션 확인 표와 런타임 어댑터 README 의 근거 칸에 남긴다.

1. 사용자 설정(Claude Code `settings.json` · `plugins/installed_plugins.json` · `plugins/known_marketplaces.json`, Codex `config.toml`)을 임시 폴더에 백업한다.
2. 임시 폴더에 Git 프로젝트를 만들고 profile 의 `paths` 를 그 아래로 정한다.
3. 마켓플레이스를 등록하고 설치한다. Claude Code 는 `--scope project` 로 그 프로젝트에만 설치한다. Codex 는 사용자 단위로 설치된다.
4. 그 프로젝트에서 `setup-project` 의 check 모드를 headless 세션으로 돌린다. 모델이 스킬 폴더에서 `<agent-workflow>` 를 정하고 `scripts/aw` 를 실행하는지 세션 기록에서 본다.
5. Claude Code 는 `aw agents gen` 뒤 `aw-verify` 서브에이전트를 띄워, 도구 없이 미리 불러온 스킬 이름을 답하는지 본다.
6. 플러그인과 마켓플레이스를 제거하고, 남은 캐시 폴더를 지우고, 설정 파일을 백업과 대조한다.

로그인 정보가 없는 격리 설정 폴더(`CLAUDE_CONFIG_DIR` · `CODEX_HOME`)에서는 설치 · 스킬 목록 · `codex debug prompt-input` 까지만 확인할 수 있다.
