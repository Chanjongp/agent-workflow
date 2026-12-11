"""aw handoff — handoff/v1 인계 파일 경로 · 연쇄 인계 가드 · 검사. 로직은 awf.handoff."""

from __future__ import annotations

from .. import handoff as handoff_mod
from ._util import emit, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("handoff", help="인계 파일(handoff/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("path", help="다음 인계 파일 경로와 연쇄 인계 가드")
    o.add_argument("key", help="상태 키(감독은 Run ID)")
    o.add_argument("--scope", required=True, help="role:<stage> · runner · supervisor")
    o.add_argument("--round", help="역할 회차(기본: 상태로 계산). 후속 회차 <k>c<j> · <k>s<j> · <k>g<j> · <k>r<j>")
    o.add_argument("--followup", choices=sorted(handoff_mod.FOLLOWUP_SUFFIX),
                   help="후속 재실행 회차를 상태(followups_count)로 계산한다(implement · ship · review)")
    o.add_argument("--rotate", action="store_true", help="감독: 옛 handoff.md 를 handoff-<시각>.md 로 옮긴다")
    o.set_defaults(func=guarded(run_path))

    o = ops.add_parser("check", help="handoff/v1 계약 검사")
    o.add_argument("files", nargs="+")
    o.set_defaults(func=guarded(run_check))


def run_path(args) -> int:
    prof = load_profile(args, slug=args.key)
    archived = handoff_mod.rotate_supervisor(prof, args.key) if args.rotate and args.scope == "supervisor" else None
    info = handoff_mod.next_path(prof, args.key, args.scope, args.round, followup=args.followup)
    emit(handoff_path=info["path"], chain=info["chain"], limit="yes" if info["limit"] else "no")
    emit(**{k: v for k, v in (("round", info["round"]), ("archived", archived)) if v})
    guard = info.get("guard")
    if guard is not None:
        emit(chain_guard="yes" if guard["guard"] else "no")
        if guard["age_min"] is not None:
            emit(session_age_min=guard["age_min"], session_from=guard["since"])
    return 0


def run_check(args) -> int:
    bad = 0
    for f in args.files:
        errors = handoff_mod.check(f)
        print(("FAIL " if errors else "OK   ") + f)
        for e in errors:
            print(f"  - {e}")
        bad += bool(errors)
    return 1 if bad else 0
