"""aw run — Run 열기 · 코디네이터 넘기기(세대 +1) · 지금 Run · 목록. 로직은 profile 이 고른 백엔드(awf.backend_base.backend_class)."""

from __future__ import annotations

from ._ops import add_session, backend, op
from ._util import emit, emit_json


def register(sub) -> None:
    p = sub.add_parser("run", help="inline 오케스트레이터 Run(backend/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("open", help="새 Run 을 열고 이 세션을 코디네이터로 묶는다")
    o.add_argument("--title", help="objective 에 붙일 한 줄(앞에 project.name 이 붙는다)")
    o.add_argument("--objective", help="objective 전체(첫 낱말이 project.name 이 아니면 붙인다)")
    o.add_argument("--force", action="store_true", help="다른 세션의 열린 Run 이 있어도 연다")
    o.add_argument("--op-key")
    add_session(o)
    o.set_defaults(func=op(run_open))

    o = ops.add_parser("use", help="코디네이터를 이 세션으로 바꾼다(세대 +1)")
    o.add_argument("run")
    add_session(o)
    o.set_defaults(func=op(run_use))

    o = ops.add_parser("current", help="이 세션이 코디네이터인 Run")
    add_session(o)
    o.set_defaults(func=op(run_current))

    o = ops.add_parser("list", help="Run 목록(--open: 열린 일이 있는 Run 을 고를 순서로)")
    o.add_argument("--open", action="store_true")
    o.add_argument("--json", action="store_true")
    add_session(o)
    o.set_defaults(func=op(run_list))

    o = ops.add_parser("counts", help="Run 마다 열린 Task · pending 게이트 수(JSON)")
    o.add_argument("--run")
    add_session(o)
    o.set_defaults(func=op(run_counts))


def run_open(args) -> int:
    emit(**backend(args).run_open(args.objective, title=args.title, force=args.force, op_key=args.op_key))
    return 0


def run_use(args) -> int:
    emit(**backend(args).run_use(args.run))
    return 0


def run_current(args) -> int:
    emit(**backend(args).run_current())
    return 0


def run_list(args) -> int:
    b = backend(args)
    rows = b.run_list_open() if args.open else b.run_list()
    if args.json:
        emit_json(rows)
        return 0
    if args.open:
        print("| run | objective | open_tasks | dispatched | pending_gates | ask_gates | latest_task |")
        print("| --- | --- | --- | --- | --- | --- | --- |")
        for r in rows:
            print(f"| {r['run']} | {r['objective']} | {r['open_tasks']} | {r['dispatched']} | {r['pending_gates']} "
                  f"| {r['ask_gates']} | {r['latest_task']} |")
    else:
        print("| run | objective | generation | open_tasks | pending_gates | mine |")
        print("| --- | --- | --- | --- | --- | --- |")
        for r in rows:
            print(f"| {r['run']} | {r['objective']} | {r['generation']} | {r['open_tasks']} | {r['pending_gates']} "
                  f"| {'yes' if r['mine'] else 'no'} |")
    emit(COUNT=len(rows))
    return 0


def run_counts(args) -> int:
    emit_json(backend(args).run_open_counts(args.run))
    return 0
