#!/usr/bin/env python3
"""호환성 기준선을 만든다. 사용: python3 scripts/compat-snapshot.py <git ref> [--note <한 줄>]

<ref> 시점의 계약 정상 예시 · 샘플 profile · 샘플 보드 상태를 tests/compat/baseline/ 에 그대로 복사한다.
tests/test_compat.py 가 이 기준선을 지금 코드로 검사한다([ADR 0020](../docs/adr/0020-python-support-and-ci.md)).

릴리스 태그를 붙인 뒤 그 태그로 다시 만든다. 기준선 폴더는 통째로 바꾼다.
종료 코드: 0 성공 · 2 사용 오류(ref 를 모름, git 실패).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASELINE = REPO / "tests" / "compat" / "baseline"
# 기준선에 담는 경로(저장소 기준). 앞부분이 맞는 파일을 모두 담는다.
INCLUDE = (
    ("contracts/", "/v1/examples/valid/"),
    ("examples/sample-project/.agent-workflow/profile.toml", ""),
    ("examples/sample-board/state/", ""),
)


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True).stdout


def wanted(path: str) -> bool:
    return any(path.startswith(head) and tail in path for head, tail in INCLUDE)


def main() -> int:
    ap = argparse.ArgumentParser(description="호환성 기준선을 만든다")
    ap.add_argument("ref")
    ap.add_argument("--note", default="", help="SOURCE 에 남길 한 줄(예: 공개 전 기준선)")
    args = ap.parse_args()
    try:
        commit = git("rev-parse", "--verify", f"{args.ref}^{{commit}}").decode().strip()
        files = [p for p in git("ls-tree", "-r", "--name-only", commit).decode().splitlines() if wanted(p)]
    except subprocess.CalledProcessError as e:
        print(f"git 실패: {e.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return 2
    if not files:
        print(f"{args.ref} 에 담을 파일이 없다", file=sys.stderr)
        return 2
    if BASELINE.exists():
        shutil.rmtree(BASELINE)
    for rel in files:
        dest = BASELINE / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(git("show", f"{commit}:{rel}"))
    lines = [f"ref = {args.ref}", f"commit = {commit}"]
    if args.note:
        lines.append(f"note = {args.note}")
    (BASELINE / "SOURCE").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"BASELINE={BASELINE.relative_to(REPO)}")
    print(f"REF={args.ref}")
    print(f"COMMIT={commit}")
    print(f"FILES={len(files)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
