# 0023 CI 검사 행렬을 Linux 에서 돌린다

- 상태: 적용 · 2026-12-12
- 대체: [0020](0020-python-support-and-ci.md) 의 3번

## 맥락

워크플로 CI는 Linux에서 Python 3.11 · 3.12 · 3.13을 검사하고, macOS hosted runner에서 Python 3.13 검사도 실행했다.

## 결정

`ubuntu-latest` 에서 Python 3.11 · 3.12 · 3.13 검사 행렬을 돌린다.

## 결과

PR과 `main` push마다 세 잡이 단위 · 계약 예시 · 호환성 테스트와 샘플 보드 상태 검증을 실행한다.

## 검토한 대안

- 기존 macOS hosted 잡을 두면 Linux 행렬과 별도로 Python 3.13 검사를 한 번 더 실행한다.
