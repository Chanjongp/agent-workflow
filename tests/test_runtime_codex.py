"""Codex 어댑터의 테스트를 기본 검사에 넣는다."""

import importlib.util

import _path  # noqa: F401
from awf import REPO_ROOT


def load_tests(loader, standard_tests, pattern):
    path = REPO_ROOT / "adapters" / "runtime" / "codex" / "tests" / "integration.py"
    spec = importlib.util.spec_from_file_location("aw_runtime_tests_codex", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return loader.loadTestsFromModule(module)
