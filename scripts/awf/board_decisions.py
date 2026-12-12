"""Orca 보드에서 제출한 판정을 읽고 처리 기록으로 옮긴다."""

from __future__ import annotations

import os
import re
from pathlib import Path

from . import fsutil


SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
OPTIONS = {
    "continuation": ("proceed", "defer"),
    "approval": ("approve", "revise-plan"),
    "security": ("ok", "needs-fix"),
    "merge": ("merged", "hold"),
}


def _directory(prof: dict, run: str) -> Path:
    if not SAFE_ID.fullmatch(run):
        raise ValueError("Run ID 를 읽을 수 없어요")
    return Path(prof["paths"]["state_dir"]) / "board-decisions" / run


def _read(path: Path, project: str, run: str) -> dict | None:
    try:
        data = fsutil.read_json(path)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != 1:
        return None
    if (data.get("project"), data.get("run"), data.get("gate")) != (project, run, path.stem):
        return None
    request, reason, kind, choice = (data.get(k) for k in ("id", "reason", "kind", "choice"))
    if not all(isinstance(v, str) for v in (request, reason, kind, choice)):
        return None
    choices = OPTIONS.get(kind, ())
    if not SAFE_ID.fullmatch(request) or choice not in choices or len(reason) > 500:
        return None
    if choice == choices[1] and not reason.strip():
        return None
    return data


def pending(prof: dict, run: str) -> list[dict]:
    project = prof["project"]["name"]
    return [data for path in sorted(_directory(prof, run).glob("*.json"))
            if SAFE_ID.fullmatch(path.stem) and (data := _read(path, project, run)) is not None]


def gate_status(request: dict, gates: dict[str, dict]) -> str:
    gate = gates.get(request["gate"])
    if gate is None or gate.get("kind") != request["kind"] or request["choice"] not in (gate.get("options") or []):
        return "stale"
    if gate.get("status") == "pending":
        return "pending"
    if gate.get("status") == "resolved" and gate.get("resolution") == resolution(request):
        return "resolved"
    return "stale"


def resolution(request: dict) -> str:
    choice = request["choice"]
    if choice in ("revise-plan", "needs-fix", "hold"):
        return f"{choice}: {request['reason']}"
    return choice


def acknowledge(prof: dict, run: str, gate: str, request: str) -> bool:
    if not SAFE_ID.fullmatch(gate) or not SAFE_ID.fullmatch(request):
        return False
    directory = _directory(prof, run)
    path = directory / f"{gate}.json"
    archive = directory / "handled" / f"{request}.json"
    with fsutil.file_lock(path):
        data = _read(path, prof["project"]["name"], run)
        if data is None or data["id"] != request:
            return archive.is_file()
        archive.parent.mkdir(mode=0o700, exist_ok=True)
        os.replace(path, archive)
    return True
