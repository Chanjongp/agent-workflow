"""work-item/v1 검증기. 계약: contracts/work-item/v1/README.md

- `validate(text)`: local 트래커 파일(frontmatter + 본문).
- `validate_body(body)`: frontmatter 없는 본문. 다른 트래커 어댑터가 받은 본문을 볼 때 쓴다.
- `acceptance_ids(text)`: 수용 기준의 AC ID 목록. plan.validate_against 가 쓴다.
"""

from __future__ import annotations

import re

from .. import style
from . import decision
from ._common import AC_ID, keyed_sections, keyed_table, pii_errors, require_sections, split_doc
from .spec import ID_RE as SPEC_ID_RE
from .spec import STEP_RE, as_list, is_item_id, strip_comments, strip_lead_comments

ID_RE = re.compile(r"^W-[0-9]{4}$")
KIND_RE = re.compile(r"^[a-z][a-z0-9-]*$")
STATUSES = {"open", "in_progress", "done", "closed"}
ROUTES = {"standard", "direct", "design"}
REQUIRED_KEYS = ["id", "kind", "title", "status"]
REQUIRED_SECTIONS = ["problem", "solution", "acceptance", "verification", "decisions"]
OPTIONAL_SECTIONS = ["scope", "repro", "evidence", "done_scope", "screen_draft"]
SCREEN_DRAFT_BLOCK = "screen-draft"

AC_ITEM_RE = re.compile(r"^[-*]\s+\[([ xX])\]\s+(AC-[A-Z]?[0-9]{2,})(?:[:.)]\s*|\s+|$)(.*)$")
AC_START_RE = re.compile(r"^(?:[-*]\s+)?(?:\[[^\]]*\]\s*)?AC-[A-Z]?[0-9]{2,}")
MAP_RE = re.compile(r"^(?:[-*]\s+)?(AC-[A-Z]?[0-9]{2,})\s*(?:→|->)\s*(.*)$")
TARGET_SPLIT_RE = re.compile(r"\s*[,·]\s*(?=SC-|test\b|review\b)")
TARGET_RE = re.compile(r"^(SC-[0-9]{2,}|test(?::\s*\S.*)?|review(?::\s*\S.*)?)$")
SC_HEAD_RE = re.compile(r"^(#{3,6})\s+(SC-[0-9]{2,})\s*/\s*(.*)$")
HEADING_RE = re.compile(r"^(#{1,6})\s")
FIELD_RE = re.compile(r"^[-*]\s+([^:：]+?)\s*[:：]\s*(.*)$")
CHECK_BY = {"ui", "store", "both"}
VERDICT_RE = re.compile(r"^(pass|fail|not_run|n/a)(?:\s+—\s+\S.*)?$")
MARKER_RE = re.compile(r"<!--\s*aw:(begin|end):([a-z0-9_-]+)\s*-->")

# 검증 시나리오 칸 이름. pack.toml 에 `[fields."work-item"]` 가 생기면 그 표시 문자열도 받는다.
SC_FIELDS = {
    "precondition": ["사전 조건", "Precondition"],
    "procedure": ["절차", "Procedure"],
    "expected": ["기대 결과", "Expected"],
    "check_by": ["확인 수단", "Check by"],
    "verdict": ["판정", "Verdict"],
    "actual": ["실제 결과", "Actual"],
    "basis": ["근거", "Basis"],
}
SC_REQUIRED = ["precondition", "procedure", "expected", "check_by", "verdict"]

# 지식 저장소 경로 꼴. 작업 항목 · 계획 본문에 쓰지 않는다.
KNOWLEDGE_PATH_RES = [
    (re.compile(r"(?<![\w./-])specs/"), "명세 폴더 경로(specs/)"),
    (re.compile(r"\b(?:SPEC|ADR|CIR)-[0-9]{4}-[\w.-]*\.md\b"), "지식 저장소 파일 경로"),
]
SPEC_ID_IN_BODY_RE = re.compile(r"\bSPEC-[0-9]{4}\b")


def knowledge_path_errors(body: str, *, allow_spec_id: bool = False) -> list[str]:
    errors = []
    for pattern, what in KNOWLEDGE_PATH_RES:
        for m in pattern.finditer(body):
            errors.append(f"본문에 {what}가 있다: {m.group(0)[:40]}")
    if not allow_spec_id:
        for m in SPEC_ID_IN_BODY_RE.finditer(body):
            errors.append(f"본문에 명세 ID {m.group(0)} 가 있다(명세 연결은 frontmatter spec_ref 로만 한다)")
    return errors


def _field_aliases() -> dict[str, str]:
    out: dict[str, str] = {}
    for key, labels in SC_FIELDS.items():
        out[key.lower()] = key
        for label in labels:
            out[label.lower()] = key
    for pack in style.all_packs():
        for key, label in style.load(pack).get("fields", {}).get("work-item", {}).items():
            if key in SC_FIELDS:
                out[str(label).lower()] = key
    return out


def marker_errors(text: str) -> list[str]:
    """표식 블록은 begin · end 가 짝을 이루고, 겹치지 않고, 이름이 한 번만 나온다."""
    errors: list[str] = []
    open_name: str | None = None
    seen: set[str] = set()
    for m in MARKER_RE.finditer(text):
        kind, name = m.group(1), m.group(2)
        if kind == "begin":
            if open_name is not None:
                errors.append(f"표식 블록 {open_name} 안에서 {name} 블록이 열린다")
            if name in seen:
                errors.append(f"표식 블록 {name} 가 두 번 나온다")
            seen.add(name)
            open_name = name
        else:
            if open_name != name:
                errors.append(f"표식 블록 end:{name} 의 짝 begin 이 없다")
            open_name = None
    if open_name is not None:
        errors.append(f"표식 블록 {open_name} 가 닫히지 않았다")
    return errors


def block_text(text: str, name: str) -> tuple[str | None, str]:
    """(표식 블록 안 글, 블록 밖 글). 블록이 없으면 (None, 전체)."""
    m = re.search(rf"<!--\s*aw:begin:{re.escape(name)}\s*-->(.*?)<!--\s*aw:end:{re.escape(name)}\s*-->", text, re.S)
    if not m:
        return None, text
    return m.group(1), text[:m.start()] + text[m.end():]


def parse_acceptance(text: str) -> tuple[list[str], list[str]]:
    ids: list[str] = []
    errors: list[str] = []
    for line in strip_comments(text).splitlines():
        s = line.strip()
        if not s or line.startswith((" ", "\t")):
            continue
        m = AC_ITEM_RE.match(s)
        if m:
            if not m.group(3).strip():
                errors.append(f"{m.group(2)}: 관찰할 결과가 비어 있다")
            if m.group(2) in ids:
                errors.append(f"{m.group(2)}: 수용 기준 ID 가 두 번 나온다")
            ids.append(m.group(2))
        elif AC_START_RE.match(s) or s.startswith(("- ", "* ")):
            errors.append(f"수용 기준 줄은 `- [ ] AC-nn <결과>` 꼴이다: {s[:50]}")
    return ids, errors


def acceptance_ids(text: str) -> list[str]:
    """작업 항목 글(frontmatter 있어도 없어도 됨)의 AC ID 목록."""
    _data, body, _errors = split_doc(strip_lead_comments(text))
    secs, _ = keyed_sections(body, "work-item", level=2)
    if "acceptance" not in secs:
        return []
    return parse_acceptance(secs["acceptance"].text)[0]


def _scenarios(text: str) -> tuple[dict[str, list[str]], list[str]]:
    """검증 방법 절의 `### SC-nn / AC-nn` 블록. {SC: [AC]} 와 오류."""
    aliases = _field_aliases()
    scenarios: dict[str, list[str]] = {}
    errors: list[str] = []
    lines = strip_comments(text).splitlines()
    i = 0
    while i < len(lines):
        m = SC_HEAD_RE.match(lines[i])
        if not m:
            i += 1
            continue
        level, sc, rest = len(m.group(1)), m.group(2), m.group(3)
        acs = AC_ID.findall(rest.split(" — ", 1)[0])
        if sc in scenarios:
            errors.append(f"{sc}: 검증 시나리오 ID 가 두 번 나온다")
        if not acs:
            errors.append(f"{sc}: 제목에 `SC-nn / AC-nn` 꼴로 AC 를 쓴다")
        scenarios[sc] = acs
        j = i + 1
        block: list[str] = []
        while j < len(lines):
            h = HEADING_RE.match(lines[j])
            if h and len(h.group(1)) <= level:
                break
            block.append(lines[j])
            j += 1
        errors += _scenario_fields(sc, block, aliases)
        i = j
    return scenarios, errors


def _scenario_fields(sc: str, block: list[str], aliases: dict[str, str]) -> list[str]:
    fields: dict[str, list[str]] = {}
    current: str | None = None
    for line in block:
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")):
            m = FIELD_RE.match(line.strip())
            current = aliases.get(m.group(1).strip().lower()) if m else None
            if current is not None:
                fields.setdefault(current, []).append(m.group(2).strip())
            continue
        if current is not None:
            fields[current].append(line.strip())
    errors = []
    for key in SC_REQUIRED:
        if not any(v for v in fields.get(key, [])):
            errors.append(f"{sc}: 칸 {key}({SC_FIELDS[key][0]})이 없거나 비어 있다")
    check_by = (fields.get("check_by") or [""])[0]
    if check_by and check_by not in CHECK_BY:
        errors.append(f"{sc}: 확인 수단 {check_by!r} 는 ui · store · both 중 하나다")
    verdict = (fields.get("verdict") or [""])[0]
    if verdict and not VERDICT_RE.match(verdict):
        errors.append(f"{sc}: 판정 {verdict!r} 는 pass · fail · not_run · n/a 중 하나다")
    return errors


def _verification(text: str, ac_ids: list[str]) -> list[str]:
    errors: list[str] = []
    scenarios, sc_errors = _scenarios(text)
    errors += sc_errors
    mapped: dict[str, list[str]] = {}
    for line in strip_comments(text).splitlines():
        s = line.strip()
        if SC_HEAD_RE.match(s):
            continue
        m = MAP_RE.match(s)
        if not m:
            continue
        ac, targets = m.group(1), [t.strip() for t in TARGET_SPLIT_RE.split(m.group(2).strip()) if t.strip()]
        if ac not in ac_ids:
            errors.append(f"검증 방법의 {ac} 가 수용 기준에 없다")
        if not targets:
            errors.append(f"{ac}: → 뒤에 SC-nn · test · review 중 하나를 쓴다")
        for t in targets:
            if not TARGET_RE.match(t):
                errors.append(f"{ac}: 검증 수단 {t[:30]!r} 는 SC-nn · test[: 위치] · review[: 대상] 꼴이 아니다")
            elif t.startswith("SC-"):
                if t not in scenarios:
                    errors.append(f"{ac}: {t} 시나리오가 검증 방법 절에 없다")
                elif ac not in scenarios[t]:
                    errors.append(f"{ac}: {t} 제목의 AC 목록에 {ac} 가 없다")
        mapped.setdefault(ac, []).extend(targets)
    for ac in ac_ids:
        if not mapped.get(ac):
            errors.append(f"{ac}: 검증 방법(SC-nn · test · review)이 없다")
    for sc, acs in scenarios.items():
        for ac in acs:
            if ac not in ac_ids:
                errors.append(f"{sc}: {ac} 가 수용 기준에 없다")
    return errors


def _decisions(text: str) -> list[str]:
    inner, outside = block_text(text, "decisions")
    table_outside = keyed_table(strip_comments(outside), ["id", "question"]) is not None
    if inner is None:
        where = "결정 필요 표가 표식 블록 밖에 있다. " if table_outside else ""
        return [f"{where}결정 필요 절에 표식 블록 <!-- aw:begin:decisions --> … <!-- aw:end:decisions --> 이 없다"]
    errors = [f"결정 필요: {e}" for e in decision.validate_table(strip_comments(inner), require_decision=True)]
    if table_outside:
        errors.append("결정 필요 표가 표식 블록 밖에 있다")
    return errors


def _screen_draft(secs: dict, body: str) -> list[str]:
    """화면 초안 절은 표식 블록 screen-draft 를 담고, 그 블록은 화면 초안 절 밖에 두지 않는다."""
    has_block = block_text(body, SCREEN_DRAFT_BLOCK)[0] is not None
    if "screen_draft" not in secs:
        return ["표식 블록 screen-draft 는 화면 초안 절 안에 둔다"] if has_block else []
    if block_text(secs["screen_draft"].text, SCREEN_DRAFT_BLOCK)[0] is None:
        return ["화면 초안 절에 표식 블록 <!-- aw:begin:screen-draft --> … <!-- aw:end:screen-draft --> 이 없다"]
    return []


def validate_body(body: str) -> list[str]:
    errors: list[str] = []
    errors += marker_errors(body)
    secs, sec_errors = keyed_sections(body, "work-item", level=2)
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
    if "verification" in secs:
        errors += _verification(secs["verification"].text, ac_ids)
    if "decisions" in secs:
        errors += _decisions(secs["decisions"].text)
    errors += _screen_draft(secs, body)
    errors += knowledge_path_errors(body)
    errors += pii_errors(body)
    return errors


def _frontmatter(data: dict) -> list[str]:
    errors = [f"frontmatter 필수 키 {k} 가 없다" for k in REQUIRED_KEYS if data.get(k) in (None, "", [])]
    wid = data.get("id")
    if wid is not None and not ID_RE.match(str(wid)):
        errors.append(f"id {wid!r} 는 local 트래커 꼴 W-NNNN 이 아니다")
    kind = data.get("kind")
    if kind is not None and not KIND_RE.match(str(kind)):
        errors.append(f"kind {kind!r} 는 소문자 이름(tracker.hierarchy 값 또는 fix 같은 계층 밖 종류)이 아니다")
    status = data.get("status")
    if status is not None and status not in STATUSES:
        errors.append(f"status {status!r} 는 {sorted(STATUSES)} 밖이다")
    route = data.get("route")
    if route is not None and route not in ROUTES:
        errors.append(f"route {route!r} 는 {sorted(ROUTES)} 밖이다")
    parent = data.get("parent")
    if parent is not None and not is_item_id(parent):
        errors.append(f"parent {parent!r} 는 작업 항목 ID 가 아니다(경로 · URL 금지)")
    spec_ref = data.get("spec_ref")
    if spec_ref is not None and not SPEC_ID_RE.match(str(spec_ref)):
        errors.append(f"spec_ref {spec_ref!r} 는 SPEC-NNNN 이 아니다(경로 금지)")
    step = data.get("step")
    if step is not None:
        if not STEP_RE.match(str(step)):
            errors.append(f"step {step!r} 는 S<n> 꼴이 아니다")
        if spec_ref is None:
            errors.append("step 은 spec_ref 와 함께 쓴다")
    for key, ok, what in [("labels", lambda v: isinstance(v, str) and bool(v.strip()), "글"),
                          ("depends_on", is_item_id, "작업 항목 ID"), ("refs", is_item_id, "작업 항목 ID")]:
        values = as_list(data.get(key))
        if values is None:
            errors.append(f"{key} 는 목록이다")
            continue
        errors += [f"{key} 의 {v!r} 는 {what} 꼴이 아니다" for v in values if not ok(v)]
    if wid is not None and str(wid) in [str(v) for v in (as_list(data.get("depends_on")) or [])]:
        errors.append("depends_on 에 자기 자신이 있다")
    return errors


def validate(text: str) -> list[str]:
    data, body, errors = split_doc(strip_lead_comments(text))
    if errors:
        return errors
    if not data:
        return ["frontmatter 가 없다(local 트래커 파일). 본문만 보려면 validate_body 를 쓴다"]
    errors += _frontmatter(data)
    errors += pii_errors(" ".join(str(v) for v in data.values()))
    errors += validate_body(body)
    return errors
