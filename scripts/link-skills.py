#!/usr/bin/env python3
"""skills/ 아래 스킬을 대상 프로젝트의 스킬 폴더에 심볼릭 링크로 연결한다.

사용:
  python3 scripts/link-skills.py <대상 프로젝트> [--runtime claude-code|codex|all] [--dry-run] [--unlink]

- claude-code: <대상>/.claude/skills/<스킬>
- codex:       <대상>/.agents/skills/<스킬>   (Codex 가 현재 폴더에서 저장소 루트까지 찾는 위치)

이미 같은 이름의 링크가 이 저장소를 가리키면 건너뛴다. 다른 파일 · 폴더가 있으면 덮지 않고 멈춘다.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILLS = REPO / "skills"
TARGET_DIRS = {"claude-code": Path(".claude") / "skills", "codex": Path(".agents") / "skills"}


def skill_dirs() -> list[Path]:
    return sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").is_file())


def main() -> int:
    ap = argparse.ArgumentParser(description="skills/ 를 대상 프로젝트 스킬 폴더에 연결한다")
    ap.add_argument("target")
    ap.add_argument("--runtime", choices=[*TARGET_DIRS, "all"], default="claude-code")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--unlink", action="store_true", help="이 저장소를 가리키는 링크만 지운다")
    args = ap.parse_args()

    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        print(f"대상 폴더가 없다: {target}", file=sys.stderr)
        return 2
    runtimes = list(TARGET_DIRS) if args.runtime == "all" else [args.runtime]
    conflicts = 0
    for rt in runtimes:
        dest_root = target / TARGET_DIRS[rt]
        for src in skill_dirs():
            dest = dest_root / src.name
            points_here = dest.is_symlink() and dest.resolve() == src.resolve()
            if args.unlink:
                if points_here:
                    print(f"unlink {dest}")
                    if not args.dry_run:
                        dest.unlink()
                continue
            if points_here:
                print(f"skip   {dest} (이미 연결됨)")
                continue
            if dest.exists() or dest.is_symlink():
                print(f"충돌   {dest} — 다른 파일이 있어 건너뛴다", file=sys.stderr)
                conflicts += 1
                continue
            print(f"link   {dest} -> {src}")
            if not args.dry_run:
                dest_root.mkdir(parents=True, exist_ok=True)
                dest.symlink_to(src, target_is_directory=True)
    return 1 if conflicts else 0


if __name__ == "__main__":
    sys.exit(main())
