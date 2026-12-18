"""러너가 기록한 판정과 감독이 관리하는 실제 게이트를 읽을 때만 합친다."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from . import fsutil, state
from .backend_base import OPEN_TASK
from .contracts import decision
from .contracts._common import pii_errors


def _path(prof: dict, key: str) -> Path:
    return Path(prof["paths"]["state_dir"]) / "decisions" / f"{state.check_key(key)}.json"


def record(prof: dict, key: str, rows: list[dict], run_key: str | None = None) -> None:
    if not rows:
        return
    data = state.read(prof, key)
    task = run_key or os.environ.get("AW_RUN_KEY")
    state.check_owner(data, task)
    task = task or (data.get("owner") or {}).get("run_key") or "manual"
    path = _path(prof, key)
    with fsutil.file_lock(path):
        history = fsutil.read_json(path) if path.exists() else {}
        for row in rows:
            if pii_errors(row["basis"]) or not row["basis"].strip() or len(row["basis"]) > 500:
                raise state.StateError("개인정보 없이 판정 근거를 500자 이내로 남긴다")
            row = row.copy()
            line = row.pop("line")
            identity = f"{task}\n{row['round']}\n{line}"
            index = hashlib.sha256(identity.encode()).hexdigest()
            entry = {**row, "task": task, "status": "resolved"}
            if index in history:
                if any(history[index].get(k) != v for k, v in entry.items()):
                    raise state.StateError("같은 질문에 다른 판정 기록이 있다", 3)
                continue
            history[index] = {**entry, "at": state.iso(state.now(prof))}
        fsutil.write_json(path, history)


def delegated(prof, key, text, qid, basis, round_k, run_key):
    matches = [q for line in text.splitlines() if (q := decision.parse_question_line(line)) and q["id"] == qid]
    if (len(matches) != 1 or decision.validate_question_line(matches[0]["line"])
            or not qid.startswith(("Q-", "R-", "D-")) or round_k < 1):
        raise state.StateError("유효한 권장안이 있는 결정 줄 하나와 양수 회차가 필요하다")
    q = matches[0]
    record(prof, key, [{"source": "delegated", "question_id": qid, "resolution": str(q["recommend"]),
                        "line": q["line"], "basis": basis.strip(), "round": round_k}], run_key)
    return f"{qid}: {q['recommend']}"


def snapshot(backend, key: str, run: str | None) -> dict:
    prof = backend.prof
    data = state.read(prof, key)
    names = {key, str(data.get("item_id") or key)}
    tasks = [t for t in backend.task_list(run=run, all_runs=not run) if t.get("item") in names]
    gates = [g for g in backend.gate_list(status="all", run=run, all_runs=not run) if g.get("item") in names]
    path = _path(prof, key)
    local = fsutil.read_json(path).values() if path.exists() else []
    task_runs = {t["id"]: t["run"] for t in tasks}
    history = [{**row, "run": task_runs.get(row["task"])} for row in local
               if not run or row["task"] in task_runs]
    for gate in gates:
        history.append({"source": "gate", "at": gate.get("resolved_at") or gate.get("created_at"),
                        "basis": gate.get("question"), **{k: gate.get(k) for k in (
                            "id", "task", "run", "kind", "question_id", "status", "resolution", "round",
                            "review_round", "origin")}})
    history.sort(key=lambda row: (row["at"] or "", row.get("id", "")))
    active = [{k: t.get(k) for k in ("run", "id", "stage", "status", "result")}
              for t in tasks if t["status"] in OPEN_TASK]
    pending = [g for g in history if g["status"] == "pending"]
    runner = {k: data.get(k) for k in ("stage", "status", "change_ref", "verified_sha")}
    current = [f"{g['kind']}/pending" for g in pending] or [
        "/".join(str(t[k]) for k in ("stage", "status", "result") if t[k]) for t in active]
    return {"key": key, "runner": runner, "active_tasks": active, "history": history,
            "current": current or [f"{runner['stage']}/{runner['status']}"],
            "rollbacks": data.get("rollbacks", {})}
