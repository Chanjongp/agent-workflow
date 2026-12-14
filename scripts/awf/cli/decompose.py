"""aw decompose — 승인된 명세의 단계마다 작업 항목을 만든다(L2). 로직은 awf.decompose."""

from __future__ import annotations

from .. import decompose as decompose_mod
from ..tracker_base import TrackerError
from ._util import emit, emit_json, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("decompose", help="명세 분해(L2): 단계마다 작업 항목")
    p.add_argument("spec", help="SPEC-NNNN 또는 명세 파일 경로")
    p.add_argument("--dry-run", action="store_true", help="만들지 않고 만들 항목만 보인다")
    p.add_argument("--ready-only", action="store_true", help="선행 단계의 작업 항목이 닫힌 단계만 만든다(지연 등록)")
    p.add_argument("--json", action="store_true", help="--dry-run 과 함께: 만들 항목의 meta · 본문을 JSON 으로")
    p.set_defaults(func=guarded(run))


def run(args) -> int:
    prof = load_profile(args)
    try:
        out = decompose_mod.decompose(prof, args.spec, dry_run=args.dry_run, ready_only=args.ready_only)
    except TrackerError as exc:
        emit(error=exc.error, reason=exc.reason, **exc.extra)
        return exc.code
    for warning in out.get("warnings", []):
        emit(warn=warning)
    items = out.get("items") or []
    if args.dry_run and args.json:
        emit_json([{"meta": decompose_mod.public_meta(m), "step": m.get("_step"), "role": m["_role"], "body": b}
                   for m, b in items])
        return 0
    if out["decompose"] == "dry-run":
        for meta, _body in items:
            print(f"PLAN {meta.get('_step') or 'parent'} kind={meta['kind']} title={meta['title']}")
    emit(decompose=out["decompose"], spec=out["spec"], parent=out.get("parent"), created=out.get("created", []),
         existing=out.get("existing", []), waiting=out.get("waiting", []), reason=out.get("reason", ""),
         next=out.get("next", ""))
    return 0
