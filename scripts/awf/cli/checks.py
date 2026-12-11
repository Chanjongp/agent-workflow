"""aw checks gate <key> <보고 파일> — implement 보고의 CHECKS 를 profile [[checks]] 와 대조한다. 로직은 awf.runner.

상태 · ledger 는 고치지 않는다(되돌림 회차는 러너가 aw state incr 로 올린다).
통과하면 ship 입력용 CHECKS_GATE 를 <work_dir>/checks-gate.txt 에 쓴다(GATE_FILE). 종료 코드: 0 pass · 1 fail · blocked.
"""

from __future__ import annotations

from pathlib import Path

from .. import runner
from ._util import emit, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("checks", help="검사 게이트")
    ops = p.add_subparsers(dest="op", required=True)
    o = ops.add_parser("gate", help="CHECKS 대조")
    o.add_argument("key")
    o.add_argument("file")
    o.add_argument("--changed", help="바뀐 파일 목록 파일(한 줄에 하나). 없으면 보고 ARTIFACTS 의 changed=")
    o.set_defaults(func=guarded(run_gate))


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
