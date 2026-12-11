"""aw slots — 판단 슬롯 사용 수(limits.judgment_slots). 항목마다 가장 최근 러너 Task 하나만 본다.
approval · security · merge · verify-skip 게이트만 기다리는 항목은 세지 않는다. exempt 항목은 판단 게이트
(decision · input · review · design)가 pending 인 동안만 센다. 로직은 awf.backend_base.BackendBase.slots."""

from __future__ import annotations

from ._ops import add_session, backend, op
from ._util import emit


def register(sub) -> None:
    p = sub.add_parser("slots", help="판단 슬롯 사용 수")
    p.add_argument("--run", help="기본: 지금 Run(세션을 모르면 모든 Run)")
    add_session(p)
    p.set_defaults(func=op(run_slots))


def run_slots(args) -> int:
    emit(**backend(args).slots(args.run))
    return 0
