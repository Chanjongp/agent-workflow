"""aw spec — 명세 번호 · specs_dir 이동 · 연결 필드(L1 · L2). 로직은 awf.specstore."""

from __future__ import annotations

from .. import specstore
from ._util import emit, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("spec", help="명세 저장소(spec/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("next-id", help="다음 명세 번호(색인 next_spec 과 파일 최대 + 1 을 비교)")
    o.set_defaults(func=guarded(run_next_id))

    o = ops.add_parser("intake", help="승인본에 번호를 붙여 specs_dir 로 옮기고 MOVED.md · 색인을 쓴다")
    o.add_argument("file", help="승인된 명세 초안(작업 폴더 안)")
    o.add_argument("--domain", help="저장 하위 폴더(없으면 frontmatter domain)")
    o.add_argument("--slug", help="파일 이름 꼬리(없으면 작업 폴더 이름)")
    o.add_argument("--reason", help="MOVED.md 의 REASON 줄")
    o.set_defaults(func=guarded(run_intake))

    o = ops.add_parser("link", help="단계 표 item 칸 · frontmatter 연결 필드를 채운다")
    o.add_argument("spec", help="SPEC-NNNN 또는 명세 파일 경로")
    o.add_argument("--step", help="단계 ID(S<n>). --item 과 함께")
    o.add_argument("--item", help="작업 항목 ID")
    o.add_argument("--parent", help="상위 작업 항목 ID")
    o.add_argument("--followup", help="후속 작업 항목 ID")
    o.set_defaults(func=guarded(run_link))


def run_next_id(args) -> int:
    info = specstore.next_id(load_profile(args))
    emit(spec=info["id"], index_next="" if info["index_next"] is None else f"{info['index_next']:04d}",
         file_next=f"{info['file_next']:04d}", mismatch="yes" if info["mismatch"] else "no")
    return 0


def run_intake(args) -> int:
    out = specstore.intake(load_profile(args), args.file, domain=args.domain, slug=args.slug, reason=args.reason)
    emit(spec=out["spec"], path=out["path"], moved=out["moved"], index=out["index"], next_spec=out["next_spec"],
         index_fixed=out["index_fixed"])
    return 0


def run_link(args) -> int:
    if not any([args.step, args.item, args.parent, args.followup]):
        print("--step/--item · --parent · --followup 중 하나는 준다")
        return 2
    prof = load_profile(args)
    out = specstore.link(specstore.find_spec(prof, args.spec), step=args.step, item=args.item,
                         parent=args.parent, followup=args.followup)
    emit(spec=out["spec"], path=out["path"], linked=out["linked"], changed=out["changed"])
    return 0
