"""Orca 보드에서 제출한 판정을 읽고 처리 기록으로 옮긴다."""

from __future__ import annotations

import os
import re
from pathlib import Path

from . import fsutil
from .contracts import gate as gate_contract


SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
OPTIONS = {
    "continuation": ("proceed", "defer"),
    "approval": ("approve", "revise-plan"),
    "security": ("ok", "needs-fix"),
    "merge": ("merged", "hold"),
}
# 러너가 만드는 표준 Q. 러너는 이 답을 선택지 번호로만 나눈다(skills/run-item/references/decisions.md).
NUMBERED_KINDS = {"verify-skip", "rollback-limit", "align-conflict", "handoff-limit"}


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
    if not SAFE_ID.fullmatch(request) or len(reason) > 500 or "\0" in reason:
        return None
    if choice == "others":
        options = data.get("options")
        if kind not in gate_contract.KINDS or not reason.strip():
            return None
        if not isinstance(options, list) or not 2 <= len(options) <= gate_contract.MAX_OPTIONS:
            return None
        if not all(isinstance(opt, str) and opt.strip() for opt in options):
            return None
        return data
    choices = OPTIONS.get(kind, ())
    if choice not in choices or (choice == choices[1] and not reason.strip()):
        return None
    return data


def pending(prof: dict, run: str) -> list[dict]:
    project = prof["project"]["name"]
    return [data for path in sorted(_directory(prof, run).glob("*.json"))
            if SAFE_ID.fullmatch(path.stem) and (data := _read(path, project, run)) is not None]


def gate_status(request: dict, gates: dict[str, dict]) -> str:
    gate = gates.get(request["gate"])
    if gate is None or gate.get("kind") != request["kind"]:
        return "stale"
    options = gate.get("options") or []
    if request["choice"] == "others":
        if options != request["options"]:
            return "stale"
    elif request["choice"] not in options:
        return "stale"
    if gate.get("status") == "pending":
        return "pending"
    answer = resolution(request)
    if gate.get("status") == "resolved" and answer and gate.get("resolution") == answer:
        return "resolved"
    return "stale"


def resolution(request: dict) -> str | None:
    """감독이 직접 검토할 글은 게이트 판정으로 바꾸지 않는다."""
    choice = request["choice"]
    if choice == "others":
        text = request["reason"].strip()
        if request["kind"] not in gate_contract.WORKER_KINDS:
            return None
        options = request["options"]
        # 번호와 선택지 본문이 다른 답을 뜻하면 감독에게 확인을 맡긴다.
        if text.isdigit() and text not in {str(n) for n in range(1, len(options) + 1)}:
            return None
        if text in options and not text.isdigit():
            text = str(options.index(text) + 1)
        if text in options and text != str(options.index(text) + 1):
            return None
        if len(text.splitlines()) != 1 or " / " in text:
            return None  # decision/v1의 다른 답과 섞인다.
        if request["kind"] in NUMBERED_KINDS and not text.isdigit():
            return None  # 번호가 아닌 답은 러너에 분기가 없다. 감독이 사용자의 뜻을 확인한다.
        return text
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
