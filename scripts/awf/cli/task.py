"""aw task — Task 만들기 · 상태 바꾸기 · 목록, 워커 기록(start · show · release · read). 로직은 profile 이 고른 백엔드(awf.backend_base.backend_class).

inline 은 워커를 따로 띄우지 않는다. `task start` 는 워커 기록을 만들고 `RUN_HERE=yes` 를 낸다.
부른 세션이 Task spec(기동 명세)으로 러너를 바로 시작한다.

`task create --spec` 이 기동 명세(첫 줄 `ROUTE:`)면 만든 Task ID 를 `TASK:` 줄로 넣고 dispatch/v1 로 검증한다.
파일로 받았으면 그 파일도 같은 글로 다시 쓴다(러너가 그 파일로 시작한다).
"""

from __future__ import annotations

from pathlib import Path

from .. import fsutil
from ..backend_base import is_launch_spec
from ._ops import add_session, backend, op, read_text
from ._util import emit, emit_json


def register(sub) -> None:
    p = sub.add_parser("task", help="inline 오케스트레이터 Task · 워커(backend/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("create", help="Task 를 만든다(만든 뒤에는 status · result 만 바뀐다)")
    o.add_argument("--item", required=True)
    o.add_argument("--stage", required=True, help="analyze · run · direct · approval · security · merge · stall · environment · gate")
    o.add_argument("--title")
    o.add_argument("--spec", help="기동 명세(dispatch/v1, TASK 줄은 넣어 준다) 또는 질문 · 카드 파일. - 는 표준 입력")
    o.add_argument("--status", choices=["ready", "pending", "blocked"])
    o.add_argument("--exempt", action="store_true", help="판단 슬롯에서 뺀다")
    o.add_argument("--due", help="YYYY-MM-DD")
    o.add_argument("--retry-task", dest="retry_task", help="다시 하려고 만든 Task 면 앞 Task ID")
    o.add_argument("--handoff-n", type=int, default=0)
    o.add_argument("--plan-round", type=int)
    o.add_argument("--change")
    o.add_argument("--run")
    o.add_argument("--op-key")
    add_session(o)
    o.set_defaults(func=op(run_create))

    o = ops.add_parser("update", help="status · result 만 바꾼다(끝난 Task 의 status 는 종료 3)")
    o.add_argument("task")
    o.add_argument("pairs", nargs="+", metavar="KEY=VALUE")
    add_session(o)
    o.set_defaults(func=op(run_update))

    o = ops.add_parser("list", help="Task 목록(기본: 지금 Run)")
    o.add_argument("--status", help="쉼표 목록")
    o.add_argument("--item")
    o.add_argument("--stage")
    o.add_argument("--run")
    o.add_argument("--all", action="store_true", help="모든 Run")
    o.add_argument("--json", action="store_true")
    add_session(o)
    o.set_defaults(func=op(run_list))

    o = ops.add_parser("start", help="워커 기록을 만들고 Task 를 dispatched 로(같은 세션이 러너가 된다)")
    o.add_argument("task")
    o.add_argument("--op-key")
    add_session(o)
    o.set_defaults(func=op(run_start))

    o = ops.add_parser("show", help="Task 와 가장 최근 워커(liveness 포함)")
    o.add_argument("task")
    add_session(o)
    o.set_defaults(func=op(run_show))

    o = ops.add_parser("release", help="끝난 워커를 놓았다고 적는다")
    o.add_argument("worker")
    add_session(o)
    o.set_defaults(func=op(run_release))

    o = ops.add_parser("read", help="워커 출력 끝부분(inline: Task spec 의 WORK_DIR 의 ledger 끝)")
    o.add_argument("worker")
    o.add_argument("--lines", type=int, default=80)
    add_session(o)
    o.set_defaults(func=op(run_read))


def run_create(args) -> int:
    spec = read_text(args.spec) if args.spec else ""
    b = backend(args)
    out = b.task_create(
        item=args.item, stage=args.stage, title=args.title, spec=spec, run=args.run, status=args.status,
        exempt=args.exempt, due=args.due, handoff_n=args.handoff_n, retry_of=args.retry_task,
        plan_round=args.plan_round, change=args.change, op_key=args.op_key)
    emit(**out)
    if spec and args.spec != "-" and is_launch_spec(spec):
        stored = b.task_get(out["TASK"]).get("spec") or ""
        path = Path(args.spec).expanduser()
        try:
            if stored and path.read_text(encoding="utf-8") != stored:
                fsutil.atomic_write(path, stored)
        except OSError as exc:
            emit(ERROR="spec-write", REASON=f"Task 는 만들었고 명세 파일을 다시 쓰지 못했다: {exc}")
            return 5
        emit(SPEC=str(path))
    return 0


def run_update(args) -> int:
    values: dict[str, str] = {}
    for pair in args.pairs:
        key, sep, value = pair.partition("=")
        if not sep or key not in ("status", "result"):
            emit(ERROR="usage", REASON=f"status=… · result=… 만 바꾼다: {pair}")
            return 2
        values[key] = value
    emit(**backend(args).task_update(args.task, status=values.get("status"), result=values.get("result")))
    return 0


def run_list(args) -> int:
    rows = backend(args).task_list(run=args.run, status=args.status, item=args.item, stage=args.stage,
                                   all_runs=args.all)
    if args.json:
        emit_json(rows)
        return 0
    print("| task | run | item | stage | status | exempt | due | result | title |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for t in rows:
        print(f"| {t['id']} | {t.get('run', '')} | {t.get('item', '')} | {t.get('stage', '')} | {t.get('status', '')} "
              f"| {'yes' if t.get('exempt') else ''} | {t.get('due') or ''} | {t.get('result') or ''} | {t.get('title', '')} |")
    emit(COUNT=len(rows))
    return 0


def run_start(args) -> int:
    emit(**backend(args).worker_start(args.task, op_key=args.op_key))
    return 0


def run_show(args) -> int:
    b = backend(args)
    emit_json({"task": b.task_get(args.task), "worker": b.worker_show(task=args.task)})
    return 0


def run_release(args) -> int:
    emit(**backend(args).worker_release(args.worker))
    return 0


def run_read(args) -> int:
    text = backend(args).worker_read(args.worker, args.lines)
    if text:
        print(text)
    return 0
