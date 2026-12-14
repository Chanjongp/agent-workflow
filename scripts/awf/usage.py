"""작업 키별 실행 비용. 프롬프트 · 응답 · 세션 원문은 저장하지 않는다."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from . import fsutil, state

LAYER_KEYS = {"L1": "design", "L2": "plan", "L3": "runner", "L3a": "role", "L4": "supervisor", "L5": "record"}
LAYERS = tuple(LAYER_KEYS)
METRICS = ("input", "cached", "output", "duration_ms")


def _path(prof, key):
    return Path(prof["paths"]["state_dir"]) / "usage" / f"{state.check_key(key)}.json"


def record(prof, key, layer, result, elapsed_ms, *, rework=False, snapshot=False):
    if not key or result.get("EXISTING") == "yes":
        return
    path = _path(prof, key)
    session = result.get("SESSION")
    if not session:
        return
    sid = hashlib.sha256(session.encode()).hexdigest()
    values = {"input": result.get("TOKENS"), "cached": result.get("CACHED_TOKENS"),
              "output": result.get("OUTPUT_TOKENS"), "duration_ms": elapsed_ms}
    row = {k: v if type(v) is int and v >= 0 else None for k, v in values.items()}
    with fsutil.file_lock(path):
        sessions = fsutil.read_json(path) if path.exists() else {}
        saved = sessions.setdefault(sid, {"layer": layer, "calls": []})
        if saved["layer"] != layer or (saved["calls"] and saved["snapshot"] != snapshot):
            raise state.StateError("이미 다른 계층이나 측정 방식으로 집계한 세션이다")
        saved["snapshot"] = snapshot
        if snapshot:
            saved["calls"].clear()  # 같은 세션의 누적치를 다시 더하지 않는다.
        saved["calls"].append({**row, "rework": rework})
        fsutil.write_json(path, sessions)


def measured(prof, key, layer, result, start, *, rework=False):
    """측정 기록 실패로 이미 끝난 역할을 다시 실행하지 않는다."""
    try:
        record(prof, key, layer, result, (time.monotonic_ns() - start) // 1_000_000, rework=rework)
    except (OSError, ValueError, fsutil.LockTimeout, state.StateError):
        result["USAGE"] = "unavailable"


def _totals(calls):
    totals = {"calls": len(calls)}
    for metric in METRICS:
        values = [row[metric] for row in calls if row[metric] is not None]
        totals[metric] = sum(values) if len(values) == len(calls) and calls else None
    if totals["input"] is not None and totals["cached"] is not None and totals["cached"] <= totals["input"]:
        totals["uncached"] = totals["input"] - totals["cached"]
    else:
        totals["uncached"] = None
    return totals


def summary(prof, key):
    path = _path(prof, key)
    sessions = fsutil.read_json(path) if path.exists() else {}
    layers = {}
    for layer in LAYERS:
        rows = [s for s in sessions.values() if s["layer"] == layer]
        calls = [r for s in rows for r in s["calls"]]
        if rows:
            layers[layer] = {"sessions": len(rows), **_totals(calls),
                             "rework": _totals([r for r in calls if r["rework"]])}
    data = state.read(prof, key) if state.path_for(prof, key).exists() else {}
    return {"layers": layers, "rollbacks": data.get("rollbacks", {}), "sessions": len(sessions),
            "total": _totals([r for s in sessions.values() for r in s["calls"]])}
