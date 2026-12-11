"""style pack 을 읽는다. 기계 표지(ASCII 키) ↔ 사람에게 보이는 표시 문자열."""

from __future__ import annotations

import functools
import tomllib

from . import REPO_ROOT
from .markdown import normalize_title

DEFAULT_PACK = "ko-ste-lite"


@functools.lru_cache(maxsize=None)
def load(pack: str = DEFAULT_PACK) -> dict:
    path = REPO_ROOT / "styles" / pack / "pack.toml"
    if not path.exists():
        raise ValueError(f"style pack 이 없다: {pack}")
    return tomllib.loads(path.read_text(encoding="utf-8"))


def all_packs() -> list[str]:
    return sorted(p.name for p in (REPO_ROOT / "styles").iterdir() if (p / "pack.toml").exists())


def section_aliases(contract: str, packs: list[str] | None = None) -> dict[str, str]:
    """정규화한 절 제목 → 절 키. 절 키 자체와 모든 팩의 표시 문자열을 받는다."""
    out: dict[str, str] = {}
    for pack in packs or all_packs():
        for key, title in load(pack).get("sections", {}).get(contract, {}).items():
            out[normalize_title(title)] = key
            out[normalize_title(key)] = key
    return out


def column_aliases(packs: list[str] | None = None, contract: str | None = None) -> dict[str, str]:
    """정규화한 표 머리 → 열 키.

    `[columns]` 의 공통 표시 문자열을 먼저 쓰고, contract 를 주면 `[columns.<contract>]` 가 덮어쓴다.
    같은 표시 문자열이 계약마다 다른 열을 뜻할 때(예: 단계 = step 또는 stage) 계약별 표가 가른다.
    """
    out: dict[str, str] = {}
    for pack in packs or all_packs():
        cols = load(pack).get("columns", {})
        for key, title in cols.items():
            if isinstance(title, str):
                out.setdefault(normalize_title(title), key)
                out[normalize_title(key)] = key
    if contract:
        for pack in packs or all_packs():
            scoped = load(pack).get("columns", {}).get(contract, {})
            if isinstance(scoped, dict):
                for key, title in scoped.items():
                    out[normalize_title(title)] = key
                    out[normalize_title(key)] = key
    return out


def label(kind: str, key: str, pack: str = DEFAULT_PACK) -> str:
    """kind = stages · routes · status · gate_kinds. 없으면 키를 그대로 돌려준다."""
    return load(pack).get(kind, {}).get(key, key)
