"""claude-code 런타임 어댑터 테스트를 어댑터 폴더에서 불러 돌린다.

도구 전용 이름(훅 입력 필드 · 환경 변수 · 도구 이름)은 adapters/ 밖에 쓰지 않는다.
그래서 테스트 본문은 adapters/runtime/claude-code/tests/ 에 두고, 이 파일은 discover 가 찾게만 한다.
"""

import importlib.util
import sys

import _path  # noqa: F401
from awf import REPO_ROOT

ADAPTER_TESTS = REPO_ROOT / "adapters" / "runtime" / "claude-code" / "tests"


def load_tests(loader, standard_tests, pattern):
    for path in sorted(ADAPTER_TESTS.glob("test_*.py")):
        name = f"aw_runtime_tests_{path.stem}"
        module = sys.modules.get(name)
        if module is None:
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
        standard_tests.addTests(loader.loadTestsFromModule(module))
    return standard_tests
