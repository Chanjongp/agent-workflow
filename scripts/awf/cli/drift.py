"""aw drift — drift 판정 순위 · drift 칸 기록 · 열린 판정 목록(L5). 로직은 awf.ledger.pick_verdict · awf.drift."""

from __future__ import annotations

from .. import drift as drift_mod
from .. import ledger
from ..contracts import ledger as ledger_contract
from ._util import emit, emit_json, fail, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("drift", help="drift 판정(ledger/v1)")
    ops = p.add_subparsers(dest="op", required=True)
    o = ops.add_parser("verdict", help="판정 순위(code-drift > ledger-behind > retire > pending > unverifiable > synced)로 하나")
    o.add_argument("verdicts", nargs="+")
    o.set_defaults(func=run_verdict)

    o = ops.add_parser("record", help="문서 frontmatter 의 drift 칸만 쓴다(본문 · 다른 줄은 그대로)")
    o.add_argument("doc", help="SPEC-NNNN · ADR-NNNN · CIR-NNNN 또는 문서 경로")
    o.add_argument("--verdict", required=True, choices=ledger_contract.VERDICTS)
    o.add_argument("--ref", help="판정에 쓴 기준 커밋 SHA(없으면 문서의 code_ref 를 그대로 쓴다)")
    o.add_argument("--note", help="반영되지 않은 결정마다 `결정 <n> <판정> <근거 ID>` 를 ` · ` 로 잇는다. synced 가 아니면 필수")
    o.add_argument("--anchors", help="code_anchors: 쉼표 목록, 찾을 이름이 없으면 none")
    o.add_argument("--live", choices=["true", "false"], help="code_live: 부분 대체된 문서를 아직 판정 대상으로 둘 때 true")
    o.set_defaults(func=guarded(run_record))

    o = ops.add_parser("list", help="명세 · ADR · CIR 의 drift 칸(code_sync) 목록")
    o.add_argument("--open", action="store_true", help="열린 판정(code-drift · ledger-behind · retire)만")
    o.add_argument("--json", action="store_true")
    o.set_defaults(func=guarded(run_list))


def run_verdict(args) -> int:
    values = [v for raw in args.verdicts for v in raw.split(",") if v.strip()]
    try:
        verdict = ledger.pick_verdict(values)
    except ValueError as exc:
        return fail(str(exc), 2)
    emit(verdict=verdict, record="auto" if verdict in ledger_contract.IMMEDIATE else "choose")
    return 0


def run_record(args) -> int:
    anchors = None
    if args.anchors is not None:
        anchors = [a.strip() for a in args.anchors.split(",") if a.strip()] or ["none"]
    live = None if args.live is None else args.live == "true"
    out = drift_mod.record(load_profile(args), args.doc, args.verdict, code_ref=args.ref, note=args.note,
                           anchors=anchors, live=live)
    emit(doc=out["doc"], path=out["path"], verdict=out["verdict"], record=out["record"],
         changed=out["changed"] or "none", mark=out["mark"])
    return 0


def run_list(args) -> int:
    rows = drift_mod.list_docs(load_profile(args), open_only=args.open)
    if args.json:
        emit_json(rows)
        return 0
    print("| doc | code_sync | status | code_checked | code_ref | code_note | path |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for r in rows:
        cells = [r["doc"], r["code_sync"] or "-", r["status"] + (" (얼림)" if r["frozen"] else ""),
                 r["code_checked"] or "-", r["code_ref"] or "-", r["code_note"] or "-", r["path"]]
        print("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    emit(count=len(rows), open=sum(1 for r in rows if r["code_sync"] in drift_mod.OPEN))
    return 0
