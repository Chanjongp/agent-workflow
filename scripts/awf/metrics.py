"""작업 항목별 병목 측정. 이미 남은 기록만 읽고, 아무것도 쓰지 않는다.

읽는 원본:
- 상태(state/v1): 경로 · 시작과 끝 시각 · 되돌림(rollbacks) · 다시 받기(reasks).
- 단계 기록(ledger/v1 표): 줄 사이 간격으로 단계별 소요 시간과 대기 시간을 추정한다(분 단위).
- 게이트 스냅숏(state_dir/eval/gates.jsonl, `aw eval gates` 가 만든다): 게이트가 열려 있던 시간.
- 사용량(state_dir/usage/<key>.json): 토큰과 실행 시간.

원본이 없는 값은 0 이 아니라 None 이다. 0 은 측정했고 없었다는 뜻이다.
"""

from __future__ import annotations

import datetime
import json
import re
import statistics

from . import evalset, ledger, usage
from . import state as state_mod

WAIT_STATUSES = {"needs_decision", "blocked"}
# next 칸은 사람이 읽는 글이다. 게이트나 사람 차례를 뜻하는 낱말로 대기를 가린다(추정).
WAIT_NEXT_RE = re.compile(r"게이트|gate|사람|멈춤|human|stop", re.IGNORECASE)
TIME_RE = re.compile(r"^(?:(\d{4})-)?(\d{2})-(\d{2}) (\d{2}):(\d{2})$")
UTC = datetime.timezone.utc
TOKEN_KEYS = ("input", "cached", "uncached", "output", "duration_ms")


def _parse_iso(value) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _row_times(rows: list[dict], start: datetime.datetime, tz) -> list[datetime.datetime | None]:
    """ledger 의 time 칸을 시각으로 바꾼다. 연도가 없으면 앞 줄의 연도를 쓰고, 달이 거꾸로 가면 해를 넘긴다."""
    out, prev = [], start
    for row in rows:
        m = TIME_RE.match(row["time"].strip())
        if not m:
            out.append(None)
            continue
        year, month, day, hour, minute = m.groups()
        try:
            at = datetime.datetime(int(year or prev.year), int(month), int(day), int(hour), int(minute), tzinfo=tz)
            if not year and at < prev - datetime.timedelta(days=180):
                at = at.replace(year=at.year + 1)
        except ValueError:
            out.append(None)
            continue
        out.append(at)
        prev = at
    return out


def stage_seconds(rows: list[dict], start: datetime.datetime, tz) -> tuple[dict, int]:
    """(단계별 초, 대기 초). 앞 줄부터 이 줄까지의 간격을 이 줄의 단계에 더한다.

    앞 줄이 사람을 기다리는 줄(status 가 needs_decision · blocked 이거나 next 칸이 게이트)이면 그 간격은 대기다.
    ledger 시각이 분 단위이므로 1분보다 짧은 단계는 0 으로 나온다.
    """
    stages: dict[str, int] = {}
    wait = 0
    # 시작 시각은 초 단위이고 ledger 는 분 단위다. 첫 줄이 음수 간격이 되지 않게 분으로 맞춘다.
    prev_at, prev_row = start.astimezone(tz).replace(second=0, microsecond=0), None
    for row, at in zip(rows, _row_times(rows, start.astimezone(tz), tz)):
        if at is None:
            continue
        # 같은 시간대끼리 빼면 벽시계 차이가 나온다. 서머타임 경계에서 틀리지 않게 UTC 로 바꿔 뺀다.
        gap = max(0, int((at.astimezone(UTC) - prev_at.astimezone(UTC)).total_seconds()))
        waiting = prev_row is not None and (prev_row["status"] in WAIT_STATUSES
                                            or WAIT_NEXT_RE.search(prev_row["next"]))
        if waiting:
            wait += gap
        else:
            stages[row["stage"]] = stages.get(row["stage"], 0) + gap
        prev_at, prev_row = at, row
    return stages, wait


def _union_seconds(spans: list[tuple[datetime.datetime, datetime.datetime]]) -> int:
    """겹치는 구간을 한 번만 센 길이. 게이트 여러 개가 동시에 열려 있으면 사람은 한 번만 기다린다."""
    total, end = 0, None
    for a, b in sorted(spans):
        if end is None or a > end:
            total += int((b - a).total_seconds())
            end = b
        elif b > end:
            total += int((b - end).total_seconds())
            end = b
    return total


def load_gates(prof: dict) -> dict[str, list[dict]] | None:
    """게이트 스냅숏을 작업 항목별로 묶는다. 스냅숏이 없으면 None."""
    path = evalset.eval_dir(prof) / evalset.SNAPSHOT
    if not path.exists():
        return None
    out: dict[str, list[dict]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("item"):
            out.setdefault(str(row["item"]), []).append(row)
    return out


def gate_metrics(rows: list[dict]) -> dict:
    spans, kinds, waits = [], {}, {}
    for row in rows:
        kind = row.get("kind") or "unknown"
        kinds[kind] = kinds.get(kind, 0) + 1
        a, b = _parse_iso(row.get("created_at")), _parse_iso(row.get("resolved_at"))
        if a and b and a.tzinfo and b.tzinfo and b >= a:  # 시간대 없는 시각은 비교하지 않는다
            spans.append((a, b))
            waits.setdefault(kind, []).append(int((b - a).total_seconds()))
    return {"count": len(rows), "by_kind": kinds, "waits_s": waits,
            "wait_s": _union_seconds(spans) if spans else None}


def item_metrics(prof: dict, data: dict, gates: dict[str, list[dict]] | None) -> dict:
    tz = state_mod.zone(prof)
    start = _parse_iso(data.get("created_at"))
    end = _parse_iso(data.get("finished_at"))
    rows = ledger.rows(ledger.path_of(data))
    stages, wait = stage_seconds(rows, start, tz) if rows and start else ({}, None)
    gate_rows = None
    if gates is not None:
        ids = {data["key"], data.get("item_id")} - {None, ""}
        gate_rows = [r for i in sorted(ids) for r in gates.get(i, [])]
    cost = usage.summary(prof, data["key"])
    rollbacks = data.get("rollbacks") or {}
    reasks = data.get("reasks")
    return {
        "key": data["key"], "route": data.get("route"), "stage": data.get("stage"), "status": data.get("status"),
        "lead_s": int((end - start).total_seconds()) if start and end and end >= start else None,
        "ledger_rows": len(rows), "stage_s": stages, "ledger_wait_s": wait,
        "gates": gate_metrics(gate_rows) if gate_rows is not None else None,
        "rollbacks": rollbacks, "rollback_total": sum(rollbacks.values()),
        "reasks": reasks, "reask_total": sum(reasks.values()) if isinstance(reasks, dict) else None,
        "usage_sessions": cost["sessions"],
        "tokens": {k: cost["total"][k] for k in TOKEN_KEYS} if cost["sessions"] else None,
        "layers": {name: {k: row[k] for k in ("calls", "uncached", "output", "duration_ms")}
                   for name, row in cost["layers"].items()},
    }


def _median(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def _sum(values: list) -> int | None:
    values = [v for v in values if v is not None]
    return sum(values) if values else None


def _gate_kinds(items: list[dict]) -> dict:
    """게이트 종류별 개수와 열려 있던 시간(게이트 하나 기준). 합이 큰 종류부터."""
    waits: dict[str, list[int]] = {}
    for i in items:
        for kind, values in ((i["gates"] or {}).get("waits_s") or {}).items():
            waits.setdefault(kind, []).extend(values)
    out = {k: {"count": len(v), "wait_s_median": statistics.median(v), "wait_s_sum": sum(v)} for k, v in waits.items()}
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["wait_s_sum"]))


def _group(items: list[dict]) -> dict:
    finished = [i for i in items if i["lead_s"] is not None]
    gated = [i for i in finished if i["gates"] and i["gates"]["wait_s"] is not None]
    walked = [i for i in finished if i["ledger_wait_s"] is not None]
    lead_gated, lead_walked = sum(i["lead_s"] for i in gated), sum(i["lead_s"] for i in walked)
    measured = [i for i in items if i["reask_total"] is not None]
    stage_s: dict[str, int] = {}
    for i in items:
        for name, sec in i["stage_s"].items():
            stage_s[name] = stage_s.get(name, 0) + sec
    return {
        "items": len(items), "finished": len(finished),
        "lead_s_median": _median([i["lead_s"] for i in finished]),
        # B1 사람의 판단 대기: 게이트가 열려 있던 시간이 끝난 항목의 전체 시간에서 차지하는 비율
        "gate_wait_s_median": _median([i["gates"]["wait_s"] for i in gated]),
        "gate_wait_share": round(sum(i["gates"]["wait_s"] for i in gated) / lead_gated, 3) if lead_gated else None,
        "gate_count": _sum([i["gates"]["count"] for i in items if i["gates"]]),
        "gate_kinds": _gate_kinds(items),
        "ledger_wait_share": round(sum(i["ledger_wait_s"] for i in walked) / lead_walked, 3) if lead_walked else None,
        # B2 요약 의존: 되돌림
        "rollback_total": sum(i["rollback_total"] for i in items),
        "rollback_items": sum(1 for i in items if i["rollback_total"]),
        "rollbacks": {k: sum(i["rollbacks"].get(k, 0) for i in items) for k in state_mod.ROLLBACK_KEYS},
        # B3 보고 형식 오류: 다시 받기. reasks 칸이 생기기 전에 끝난 항목은 세지 못한다
        "reask_measured_items": len(measured),
        "reask_total": _sum([i["reask_total"] for i in measured]),
        "stage_s": dict(sorted(stage_s.items(), key=lambda kv: -kv[1])),
        "usage_items": sum(1 for i in items if i["tokens"]),
        "tokens": {k: _sum([i["tokens"][k] for i in items if i["tokens"]]) for k in TOKEN_KEYS},
    }


def collect(prof: dict, keys: list[str] | None = None, *, since: str | None = None,
            route: str | None = None) -> dict:
    """항목별 측정과 묶음(전체 · 경로별) 요약."""
    if keys:
        states = []
        for k in keys:
            try:
                states.append(state_mod.read(prof, k))
            except ValueError as exc:  # 깨진 JSON
                raise state_mod.StateError(f"상태를 읽지 못했다: {k}") from exc
    else:
        states = state_mod.list_states(prof)
    # 읽지 못했거나 객체가 아닌 상태 파일은 뺀다
    states = [d for d in states if isinstance(d, dict) and d.get("created_at") and d.get("key")]
    if since:
        states = [d for d in states if str(d.get("created_at", ""))[:10] >= since]
    if route:
        states = [d for d in states if d.get("route") == route]
    gates = load_gates(prof)
    items = [item_metrics(prof, d, gates) for d in sorted(states, key=lambda d: str(d.get("created_at")))]
    routes = sorted({i["route"] for i in items if i["route"]})
    return {"gates_snapshot": gates is not None, "summary": _group(items),
            "routes": {r: _group([i for i in items if i["route"] == r]) for r in routes}, "items": items}
