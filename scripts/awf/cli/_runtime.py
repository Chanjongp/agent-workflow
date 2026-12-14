"""런타임 어댑터 CLI 묶음(agents · context-usage · hook)이 함께 쓰는 도구.

어댑터는 이름으로만 고른다. `--runtime` 인자 → 계층 설정 → `runtime.targets`의 첫 값 순서다.
"""

from __future__ import annotations

from pathlib import Path

from .. import adapters, roles
from .. import profile as profile_mod


def add_runtime_arg(p) -> None:
    p.add_argument("--runtime", help="런타임 어댑터 이름(기본: 계층 설정 또는 runtime.targets 의 첫 값)")


def load_profile_optional(args, start: Path | None = None) -> dict | None:
    """profile 을 찾으면 읽고, 없으면 None. 찾았는데 검사에 실패하면 ProfileError."""
    explicit = getattr(args, "profile", None)
    try:
        path = profile_mod.find(explicit, start=start)
    except profile_mod.ProfileError:
        return None
    if not path.is_file():
        raise profile_mod.ProfileError(f"profile 파일이 없다: {path}")
    return profile_mod.load(path)


def runtime_module(args, prof: dict | None, *, layer: str | None = None, instance: str | None = None):
    name = getattr(args, "runtime", None)
    if not name and prof and instance:
        name = roles.instance_runtime(prof, instance)
    return adapters.load_runtime(name or profile_mod.runtime_for(prof or {}, layer))
