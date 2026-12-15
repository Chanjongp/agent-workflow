"""spec/v1 검증기. 계약: contracts/spec/v1/README.md

명세 파일 하나(frontmatter + 본문)를 본다. 절은 `##` 제목으로 나눈다.
"""

from __future__ import annotations

import re

from .. import markdown, style
from . import decision, ledger
from ._common import AC_ID, DATE, keyed_sections, keyed_table, pii_errors, require_sections, split_doc

ID_RE = re.compile(r"^SPEC-[0-9]{4}$")
ADR_RE = re.compile(r"^ADR-[0-9]{4}$")
CIR_RE = re.compile(r"^CIR-[0-9]{4}$")
STEP_RE = re.compile(r"^S[1-9][0-9]*$")
STEP_IN_CELL_RE = re.compile(r"\bS[1-9][0-9]*\b")
# 작업 항목 ID 는 트래커마다 꼴이 다르다. 경로 · URL 이 아니면 받는다.
ITEM_ID_RE = re.compile(r"^[A-Za-z0-9#][A-Za-z0-9#_.:-]*$")
REVISION_RE = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2}) (\S.*?) — (\S.*)$")
AC_LINE_RE = re.compile(r"^(?:[-*]\s+)?(AC-[A-Z]?[0-9]{2,})(?:[:.)]\s*|\s+|$)(.*)$")
CHECKBOX_RE = re.compile(r"^\s*(?:[-*]|[0-9]+[.)])\s+\[[ xX]\]")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
LEAD_COMMENTS_RE = re.compile(r"\A(?:[ \t]*<!--.*?-->[ \t]*\n)+(?=---[ \t]*\n)", re.S)
FENCE_RE = re.compile(r"^\s*(```|~~~)")

STATUSES = {"draft", "approved", "superseded", "withdrawn"}
SOURCES = {"egm", "markdown-prd", "manual"}
REQUIRED_KEYS = ["id", "title", "status", "revisions"]
REQUIRED_SECTIONS = ["problem", "goals", "non_goals", "acceptance", "steps", "boundaries", "decisions", "alternatives"]
OPTIONAL_SECTIONS = ["overview", "terms", "flows", "tech_plan", "nfr", "risks", "decided"]
STEP_COLUMNS = ["step", "outcome", "ac", "depends", "item"]
PROGRESS_COLUMNS = {"status", "state"}
EMPTY_CELLS = {"", "-"}


def strip_lead_comments(text: str) -> str:
    """frontmatter 앞에 붙은 HTML 주석 줄(예시 파일의 reason 줄)을 뗀다."""
    return LEAD_COMMENTS_RE.sub("", text, count=1)


def strip_comments(text: str) -> str:
    return COMMENT_RE.sub("", text)


def as_list(value) -> list | None:
    """목록 칸 값. 비어 있으면 [], 목록이 아니면 None."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return None


def is_item_id(value) -> bool:
    text = str(value)
    return bool(ITEM_ID_RE.match(text)) and not text.lower().endswith(".md")


def unfenced_lines(text: str) -> list[str]:
    out, in_fence = [], False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(line)
    return out


def progress_errors(body: str) -> list[str]:
    """진행 상태(체크박스 · 상태 열)를 찾는다."""
    errors = []
    if any(CHECKBOX_RE.match(line) for line in unfenced_lines(body)):
        errors.append("명세에 체크박스(진행 상태)가 있다")
    aliases = style.column_aliases()
    for header, _rows in markdown.tables(body):
        keys = {aliases.get(markdown.normalize_title(h), markdown.normalize_title(h)) for h in header}
        if keys & PROGRESS_COLUMNS:
            errors.append(f"명세 표에 상태 열이 있다: {' | '.join(header)}")
    return errors


def parse_acceptance(text: str) -> tuple[list[str], list[str]]:
    """수용 기준 절의 AC ID 목록(나온 순서)과 오류."""
    ids: list[str] = []
    errors: list[str] = []
    for line in strip_comments(text).splitlines():
        s = line.strip()
        if not s or line.startswith((" ", "\t")):
            continue
        m = AC_LINE_RE.match(s)
        if m:
            if not m.group(2).strip():
                errors.append(f"{m.group(1)}: 관찰할 결과가 비어 있다")
            if m.group(1) in ids:
                errors.append(f"{m.group(1)}: 수용 기준 ID 가 두 번 나온다")
            ids.append(m.group(1))
        elif s.startswith(("- ", "* ")):
            errors.append(f"수용 기준 목록 줄은 AC-nn 으로 시작한다: {s[:50]}")
    return ids, errors


def _frontmatter(data: dict) -> list[str]:
    errors = [f"frontmatter 필수 키 {k} 가 없다" for k in REQUIRED_KEYS if data.get(k) in (None, "", [])]
    sid = data.get("id")
    if sid is not None and not ID_RE.match(str(sid)):
        errors.append(f"id {sid!r} 는 SPEC-NNNN 꼴이 아니다")
    status = data.get("status")
    if status is not None and status not in STATUSES:
        errors.append(f"status {status!r} 는 {sorted(STATUSES)} 밖이다")
    revisions = as_list(data.get("revisions"))
    if revisions is None:
        errors.append("revisions 는 목록이다")
    else:
        dates = []
        for rev in revisions:
            m = REVISION_RE.match(str(rev))
            if not m or not DATE.match(m.group(1)):
                errors.append(f"revisions 항목 꼴은 `YYYY-MM-DD <무엇을> — <왜>` 다: {str(rev)[:50]}")
            else:
                dates.append(m.group(1))
        if dates != sorted(dates):
            errors.append("revisions 는 날짜 순서로 덧붙인다")
    approved = data.get("approved")
    if approved is not None and not DATE.match(str(approved)):
        errors.append(f"approved {approved!r} 는 YYYY-MM-DD 가 아니다")
    if status == "approved" and approved is None:
        errors.append("status 가 approved 면 approved 날짜가 있어야 한다")
    if status == "draft" and approved is not None:
        errors.append("status 가 draft 면 approved 를 쓰지 않는다")
    if status == "superseded" and not data.get("superseded_by"):
        errors.append("status 가 superseded 면 superseded_by 가 있어야 한다")
    if data.get("superseded_by") and status != "superseded":
        errors.append("superseded_by 는 status 가 superseded 일 때만 쓴다")
    source = data.get("source")
    if source is not None and source not in SOURCES:
        errors.append(f"source {source!r} 는 {sorted(SOURCES)} 밖이다")
    errors += _links(data)
    errors += local_term_errors(data)
    errors += ledger.validate_drift_fields(data)  # drift 칸(code_*)의 규칙은 ledger/v1 이 정한다
    return errors


def local_term_errors(data: dict) -> list[str]:
    errors = []
    names = set()
    for field in ("local_aliases", "local_id_patterns"):
        values = as_list(data.get(field))
        if not isinstance(values, list):
            errors.append(f"{field} 는 목록이다")
            continue
        for i, value in enumerate(values):
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{field}[{i}] 는 비어 있지 않은 글이다")
            elif field == "local_aliases":
                name, _, meaning = value.partition("=")
                if (not name or name.strip() != name or not meaning.strip() or name in names
                        or re.search(r"(?:^|\s)(?:[~/]|[a-zA-Z]:[\\/])", meaning)):
                    errors.append(f"{field}[{i}] 는 중복 없는 약칭=공개할 뜻으로 쓴다")
                names.add(name)
            else:
                try:
                    re.compile(value)
                except (re.error, OverflowError, RecursionError):
                    errors.append(f"{field}[{i}] 정규식이 올바르지 않다")
    return errors


def _links(data: dict) -> list[str]:
    """연결 필드는 ID 만 쓴다."""
    errors: list[str] = []
    parent = data.get("parent")
    if parent is not None and not is_item_id(parent):
        errors.append(f"parent {parent!r} 는 작업 항목 ID 가 아니다(경로 · URL 금지)")
    checks = [("items", is_item_id, "작업 항목 ID"), ("followups", is_item_id, "작업 항목 ID"),
              ("adr", lambda v: bool(ADR_RE.match(str(v))), "ADR-NNNN"),
              ("cir", lambda v: bool(CIR_RE.match(str(v))), "CIR-NNNN"),
              ("tags", lambda v: isinstance(v, str) and bool(v.strip()), "글")]
    for key, ok, what in checks:
        values = as_list(data.get(key))
        if values is None:
            errors.append(f"{key} 는 목록이다")
            continue
        errors += [f"{key} 의 {v!r} 는 {what} 꼴이 아니다" for v in values if not ok(v)]
    supersedes = data.get("supersedes")
    for v in (supersedes if isinstance(supersedes, list) else [supersedes] if supersedes is not None else []):
        if not ID_RE.match(str(v)):
            errors.append(f"supersedes 의 {v!r} 는 SPEC-NNNN 이 아니다")
    by = data.get("superseded_by")
    if by is not None and not ID_RE.match(str(by)):
        errors.append(f"superseded_by {by!r} 는 SPEC-NNNN 이 아니다")
    return errors


def _split_ids(cell: str, pattern: re.Pattern) -> tuple[list[str], str]:
    """칸에서 ID 를 뽑고, ID · 구분자(, · 공백)를 뺀 나머지를 돌려준다."""
    ids = pattern.findall(cell)
    rest = re.sub(r"[,·\s]", "", pattern.sub("", cell))
    return ids, rest


def _steps(section: markdown.Section | None, ac_ids: list[str]) -> tuple[list[dict], list[str]]:
    if section is None:
        return [], []
    found = keyed_table(section.text, STEP_COLUMNS)
    if found is None:
        return [], ["단계 절에 표(열 step · outcome · ac · depends · item)가 없다"]
    _keys, rows = found
    errors: list[str] = []
    if not rows:
        errors.append("단계 표에 행이 없다")
    steps: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        sid = row.get("step", "").strip()
        if not STEP_RE.match(sid):
            errors.append(f"단계 ID {sid!r} 는 S<n> 꼴이 아니다")
        if sid in seen:
            errors.append(f"{sid}: 단계 ID 가 두 번 나온다")
        seen.add(sid)
        if not row.get("outcome", "").strip():
            errors.append(f"{sid}: 확인할 결과(outcome)가 비어 있다")
        acs, rest = _split_ids(row.get("ac", ""), AC_ID)
        if not acs:
            errors.append(f"{sid}: ac 칸에 AC ID 가 없다")
        if rest:
            errors.append(f"{sid}: ac 칸에는 AC ID 목록만 쓴다")
        for ac in acs:
            if ac not in ac_ids:
                errors.append(f"{sid}: {ac} 가 수용 기준에 없다")
        dep_cell = row.get("depends", "").strip()
        deps: list[str] = []
        if dep_cell not in EMPTY_CELLS:
            deps, rest = _split_ids(dep_cell, STEP_IN_CELL_RE)
            if rest or not deps:
                errors.append(f"{sid}: depends 칸은 단계 ID 목록 또는 - 다")
        item = row.get("item", "").strip()
        if item not in EMPTY_CELLS and not is_item_id(item):
            errors.append(f"{sid}: item 칸 {item!r} 는 작업 항목 ID 하나가 아니다")
        steps.append({"id": sid, "ac": acs, "depends": deps, "item": "" if item in EMPTY_CELLS else item})
    ids = {s["id"] for s in steps}
    for s in steps:
        for d in s["depends"]:
            if d == s["id"]:
                errors.append(f"{s['id']}: 자기 자신을 선행으로 둔다")
            elif d not in ids:
                errors.append(f"{s['id']}: 선행 {d} 가 단계 표에 없다")
    errors += _cycle_errors(steps)
    covered = {ac for s in steps for ac in s["ac"]}
    errors += [f"{ac}: 어느 단계에도 속하지 않는다" for ac in ac_ids if ac not in covered]
    return steps, errors


def _cycle_errors(steps: list[dict]) -> list[str]:
    graph = {s["id"]: [d for d in s["depends"] if d != s["id"]] for s in steps}
    state: dict[str, int] = {}

    def visit(node: str) -> bool:
        state[node] = 1
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1 or (state.get(nxt) is None and nxt in graph and visit(nxt)):
                return True
        state[node] = 2
        return False

    for node in graph:
        if state.get(node) is None and visit(node):
            return ["단계 선행 관계에 순환이 있다"]
    return []


def _item_links(data: dict, steps: list[dict]) -> list[str]:
    """단계 표 item 칸과 frontmatter items 는 같은 작업 항목 집합이다."""
    errors: list[str] = []
    fm_items = as_list(data.get("items")) or []
    fm = [str(v) for v in fm_items]
    table = [s["item"] for s in steps if s["item"]]
    if data.get("status") == "draft" and (fm or table):
        errors.append("draft 명세에는 작업 항목을 연결하지 않는다(items · 단계 표 item 칸)")
    for item in table:
        if item not in fm:
            errors.append(f"단계 표의 작업 항목 {item} 가 frontmatter items 에 없다")
    for item in fm:
        if item not in table:
            errors.append(f"frontmatter items 의 {item} 가 단계 표 item 칸에 없다")
    dup = {i for i in table if table.count(i) > 1}
    errors += [f"작업 항목 {i} 가 두 단계에 걸려 있다" for i in sorted(dup)]
    return errors


def _decision_ids(text: str) -> set[str]:
    found = keyed_table(text, ["id"])
    return {r.get("id", "").strip() for r in found[1]} if found else set()


def validate(text: str) -> list[str]:
    data, body, errors = split_doc(strip_lead_comments(text))
    if errors:
        return errors
    if not data:
        return ["frontmatter 가 없다"]
    errors += _frontmatter(data)
    secs, sec_errors = keyed_sections(body, "spec", level=2)
    errors += sec_errors
    errors += require_sections(secs, REQUIRED_SECTIONS)
    for key in REQUIRED_SECTIONS:
        if key in secs and not strip_comments(secs[key].text).strip():
            errors.append(f"절 {key} 가 비어 있다")
    ac_ids: list[str] = []
    if "acceptance" in secs:
        ac_ids, ac_errors = parse_acceptance(secs["acceptance"].text)
        errors += ac_errors
        if not ac_ids:
            errors.append("수용 기준 절에 AC 줄이 없다")
    steps, step_errors = _steps(secs.get("steps"), ac_ids)
    errors += step_errors
    errors += _item_links(data, steps)
    open_ids: set[str] = set()
    if "decisions" in secs:
        dtext = strip_comments(secs["decisions"].text)
        errors += [f"결정 필요: {e}" for e in decision.validate_table(dtext)]
        open_ids = _decision_ids(dtext)
    if "decided" in secs:
        both = open_ids & _decision_ids(strip_comments(secs["decided"].text))
        errors += [f"{d}: 정해진 결정과 결정 필요에 함께 있다" for d in sorted(both)]
    errors += progress_errors(body)
    errors += pii_errors(text)
    return errors
