#!/usr/bin/env python3
"""계약 검증기. 사용: python3 scripts/validate.py <계약> <파일> [<파일> ...]

종료 코드: 0 모두 통과 · 1 위반 있음 · 2 사용 오류.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from awf import contracts  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__)
        print("계약:", ", ".join(contracts.available()))
        return 2
    name, files = argv[0], argv[1:]
    bad = 0
    for f in files:
        errors = contracts.validate_file(name, f)
        if errors:
            bad += 1
            print(f"FAIL {f}")
            for e in errors:
                print(f"  - {e}")
        else:
            print(f"OK   {f}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
