"""aw metrics [key …] — 작업 항목별 병목 측정(게이트 대기 · 되돌림 · 다시 받기 · 단계별 시간 · 토큰). 로직은 awf.metrics.

기록을 읽기만 한다. 값이 `-` 이면 원본이 없어 재지 못한 것이다(0 은 쟀고 없었다는 뜻이다).
"""

from __future__ import annotations

from .. import metrics
from ._util import emit, emit_json, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("metrics", help="작업 항목별 병목 측정(읽기 전용)")
    p.add_argument("keys", nargs="*", help="작업 키(없으면 상태 폴더의 모든 항목)")
    p.add_argument("--since", help="이 날짜(YYYY-MM-DD) 이후에 만든 항목만")
    p.add_argument("--route", choices=["standard", "direct", "design"])
    p.add_argument("--json", action="store_true", help="항목별 값까지 JSON 으로 낸다")
    p.set_defaults(func=guarded(run))


def _v(value):
    return "-" if value is None else value


def _emit_group(prefix: str, g: dict) -> None:
    emit(**{f"{prefix}{k}": _v(g[k]) for k in (
        "items", "finished", "lead_s_median", "gate_count", "gate_wait_s_median", "gate_wait_share",
        "ledger_wait_share", "rollback_total", "rollback_items", "reask_measured_items", "reask_total",
        "usage_items")})
    emit(**{f"{prefix}rollbacks": " ".join(f"{k}={v}" for k, v in g["rollbacks"].items()),
            f"{prefix}stage_s": " ".join(f"{k}={v}" for k, v in g["stage_s"].items()) or "-",
            f"{prefix}tokens": " ".join(f"{k}={_v(v)}" for k, v in g["tokens"].items())})
    for kind, row in g["gate_kinds"].items():
        print(f"GATE_KIND {kind} | scope={prefix[:-1] or 'all'} count={row['count']}"
              f" wait_s_median={row['wait_s_median']}"
              f" wait_s_sum={row['wait_s_sum']}")


def run(args) -> int:
    out = metrics.collect(load_profile(args), args.keys, since=args.since, route=args.route)
    if args.json:
        emit_json(out)
        return 0
    emit(gates_snapshot="yes" if out["gates_snapshot"] else "no")
    _emit_group("", out["summary"])
    for route, group in out["routes"].items():
        _emit_group(f"{route}_", group)
    for i in out["items"]:
        gates = i["gates"] or {}
        print(f"ITEM {i['key']} | route={i['route']} status={i['status']} lead_s={_v(i['lead_s'])}"
              f" gates={_v(gates.get('count'))} gate_wait_s={_v(gates.get('wait_s'))}"
              f" ledger_wait_s={_v(i['ledger_wait_s'])} rollbacks={i['rollback_total']}"
              f" reasks={_v(i['reask_total'])}"
              f" uncached={_v((i['tokens'] or {}).get('uncached'))} output={_v((i['tokens'] or {}).get('output'))}")
    return 0
