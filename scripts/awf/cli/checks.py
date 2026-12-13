"""aw checks gate <key> <보고 파일> — implement 보고의 CHECKS 를 profile [[checks]] 와 대조한다. 로직은 awf.runner.

상태 · ledger 는 고치지 않는다(되돌림 회차는 러너가 aw state incr 로 올린다).
통과하면 ship 입력용 CHECKS_GATE 를 <work_dir>/checks-gate.txt 에 쓴다(GATE_FILE). 종료 코드: 0 pass · 1 fail · blocked.
"""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from .. import runner
from ._util import emit, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("checks", help="검사 게이트")
    ops = p.add_subparsers(dest="op", required=True)
    o = ops.add_parser("compare", help="같은 검사의 기준 · 현재 진단을 줄 단위로 대조한다")
    o.add_argument("baseline")
    o.add_argument("current")
    o.add_argument("--baseline-root")
    o.add_argument("--current-root")
    o.set_defaults(func=guarded(run_compare))

    o = ops.add_parser("gate", help="CHECKS 대조")
    o.add_argument("key")
    o.add_argument("file")
    o.add_argument("--changed", help="바뀐 파일 목록 파일(한 줄에 하나). 없으면 보고 ARTIFACTS 의 changed=")
    o.set_defaults(func=guarded(run_gate))


def _diagnostics(file, root):
    prefix = str(Path(root).resolve()) + "/" if root else ""
    return Counter(line.removeprefix(prefix).removeprefix("./")
                   for raw in Path(file).read_text(encoding="utf-8").splitlines() if (line := raw.strip()))


def _align(old, before, after):
    """파일과 진단이 같아도 바뀐 소스 줄의 오류는 기존 오류로 상계하지 않는다."""
    roots = [Path(r).resolve(strict=True) for r in (before, after)]
    mappings = {}
    aligned = Counter()
    for line, count in old.items():
        match = re.fullmatch(r"(.+?):([1-9][0-9]*):(.+)", line)
        if not match:
            aligned[line] += count
            continue
        name, number, message = match.groups()
        if name not in mappings:
            paths = [(root / name).resolve() for root in roots]
            if any(not path.is_relative_to(root) for path, root in zip(paths, roots)):
                raise ValueError("진단 경로가 루트 밖이다")
            if not paths[0].is_file():
                raise ValueError("기준 파일을 찾을 수 없다")
            a = paths[0].read_text(encoding="utf-8").splitlines()
            b = paths[1].read_text(encoding="utf-8").splitlines() if paths[1].is_file() else []
            blocks = SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
            mappings[name] = {i + k + 1: j + k + 1 for i, j, size in blocks for k in range(size)}
        position = mappings[name].get(int(number))
        aligned[f"{name}:{position}:{message}" if position else (line, None)] += count
    return aligned


def run_compare(args):
    try:
        old = _diagnostics(args.baseline, args.baseline_root)
        new = _diagnostics(args.current, args.current_root)
        if bool(args.baseline_root) != bool(args.current_root):
            raise ValueError("두 루트가 모두 필요하다")
        if args.baseline_root:
            old = _align(old, args.baseline_root, args.current_root)
    except (OSError, ValueError):
        emit(error="diagnostics-unreadable")
        return 2
    added = new - old
    emit(baseline=old.total(), current=new.total(), existing=(old & new).total(),
         resolved=(old - new).total(), new=added.total())
    return int(bool(added))


def run_gate(args) -> int:
    changed = None
    if args.changed:
        changed = [ln.strip() for ln in Path(args.changed).read_text(encoding="utf-8").splitlines() if ln.strip()]
    out = runner.checks_gate(load_profile(args, slug=args.key), args.key,
                             Path(args.file).read_text(encoding="utf-8"), changed)
    emit(gate=out["gate"], missing=out["missing"], failed=out["failed"])
    extra = {k: out[k] for k in ("blocked", "applicable", "changed", "rollback_input", "gate_file")}
    emit(**{k: v for k, v in extra.items() if v not in (None, "", [])})
    return 0 if out["gate"] == "pass" else 1
