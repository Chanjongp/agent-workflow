"""어댑터 모듈을 이름으로 불러온다.

어댑터 폴더 이름에 하이픈이 있어(`adapters/runtime/claude-code/`) import 문으로 부를 수 없다.
그래서 `importlib.util.spec_from_file_location` 으로 `adapters/<종류>/<이름>/adapter.py` 를 불러온다.
core 코드는 어댑터를 이름으로 고르기만 하고, 도구 전용 명령 · 플래그 · 경로는 어댑터 안에 둔다.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from types import ModuleType

from . import REPO_ROOT

ADAPTERS_DIR = REPO_ROOT / "adapters"
ENTRY = "adapter.py"
_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class AdapterError(LookupError):
    pass


def names(kind: str) -> list[str]:
    """그 종류에서 구현 파일이 있는 어댑터 이름 목록."""
    root = ADAPTERS_DIR / kind
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if (p / ENTRY).is_file())


def load(kind: str, name: str) -> ModuleType:
    if not _NAME_RE.match(kind or "") or not _NAME_RE.match(name or ""):
        raise AdapterError(f"어댑터 이름 꼴이 아니다: {kind}/{name}")
    module_name = f"awf_adapter_{kind}_{name.replace('-', '_')}"
    if module_name in sys.modules:
        return sys.modules[module_name]
    path = ADAPTERS_DIR / kind / name / ENTRY
    if not path.is_file():
        have = ", ".join(names(kind)) or "없음"
        raise AdapterError(f"{kind} 어댑터 {name} 의 구현이 없다(구현된 것: {have})")
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


def load_runtime(name: str) -> ModuleType:
    return load("runtime", name)
