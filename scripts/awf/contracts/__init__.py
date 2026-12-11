"""계약별 검증기 모음. 각 모듈은 `validate(text: str) -> list[str]` 를 제공한다(빈 목록이면 통과)."""

from __future__ import annotations

import importlib
from pathlib import Path

NAMES = [
    "spec", "work-item", "plan", "role-input", "stage-report", "decision", "gate",
    "dispatch", "state", "handoff", "ledger", "guard-policy", "profile",
]


def module_name(contract: str) -> str:
    return contract.replace("-", "_")


def available() -> list[str]:
    here = Path(__file__).parent
    return [n for n in NAMES if (here / f"{module_name(n)}.py").exists()]


def validate_text(contract: str, text: str) -> list[str]:
    if contract not in NAMES:
        return [f"모르는 계약: {contract}"]
    try:
        mod = importlib.import_module(f"{__name__}.{module_name(contract)}")
    except ModuleNotFoundError:
        return [f"{contract} 검증기가 아직 없다"]
    return mod.validate(text)


def validate_file(contract: str, path: str | Path) -> list[str]:
    return validate_text(contract, Path(path).read_text(encoding="utf-8"))
