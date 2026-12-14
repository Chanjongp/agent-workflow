"""aw gates — 게이트 만들기(중복 검사 · gate/v1 검증) · 인박스(순위 · 묶음) · 판정 · 옮기기.

로직은 profile 이 고른 백엔드, 묶음 · 순위는 awf.backend_base. 순위 · 묶음 규칙의 원본은 contracts/gate/v1/README.md 게이트 인박스 절이다.
"""

from __future__ import annotations

import json

from .. import board_decisions, progress
from ..backend_base import BackendError
from ..contracts import gate as gate_contract
from ._ops import add_session, backend, op, read_text
from ._util import emit, emit_json, guarded, load_profile

RANK_NAMES = {0: "0 due_soon", 1: "1 worker_waiting", 2: "2 human_check"}


def register(sub) -> None:
    p = sub.add_parser("gates", help="게이트 · 인박스(gate/v1, backend/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("create", help="게이트를 만든다(같은 qid · 질문 ID 의 pending 이 있으면 만들지 않음)")
    o.add_argument("--item", required=True)
    o.add_argument("--kind", required=True, choices=sorted(gate_contract.KINDS))
    o.add_argument("--question-file", required=True,
                   help="워커 kind: decision/v1 질문 줄(줄마다 게이트 하나, 카드 줄 포함 가능) · 감독 kind: 질문문")
    o.add_argument("--qid", help="질문 묶음 ID(msg ask 가 준 ask-NNNN). 워커 kind 는 필수")
    o.add_argument("--card-file")
    o.add_argument("--due", help="YYYY-MM-DD(기본: Task 의 기한)")
    o.add_argument("--stage", help="state/v1 단계(기본: kind · 카드 STAGE 줄 · Task 로 정한다)")
    o.add_argument("--task", help="게이트가 걸린 Task(기본: qid 질문의 Task)")
    o.add_argument("--round", type=int, help="approval · security 게이트를 다시 만든 회차")
    o.add_argument("--options", help="선택지 JSON 배열(기본: 결정 줄 · 고정 선택지)")
    o.add_argument("--question-id", help="질문 파일의 결정 줄 중 이 ID 만")
    o.add_argument("--context", choices=sorted(gate_contract.CONTEXTS),
                   help="environment 게이트가 생긴 자리. intake · align-conflict 면 skip 을 주지 않는다")
    o.add_argument("--run")
    o.add_argument("--op-key")
    add_session(o)
    o.set_defaults(func=op(run_create))

    o = ops.add_parser("list", help="인박스(순위 · 묶음). --json 이면 레코드 목록")
    o.add_argument("--status", default="pending", choices=["pending", "resolved", "all"])
    o.add_argument("--item")
    o.add_argument("--qid")
    o.add_argument("--kind")
    o.add_argument("--run")
    o.add_argument("--all-runs", action="store_true")
    o.add_argument("--json", action="store_true")
    add_session(o)
    o.set_defaults(func=op(run_list))

    o = ops.add_parser("history", help="실제 게이트와 자동 · 위임 판정을 함께 읽는다")
    o.add_argument("key")
    o.add_argument("--run")
    o.set_defaults(func=guarded(run_history))

    o = ops.add_parser("delegated", help="사전 위임받은 권장안의 근거만 기록한다")
    o.add_argument("key")
    o.add_argument("file")
    o.add_argument("--question-id", required=True)
    o.add_argument("--basis-file", required=True)
    o.add_argument("--round", type=int, default=1)
    o.add_argument("--run-key")
    o.set_defaults(func=guarded(run_delegated))

    o = ops.add_parser("next", help="맨 위 묶음과 카드")
    o.add_argument("--run")
    o.add_argument("--all-runs", action="store_true")
    add_session(o)
    o.set_defaults(func=op(run_next))

    o = ops.add_parser("resolve", help="판정을 기록한다. 묶음이 모두 풀리면 답 한 줄을 낸다")
    o.add_argument("gate")
    o.add_argument("answer", help="워커 게이트: 선택지 번호 · 감독 게이트: 선택지 값(번호도 받는다)")
    add_session(o)
    o.set_defaults(func=op(run_resolve))

    o = ops.add_parser("requests", help="보드에서 제출한 게이트 판정 요청을 읽는다")
    o.add_argument("--run")
    add_session(o)
    o.set_defaults(func=op(run_requests))

    o = ops.add_parser("apply-request", help="보드의 선택을 게이트 판정에 반영한다")
    o.add_argument("--run", required=True)
    o.add_argument("gate")
    o.add_argument("request")
    add_session(o)
    o.set_defaults(func=op(run_apply_request))

    o = ops.add_parser("acknowledge", help="후속 행동을 확인한 판정 요청을 처리 기록으로 옮긴다")
    o.add_argument("--run", required=True)
    o.add_argument("gate")
    o.add_argument("request")
    add_session(o)
    o.set_defaults(func=op(run_acknowledge))

    o = ops.add_parser("move", help="워커 없는 pending 게이트를 지금 Run 으로 옮긴다")
    o.add_argument("--from", dest="from_run", required=True)
    add_session(o)
    o.set_defaults(func=op(run_move))


def run_history(args):
    emit_json(progress.snapshot(backend(args), args.key, args.run)["history"])
    return 0


def run_delegated(args):
    emit(RECORDED=progress.delegated(load_profile(args), args.key, read_text(args.file),
                                    args.question_id, read_text(args.basis_file), args.round, args.run_key))
    return 0


def run_create(args) -> int:
    b = backend(args)
    text = read_text(args.question_file)
    card = read_text(args.card_file).strip() if args.card_file else None
    options = json.loads(args.options) if args.options else None
    rows = b.build_gates(item=args.item, kind=args.kind, text=text, qid=args.qid, card=card, due=args.due,
                         stage=args.stage, task=args.task, round_=args.round, options=options,
                         question_id=args.question_id, context=args.context)
    gates, dup = [], []
    for row in rows:
        key = f"{args.op_key}:{row.get('question_id', '')}" if args.op_key and len(rows) > 1 else args.op_key
        out = b.gate_create(row, run=args.run, op_key=key)
        gates.append(out["GATE"])
        dup.append(out["EXISTING"])
    emit(GATE=gates, DUPLICATE=dup)
    if len(rows) > 1:
        emit(COUNT=len(rows))
    return 0


def _usable(b, gates: list[dict]) -> tuple[list[dict], list[tuple[str, list[str]]]]:
    ok, bad = [], []
    for g in gates:
        errors = b.gate_errors(g)
        card_only = errors and all(e.startswith("card") for e in errors)
        if errors and not card_only:
            bad.append((g["id"], errors))
            continue
        if card_only:
            g = {**g, "card": None}
        ok.append(g)
    return ok, bad


def _print_inbox(b, gates: list[dict], run: str | None) -> list[list[dict]]:
    usable, bad = _usable(b, gates)
    groups = b.inbox(usable)
    slots = b.slots(run)
    print(f"SLOTS judgment={slots['USED']}/{slots['LIMIT']} waiting_tasks={slots['WAITING']}")
    if slots["FREE"] == 0 and slots["WAITING"]:
        print(f"판단 슬롯이 차서 대기 작업 {slots['WAITING']}개를 띄우지 못한다")
    print("| seq | rank | item | gate | kind | due | waiting | question |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for seq, members in enumerate(groups, start=1):
        top = min(b.rank(m) for m in members)
        for n, g in enumerate(members):
            gate = f"{g['id']} {g.get('question_id', '')}".strip()
            question = str(g.get("question", ""))[:80].replace("|", "｜")
            print(f"| {seq if n == 0 else ''} | {RANK_NAMES[top] if n == 0 else ''} | {g.get('item')} | {gate} "
                  f"| {g.get('kind')} | {g.get('due') or ''} | {b.waiting(g)} | {question} |")
    for gid, errors in bad:
        print(f"INVALID {gid}: " + "; ".join(errors))
    if groups:
        first = groups[0]
        qs = ",".join(g.get("question_id") or g["kind"] for g in first)
        print(f"NEXT: group=1 item={first[0].get('item')} questions={qs}")
    return groups


def run_list(args) -> int:
    b = backend(args)
    gates = b.gate_list(run=args.run, status=args.status, item=args.item, qid=args.qid, kind=args.kind,
                        all_runs=args.all_runs)
    if args.json or args.status != "pending":
        emit_json(gates)
        return 0
    _print_inbox(b, gates, None if args.all_runs else args.run)
    return 0


def run_next(args) -> int:
    b = backend(args)
    usable, _bad = _usable(b, b.gate_list(run=args.run, all_runs=args.all_runs))
    groups = b.inbox(usable)
    if not groups:
        emit(GROUP="none")
        return 0
    first = groups[0]
    emit(GROUP=1, ITEM=first[0].get("item"), GATES=[g["id"] for g in first],
         QUESTIONS=[g.get("question_id") or g["kind"] for g in first])
    cards_seen: set[str] = set()
    for g in first:
        print(f"\n## {g['id']} {g.get('question_id') or g['kind']} ({g['kind']})")
        print(g.get("question", ""))
        rec = g.get("recommend")
        outcomes = g.get("outcomes") or []
        for i, opt in enumerate(g.get("options") or [], start=1):
            mark = " (권장)" if rec == i else ""
            tail = f" → {outcomes[i - 1]}" if i - 1 < len(outcomes) else ""
            print(f"{i}) {opt}{mark}{tail}")
        card = g.get("card")
        if not card:
            print("card: missing")
        elif card not in cards_seen:
            cards_seen.add(card)
            print(card)
    return 0


def run_resolve(args) -> int:
    emit(**backend(args).gate_resolve(args.gate, args.answer))
    return 0


def run_requests(args) -> int:
    b = backend(args)
    run = b.current_run_id(args.run)
    if not run:
        emit_json([])
        return 0
    if not b.owns_objective(b.run_json(run).get("objective", "")):
        raise BackendError(2, "wrong-project", "현재 프로젝트의 Run 을 지정하세요")
    requests = board_decisions.pending(b.prof, run)
    gates = {g["id"]: g for g in b.gate_list(run=run, status="all")} if requests else {}
    emit_json([{**req, "status": board_decisions.gate_status(req, gates)} for req in requests])
    return 0


def _request_coordinator(args):
    b = backend(args)
    if b.current_run_id(None) != args.run or not b.owns_objective(b.run_json(args.run).get("objective", "")):
        raise BackendError(3, "not-coordinator", "해당 Run 의 감독이 판정 요청을 닫습니다")
    return b


def run_apply_request(args) -> int:
    b = _request_coordinator(args)
    requests = board_decisions.pending(b.prof, args.run)
    request = next((req for req in requests if req["gate"] == args.gate and req["id"] == args.request), None)
    if request is None:
        raise BackendError(2, "not-found", "이 게이트의 판정 요청을 찾지 못했어요")
    gates = {g["id"]: g for g in b.gate_list(run=args.run, status="all")}
    status = board_decisions.gate_status(request, gates)
    if status == "stale":
        raise BackendError(3, "stale", "게이트의 위치나 판정이 바뀌었어요")
    choice = request["choice"]
    if choice == "defer":
        emit(GATE=args.gate, CHOICE=choice, APPLIED="deferred")
        return 0
    answer = board_decisions.resolution(request)
    if answer is None:
        emit(GATE=args.gate, CHOICE=choice, APPLIED="review")
        return 0
    gate = gates[args.gate]
    bundle = {}
    if status == "pending":
        result = b.gate_resolve(args.gate, answer)
        if gate.get("source") == "worker":
            bundle = {k: result[k] for k in ("QID", "BUNDLE_DONE", "ANSWER", "PENDING") if k in result}
    elif gate.get("source") == "worker":
        bundle = {"ANSWERED": "yes"} if gate.get("answered_at") else b.bundle_answer(gate)
    emit(GATE=args.gate, CHOICE=choice, APPLIED="yes" if status == "pending" else "already", **bundle)
    return 0


def run_acknowledge(args) -> int:
    b = _request_coordinator(args)
    if not board_decisions.acknowledge(b.prof, args.run, args.gate, args.request):
        raise BackendError(2, "not-found", "이 게이트의 판정 요청을 찾지 못했어요")
    emit(ACKNOWLEDGED=args.request)
    return 0


def run_move(args) -> int:
    emit(**backend(args).gates_move_from(args.from_run))
    return 0
