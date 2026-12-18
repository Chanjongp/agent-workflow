"""aw eval — 게이트 eval · 검증기 후보 풀 · 호스트 바인딩(ADR 0034).

- `gates`: 판정된 게이트를 읽어 스냅숏(원문 없음)을 갱신하고 권장 따름 비율과 정책 재생 결과를 낸다
- `pool`: 스냅숏과 자동 판정 기록에서 검증기 후보 풀을 만든다
- `show`: 참조의 원문을 원본에서 읽어 표준 출력으로만 낸다(파일을 쓰지 않는다)
- `candidates add`: 검증기 후보를 검사하고 기록한다
- `bind plan|apply`: profile 의 eval.bindings 를 호스트 쪽 설정과 맞춘다
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .. import evalset, hostbind
from .. import state as state_mod
from ..backend_base import BackendBase
from ..evalset import EvalError
from ._ops import backend
from ._util import emit, emit_json, guarded, load_profile

SOURCE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def register(sub) -> None:
    p = sub.add_parser("eval", help="게이트 eval · 검증기 후보 · 호스트 바인딩(ADR 0034)")
    ops = p.add_subparsers(dest="op", required=True)

    g = ops.add_parser("gates", help="스냅숏 갱신 · 권장 따름 비율 · 정책 재생")
    g.add_argument("--run", action="append", help="이 Run 만 읽는다(여러 번 가능)")
    g.add_argument("--since", help="이 날짜(YYYY-MM-DD) 이후 만든 게이트만 본다")
    g.add_argument("--from-stdin", action="store_true", help="표준 입력의 gate/v1 레코드 목록을 읽는다")
    g.add_argument("--source", help="--from-stdin 의 출처 이름(소문자 · 숫자 · - · _)")
    g.add_argument("--by", default="source,qtype,cls,severity", help="묶음 칸(쉼표)")
    g.add_argument("--policy", help="재생할 정책 TOML(strict_classes · low_severity · followup_round · multi_plan_auto)")
    g.add_argument("--report", action="store_true", help="마크다운 보고서를 state_dir/eval/reports/ 에 쓴다")
    g.add_argument("--count-new", action="store_true",
                   help="새 판정 게이트 수만 센다(스냅숏은 쓰지 않는다). 있으면 0, 없으면 1")
    g.add_argument("--binding", help="--count-new 를 이 바인딩의 마지막 실행 뒤로 센다. 0 으로 끝나면 표지를 옮긴다")
    g.add_argument("--json", action="store_true")
    g.set_defaults(func=guarded(run_gates))

    pl = ops.add_parser("pool", help="검증기 후보 풀(반영으로 끝난 R 지적을 분류별로)")
    pl.add_argument("--min-count", type=int, default=3)
    pl.add_argument("--min-items", type=int, default=2)
    pl.add_argument("--since")
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(func=guarded(run_pool))

    sh = ops.add_parser("show", help="참조의 원문을 원본에서 읽는다(표준 출력만)")
    sh.add_argument("refs", nargs="+")
    sh.set_defaults(func=guarded(run_show))

    ca = ops.add_parser("candidates", help="검증기 후보")
    cops = ca.add_subparsers(dest="cop", required=True)
    add = cops.add_parser("add", help="후보 JSON 을 검사하고 기록한다")
    add.add_argument("file")
    add.set_defaults(func=guarded(run_candidates_add))

    bd = ops.add_parser("bind", help="호스트 바인딩")
    bops = bd.add_subparsers(dest="bop", required=True)
    bp = bops.add_parser("plan", help="바꿀 것을 보인다(아무것도 바꾸지 않는다)")
    bp.add_argument("--json", action="store_true")
    bp.set_defaults(func=guarded(run_bind_plan))
    ba = bops.add_parser("apply", help="--yes 가 있을 때만 호스트 쪽 설정을 바꾼다")
    ba.add_argument("--yes", action="store_true")
    ba.set_defaults(func=guarded(run_bind_apply))


# ---------------------------------------------------------------- gates

def _comment_followups(prof: dict) -> dict:
    """작업 항목(키와 항목 ID) → 사람 코멘트 후속 횟수."""
    folder = Path(prof["paths"]["state_dir"]).expanduser() / "items"
    out: dict[str, int] = {}
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        count = int(((data.get("followups_count") or {}).get("comment")) or 0)
        for name in {path.stem, str(data.get("item_id") or path.stem)}:
            out[name] = count
    return out


def _read_gates(args, prof: dict) -> tuple[list[tuple[dict, str, bool]], int]:
    """(게이트, 참조 접두어, 다시 읽을 수 있음) 목록과 형식 오류 수."""
    if args.from_stdin:
        if not args.source or not SOURCE_RE.match(args.source):
            raise EvalError("--from-stdin 에는 --source <이름>(소문자 · 숫자 · - · _)이 필요하다")
        try:
            raw = json.loads(sys.stdin.read() or "[]")
        except json.JSONDecodeError as exc:
            raise EvalError(f"표준 입력이 JSON 이 아니다: {exc}") from exc
        rows = raw.get("gates") if isinstance(raw, dict) else raw
        if not isinstance(rows, list):
            raise EvalError("표준 입력은 gate/v1 레코드 목록(또는 {\"gates\": [...]})이다")
        out, invalid = [], 0
        for i, gate in enumerate(rows):
            try:
                errors = BackendBase.gate_errors(gate) if isinstance(gate, dict) else ["객체가 아니다"]
            except (TypeError, ValueError) as exc:  # 검증기가 예외를 내는 값도 형식 오류로 센다
                errors = [f"검사 중 오류: {exc}"]
            if errors:
                invalid += 1
                if invalid <= 3:
                    print(f"INVALID=$[{i}] {errors[0]}", file=sys.stderr)
                continue
            out.append((gate, f"stdin:{args.source}:{gate.get('run')}", False))
        return out, invalid
    be = backend(args)
    kind = (prof.get("orchestrator") or {}).get("kind", "inline")
    gates = []
    if args.run:
        for run in args.run:
            gates += be.gate_list(status="resolved", run=run)
    else:
        gates = be.gate_list(status="resolved", all_runs=True)
    return [(g, f"{kind}:{g.get('run')}", True) for g in gates], 0


def _source(ref: str) -> str:
    return ":".join(ref.split(":")[:2]) if ref.startswith("stdin:") else ref.split(":", 1)[0]


def _count_new(prof: dict, rows: list[dict], snap: Path, binding: str | None) -> int:
    """새 판정 게이트를 센다. 바인딩을 주면 그 바인딩의 표지(마지막으로 센 판정 시각) 뒤만 센다.

    바인딩마다 표지가 따로 있어서, 한 바인딩이 스냅숏을 갱신해도 다른 바인딩의 실행이 막히지 않는다.
    """
    if not binding:
        known = {r["ref"] for r in evalset.read_jsonl(snap)}
        new = sum(1 for r in rows if r["ref"] not in known)
        emit(new=new)
        return 0 if new else 1
    if not SOURCE_RE.match(binding):
        raise EvalError("--binding 은 바인딩 ID(소문자 · 숫자 · -)다")
    mark = evalset.eval_dir(prof) / "markers" / binding
    last = evalset.utc(mark.read_text(encoding="utf-8").strip()) if mark.exists() else None
    fresh = [t for t in (evalset.utc(r.get("resolved_at")) for r in rows) if t and (last is None or t > last)]
    emit(new=len(fresh), since=last.isoformat() if last else "")
    if not fresh:
        return 1
    mark.parent.mkdir(parents=True, exist_ok=True)
    state_mod.atomic_write(mark, max(fresh).isoformat() + "\n")
    return 0


def run_gates(args) -> int:
    prof = load_profile(args)
    read, invalid = _read_gates(args, prof)
    if args.since:
        read = [t for t in read if str(t[0].get("created_at") or "") >= args.since]
    followups = _comment_followups(prof)
    rows = []
    for gate, prefix, readable in read:
        row = evalset.features(gate, ref_prefix=prefix, readable=readable, comment_followups=followups,
                               legacy=args.from_stdin)
        if row:
            row["source"] = _source(row["ref"])
            rows.append(row)
    snap = evalset.eval_dir(prof) / evalset.SNAPSHOT
    if args.count_new:
        return _count_new(prof, rows, snap, args.binding)
    if args.binding:
        raise EvalError("--binding 은 --count-new 와 함께 쓴다")
    merged, added, changed = evalset.merge_snapshot(snap, rows)
    view = [r for r in merged if (not args.since or str(r.get("created_at") or "") >= args.since)
            and (not args.run or r.get("run") in args.run)]
    by = [f.strip() for f in args.by.split(",") if f.strip()]
    followup_round = int(prof["limits"]["review_followup_round"])
    replays = {"default": evalset.replay(view, evalset.load_policy(None)[0], followup_round)}
    if args.policy:
        policy, override = evalset.load_policy(args.policy)
        replays["policy"] = evalset.replay(view, policy, override or followup_round)
    now = state_mod.now(prof)
    result = {"date": now.date().isoformat(), "snapshot_rows": len(view),
              "full": sum(1 for r in view if r["parse"] == "full"),
              "partial": sum(1 for r in view if r["parse"] == "partial"),
              "read": len(read), "excluded": len(read) - len(rows), "invalid": invalid,
              "added": added, "changed": changed, "by": by, "agree": evalset.agree(view, by), "replay": replays}
    out_dir = evalset.eval_dir(prof)
    result_path = out_dir / "last-gates.json"
    state_mod.atomic_write(result_path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    report_path = ""
    if args.report:
        report_path = out_dir / "reports" / f"{result['date']}-gates.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        state_mod.atomic_write(report_path, evalset.render_report(result))
    if args.json:
        emit_json(result)
        return 0
    base = replays["default"]
    emit(rows=result["snapshot_rows"], full=result["full"], partial=result["partial"], read=result["read"],
         excluded=result["excluded"], invalid=invalid, added=added, changed=changed,
         base_auto=base["auto"], round_sensitive=base["round_sensitive"], snapshot=snap, result=result_path,
         report=report_path)
    if "policy" in replays:
        pol = replays["policy"]
        emit(policy_auto=pol["auto"], policy_correct=pol["correct"], policy_wrong=pol["wrong"],
             policy_free=pol["free"], policy_round_sensitive=pol["round_sensitive"])
    for g in result["agree"][:30]:
        label = " ".join(f"{k}={v}" for k, v in g["group"].items())
        print(f"GROUP {label} n={g['n']} follow={g['follow']} rate={g['rate']:.2f} lower={g['lower']:.2f}")
    return 0


# ---------------------------------------------------------------- pool · show · candidates

def run_pool(args) -> int:
    prof = load_profile(args)
    rows = evalset.read_jsonl(evalset.eval_dir(prof) / evalset.SNAPSHOT)
    if args.since:
        rows = [r for r in rows if str(r.get("created_at") or "") >= args.since]
    groups = evalset.pool(rows, evalset.auto_rows(prof, args.since),
                          min_count=args.min_count, min_items=args.min_items)
    path = evalset.eval_dir(prof) / "pool.json"
    state_mod.atomic_write(path, json.dumps(groups, ensure_ascii=False, indent=2) + "\n")
    if args.json:
        emit_json(groups)
        return 0
    emit(groups=len(groups), snapshot_rows=len(rows), pool=path)
    for g in groups:
        print(f"GROUP cls={g['cls']} total={g['total']} readable={g['readable']} unreadable={g['unreadable']}"
              f" auto={g['auto']} items={g['items']}")
        for ref in g["refs"]:
            print(f"  REF={ref}")
    return 0


def run_show(args) -> int:
    prof = load_profile(args)
    kind = (prof.get("orchestrator") or {}).get("kind", "inline")
    be = None
    cache: dict[str, list[dict]] = {}
    unreadable = 0
    for ref in args.refs:
        parts = ref.split(":", 2)
        if ref.startswith("stdin:") or len(parts) != 3 or parts[0] != kind:
            print(f"UNREADABLE={ref}")
            unreadable += 1
            continue
        _, run, gate_id = parts
        if be is None:
            be = backend(args)
        if run not in cache:
            try:
                cache[run] = be.gate_list(status="all", run=run)
            except Exception:  # noqa: BLE001 — Run 이 사라졌으면 읽지 못한 참조로 낸다
                cache[run] = []
        gate = next((g for g in cache[run] if g.get("id") == gate_id), None)
        if gate is None:
            print(f"UNREADABLE={ref}")
            unreadable += 1
            continue
        options = " / ".join(f"{i}) {o}" for i, o in enumerate(gate.get("options") or [], 1))
        emit(ref=ref, question=gate.get("question"), options=options, recommend=gate.get("recommend"),
             resolution=gate.get("resolution"))
        print("---")
    return 0 if unreadable < len(args.refs) else 1


def run_candidates_add(args) -> int:
    prof = load_profile(args)
    try:
        data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvalError(f"후보 파일을 읽지 못했다: {exc}") from exc
    out = evalset.add_candidates(prof, data)
    emit(added=out["added"], merged=out["merged"], candidates=out["path"])
    return 0


# ---------------------------------------------------------------- bind

def _print_plan(actions: list[dict], warnings: list[str]) -> None:
    for w in warnings:
        print(f"WARN={w}")
    for a in actions:
        target = a.get("target") or ""
        print(f"{a['op']} {a.get('binding') or '-'} {a['adapter']}{':' + target if target else ''}"
              f"{' — ' + a['detail'] if a.get('detail') else ''}")


def run_bind_plan(args) -> int:
    prof = load_profile(args)
    ctx = hostbind.make_ctx(prof)
    actions = hostbind.plan(prof, ctx)
    if args.json:
        emit_json([{k: v for k, v in a.items() if k != "binding_data"} for a in actions])
        return 0
    _print_plan(actions, ctx["warnings"])
    emit(drift=hostbind.drift(actions), bindings=len(hostbind.bindings(prof)))
    return 0


def run_bind_apply(args) -> int:
    prof = load_profile(args)
    ctx = hostbind.make_ctx(prof)
    actions = hostbind.plan(prof, ctx)
    _print_plan(actions, ctx["warnings"])
    if not args.yes:
        emit(drift=hostbind.drift(actions), apply="dry-run")
        return 0
    results = hostbind.apply(prof, ctx, actions)
    failed = [r for r in results if not r["ok"]]
    for r in results:
        for m in r["manual"]:
            print(f"MANUAL={m}")
        if r["error"]:
            print(f"FAILED={r['op']} {r['binding'] or '-'} {r['adapter']} — {r['error']}")
    emit(applied=len(results) - len(failed), failed=len(failed), host_state=hostbind.state_path(prof))
    return 1 if failed else 0
