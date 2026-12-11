"""aw health — 생존 감시. backend/v1 읽기 연산과 전달물 상태만 읽고 아무것도 고치지 않는다. 로직은 awf.health.

한 번: 발견 줄 `<발견> <ID> key=value …` 뒤 끝 줄 `HEALTH=ok` 또는 `HEALTH=findings <n>`. 발견이 있어도 종료 0 이다.
--watch: 처음 보는 발견이 나올 때까지 --interval 마다 점검한다. 끝 줄 `HEALTH_WATCH=<값>`(awf.health 감시 절). 종료 0.
"""

from __future__ import annotations

from .. import health
from ._ops import add_session, backend, op
from ._util import emit, emit_json


def register(sub) -> None:
    p = sub.add_parser("health", help="생존 감시 한 번(STALLED · UNGATED_ASK · ANSWER_UNSENT · MERGED_OPEN · CLOSED_OPEN)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--watch", action="store_true", help="감시: 처음 보는 발견이 나오면 그 줄과 HEALTH_WATCH=found 를 내고 끝난다")
    p.add_argument("--interval", type=int, help="감시 간격(초, 기본 limits.watch_interval_s)")
    p.add_argument("--max-minutes", type=int, help="감시 상한(분, 기본 limits.watch_max_min)")
    p.add_argument("--no-coordinator-check", action="store_true",
                   help="코디네이터가 바뀌어도 감시를 이어 간다(시험할 때)")
    add_session(p)
    p.set_defaults(func=op(run_health))


def run_health(args) -> int:
    b = backend(args)
    if args.watch:
        limits = b.prof.get("limits") or {}
        interval = args.interval if args.interval is not None else int(limits.get("watch_interval_s", health.DEFAULT_INTERVAL_S))
        max_minutes = args.max_minutes if args.max_minutes is not None else int(limits.get("watch_max_min", health.DEFAULT_MAX_MINUTES))
        health.watch(b.prof, lambda: backend(args), interval=interval, max_minutes=max_minutes,
                     coordinator_check=not args.no_coordinator_check)
        return 0
    out = health.check(b.prof, b)
    if args.json:
        emit_json(out)
        return 0
    for f in out["findings"]:
        print(health.line(f))
    if out["unchecked"]:
        emit(UNCHECKED=sorted(set(out["unchecked"])))
    emit(HEALTH="ok" if out["health"] == "ok" else f"findings {out['count']}")
    return 0
