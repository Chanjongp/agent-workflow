"""stage-report/v1 검증기. 계약: contracts/stage-report/v1/README.md"""

from __future__ import annotations

import re

from ._common import kv_lines, pii_errors
from .decision import is_question_line, validate_question_line

KEYS = ["STATUS", "STAGE", "ARTIFACTS", "CHECKS", "WRITES", "NOT_DONE", "DECISIONS", "NEXT_INPUT"]
REQUIRED = ["STATUS", "STAGE", "ARTIFACTS", "CHECKS", "WRITES", "NOT_DONE", "NEXT_INPUT"]
STATUSES = {"done", "needs_decision", "blocked", "failed"}
STAGES = {"analyze", "implement", "ship", "verify"}
MAX_LINES = 40
CHECK_LINE = re.compile(r"^(?:-\s+)?.+ — (pass|fail|n/a)(?: — .+)?$")
WRITES_LINE = re.compile(r"^(?:-\s+)?\S+ · (body|record|change) · \S.*$")
ARTIFACT_ITEM = re.compile(r"^[a-z][a-z0-9_]*=\S")
HANDOFF_RE = re.compile(r"^HANDOFF (\S+)$")
PCT_RE = re.compile(r"^CONTEXT_PCT=([0-9]+(?:\.[0-9]+)?|unknown)$")


def extract_block(text: str) -> str:
    """메시지 전체가 와도 마지막 `STATUS:` 줄부터를 보고 블록으로 본다."""
    lines = text.rstrip().splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("STATUS:")]
    if starts:
        return "\n".join(lines[starts[-1]:])
    return "\n".join(lines[-2:]) if len(lines) >= 2 else text


def validate(text: str, max_lines: int = MAX_LINES) -> list[str]:
    """max_lines 는 profile `limits.report_max_lines` 를 넘길 때 쓴다."""
    block = extract_block(text)
    lines = [line for line in block.splitlines() if line.strip()]
    if lines and HANDOFF_RE.match(lines[0]):
        return _validate_handoff(lines)
    errors: list[str] = []
    if len(lines) > max_lines:
        errors.append(f"보고가 {len(lines)}줄이다(상한 {max_lines}줄)")
    items, stray = kv_lines(block)
    for line in stray:
        errors.append(f"키에 속하지 않는 줄: {line[:60]}")
    seen = [k for k, _, _ in items]
    for k in seen:
        if k not in KEYS:
            errors.append(f"모르는 키 {k}")
    if len(set(seen)) != len(seen):
        errors.append("같은 키가 두 번 나온다")
    order = [k for k in seen if k in KEYS]
    if order != sorted(order, key=KEYS.index):
        errors.append(f"키 순서가 {' · '.join(KEYS)} 와 다르다")
    data = {k: (v, cont) for k, v, cont in items}
    for k in REQUIRED:
        if k not in data:
            errors.append(f"필수 키 {k} 가 없다")
    status = data.get("STATUS", ("", []))[0]
    if status and status not in STATUSES:
        errors.append(f"STATUS {status!r} 는 {sorted(STATUSES)} 밖이다")
    stage = data.get("STAGE", ("", []))[0]
    if stage and stage not in STAGES:
        errors.append(f"STAGE {stage!r} 는 {sorted(STAGES)} 밖이다")
    for key in ("ARTIFACTS", "CHECKS", "WRITES", "NOT_DONE", "NEXT_INPUT"):
        if key in data and not data[key][0] and not data[key][1]:
            errors.append(f"{key} 가 비어 있다(없으면 none 을 쓴다)")
    errors += _checks(data)
    errors += _writes(data)
    errors += _artifacts(data)
    errors += _decisions(data, status, stage)
    if status in ("blocked", "failed"):
        detail = " ".join([data.get("NOT_DONE", ("", []))[0], *data.get("NOT_DONE", ("", []))[1], data.get("NEXT_INPUT", ("", []))[0]])
        if detail.strip().lower() in ("", "none"):
            errors.append(f"STATUS {status} 는 NOT_DONE · NEXT_INPUT 에 이유와 다음 행동이 있어야 한다")
    errors += pii_errors(block)
    return errors


def _checks(data: dict) -> list[str]:
    if "CHECKS" not in data:
        return []
    first, cont = data["CHECKS"]
    lines = ([first] if first else []) + [c.strip() for c in cont]
    if lines == ["none"]:
        return []
    return [f"CHECKS 줄 꼴이 `<검사> — pass|fail|n/a [— 이유]` 가 아니다: {line[:60]}"
            for line in lines if not CHECK_LINE.match(line)]


def _lines_of(data: dict, key: str) -> list[str]:
    first, cont = data[key]
    return ([first] if first else []) + [c.strip() for c in cont]


def _writes(data: dict) -> list[str]:
    if "WRITES" not in data:
        return []
    lines = _lines_of(data, "WRITES")
    if lines == ["none"]:
        return []
    return [f"WRITES 줄 꼴이 `<대상> · <body|record|change> · <위치>` 가 아니다: {line[:60]}"
            for line in lines if not WRITES_LINE.match(line)]


def _artifacts(data: dict) -> list[str]:
    if "ARTIFACTS" not in data:
        return []
    lines = _lines_of(data, "ARTIFACTS")
    if lines == ["none"]:
        return []
    errors = []
    for line in lines:
        line = line[2:].strip() if line.startswith("- ") else line
        for part in line.split(" · "):
            if not ARTIFACT_ITEM.match(part.strip()):
                errors.append(f"ARTIFACTS 항목은 `<key>=<value>` 꼴이다: {part.strip()[:40]}")
    return errors


def decision_rows(first: str, cont: list[str]) -> list[str]:
    """키 옆 질문과 이어지는 질문에서 목록 기호를 한 번만 뗀다."""
    rows = ([first] if first and first != "none" else []) + cont
    return [line.strip().removeprefix("- ").strip() for line in rows if line.strip()]


def _decisions(data: dict, status: str, stage: str) -> list[str]:
    errors: list[str] = []
    rows = decision_rows(*data.get("DECISIONS", ("", [])))
    if status == "needs_decision" and not rows:
        errors.append("needs_decision 인데 DECISIONS 가 없다")
    if status != "needs_decision" and rows:
        errors.append("DECISIONS 는 needs_decision 일 때만 쓴다")
    ids = []
    for row in rows:
        if not is_question_line(row) or row.startswith("- "):
            errors.append("DECISIONS 에는 ID 뒤에 공백과 | 가 오는 질문 줄을 쓴다")
            continue
        errors += validate_question_line(row)
        qid = row.split("|", 1)[0].strip()
        if qid in ids:
            errors.append(f"DECISIONS 에 {qid} 가 두 번 나온다")
        ids.append(qid)
    if "DESIGN" in ids:
        if len(ids) > 1:
            errors.append("DESIGN 은 다른 결정 줄 없이 혼자 쓴다")
        if stage and stage != "analyze":
            errors.append("DESIGN 은 analyze 만 보고한다")
    return errors


def _validate_handoff(lines: list[str]) -> list[str]:
    errors = []
    if len(lines) != 2 or not PCT_RE.match(lines[1]):
        errors.append("인계 종료는 `HANDOFF <경로>` 와 `CONTEXT_PCT=<값>` 두 줄이어야 한다")
    return errors
