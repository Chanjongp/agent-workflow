"""handoff/v1 검증기. 계약: contracts/handoff/v1/README.md

인계 파일(마크다운) 하나를 본다. 첫 줄의 scope 로 필수 절이 갈린다.
- role:<stage> · runner → goal · done · remaining · changed_files · constraints · blocked · first_action
- supervisor → in_progress · align_queue · waiting · user_said · next
"""

from __future__ import annotations

import re

from ._common import keyed_sections, keyed_table, pii_errors, require_sections
from ..markdown import tables

TITLE_RE = re.compile(
    r"^# handoff — (role:([a-z]+)|runner|supervisor) (\S+) \(context ([0-9]+(?:\.[0-9]+)?%|unknown)\)$")
ROLE_STAGES = {"analyze", "implement", "ship", "verify", "review"}
WORKER_SECTIONS = ["goal", "done", "remaining", "changed_files", "constraints", "blocked", "first_action"]
SUPERVISOR_SECTIONS = ["in_progress", "align_queue", "waiting", "user_said", "next"]
FILE_STATES = {"done", "in_progress", "revert"}
QUEUE_STATES = {"aligning", "merge_gate", "align_wait"}
EMPTY = {"없음", "none"}
NUMBERED = re.compile(r"^\s*[0-9]+\.\s+\S")


def _lead_trimmed(lines: list[str]) -> list[str]:
    """앞쪽 빈 줄과 한 줄짜리 HTML 주석(예시의 reason 줄 등)을 건너뛴다."""
    i = 0
    while i < len(lines) and (not lines[i].strip() or
                              (lines[i].strip().startswith("<!--") and lines[i].strip().endswith("-->"))):
        i += 1
    return lines[i:]


def _content(sec) -> list[str]:
    return [line.strip() for line in sec.lines if line.strip() and not line.strip().startswith("<!--")]


def _is_empty_marker(lines: list[str]) -> bool:
    return len(lines) == 1 and lines[0].lower() in EMPTY


def validate(text: str) -> list[str]:
    lines = _lead_trimmed(text.splitlines())
    if not lines:
        return ["인계 파일이 비어 있다"]
    errors: list[str] = []
    m = TITLE_RE.match(lines[0].strip())
    if not m:
        return ["첫 줄은 `# handoff — <role:<stage>|runner|supervisor> <key> (context <pct>%)` 이어야 한다"]
    scope, stage = m.group(1), m.group(2)
    if stage is not None and stage not in ROLE_STAGES:
        errors.append(f"role 인계의 단계 {stage} 는 {' · '.join(sorted(ROLE_STAGES))} 밖이다")

    body = "\n".join(lines[1:])
    found, dup = keyed_sections(body, "handoff", level=2)
    errors += dup
    if scope == "supervisor":
        need, other = SUPERVISOR_SECTIONS, WORKER_SECTIONS
    else:
        need, other = WORKER_SECTIONS, SUPERVISOR_SECTIONS
    errors += require_sections(found, need)
    for k in other:
        if k in found:
            errors.append(f"절 {k} 는 {scope.split(':')[0]} 인계에 쓰지 않는다")
    for k in need:
        if k in found and not _content(found[k]):
            errors.append(f"절 {k} 가 비어 있다(없으면 없음 을 쓴다)")

    if scope == "supervisor":
        errors += _in_progress(found)
        errors += _align_queue(found)
    else:
        errors += _remaining(found)
        errors += _changed_files(found)
        if "first_action" in found and _is_empty_marker(_content(found["first_action"])):
            errors.append("first_action 은 없음 이 될 수 없다(이어받는 쪽이 처음 할 행동 하나)")
    errors += pii_errors(text)
    return errors


def _remaining(found: dict) -> list[str]:
    if "remaining" not in found:
        return []
    content = _content(found["remaining"])
    if not content or _is_empty_marker(content):
        return []
    if not any(NUMBERED.match(line) for line in content):
        return ["remaining 은 순서가 있는 번호 목록(1. 2. …)으로 쓴다"]
    return []


def _table_rows(sec, required: list[str], rename: dict[str, str]) -> tuple[list[str], list[dict]] | None:
    """열 머리를 열 키로 바꾼 표. rename 은 팩의 같은 표시 문자열로 생긴 다른 키를 이 절의 키로 맞춘다."""
    found = keyed_table(sec.text, [], contract="handoff")
    if found is None:
        return None
    keys, rows = found
    # 머리 정규화가 밑줄을 지우므로(spec_ref → specref) 열 키 꼴로 되돌린다.
    rename = {**{r.replace("_", ""): r for r in required}, **rename}
    keys = [rename.get(k, k) for k in keys]
    rows = [{rename.get(k, k): v for k, v in row.items()} for row in rows]
    if not all(r in keys for r in required):
        return None
    return keys, rows


def _changed_files(found: dict) -> list[str]:
    if "changed_files" not in found:
        return []
    sec = found["changed_files"]
    if _is_empty_marker(_content(sec)):
        return []
    table = _table_rows(sec, ["file", "state", "note"], {"status": "state"})
    if table is None:
        return ["changed_files 는 file · state · note 열의 표다(바꾼 파일이 없으면 없음)"]
    errors = []
    for row in table[1]:
        if not row.get("file"):
            errors.append("changed_files 의 file 칸이 비어 있다")
        if row.get("state") not in FILE_STATES:
            errors.append(f"changed_files 의 state {row.get('state')!r} 는 {' · '.join(sorted(FILE_STATES))} 밖이다")
    return errors


def _in_progress(found: dict) -> list[str]:
    if "in_progress" not in found:
        return []
    sec = found["in_progress"]
    if _is_empty_marker(_content(sec)):
        return []
    table = _table_rows(sec, ["item", "stage", "task", "exempt", "spec_ref", "memo"], {"step": "stage"})
    if table is None:
        return ["in_progress 는 item · stage · task · exempt · spec_ref · memo 열의 표다(없으면 없음)"]
    errors = []
    for row in table[1]:
        if row.get("exempt") not in ("yes", "no"):
            errors.append(f"in_progress 의 exempt 는 yes 또는 no 다: {row.get('exempt')!r}")
    return errors


def _align_queue(found: dict) -> list[str]:
    if "align_queue" not in found:
        return []
    sec = found["align_queue"]
    if _is_empty_marker(_content(sec)):
        return []
    if not tables(sec.text):
        return ["align_queue 는 order · item · change · state 열의 표다(없으면 없음)"]
    table = _table_rows(sec, ["order", "item", "change", "state"], {"status": "state"})
    if table is None:
        return ["align_queue 표에 order · item · change · state 열이 없다"]
    errors = []
    for row in table[1]:
        state = row.get("state", "")
        if state.split(" ", 1)[0] not in QUEUE_STATES:
            errors.append(f"align_queue 의 state {state!r} 는 {' · '.join(sorted(QUEUE_STATES))} 밖이다")
    return errors

