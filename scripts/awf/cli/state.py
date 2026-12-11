"""aw state — state/v1 상태 파일(러너만 쓰기). 로직은 awf.state.

쓰기 연산(set · incr · append · done)은 --run-key 또는 환경변수 AW_RUN_KEY 를 주면 owner 와 대조한다(다르면 종료 3).
"""

from __future__ import annotations

import json
import os

from .. import state as state_mod
from ._util import emit, fail, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("state", help="상태 파일(state/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("init", help="상태를 만든다(다른 실행이 쥐고 있으면 종료 3)")
    o.add_argument("key")
    o.add_argument("--route", required=True, choices=state_mod.ROUTES)
    o.add_argument("--item")
    o.add_argument("--title")
    o.add_argument("--request-file")
    o.add_argument("--run-key")
    o.add_argument("--force", action="store_true", help="다른 실행의 소유를 가져온다")
    o.set_defaults(func=guarded(run_init))

    o = ops.add_parser("get", help="값 읽기(점 경로)")
    o.add_argument("key")
    o.add_argument("path", nargs="?")
    o.set_defaults(func=guarded(run_get))

    o = ops.add_parser("set", help="값 쓰기(JSON 리터럴이면 해석)")
    o.add_argument("key")
    o.add_argument("pairs", nargs="+", metavar="PATH=VALUE")
    o.add_argument("--run-key")
    o.set_defaults(func=guarded(run_set))

    o = ops.add_parser("incr", help="되돌림 회차 +1 과 상한 판정")
    o.add_argument("key")
    o.add_argument("path", metavar="rollbacks.<키>")
    o.add_argument("--run-key")
    o.set_defaults(func=guarded(run_incr))

    o = ops.add_parser("append", help="목록에 더하기")
    o.add_argument("key")
    o.add_argument("path")
    o.add_argument("value")
    o.add_argument("--run-key")
    o.set_defaults(func=guarded(run_append))

    o = ops.add_parser("list", help="상태 목록")
    o.set_defaults(func=guarded(run_list))

    o = ops.add_parser("resume", help="소유를 이 실행으로 가져온다")
    o.add_argument("key")
    o.add_argument("--run-key")
    o.add_argument("--force", action="store_true")
    o.set_defaults(func=guarded(run_resume))

    o = ops.add_parser("done", help="stage=done, finished_at, 소유 풀기")
    o.add_argument("key")
    o.add_argument("--run-key")
    o.set_defaults(func=guarded(run_done))

    o = ops.add_parser("path", help="상태 파일 경로")
    o.add_argument("key")
    o.set_defaults(func=guarded(run_path))


def _prof(args):
    return load_profile(args, slug=getattr(args, "key", None) or "_")


def _writer(args) -> str | None:
    return getattr(args, "run_key", None) or os.environ.get("AW_RUN_KEY")


def run_init(args) -> int:
    prof = _prof(args)
    data, created = state_mod.init(prof, args.key, args.route, item=args.item, title=args.title,
                                   request_file=args.request_file, run_key=args.run_key, force=args.force)
    emit(state=state_mod.path_for(prof, args.key), work_dir=data.get("work_dir"),
         created="yes" if created else "no", owner=(data.get("owner") or {}).get("run_key"))
    return 0


def run_get(args) -> int:
    value = state_mod.get_path(state_mod.read(_prof(args), args.key), args.path)
    if isinstance(value, str):
        print(value)
    else:
        print(json.dumps(value, ensure_ascii=False, indent=2 if isinstance(value, (dict, list)) else None))
    return 0


def run_set(args) -> int:
    pairs = []
    for item in args.pairs:
        if "=" not in item:
            return fail(f"PATH=VALUE 꼴이 아니다: {item}")
        path, value = item.split("=", 1)
        pairs.append((path.strip(), state_mod.parse_value(value)))
    prof = _prof(args)
    state_mod.set_values(prof, args.key, pairs, run_key=_writer(args))
    emit(state=state_mod.path_for(prof, args.key))
    return 0


def run_incr(args) -> int:
    value, limit, over = state_mod.incr(_prof(args), args.key, args.path, run_key=_writer(args))
    emit(value=value, limit="" if limit is None else limit, over="yes" if over else "no")
    return 1 if over else 0


def run_append(args) -> int:
    count = state_mod.append(_prof(args), args.key, args.path, state_mod.parse_value(args.value),
                             run_key=_writer(args))
    emit(count=count)
    return 0


def run_list(args) -> int:
    rows = state_mod.list_states(_prof(args))
    print("| key | route | stage | status | owner | updated_at |")
    print("| --- | --- | --- | --- | --- | --- |")
    for d in rows:
        owner = (d.get("owner") or {}).get("run_key", "-")
        print(f"| {d.get('key', '-')} | {d.get('route', '-')} | {d.get('stage', '-')} | {d.get('status', '-')} "
              f"| {owner} | {d.get('updated_at', '-')} |")
    emit(count=len(rows))
    return 0


def run_resume(args) -> int:
    prof = _prof(args)
    data = state_mod.resume(prof, args.key, run_key=args.run_key, force=args.force)
    emit(state=state_mod.path_for(prof, args.key), stage=data["stage"], status=data["status"],
         owner=data["owner"]["run_key"])
    return 0


def run_done(args) -> int:
    state_mod.done(_prof(args), args.key, run_key=_writer(args))
    emit(done=args.key)
    return 0


def run_path(args) -> int:
    print(state_mod.path_for(_prof(args), args.key))
    return 0
