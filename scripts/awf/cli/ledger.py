"""aw ledger — ledger/v1 단계 기록 표. 로직은 awf.ledger."""

from __future__ import annotations

import os

from .. import ledger as ledger_mod
from ._util import emit, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("ledger", help="단계 기록(ledger/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("add", help="단계 기록 한 줄")
    o.add_argument("key")
    o.add_argument("--stage", required=True)
    o.add_argument("--status", required=True)
    o.add_argument("--summary", required=True)
    o.add_argument("--writes", action="append", default=[], help="여러 번 주면 `; ` 로 잇는다")
    o.add_argument("--next", default="-")
    o.add_argument("--run-key")
    o.set_defaults(func=guarded(run_add))

    o = ops.add_parser("show", help="ledger 표")
    o.add_argument("key")
    o.set_defaults(func=guarded(run_show))


def run_add(args) -> int:
    prof = load_profile(args, slug=args.key)
    path = ledger_mod.add(prof, args.key, stage=args.stage, status=args.status, summary=args.summary,
                          writes=args.writes or "-", next_step=args.next,
                          run_key=args.run_key or os.environ.get("AW_RUN_KEY"))
    emit(ledger=path)
    return 0


def run_show(args) -> int:
    print(ledger_mod.show(load_profile(args, slug=args.key), args.key), end="")
    return 0
