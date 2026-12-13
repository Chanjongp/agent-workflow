"""aw msg — 질문 · 답 · 후속 메시지 · 받은 메시지 · 완료 보고(backend/v1 메시지). 로직은 profile 이 고른 백엔드(awf.backend_base.backend_class)."""

from __future__ import annotations

from ..contracts import dispatch
from ._ops import add_session, backend, op, read_text
from ._util import emit, emit_json


def register(sub) -> None:
    p = sub.add_parser("msg", help="inline 오케스트레이터 메시지(backend/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("ask", help="워커(러너)가 코디네이터에게 질문을 올린다 → QID")
    o.add_argument("task")
    o.add_argument("file", help="decision/v1 질문 줄과 카드. - 는 표준 입력")
    o.add_argument("--from", dest="frm", help="워커 ID(기본: 그 Task 의 도는 워커)")
    add_session(o)
    o.set_defaults(func=op(run_ask))

    o = ops.add_parser("reply", help="질문 묶음에 답한다(답 줄: D-1: 2 / D-2: 1). 게이트가 다 풀린 Task 는 dispatched 로")
    o.add_argument("qid")
    o.add_argument("answer")
    add_session(o)
    o.set_defaults(func=op(run_reply))

    o = ops.add_parser("send", help="후속 메시지를 Task 의 가장 최근 워커로 보낸다(dispatch/v1)")
    o.add_argument("task")
    o.add_argument("file", help="첫 줄이 후속 메시지 종류. - 는 표준 입력")
    o.add_argument("--subject", help="기본: 첫 줄 첫 낱말")
    add_session(o)
    o.set_defaults(func=op(run_send))

    o = ops.add_parser("inbox", help="받은 메시지(기본: 코디네이터 앞, 처리 안 한 것)")
    o.add_argument("--all", action="store_true", help="처리한 메시지도 보인다")
    o.add_argument("--mark", action="store_true", help="보인 메시지를 처리함으로 표시한다")
    o.add_argument("--to", default="coordinator")
    o.add_argument("--run")
    o.add_argument("--json", action="store_true")
    add_session(o)
    o.set_defaults(func=op(run_inbox))

    o = ops.add_parser("done", help="완료 보고를 보내고 워커를 끝낸다(dispatch/v1 완료 보고)")
    o.add_argument("task")
    o.add_argument("file", help="완료 보고. 첫 줄 DONE · HANDOFF · DESIGN · BLOCKED · FAILED")
    o.add_argument("--result", choices=["succeeded", "failed"], help="기본: 보고 첫 줄로 정한다")
    o.add_argument("--from", dest="frm")
    add_session(o)
    o.set_defaults(func=op(run_done))


def run_ask(args) -> int:
    emit(**backend(args).msg_ask(read_text(args.file), task=args.task, frm=args.frm))
    return 0


def run_reply(args) -> int:
    emit(**backend(args).msg_reply(args.qid, args.answer))
    return 0


def run_send(args) -> int:
    emit(**backend(args).msg_send(read_text(args.file), task=args.task, subject=args.subject))
    return 0


def run_inbox(args) -> int:
    rows = backend(args).msg_inbox(run=args.run, to=args.to, include_handled=args.all, mark_handled=args.mark)
    if args.json:
        for row in rows:
            if row.get("type") == "done" and (review := dispatch.review_summary(row.get("body") or "")):
                row["change_review"] = review
        emit_json(rows)
        return 0
    print("| id | type | from | to | thread | subject | created_at | handled | first_line |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for m in rows:
        first = (m.get("body", "").strip().splitlines() or [""])[0][:60].replace("|", "｜")
        print(f"| {m['id']} | {m.get('type')} | {m.get('from')} | {m.get('to')} | {m.get('thread') or ''} "
              f"| {m.get('subject') or ''} | {m.get('created_at')} | {'yes' if m.get('handled') else 'no'} | {first} |")
    emit(COUNT=len(rows))
    return 0


def run_done(args) -> int:
    emit(**backend(args).msg_worker_done(read_text(args.file), task=args.task, frm=args.frm, outcome=args.result))
    return 0
