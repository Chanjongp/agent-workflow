"""dispatch/v1 검증기. 계약: contracts/dispatch/v1/README.md

파일 하나는 세 꼴 중 하나다. 첫 줄(빈 줄 제외)로 꼴을 가른다.
- `ROUTE:` 로 시작 → 기동 명세(감독 → 러너, `KEY: value` 줄)
- 후속 메시지 종류 낱말로 시작 → 후속 메시지(감독 → 러너)
- `DONE` · `BLOCKED` · `FAILED` · `DESIGN` · `HANDOFF` 로 시작 → 완료 보고(러너 → 감독)
"""

from __future__ import annotations

import re

from ._common import kv_lines, pii_errors
from .decision import parse_answer
from . import stage_report

# 기동 명세
ROUTES = {"standard", "direct", "design"}
RESERVED_ROUTES = {"ui-design"}
LAUNCH_REQUIRED = ["ROUTE", "KEY", "TASK"]
LAUNCH_OPTIONAL = ["ITEM", "TITLE", "REQUEST_FILE", "WORKSPACE", "BRANCH", "WORK_DIR", "DESIGN_DOC",
                   "DESIGN_JUDGMENT", "DESIGN_BASIS", "APPROVED_PLAN", "ANSWERS", "FOLLOWUP",
                   "RESUME_FROM", "EXEMPT", "MODELS", "ANALYSIS"]
MODEL_ROLES = {"runner", "analyze", "implement", "ship", "verify", "review"}
ROUTE_RE = re.compile(r"^([a-z-]+)(?: — .+)?$")
MODELS_RE = re.compile(r"^[a-z]+=\S+(?: [a-z]+=\S+)*$")
DESIGN_DOC_RE = re.compile(r"^\S+(?: \(step S[0-9]+\))?$")

# 후속 메시지: 종류 → 값이 꼭 있어야 하는가
FOLLOWUPS = {
    "decision": True, "comments": True, "security-fix": True, "env-resolved": False,
    "checks-skipped": True, "align": False, "merged": False, "closed": False, "plan-revision": True,
}

# 완료 보고
STATUS_WORDS = ("DONE", "BLOCKED", "FAILED", "DESIGN", "HANDOFF")
DONE_KINDS = {"plan", "comments", "fix", "rebase", "merged", "closed"}
BLOCKED_KINDS = {"environment", "route-switch", "align-conflict"}
REPORT_KEYS = ["HEAD", "CHANGE", "VERIFIED", "RANGE_DIFF", "CONFLICTS", "WORKTREE_CLEAN", "DETACHED",
               "CHANGE_REVIEW", "FOLLOWUPS", "LEDGER", "REASON", "CONTEXT_PCT"]
REPORT_VALUE_RE = {
    "HEAD": re.compile(r"^[0-9a-f]{7,40}$"),
    "CHANGE": re.compile(r"^\S+$"),
    "VERIFIED": re.compile(r"^(?:[0-9a-f]{7,40}|skipped — .+)$"),
    "RANGE_DIFF": re.compile(r"^(?:same|changed)$"),
    "CONFLICTS": re.compile(r"^(?:none|\S+(?:, \S+)*)$"),
    "WORKTREE_CLEAN": re.compile(r"^(?:yes|no(?: — .+)?)$"),
    "DETACHED": re.compile(r"^(?:[0-9a-f]{7,40}|no — .+)$"),
    "CHANGE_REVIEW": re.compile(r"^(?:(?!n/a )\S+ major=[0-9]{1,9}|n/a — \S.*)$"),
    "FOLLOWUPS": re.compile(r"^[0-9]+(?: — .+)?$"),
    "LEDGER": re.compile(r"^\S+$"),
    "REASON": re.compile(r"^\S.*$"),
    "CONTEXT_PCT": re.compile(r"^(?:[0-9]+(?:\.[0-9]+)?|unknown)$"),
}
REPORT_LINE_RE = re.compile(r"^([A-Z][A-Z_]*)=(.*)$")
DONE_REQUIRED = {
    "rebase": ["HEAD", "RANGE_DIFF", "CONFLICTS"],
    "comments": ["HEAD"],
    "fix": ["HEAD"],
    "merged": ["WORKTREE_CLEAN"],
    "closed": ["WORKTREE_CLEAN"],
}


def _lead_trimmed(lines: list[str]) -> list[str]:
    """앞쪽 빈 줄과 한 줄짜리 HTML 주석(예시의 reason 줄 등)을 건너뛴다."""
    i = 0
    while i < len(lines) and (not lines[i].strip() or
                              (lines[i].strip().startswith("<!--") and lines[i].strip().endswith("-->"))):
        i += 1
    return lines[i:]


def form_of(first_line: str) -> str:
    word = first_line.split(" ", 1)[0]
    if first_line.startswith("ROUTE:"):
        return "launch"
    if word in FOLLOWUPS:
        return "followup"
    if word in STATUS_WORDS:
        return "report"
    return ""


def validate(text: str) -> list[str]:
    lines = _lead_trimmed([line.rstrip() for line in text.splitlines()])
    if not lines:
        return ["메시지가 비어 있다"]
    form = form_of(lines[0])
    if form == "launch":
        errors = validate_launch("\n".join(lines))
    elif form == "followup":
        errors = validate_followup(lines)
    elif form == "report":
        errors = validate_report(lines)
    else:
        return [f"첫 줄로 꼴을 알 수 없다(ROUTE: · 후속 종류 · 완료 상태어가 아니다): {lines[0][:50]}"]
    return errors + pii_errors(text)


# ── 기동 명세 ─────────────────────────────────────────────

def validate_launch(text: str) -> list[str]:
    errors: list[str] = []
    items, stray = kv_lines(text)
    for line in stray:
        errors.append(f"키에 속하지 않는 줄: {line[:60]}")
    seen = [k for k, _, _ in items]
    for k in sorted({k for k in seen if seen.count(k) > 1}):
        errors.append(f"키 {k} 가 두 번 나온다")
    known = set(LAUNCH_REQUIRED + LAUNCH_OPTIONAL)
    data = {}
    for k, v, cont in items:
        if cont:
            errors.append(f"키 {k} 는 이어지는 줄을 받지 않는다")
        if k in known and not v:
            errors.append(f"키 {k} 의 값이 비어 있다")
        data[k] = v
    for k in LAUNCH_REQUIRED:
        if k not in data:
            errors.append(f"필수 키 {k} 가 없다")

    route = ""
    m = ROUTE_RE.match(data.get("ROUTE", ""))
    if m:
        route = m.group(1)
    if route in RESERVED_ROUTES:
        errors.append(f"ROUTE {route} 는 v2 예약이라 v1 에서 쓰지 않는다")
    elif "ROUTE" in data and route not in ROUTES:
        errors.append(f"ROUTE 값은 `<{' · '.join(sorted(ROUTES))}> [— <이유>]` 꼴이다")

    for k in ("KEY", "TASK", "ITEM", "BRANCH"):
        if " " in data.get(k, ""):
            errors.append(f"{k} 값에 공백이 있다")
    if route == "direct":
        if not data.get("KEY", "").startswith("new-"):
            errors.append("direct 경로의 KEY 는 new-<slug> 다(작업 항목이 없다)")
        if "ITEM" in data:
            errors.append("direct 경로에는 ITEM 을 쓰지 않는다")
    if "APPROVED_PLAN" in data and route != "standard":
        errors.append("APPROVED_PLAN 은 standard 경로에만 쓴다(승인 게이트가 있는 경로)")
    if "ANALYSIS" in data and route != "direct":
        errors.append("ANALYSIS(분석 문서 경로)는 direct 경로에만 쓴다")
    if " " in data.get("ANALYSIS", ""):
        errors.append("ANALYSIS 값에 공백이 있다")
    if route == "design" and "DESIGN_BASIS" not in data:
        errors.append("design 경로는 DESIGN_BASIS(설계 게이트 근거)가 있어야 한다")
    if "DESIGN_BASIS" in data and "→" not in data["DESIGN_BASIS"]:
        errors.append("DESIGN_BASIS 꼴은 `<근거> → <다음 명령>` 이다")
    if not any(k in data for k in ("ITEM", "REQUEST_FILE", "RESUME_FROM")):
        errors.append("시작할 원천이 없다: ITEM · REQUEST_FILE · RESUME_FROM 중 하나가 있어야 한다")

    if data.get("DESIGN_DOC") and not DESIGN_DOC_RE.match(data["DESIGN_DOC"]):
        errors.append("DESIGN_DOC 꼴은 `<경로> [(step S<n>)]` 이다")
    if "DESIGN_JUDGMENT" in data and data["DESIGN_JUDGMENT"] != "yes":
        errors.append("DESIGN_JUDGMENT 값은 yes 하나다")
    if "EXEMPT" in data and data["EXEMPT"] not in ("yes", "no"):
        errors.append("EXEMPT 값은 yes 또는 no 다")
    if data.get("MODELS"):
        if not MODELS_RE.match(data["MODELS"]):
            errors.append("MODELS 꼴은 `<역할>=<등급>` 을 공백으로 잇는 것이다")
        else:
            for pair in data["MODELS"].split(" "):
                who = pair.split("=", 1)[0]
                if who not in MODEL_ROLES:
                    errors.append(f"MODELS 의 {who} 는 {' · '.join(sorted(MODEL_ROLES))} 밖이다")
    if "ANSWERS" in data:
        errors += [f"ANSWERS: {e}" for e in parse_answer(data["ANSWERS"])[1]]
    if data.get("FOLLOWUP"):
        if form_of(data["FOLLOWUP"]) != "followup":
            errors.append("FOLLOWUP 값은 후속 메시지 첫 줄(`<종류> [값]`)이다")
        else:
            errors += [f"FOLLOWUP: {e}" for e in _followup_head(data["FOLLOWUP"])]
    return errors


# ── 후속 메시지 ───────────────────────────────────────────

def _followup_head(line: str) -> list[str]:
    kind, _, value = line.partition(" ")
    value = value.strip()
    errors = []
    if FOLLOWUPS[kind] and not value:
        errors.append(f"후속 {kind} 는 값이 있어야 한다(`{kind} <값>`)")
    if kind == "decision" and value:
        errors += [f"decision 답: {e}" for e in parse_answer(value)[1]]
    return errors


def validate_followup(lines: list[str]) -> list[str]:
    return _followup_head(lines[0].strip())


# ── 완료 보고 ─────────────────────────────────────────────

def validate_report(lines: list[str]) -> list[str]:
    errors: list[str] = []
    head = lines[0].strip()
    word, _, rest = head.partition(" ")
    rest = rest.strip()

    body = lines[1:]
    block_at = next((i for i, line in enumerate(body) if line.startswith("STATUS:")), None)
    kv_part = body if block_at is None else body[:block_at]
    block = None if block_at is None else "\n".join(body[block_at:])

    values: dict[str, str] = {}
    for line in kv_part:
        if not line.strip():
            continue
        m = REPORT_LINE_RE.match(line.strip())
        if not m:
            errors.append(f"완료 보고 뒤 줄은 `KEY=value` 또는 역할 보고 블록이어야 한다: {line[:60]}")
            continue
        key, value = m.group(1), m.group(2).strip()
        if key in values:
            errors.append(f"키 {key} 가 두 번 나온다")
        values[key] = value
        if key in REPORT_VALUE_RE and not REPORT_VALUE_RE[key].match(value):
            errors.append(f"{key} 값 꼴이 계약과 다르다: {value[:40]}")
        elif key not in REPORT_VALUE_RE:
            errors.append(f"모르는 키 {key}")

    if "CHANGE_REVIEW" in values and head != "DONE":
        errors.append("CHANGE_REVIEW 는 실행 DONE 에만 쓴다")
    stage = ""
    if block is not None:
        errors += [f"역할 보고 블록: {e}" for e in stage_report.validate(block)]
        m = re.search(r"^STAGE:\s*(\S+)", block, re.M)
        stage = m.group(1) if m else ""

    if word == "DONE":
        if rest and rest not in DONE_KINDS:
            errors.append(f"DONE 뒤 종류 {rest!r} 는 {' · '.join(sorted(DONE_KINDS))} 밖이다")
        for k in DONE_REQUIRED.get(rest, []):
            if k not in values:
                errors.append(f"DONE {rest} 는 {k}= 줄이 있어야 한다")
        if rest in ("", "plan") and block is None:
            errors.append(f"DONE{' ' + rest if rest else ''} 은 마지막 역할 보고 블록(STATUS: …)을 싣는다")
        if "CHANGE_REVIEW" in values and stage not in ("ship", "verify"):
            errors.append("CHANGE_REVIEW 는 ship · verify 보고에만 쓴다")
        if rest == "" and stage in ("ship", "verify"):
            for k in ("HEAD", "CHANGE", "VERIFIED"):
                if k not in values:
                    errors.append(f"{stage} 까지 끝난 DONE 은 {k}= 줄이 있어야 한다")
    elif word == "BLOCKED":
        kind = rest.split(" ", 1)[0] if rest else ""
        if kind not in BLOCKED_KINDS:
            errors.append(f"BLOCKED 뒤 종류는 {' · '.join(sorted(BLOCKED_KINDS))} 중 하나다(`BLOCKED <종류> — <설명>`)")
        elif " — " not in rest:
            errors.append("BLOCKED 는 `BLOCKED <종류> — <설명>` 꼴로 이유를 쓴다")
    elif word == "FAILED":
        if not rest:
            errors.append("FAILED 는 이유를 첫 줄에 쓴다(`FAILED <이유>`)")
    elif word == "DESIGN":
        if rest:
            errors.append("DESIGN 은 첫 줄에 다른 글을 붙이지 않는다(근거는 REASON=)")
        if "→" not in values.get("REASON", ""):
            errors.append("DESIGN 은 REASON=<근거> → <다음 명령> 줄이 있어야 한다")
    elif word == "HANDOFF":
        if not rest or " " in rest:
            errors.append("HANDOFF 는 `HANDOFF <러너 인계 파일 경로>` 꼴이다")
    return errors


def review_value(artifacts: dict, checks: list) -> str:
    """출고 보고에서 실행 DONE 에 옮길 리뷰 값. 불완전한 기록은 승인 근거가 아니다."""
    record = artifacts.get("change_review")
    major = artifacts.get("change_review_major")
    value = f"{record} major={major}"
    if record and REPORT_VALUE_RE["CHANGE_REVIEW"].fullmatch(value):
        return value
    for label, result, reason in checks:
        if label == "change-review" and result == "n/a" and reason:
            return f"n/a — {reason}"
    return ""


def review_summary(text: str) -> dict | None:
    """감독은 검증을 통과한 실행 보고의 헤더만 읽는다."""
    if "CHANGE_REVIEW=" not in text or validate(text):
        return None
    lines = _lead_trimmed(text.splitlines())
    if lines[0].strip() != "DONE":
        return None
    for line in lines[1:]:
        if line.startswith("STATUS:"):
            break
        if line.strip().startswith("CHANGE_REVIEW="):
            value = line.strip().partition("=")[2].strip()
            if value.startswith("n/a — "):
                return {"major": None, "reason": value[6:]}
            record, major = value.rsplit(" major=", 1)
            return {"record": record, "major": int(major)}
    return None
