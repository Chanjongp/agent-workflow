"""role-input/v1 검증기. 계약: contracts/role-input/v1/README.md

러너가 역할을 띄울 때 프롬프트 맨 앞에 두는 `KEY: value` 줄 묶음을 본다.
블록은 첫 빈 줄에서 끝난다. 그 뒤의 글은 검사하지 않는다.
"""

from __future__ import annotations

import json
import re

from ._common import AC_ID, kv_lines, pii_errors
from .decision import parse_answer, validate_question_line
from .stage_report import CHECK_LINE

ROLES = ("analyze", "implement", "ship", "verify")
COMMON_REQUIRED = ["ROLE", "ITEM", "STATE", "WORK_DIR", "REPORT"]
COMMON_OPTIONAL = ["TITLE", "ANALYSIS", "DECISIONS_ANSWERED", "RESUME_FROM", "CONTEXT_HANDOFF"]
ROLE_REQUIRED = {
    "analyze": ["INPUT"],
    "implement": ["WORKSPACE", "BRANCH"],
    "ship": ["WORKSPACE", "BRANCH", "CHECKS_GATE"],
    "verify": ["WORKSPACE", "CHANGE", "EXPECTED_HEAD", "RUN"],
}
ROLE_OPTIONAL = {
    "analyze": ["ITEM_RULES", "WORKSPACE", "MODE", "DESIGN_DOC", "DESIGN_JUDGMENT", "PLAN_REVISION", "DECISION_ADD"],
    "implement": ["APPROVED_PLAN", "DESIGN_DOC", "ROLLBACK_INPUT", "COPY_RULES"],
    "ship": ["MODE", "PRE_REBASE_SHA", "REVIEW_ROUND", "REVIEW_MODELS"],
    "verify": ["BRANCH", "PLAN_RECORD", "RERUN_SCOPE", "PREVIOUS_RUN"],
}
KNOWN = set(COMMON_REQUIRED + COMMON_OPTIONAL).union(
    *ROLE_REQUIRED.values(), *ROLE_OPTIONAL.values())
MULTILINE = {"CHECKS_GATE", "ROLLBACK_INPUT", "DECISION_ADD"}
MODES = {"analyze": {"analyze-first", "direct"}, "ship": {"align"}}
ROLLBACK_KINDS = {"checks", "review", "verify", "security-fix", "comments", "regenerate"}

SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
DESIGN_DOC_RE = re.compile(r"^(\S+)(?: \(step (S[0-9]+)\))?$")
REVIEW_ROUND_RE = re.compile(r"^[1-9][0-9]*(?:[csgr][1-9][0-9]*)?$")
REVIEW_MODELS_RE = re.compile(r"^first \S+ / delta \S+$")
AC_LIST = rf"{AC_ID.pattern}(?:, {AC_ID.pattern})*"
RERUN_RE = re.compile(rf"^(?:all|none(?: — .+)?|{AC_LIST} — .+)$")
CONTEXT_HANDOFF_RE = re.compile(r"^pct=[0-9]+ tokens=[0-9]+ file=\S+$")
GATE_HEAD_RE = re.compile(r"^(pass|skipped — .+)$")
ROLLBACK_HEAD_RE = re.compile(r"^([a-z-]+)(?: — .+)?$")
ADD_ANSWER_RE = re.compile(r"^answer: (D-[0-9]+): (.+?) — (.+)$")


def _lead_trimmed(lines: list[str]) -> list[str]:
    """앞쪽 빈 줄과 한 줄짜리 HTML 주석(예시의 reason 줄 등)을 건너뛴다."""
    i = 0
    while i < len(lines) and (not lines[i].strip() or
                              (lines[i].strip().startswith("<!--") and lines[i].strip().endswith("-->"))):
        i += 1
    return lines[i:]


def block_of(text: str) -> str:
    """앞쪽 빈 줄 · 주석 줄을 건너뛰고 첫 빈 줄 전까지를 블록으로 본다."""
    lines = _lead_trimmed(text.splitlines())
    out = []
    for line in lines:
        if not line.strip():
            break
        out.append(line)
    return "\n".join(out)


def validate(text: str) -> list[str]:
    block = block_of(text)
    if not block:
        return ["역할 입력 블록이 비어 있다"]
    errors: list[str] = []
    first = block.splitlines()[0]
    if not first.startswith("ROLE:"):
        errors.append("첫 줄은 `ROLE: <analyze|implement|ship|verify>` 이어야 한다")
    items, stray = kv_lines(block)
    for line in stray:
        errors.append(f"키에 속하지 않는 줄: {line[:60]}")
    seen = [k for k, _, _ in items]
    for k in sorted({k for k in seen if seen.count(k) > 1}):
        errors.append(f"키 {k} 가 두 번 나온다")
    data = {k: (v, [c.strip() for c in cont]) for k, v, cont in items}

    role = data.get("ROLE", ("", []))[0]
    if role not in ROLES:
        errors.append(f"ROLE {role!r} 는 {' · '.join(ROLES)} 밖이다")
        role = ""

    required = COMMON_REQUIRED + (ROLE_REQUIRED[role] if role else [])
    if role == "ship" and data.get("MODE", ("", []))[0] == "align":
        required = [k for k in required if k != "CHECKS_GATE"]  # 정렬은 검사 게이트를 다시 거치지 않는다
    for k in required:
        if k not in data:
            errors.append(f"필수 키 {k} 가 없다" + (f"({role})" if k not in COMMON_REQUIRED else ""))
    if role:
        allowed = set(COMMON_REQUIRED + COMMON_OPTIONAL + ROLE_REQUIRED[role] + ROLE_OPTIONAL[role])
        for k in seen:
            if k in KNOWN and k not in allowed:
                errors.append(f"키 {k} 는 {role} 입력에 쓰지 않는다")
    for k, (v, cont) in data.items():
        if k in KNOWN and not v and not (k in MULTILINE and cont):
            errors.append(f"키 {k} 의 값이 비어 있다")
        if cont and k not in MULTILINE:
            errors.append(f"키 {k} 는 이어지는 줄을 받지 않는다")

    errors += _values(data, role)
    errors += pii_errors(block)
    return errors


def _values(data: dict, role: str) -> list[str]:
    errors: list[str] = []
    get = lambda k: data.get(k, ("", []))  # noqa: E731

    report = get("REPORT")[0]
    if "REPORT" in data and report != "stage-report/v1":
        errors.append(f"REPORT 는 stage-report/v1 이어야 한다: {report}")
    for k in ("ITEM", "BRANCH", "CHANGE"):
        v = get(k)[0]
        if v and " " in v:
            errors.append(f"{k} 값에 공백이 있다: {v}")

    mode = get("MODE")[0]
    modes = MODES.get(role, set())
    if mode and role in MODES and mode not in modes:
        errors.append(f"{role} 의 MODE {mode!r} 는 {' · '.join(sorted(modes))} 밖이다")
    if mode == "direct" and "ANALYSIS" not in data:
        errors.append("MODE direct 는 분석 문서를 쓸 ANALYSIS 경로가 있어야 한다")
    if mode == "align" and "PRE_REBASE_SHA" not in data:
        errors.append("MODE align 은 rebase 직전 HEAD(PRE_REBASE_SHA)가 있어야 한다")
    if "PRE_REBASE_SHA" in data and mode != "align":
        errors.append("PRE_REBASE_SHA 는 MODE align 과 함께 쓴다")
    pre = get("PRE_REBASE_SHA")[0]
    if pre and not SHA_RE.match(pre):
        errors.append(f"PRE_REBASE_SHA 는 커밋 해시(16진수 7~40자)다: {pre}")
    if "DESIGN_JUDGMENT" in data and get("DESIGN_JUDGMENT")[0] != "yes":
        errors.append("DESIGN_JUDGMENT 값은 yes 하나다")

    if "ITEM_RULES" in data:
        try:
            paths = json.loads(get("ITEM_RULES")[0])
        except ValueError:
            paths = None
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p.strip() for p in paths):
            errors.append("ITEM_RULES 는 경로를 담은 JSON 배열이다")
    design_doc = get("DESIGN_DOC")[0]
    if design_doc:
        m = DESIGN_DOC_RE.match(design_doc)
        if not m:
            errors.append("DESIGN_DOC 꼴은 `<경로> (step S<n>)` 이다")
        elif role == "implement" and not m.group(2):
            errors.append("implement 의 DESIGN_DOC 는 이 항목 몫 `(step S<n>)` 을 붙인다")

    head = get("EXPECTED_HEAD")[0]
    if head and not SHA_RE.match(head):
        errors.append(f"EXPECTED_HEAD 는 커밋 해시(16진수 7~40자)다: {head}")
    run_text = get("RUN")[0]
    run = int(run_text) if run_text.isdigit() else 0
    if run_text and run < 1:
        errors.append(f"RUN 은 1 이상의 정수다: {run_text}")
    if run >= 2:
        for k in ("RERUN_SCOPE", "PREVIOUS_RUN"):
            if k not in data:
                errors.append(f"RUN {run} 은 {k} 가 있어야 한다(2회차부터)")
    scope = get("RERUN_SCOPE")[0]
    if scope and not RERUN_RE.match(scope):
        errors.append("RERUN_SCOPE 꼴은 `all` · `none [— <근거>]` · `AC-01, AC-03 — <근거>` 중 하나다")

    if get("REVIEW_ROUND")[0] and not REVIEW_ROUND_RE.match(get("REVIEW_ROUND")[0]):
        errors.append("REVIEW_ROUND 꼴은 `<k>` 또는 `<k>c<j>` · `<k>s<j>` · `<k>g<j>` · `<k>r<j>` 다")
    if get("REVIEW_MODELS")[0] and not REVIEW_MODELS_RE.match(get("REVIEW_MODELS")[0]):
        errors.append("REVIEW_MODELS 꼴은 `first <등급> / delta <등급>` 이다")
    if get("CONTEXT_HANDOFF")[0] and not CONTEXT_HANDOFF_RE.match(get("CONTEXT_HANDOFF")[0]):
        errors.append("CONTEXT_HANDOFF 꼴은 `pct=<n> tokens=<n> file=<인계 파일 경로>` 다")

    if "DECISIONS_ANSWERED" in data:
        errors += [f"DECISIONS_ANSWERED: {e}" for e in parse_answer(get("DECISIONS_ANSWERED")[0])[1]]
    if "CHECKS_GATE" in data:
        errors += _checks_gate(*get("CHECKS_GATE"))
    if "ROLLBACK_INPUT" in data:
        errors += _rollback(*get("ROLLBACK_INPUT"))
    if "DECISION_ADD" in data:
        errors += _decision_add(*get("DECISION_ADD"))
    return errors


def _strip_dash(line: str) -> str:
    return line[2:].strip() if line.startswith("- ") else line.strip()


def _checks_gate(first: str, cont: list[str]) -> list[str]:
    errors = []
    if not GATE_HEAD_RE.match(first):
        errors.append("CHECKS_GATE 첫 값은 `pass` 또는 `skipped — <이유>` 다")
    for line in cont:
        if not CHECK_LINE.match(line):
            errors.append(f"CHECKS_GATE 의 검사 줄 꼴이 `<검사> — pass|fail|n/a [— 이유]` 가 아니다: {line[:60]}")
    return errors


def _rollback(first: str, cont: list[str]) -> list[str]:
    errors = []
    m = ROLLBACK_HEAD_RE.match(first)
    if not m or m.group(1) not in ROLLBACK_KINDS:
        errors.append(f"ROLLBACK_INPUT 첫 값은 `<종류> [— <요약>]` 이고 종류는 {' · '.join(sorted(ROLLBACK_KINDS))} 중 하나다")
    for line in cont:
        row = _strip_dash(line)
        if re.match(r"^(D|R)-[0-9]+ \|", row):
            errors += validate_question_line(row)
    return errors


def _decision_add(first: str, cont: list[str]) -> list[str]:
    errors: list[str] = []
    lines = ([first] if first else []) + [_strip_dash(c) for c in cont]
    asked: list[str] = []
    answered: dict[str, str] = {}
    for row in lines:
        m = ADD_ANSWER_RE.match(row)
        if m:
            answered[m.group(1)] = m.group(2)
            continue
        qid = row.split("|", 1)[0].strip()
        if not qid.startswith("D-"):
            errors.append(f"DECISION_ADD 는 D-n 질문 줄과 `answer: D-n: <답> — <출처>` 줄만 받는다: {row[:50]}")
            continue
        errors += validate_question_line(row)
        asked.append(qid)
    if not asked:
        errors.append("DECISION_ADD 에 D-n 질문 줄이 없다")
    for qid in asked:
        if qid not in answered:
            errors.append(f"DECISION_ADD: {qid} 의 answer 줄이 없다")
    for qid in answered:
        if qid not in asked:
            errors.append(f"DECISION_ADD: {qid} 질문 줄 없이 answer 만 있다")
    return errors
