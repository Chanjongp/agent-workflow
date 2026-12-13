"""aw status — 러너 상태와 감독이 기다리는 항목."""

from .. import progress
from ._ops import backend
from ._util import emit, emit_json, guarded


def register(sub):
    p = sub.add_parser("status", help="러너 상태와 감독의 Task · 판정 이력을 함께 본다")
    p.add_argument("key")
    p.add_argument("--run")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=guarded(run))


def run(args):
    out = progress.snapshot(backend(args), args.key, args.run)
    if args.json:
        emit_json(out)
    else:
        runner = out["runner"]
        emit(current=out["current"], runner=f"{runner['stage']}/{runner['status']}",
             change=runner["change_ref"], verified=runner["verified_sha"])
        for t in out["active_tasks"]:
            print(f"TASK {t['run']} {t['id']} {t['stage']} {t['status']} {t['result'] or ''}")
        for row in out["history"]:
            print(f"{row['at']} {row['source']} {row.get('kind') or row.get('question_id')} "
                  f"{row['status']} {row['resolution'] or ''}")
    return 0
