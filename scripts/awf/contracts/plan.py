"""plan/v1 검증기. 계약: contracts/plan/v1/README.md

- `validate(text)`: 계획 파일 하나(`<work_dir>/plan.md` 또는 트래커 계획 기록)를 본다.
- `validate_against(plan_text, work_item_text)`: 계획의 T-nn ↔ 작업 항목 AC 대응을 본다.
  파일 하나로는 작업 항목의 AC 목록을 모르므로 따로 둔다.
"""

from __future__ import annotations

import re

from . import work_item
from ._common import AC_ID, T_ID, keyed_sections, pii_errors, require_sections
from .spec import strip_comments

PLAN_MARKER = "<!-- aw:plan -->"
REQUIRED_SECTIONS = ["plan", "tasks"]
OPTIONAL_SECTIONS = ["changes"]
TASK_RE = re.compile(
    r"^[-*]\s+\[([ xX])\]\s+(T-[0-9]{2,}):\s*(\S.*?)\s*"
    r"\(\s*(AC-[A-Z]?[0-9]{2,}(?:\s*[,·]\s*AC-[A-Z]?[0-9]{2,})*)\s*\)\s*$"
)
CHANGE_RE = re.compile(r"^[-*]\s+change ([0-9]{4}-[0-9]{2}-[0-9]{2}): (\S.*)$")
VERIFY_RE = re.compile(r"^[-*]\s+verify (run-[1-9][0-9]*) ([0-9]{4}-[0-9]{2}-[0-9]{2}): (.+?) — (\S.*)$")


def _marker_errors(text: str) -> list[str]:
    """`<!-- aw:plan -->` 가 있으면 내용 줄보다 먼저 나온다(앞에는 주석 · 빈 줄만)."""
    lines = text.splitlines()
    hits = [i for i, line in enumerate(lines) if line.strip() == PLAN_MARKER]
    if not hits:
        return []
    errors = []
    if len(hits) > 1:
        errors.append("계획 표식 <!-- aw:plan --> 가 두 번 나온다")
    before = lines[:hits[0]]
    if any(line.strip() and not (line.strip().startswith("<!--") and line.strip().endswith("-->")) for line in before):
        errors.append("계획 표식 <!-- aw:plan --> 는 첫 줄에 둔다")
    return errors


def parse_tasks(text: str) -> tuple[dict[str, list[str]], list[str]]:
    """tasks 절 → ({T-nn: [AC-nn]}, 오류)."""
    tasks: dict[str, list[str]] = {}
    errors: list[str] = []
    for line in strip_comments(text).splitlines():
        s = line.strip()
        if not s or line.startswith((" ", "\t")):
            continue
        m = TASK_RE.match(s)
        if m:
            tid = m.group(2)
            if tid in tasks:
                errors.append(f"{tid}: 작업 ID 가 두 번 나온다")
            tasks[tid] = AC_ID.findall(m.group(4))
            continue
        if s.startswith(("- ", "* ")) or T_ID.search(s):
            errors.append(f"작업 줄 꼴은 `- [ ] T-nn: <행동> (AC-nn[, AC-nn])` 이다: {s[:60]}")
    return tasks, errors


def _changes(text: str, tasks: dict[str, list[str]]) -> list[str]:
    errors: list[str] = []
    for line in strip_comments(text).splitlines():
        s = line.strip()
        if not s or line.startswith((" ", "\t")) or not s.startswith(("- ", "* ")):
            continue
        if CHANGE_RE.match(s):
            continue
        m = VERIFY_RE.match(s)
        if not m:
            errors.append(f"변경 기록 줄은 `- change YYYY-MM-DD: …` 또는 `- verify run-<n> YYYY-MM-DD: <T 목록> — <기록 위치>` 다: {s[:60]}")
            continue
        tids = T_ID.findall(m.group(3))
        if not tids:
            errors.append(f"{m.group(1)}: 체크한 작업(T-nn) 목록이 없다")
        errors += [f"{m.group(1)}: {t} 가 작업 목록에 없다" for t in tids if t not in tasks]
    return errors


def _sections(text: str):
    return keyed_sections(text, "plan", level=2)


def validate(text: str) -> list[str]:
    errors = _marker_errors(text)
    body = text.replace(PLAN_MARKER, "", 1)
    secs, sec_errors = _sections(body)
    errors += sec_errors
    errors += require_sections(secs, REQUIRED_SECTIONS)
    for key in REQUIRED_SECTIONS:
        if key in secs and not strip_comments(secs[key].text).strip():
            errors.append(f"절 {key} 가 비어 있다")
    tasks: dict[str, list[str]] = {}
    if "tasks" in secs:
        tasks, task_errors = parse_tasks(secs["tasks"].text)
        errors += task_errors
        if not tasks:
            errors.append("작업 목록 절에 T-nn 줄이 없다")
    if "changes" in secs:
        errors += _changes(secs["changes"].text, tasks)
    errors += work_item.knowledge_path_errors(body, allow_spec_id=True)
    errors += pii_errors(text)
    return errors


def validate_against(plan_text: str, work_item_text: str) -> list[str]:
    """모든 작업 항목 AC 가 T-nn 하나 이상에 걸리고, T-nn 이 작업 항목에 없는 AC 를 가리키지 않는지 본다."""
    secs, _ = _sections(plan_text.replace(PLAN_MARKER, "", 1))
    if "tasks" not in secs:
        return ["계획에 작업 목록 절이 없다"]
    tasks, _ = parse_tasks(secs["tasks"].text)
    item_acs = work_item.acceptance_ids(work_item_text)
    if not item_acs:
        return ["작업 항목에서 수용 기준 AC 를 찾지 못했다"]
    errors: list[str] = []
    for tid, acs in tasks.items():
        errors += [f"{tid}: {ac} 가 작업 항목 수용 기준에 없다" for ac in acs if ac not in item_acs]
    covered = {ac for acs in tasks.values() for ac in acs}
    errors += [f"{ac}: 이 AC 를 맡는 작업(T-nn)이 없다" for ac in item_acs if ac not in covered]
    return errors
