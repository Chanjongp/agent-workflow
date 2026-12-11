#!/usr/bin/env python3
"""agent-workflow CLI. 사용: python3 scripts/aw.py <묶음> <연산> [인자]

묶음은 scripts/awf/cli/<묶음>.py 모듈이 등록한다. 출력은 사람이 읽는 줄과 `KEY=value` 줄이다.
종료 코드: 0 성공 · 1 판정 실패(검사 불통과 등) · 2 사용 오류 · 3 충돌 · 4 범위 위반 · 5 일부 실패.
"""

from __future__ import annotations

import argparse
import importlib
import pkgutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from awf import cli as cli_pkg  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="aw", description="agent-workflow CLI")
    ap.add_argument("--profile", help="profile.toml 경로(기본: 현재 폴더에서 위로 .agent-workflow/profile.toml)")
    sub = ap.add_subparsers(dest="group", required=True)
    for mod in sorted(pkgutil.iter_modules(cli_pkg.__path__), key=lambda m: m.name):
        if mod.name.startswith("_"):
            continue
        module = importlib.import_module(f"awf.cli.{mod.name}")
        module.register(sub)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
