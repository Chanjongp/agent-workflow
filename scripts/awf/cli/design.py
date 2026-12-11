"""aw design — 설계 원본 → spec/v1 초안(L1). 로직은 awf.design, 변환은 adapters/design-source/<이름>/convert.py."""

from __future__ import annotations

from .. import design as design_mod
from ._util import emit, guarded


def register(sub) -> None:
    p = sub.add_parser("design", help="설계 원본 변환(L1)")
    ops = p.add_subparsers(dest="op", required=True)
    o = ops.add_parser("convert", help="설계 원본 → spec/v1 초안. 빠진 절은 Q-n 줄로 보고")
    o.add_argument("--from", dest="source", required=True, choices=design_mod.names() or None,
                   help="설계 원본 어댑터 이름")
    o.add_argument("src", help="설계 원본 파일")
    o.add_argument("-o", "--out", required=True, help="spec 초안 파일(작업 폴더 안)")
    o.add_argument("--force", action="store_true", help="초안 파일이 있어도 덮는다")
    o.set_defaults(func=guarded(run_convert))


def run_convert(args) -> int:
    result = design_mod.convert_file(args.source, args.src, args.out, force=args.force)
    for line in result["questions"]:
        print(line)
    if result["errors"] and not result["questions"]:
        for e in result["errors"]:
            print(f"  - {e}")
    valid = not result["errors"]
    emit(spec=result["spec"], questions=len(result["questions"]), valid="yes" if valid else "no")
    return 0 if valid and not result["questions"] else 1
