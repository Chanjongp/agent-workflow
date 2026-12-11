"""agent-workflow 의 표준 라이브러리 구현.

계약(contracts/)을 검증하고, inline 오케스트레이터 · local 트래커 · 상태 · 기록 연산을 제공한다.

지원 Python: 최소 3.11, 공식 3.13([ADR 0020](../../docs/adr/0020-python-support-and-ci.md)).
이 파일은 3.11 보다 낮은 판에서도 읽혀야 한다. 낮은 판이면 하위 모듈을 불러오기 전에 안내하고 끝낸다.
"""

import sys
from pathlib import Path

MIN_PYTHON = (3, 11)
OFFICIAL_PYTHON = (3, 13)


def python_supported(version=None) -> bool:
    return tuple((version or sys.version_info)[:2]) >= MIN_PYTHON


if not python_supported():
    sys.stderr.write(
        "agent-workflow 는 Python %d.%d 이상이 필요하다(공식 %d.%d). 지금 실행 파일: %s (%d.%d).\n"
        "python3.13 처럼 판을 붙인 실행 파일로 다시 실행한다.\n"
        % (*MIN_PYTHON, *OFFICIAL_PYTHON, sys.executable, *sys.version_info[:2])
    )
    raise SystemExit(2)

REPO_ROOT = Path(__file__).resolve().parents[2]
# 런타임 플러그인 이름. 플러그인 매니페스트의 name 과 같아야 한다(tests/test_plugin_manifests.py).
PLUGIN_NAME = "agent-workflow"
