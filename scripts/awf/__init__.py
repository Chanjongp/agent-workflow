"""agent-workflow 의 표준 라이브러리 구현.

계약(contracts/)을 검증하고, inline 오케스트레이터 · local 트래커 · 상태 · 기록 연산을 제공한다.
"""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
