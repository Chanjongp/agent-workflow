"""런타임 플러그인 설치와 프로젝트 링크 설치가 겹치는지 본다(ADR 0019 의 4번, ADR 0021).

런타임마다 설치 기록을 읽는 법은 `adapters/runtime/<이름>/plugin.py` 의 `installs(target, plugin)` 가 맡는다.
그 파일이 없는 런타임은 찾지 않는다.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

from . import PLUGIN_NAME, REPO_ROOT

RUNTIME_DIR = REPO_ROOT / "adapters" / "runtime"
# 프로젝트 링크 설치가 스킬을 두는 곳(scripts/link-skills.py 와 같다).
LINK_DIRS = {"claude-code": Path(".claude") / "skills", "codex": Path(".agents") / "skills"}


def _module(runtime: str) -> ModuleType | None:
    path = RUNTIME_DIR / runtime / "plugin.py"
    if not path.is_file():
        return None
    name = f"awf_runtime_plugin_{runtime.replace('-', '_')}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def installs(runtime: str, target: str | os.PathLike, env: dict | None = None) -> list[str]:
    """그 런타임에 이 워크플로가 플러그인으로 켜져 있으면 설치 설명 목록. 모르면 빈 목록."""
    mod = _module(runtime)
    if mod is None:
        return []
    try:
        return list(mod.installs(target, PLUGIN_NAME, env=env))
    except Exception:  # noqa: BLE001 — 설치 기록을 못 읽으면 겹침을 알리지 못할 뿐이다
        return []


def skill_names() -> list[str]:
    root = REPO_ROOT / "skills"
    return sorted(p.name for p in root.iterdir() if (p / "SKILL.md").is_file())


def linked(runtime: str, target: str | os.PathLike) -> list[str]:
    """대상 프로젝트에 링크(또는 같은 이름 폴더)로 있는 이 워크플로의 스킬 이름."""
    rel = LINK_DIRS.get(runtime)
    if rel is None:
        return []
    base = Path(target).expanduser() / rel
    return [name for name in skill_names() if (base / name / "SKILL.md").is_file()]


def dual(runtimes: list[str], target: str | os.PathLike, env: dict | None = None) -> list[str]:
    """플러그인과 링크가 함께 있는 런타임마다 `<런타임>:<설치>` 한 줄."""
    out = []
    for rt in runtimes:
        if linked(rt, target):
            out += [f"{rt}:{i}" for i in installs(rt, target, env=env)]
    return out
