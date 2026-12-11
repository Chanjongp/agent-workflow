"""aw record — ADR · CIR 번호 · 상태 · 대체 · 폐기 · 목록(L5). 로직은 awf.records."""

from __future__ import annotations

from pathlib import Path

from .. import records
from ._util import emit, emit_json, guarded, load_profile

REASON_ARGS = {
    "adr": [("structural", "--why-structural", "코드 · 저장 구조 · 모듈 경계 · 데이터 흐름을 바꾸는 이유"),
            ("alternatives", "--why-alternatives", "실제로 검토한 대안"),
            ("costly", "--why-costly", "되돌리는 데 드는 비용")],
    "cir": [("intent", "--why-intent", "코드만 보면 드러나지 않는 의도 · 제약"),
            ("alternatives", "--why-alternatives", "뒤의 독자가 다시 시도할 만한, 실제로 버린 대안"),
            ("costly", "--why-costly", "잘못 고르면 생기는 실제 문제(사용자 규칙 깨짐 · 재작업 · 재합의)")],
}


def register(sub) -> None:
    p = sub.add_parser("record", help="결정 기록(ADR) · 변경 의도 기록(CIR)")
    kinds = p.add_subparsers(dest="kind", required=True)
    for kind in ("adr", "cir"):
        k = kinds.add_parser(kind, help=f"{kind.upper()} 연산")
        ops = k.add_subparsers(dest="op", required=True)

        o = ops.add_parser("new", help="번호를 붙여 proposed 기록을 만든다(판정 세 근거 필수)")
        o.add_argument("--title", required=True)
        for dest, flag, help_text in REASON_ARGS[kind]:
            o.add_argument(flag, dest=f"why_{dest}", required=True, help=help_text)
        if kind == "cir":
            o.add_argument("--decided-by", required=True, help="방향을 정한 역할(사람 이름 아님)")
        o.add_argument("--domain")
        o.add_argument("--slug", help="파일 이름 꼬리(제목이 영문이 아니면 필수)")
        o.add_argument("--draft", help="사람이 확인한 초안 본문 파일(ADR 절: 맥락 · 결정 · 근거 · 결과 · 검토한 대안 / CIR 절: 의도 · 행동 · 제약 · 결정)")
        o.add_argument("--tags", help="쉼표 목록")
        o.set_defaults(func=guarded(run_new))

        o = ops.add_parser("accept", help="proposed → accepted(상태 절 · frontmatter · 색인)")
        o.add_argument("id")
        o.set_defaults(func=guarded(run_accept))

        o = ops.add_parser("deprecate", help="폐기(상태 절 · frontmatter · 색인 행, CIR 은 현재 유효 의도 표에서 뺀다)")
        o.add_argument("id")
        o.add_argument("--reason", required=True, help="폐기 이유(상태 절에 남긴다)")
        o.set_defaults(func=guarded(run_deprecate))

        o = ops.add_parser("supersede", help="옛 기록을 새 기록으로 대체(양쪽 · 색인 두 행)")
        o.add_argument("old")
        o.add_argument("new")
        o.add_argument("--reason", help="새 기록 맥락 절(CIR 은 의도 절) 첫 줄의 뒤집는 이유")
        o.set_defaults(func=guarded(run_supersede))

        o = ops.add_parser("list", help="기록 목록")
        o.add_argument("--status", choices=records.STATUSES)
        o.add_argument("--json", action="store_true")
        o.set_defaults(func=guarded(run_list))


def run_new(args) -> int:
    reasons = {dest: getattr(args, f"why_{dest}") for dest, _f, _h in REASON_ARGS[args.kind]}
    body = Path(args.draft).read_text(encoding="utf-8") if args.draft else None
    out = records.new(load_profile(args), args.kind, title=args.title, reasons=reasons, domain=args.domain,
                      slug=args.slug, body=body, decided_by=getattr(args, "decided_by", None),
                      tags=[t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else None)
    emit(**{args.kind: out["id"]}, path=out["path"], index=out["index"], next=out["next"],
         index_fixed=out["index_fixed"])
    return 0


def run_accept(args) -> int:
    out = records.accept(load_profile(args), args.kind, args.id)
    emit(**{args.kind: out["id"]}, path=out["path"], status=out["status"], mark=out["mark"])
    return 0


def run_deprecate(args) -> int:
    out = records.deprecate(load_profile(args), args.kind, args.id, reason=args.reason)
    emit(**{args.kind: out["id"]}, path=out["path"], status=out["status"], mark=out["mark"], index=out["index"])
    return 0


def run_supersede(args) -> int:
    out = records.supersede(load_profile(args), args.kind, args.old, args.new, reason=args.reason)
    emit(old=out["old"], new=out["new"], mark=out["mark"], index=out.get("index", ""))
    return 0


def run_list(args) -> int:
    rows = records.list_records(load_profile(args), args.kind, status=args.status)
    if args.json:
        emit_json(rows)
        return 0
    for r in rows:
        print(f"{r['id']} | {r['status']} | {r['date']} | {r['title']} | {r['path']}")
    emit(count=len(rows))
    return 0
