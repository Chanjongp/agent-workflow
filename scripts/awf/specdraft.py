"""설계 원본 → spec/v1 초안 변환의 공통 부분. 설계 원본 어댑터(adapters/design-source/*/convert.py)가 쓴다.

어댑터는 원본 절 제목 → spec 절 키 대응표와 원본 전용 정리만 갖고, 나머지(절 나누기 · AC · 단계 표 ·
결정 필요 표 정리 · 조립 · 빠진 절 질문)는 여기서 한다.

규칙:
- 초안은 언제나 `status: draft` 다. 승인은 사람이 L1 에서 한다.
- 빠진 필수 절은 빈 자리표시자를 쓰지 않고 `Q-n` 질문(decision/v1 질문 줄)으로 돌려준다.
- 질문이 없으면 결과는 spec/v1 검증기를 통과한다. 통과하지 못하면 그 오류도 질문으로 돌려준다.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field

from . import markdown, style
from .contracts import spec as spec_contract
from .contracts.decision import TABLE_COLUMNS, validate_question_cells

DISPLAY = style.load(style.DEFAULT_PACK)["sections"]["spec"]
COLUMN_TITLES = style.load(style.DEFAULT_PACK)["columns"]
ORDER = ["overview", "problem", "terms", "goals", "non_goals", "flows", "tech_plan", "steps", "alternatives",
         "nfr", "risks", "acceptance", "boundaries", "decided", "decisions"]
REQUIRED = spec_contract.REQUIRED_SECTIONS
NONE_WORDS = {"없음", "none", "n/a", "na", "해당 없음", "-", "없다"}

COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
HR_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
PLACEHOLDER_RE = re.compile(r"^\s*(?:[-*]\s+)?\[[^\]]*\]\s*$")
PAREN_TAIL_RE = re.compile(r"\s*[(（][^)）]*[)）]\s*$")
AC_REF_RE = re.compile(r"\bAC-([A-Z]?)([0-9]+)\b")
AC_LINE_RE = re.compile(r"^(?:[-*]|[0-9]+[.)])\s+(?:\[[ xX]\]\s+)?(?:\*\*)?AC-([A-Z]?)([0-9]+)(?:\*\*)?\s*[:.)]?\s*(.*)$")
BULLET_RE = re.compile(r"^(?:[-*]|[0-9]+[.)])\s+(?:\[[ xX]\]\s+)?(.*)$")
STEP_ID_RE = re.compile(r"^S[1-9][0-9]*$")
CIRCLED = "①②③④⑤⑥⑦⑧⑨"

# 단계 · 결정 표 머리 중 style pack [columns] 에 없는 이름. 정규화한 머리 → 열 키.
EXTRA_COLUMNS = {
    "사용자가 확인할 결과": "outcome", "결과": "outcome", "outcome": "outcome", "result": "outcome",
    "확인할 ac": "ac", "acceptance": "ac", "ac": "ac",
    "선행 단계": "depends", "depends on": "depends", "dependencies": "depends", "선행": "depends",
    "작업": "item", "issue": "item", "이슈": "item", "work item": "item",
    "마일스톤": "step", "milestone": "step", "phase": "step", "step": "step",
    "권장안": "recommend", "추천": "recommend", "recommendation": "recommend",
    "옵션": "options", "이유": "rationale", "reason": "rationale",
    "담당": "owner", "정할 사람": "owner", "owner": "owner",
}


@dataclass
class Source:
    """원본을 절 키로 나눈 결과."""
    title: str = ""
    sections: dict[str, str] = field(default_factory=dict)
    preamble: str = ""
    dropped: list[str] = field(default_factory=list)


def today_iso() -> str:
    return datetime.date.today().isoformat()


def clean(text: str, extra_line_res: list[re.Pattern] | None = None) -> str:
    """HTML 주석 · 가로줄 · 자리표시 줄 · 원본 전용 줄을 지운다. 코드 펜스 안은 그대로 둔다."""
    text = COMMENT_RE.sub("", text)
    out, in_fence = [], False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if not in_fence:
            if HR_RE.match(line) or PLACEHOLDER_RE.match(line):
                continue
            if extra_line_res and any(p.match(line) for p in extra_line_res):
                continue
        out.append(line.rstrip())
    return "\n".join(out)


def heading_key(title: str, table: dict[str, str]) -> str | None:
    """원본 절 제목 → spec 절 키. 표의 키는 정규화한 제목이다. 괄호 꼬리를 떼고도 찾는다."""
    norm = markdown.normalize_title(title)
    for candidate in (norm, PAREN_TAIL_RE.sub("", norm)):
        if candidate in table:
            return table[candidate]
    return None


def base_table() -> dict[str, str]:
    """spec 절 키와 모든 style pack 의 표시 문자열."""
    return dict(style.section_aliases("spec"))


def drop_subsections(text: str, titles: set[str]) -> str:
    """`###` 이하 절 중 제목이 titles 에 있는 것을 지운다(정규화한 제목으로 비교)."""
    out, skip_level = [], None
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
        m = None if in_fence else re.match(r"^(#{3,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            level = len(m.group(1))
            if skip_level is not None and level <= skip_level:
                skip_level = None
            norm = markdown.normalize_title(m.group(2))
            if skip_level is None and (norm in titles or PAREN_TAIL_RE.sub("", norm) in titles):
                skip_level = level
                continue
        if skip_level is None:
            out.append(line)
    return "\n".join(out)


def split_source(text: str, table: dict[str, str], *, drop: set[str], drop_sub: set[str] = frozenset(),
                 extra_line_res: list[re.Pattern] | None = None) -> Source:
    """원본을 `##` 절로 나눠 spec 절 키로 모은다. 같은 키가 여러 번이면 뒤 절은 `###` 제목을 붙여 잇는다."""
    from . import frontmatter
    try:
        fm, body = frontmatter.split(text)
    except frontmatter.FrontmatterError:
        fm, body = {}, text
    body = clean(body, extra_line_res)
    src = Source(title=str(fm.get("title") or ""))
    for sec in markdown.sections(body):
        if sec.level == 1 and not src.title:
            src.title = sec.title.strip()
    for sec in markdown.sections(body, level=2):
        content = drop_subsections(sec.text, drop_sub).strip()
        if sec.level == 0:
            src.preamble = "\n".join(ln for ln in content.splitlines() if not ln.startswith("# ")).strip()
            continue
        norm = markdown.normalize_title(sec.title)
        if norm in drop or PAREN_TAIL_RE.sub("", norm) in drop:
            src.dropped.append(sec.title)
            continue
        key = heading_key(sec.title, table)
        if key is None:
            src.dropped.append(sec.title)
            continue
        if key in src.sections and content:
            src.sections[key] = f"{src.sections[key]}\n\n### {sec.title}\n\n{content}".strip()
        elif key not in src.sections:
            src.sections[key] = content
    return src


def is_none_text(text: str) -> bool:
    s = re.sub(r"^[-*]\s+", "", text.strip()).strip().rstrip(".").lower()
    return s in NONE_WORDS


def _cell(text: str) -> str:
    return re.sub(r"\s+", " ", str(text).replace("|", "/")).strip()


class Questions:
    """Q-n 질문 줄(decision/v1)을 모은다."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def add(self, question: str, options: list[str], recommend: int, rationale: str, outcomes: list[str]) -> None:
        n = len(self.lines) + 1
        opts = " / ".join(f"{i}) {_cell(o)}" for i, o in enumerate(options, 1))
        outs = " / ".join(f"{i} → {_cell(o)}" for i, o in enumerate(outcomes, 1))
        self.lines.append(f"Q-{n} | {_cell(question)} | {opts} | {recommend} | {_cell(rationale)} | {outs}")

    def missing(self, key: str, why: str = "없다") -> None:
        name = DISPLAY.get(key, key)
        self.add(f"설계 원본에 {name}({key}) 절이 {why}. 어떻게 채울까",
                 [f"설계 세션에서 원본에 {name} 절을 쓰고 다시 변환한다", "이 초안에 직접 쓴다"], 1,
                 "spec/v1 필수 절이다. 빈 자리표시자로 두면 승인 · 분해를 할 수 없다",
                 ["원본과 초안이 같은 내용을 가진다", "원본과 초안이 달라진다"])


# ---------- 수용 기준 ----------

def _ac_id(letter: str, digits: str) -> str:
    return f"AC-{letter}{int(digits):02d}"


def normalize_acceptance(text: str) -> tuple[str, list[str], dict[str, str]]:
    """수용 기준 절 → (`- AC-nn: …` 줄 글, AC ID 목록, 원본 ID → 새 ID). ID 없는 목록 줄에는 다음 번호를 붙인다."""
    lines_out: list[str] = []
    ids: list[str] = []
    renames: dict[str, str] = {}
    pending: list[int] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or line.startswith((" ", "\t")) or s.startswith("#"):
            lines_out.append(line)
            continue
        m = AC_LINE_RE.match(s)
        if m:
            new = _ac_id(m.group(1), m.group(2))
            renames[f"AC-{m.group(1)}{m.group(2)}"] = new
            ids.append(new)
            lines_out.append(f"- {new}: {m.group(3).strip()}")
            continue
        b = BULLET_RE.match(s)
        if b and b.group(1).strip():
            pending.append(len(lines_out))
            lines_out.append(b.group(1).strip())
            continue
        lines_out.append(line)
    used = {int(re.sub(r"\D", "", i)) for i in ids}
    nxt = 1
    for idx in pending:
        while nxt in used:
            nxt += 1
        used.add(nxt)
        new = f"AC-{nxt:02d}"
        ids.append(new)
        lines_out[idx] = f"- {new}: {lines_out[idx]}"
    return "\n".join(lines_out).strip(), ids, renames


# ---------- 표 ----------

def _column_keys(header: list[str], contract: str | None = None) -> list[str]:
    aliases = style.column_aliases(contract=contract)
    keys = []
    for h in header:
        n = markdown.normalize_title(h)
        keys.append(EXTRA_COLUMNS.get(n) or aliases.get(n) or n)
    return keys


def find_table(text: str, required: list[str], contract: str | None = None
               ) -> tuple[int, int, list[str], list[dict[str, str]]] | None:
    """필수 열 키를 가진 첫 표의 (머리 줄, 끝 줄 다음, 열 키, 행)."""
    lines = text.splitlines()
    i = 0
    while i + 1 < len(lines):
        if markdown._is_row(lines[i]) and markdown._is_sep(lines[i + 1]):
            header = markdown.split_row(lines[i])
            keys = _column_keys(header, contract)
            j = i + 2
            rows = []
            while j < len(lines) and markdown._is_row(lines[j]):
                cells = markdown.split_row(lines[j])
                cells += [""] * (len(keys) - len(cells))
                rows.append({k: cells[n].strip() for n, k in enumerate(keys)})
                j += 1
            if all(r in keys for r in required):
                return i, j, keys, rows
            i = j
            continue
        i += 1
    return None


def render_table(columns: list[str], rows: list[list[str]]) -> str:
    head = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    body = ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return "\n".join([head, sep] + body)


# ---------- 단계 ----------

def normalize_steps(text: str, ac_ids: list[str], renames: dict[str, str], q: Questions) -> str | None:
    """단계 절 → 표준 단계 표. 만들 수 없으면 None(질문을 더한다)."""
    found = find_table(text, ["step", "outcome"], contract="spec")
    lines = text.splitlines()
    other: list[str] = []
    rows: list[dict] = []
    if found:
        start, end, _keys, raw = found
        other = lines[:start] + lines[end:]
        for r in raw:
            rows.append({"id": r.get("step", ""), "outcome": r.get("outcome", ""), "ac": r.get("ac", ""),
                         "depends": r.get("depends", ""), "item": r.get("item", "")})
    else:
        for line in lines:
            b = BULLET_RE.match(line.strip()) if not line.startswith((" ", "\t")) else None
            if b and b.group(1).strip():
                body = b.group(1).strip()
                head = re.match(r"^(?:\*\*)?(S[1-9][0-9]*)(?:\*\*)?\s*[:.)—-]\s*(.*)$", body)
                sid, body = (head.group(1), head.group(2)) if head else ("", body)
                dep = re.search(r"(?:선행|depends(?: on)?)\s*[:：]\s*([S0-9, ·]+)", body, re.I)
                outcome = re.sub(r"\s*[(（][^)）]*\bAC-[^)）]*[)）]", "", body)
                outcome = re.sub(r"\s*[(（]?(?:선행|depends(?: on)?)\s*[:：][^)）]*[)）]?", "", outcome, flags=re.I)
                rows.append({"id": sid, "outcome": outcome.strip(),
                             "ac": " ".join(m.group(0) for m in AC_REF_RE.finditer(body)),
                             "depends": dep.group(1) if dep else "-", "item": ""})
            else:
                other.append(line)
    if not rows:
        q.missing("steps", "없거나 단계 표가 아니다")
        return None
    id_map: dict[str, str] = {}
    for n, r in enumerate(rows, 1):
        old = r["id"].strip().strip("*")
        new = old if STEP_ID_RE.match(old) and old not in id_map.values() else f"S{n}"
        if old:
            id_map[old] = new
        r["id"] = new
    linked = []
    for r in rows:
        r["ac"] = [renames.get(m.group(0), _ac_id(m.group(1), m.group(2))) for m in AC_REF_RE.finditer(r["ac"])]
        dep = r["depends"].strip()
        if dep in NONE_WORDS or not dep:
            r["depends"] = []
        else:
            tokens = [t for t in re.split(r"[\s,·/]+", dep) if t]
            r["depends"] = [id_map.get(t, t) for t in tokens]
        item = r["item"].strip()
        if item and item not in NONE_WORDS:
            linked.append(f"{r['id']}: {item}")
    if len(rows) == 1 and not rows[0]["ac"]:
        rows[0]["ac"] = list(ac_ids)
    for r in rows:
        if not r["outcome"]:
            q.add(f"단계 {r['id']} 의 확인할 결과가 비어 있다", ["원본 단계 표에 결과를 쓰고 다시 변환한다", "이 초안에 직접 쓴다"], 1,
                  "단계 하나는 사람이 확인할 결과 하나다", ["원본과 초안이 같아진다", "원본과 초안이 달라진다"])
        if not r["ac"]:
            q.add(f"단계 {r['id']} 에 걸린 AC 가 없다", ["단계 표 AC 칸에 AC ID 를 쓴다", "이 단계를 다른 단계와 합친다"], 1,
                  "모든 단계는 AC 하나 이상으로 확인한다", ["단계 수 그대로", "단계 수가 준다"])
    covered = {a for r in rows for a in r["ac"]}
    for ac in ac_ids:
        if ac not in covered:
            q.add(f"{ac} 이 어느 단계에도 속하지 않는다", ["알맞은 단계의 AC 칸에 더한다", "수용 기준에서 뺀다"], 1,
                  "spec/v1 규칙 4: 모든 AC 는 어느 단계에 속한다", ["단계 표가 바뀐다", "수용 기준이 준다"])
    if linked:
        q.add(f"원본 단계 표에 작업 항목이 걸려 있다({'; '.join(linked)}). 초안에서는 비웠다",
              ["승인 뒤 분해 · 연결 명령으로 다시 건다", "버린다"], 1,
              "draft 명세에는 작업 항목을 연결하지 않는다(spec/v1 규칙 5)",
              ["승인 뒤 같은 항목이 다시 걸린다", "새 항목을 만든다"])
    if id_map and any(k != v for k, v in id_map.items()):
        other = [_map_steps(line, id_map) if "→" in line else line for line in other]
    columns = [COLUMN_TITLES[k] for k in spec_contract.STEP_COLUMNS]
    table = render_table(columns, [[r["id"], r["outcome"], ", ".join(r["ac"]), ", ".join(r["depends"]) or "-", ""]
                                   for r in rows])
    rest = "\n".join(other).strip()
    return f"{rest}\n\n{table}".strip() if rest else table


def _map_steps(line: str, id_map: dict[str, str]) -> str:
    return re.sub(r"(?<![A-Za-z0-9])([A-Z][0-9]*)(?![A-Za-z0-9])", lambda m: id_map.get(m.group(1), m.group(1)), line)


# ---------- 결정 ----------

def _options(cell: str) -> str:
    s = cell.strip()
    if any(c in s for c in CIRCLED):
        parts = [p.strip(" /,;") for p in re.split(f"[{CIRCLED}]", s) if p.strip(" /,;")]
        return " / ".join(f"{i}) {p}" for i, p in enumerate(parts, 1))
    s = re.sub(r"<br\s*/?>", " / ", s)
    if re.match(r"^[1-9]\)", s) and " / " not in s:
        s = re.sub(r"\s*[,;]?\s+(?=[2-9]\))", " / ", s)
    return s


def _recommend(cell: str) -> str:
    s = cell.strip()
    for i, c in enumerate(CIRCLED, 1):
        if s.startswith(c):
            return str(i)
    m = re.match(r"^([1-9])", s)
    return m.group(1) if m else s


def normalize_decisions(text: str, q: Questions) -> tuple[str | None, list[list[str]]]:
    """결정 필요 절 → (표 글 또는 `없음`, 정해진 결정 행). 옮길 수 없으면 (None, …) 과 질문."""
    if not text.strip() or is_none_text(text):
        return "없음", []
    found = find_table(text, ["id", "question"])
    if found is None:
        bullets = [BULLET_RE.match(ln.strip()).group(1).strip() for ln in text.splitlines()
                   if BULLET_RE.match(ln.strip()) and not ln.startswith((" ", "\t"))]
        bullets = [b for b in bullets if b and not is_none_text(b)]
        if not bullets:
            return "없음", []
        for b in bullets:
            open_question(q, b)
        return None, []
    _s, _e, keys, raw = found
    has_owner = any(r.get("owner") for r in raw)
    rows, decided, invalid = [], [], 0
    for r in raw:
        did = r.get("id", "").strip()
        answer = r.get("decision", "").strip()
        if answer and answer not in NONE_WORDS:
            decided.append([did, answer, "-"])
            continue
        cells = [did, r.get("question", ""), _options(r.get("options", "")), _recommend(r.get("recommend", "")),
                 r.get("rationale", ""), r.get("outcomes", "").strip() or "outcome: unstated"]
        errors = validate_question_cells(*[_cell(c) for c in cells])
        if errors:
            q.add(f"결정 필요 행 {did or '?'} 를 decision/v1 꼴로 옮기지 못했다: {'; '.join(errors)[:160]}",
                  ["원본 행을 고쳐 다시 변환한다", "이 초안 표에 직접 고쳐 쓴다"], 1,
                  "결정 필요 표는 선택지 · 권장 · 선택지별 결과가 있어야 사람에게 한 번에 물을 수 있다",
                  ["원본과 초안이 같아진다", "원본과 초안이 달라진다"])
            invalid += 1
            continue
        rows.append(cells + ([r.get("owner", "")] if has_owner else []))
    if not rows:
        return (None if invalid else "없음"), decided
    columns = [COLUMN_TITLES[k] for k in TABLE_COLUMNS] + ([COLUMN_TITLES["owner"]] if has_owner else [])
    return render_table(columns, rows), decided


def open_question(q: Questions, text: str) -> None:
    text = text.replace("**", "").strip()
    q.add(f"원본의 열린 질문이 결정 필요 표에 없다: {text[:120]}",
          ["결정 필요 행(D-n)으로 옮긴다", "설계 세션에서 답을 정해 본문에 쓴다"], 1,
          "열린 질문을 남긴 채 승인하면 분해 뒤 구현 중에 같은 질문이 다시 나온다",
          ["결정 필요 표에 행이 는다", "열린 질문이 사라진다"])


def merge_decided(text: str | None, extra: list[list[str]]) -> str | None:
    if not extra:
        return text
    columns = [COLUMN_TITLES["id"], COLUMN_TITLES["decision"], COLUMN_TITLES["date"]]
    if text:
        found = find_table(text, ["id", "decision"])
        if found:
            _s, _e, _k, raw = found
            extra = [[r.get("id", ""), r.get("decision", ""), r.get("date", "-")] for r in raw] + extra
    return render_table(columns, extra)


# ---------- 조립 ----------

def assemble(src: Source, *, source: str, today: str | None = None, q: Questions | None = None
             ) -> tuple[str, list[str]]:
    """Source → (spec 초안 글, 질문 줄 목록)."""
    q = q or Questions()
    today = today or today_iso()
    secs = {k: v.strip() for k, v in src.sections.items()}
    asked: set[str] = set()
    if not src.title:
        q.add("설계 원본에 제목(# 제목 줄)이 없다. 명세 제목을 무엇으로 할까",
              ["원본 맨 위에 # 제목 줄을 쓰고 다시 변환한다", "이 초안 frontmatter title 에 직접 쓴다"], 1,
              "spec/v1 frontmatter 필수 키 title 이다", ["원본과 초안이 같아진다", "원본과 초안이 달라진다"])
    if "overview" not in secs and src.preamble and not is_none_text(src.preamble):
        secs["overview"] = src.preamble
    ac_ids: list[str] = []
    renames: dict[str, str] = {}
    if secs.get("acceptance"):
        secs["acceptance"], ac_ids, renames = normalize_acceptance(secs["acceptance"])
    if secs.get("steps"):
        table = normalize_steps(secs["steps"], ac_ids, renames, q)
        if table is None:
            secs.pop("steps")
            asked.add("steps")
        else:
            secs["steps"] = table
    decided_extra: list[list[str]] = []
    if "decisions" in secs:
        table, decided_extra = normalize_decisions(secs["decisions"], q)
        if table is None:
            secs.pop("decisions")
            asked.add("decisions")
        else:
            secs["decisions"] = table
    if decided_extra:
        secs["decided"] = merge_decided(secs.get("decided"), decided_extra)
    for key in list(secs):
        if key not in REQUIRED and (not secs[key] or is_none_text(secs[key])):
            secs.pop(key)
    for key in REQUIRED:
        if key in asked:
            continue
        if key not in secs:
            q.missing(key)
        elif not secs[key]:
            q.missing(key, "비어 있다")
            secs.pop(key)
    lines = ["---", "id: SPEC-0000"]
    if src.title:
        lines.append(f"title: {_title(src.title)}")
    lines += ["status: draft", "revisions:", f"  - {today} {source} 원본에서 초안으로 변환 — 설계 원본을 spec/v1 꼴로 옮겼다",
              f"source: {source}", "---", "", f"# {src.title or '제목 없음'}", ""]
    for key in ORDER:
        if key in secs:
            lines += [f"## {DISPLAY[key]}", "", secs[key], ""]
    text = "\n".join(lines).rstrip() + "\n"
    if not q.lines:
        errors = spec_contract.validate(text)
        if errors:
            q.add(f"변환한 초안이 spec/v1 검증을 통과하지 못한다: {'; '.join(errors)[:200]}",
                  ["원본을 고치고 다시 변환한다", "이 초안을 직접 고친다"], 2,
                  "변환기가 원본 꼴을 다 알아보지 못했다", ["원본과 초안이 같아진다", "원본과 초안이 달라진다"])
    return text, q.lines


def _title(title: str) -> str:
    t = re.sub(r"\s+", " ", title).strip()
    if t.startswith(("[", "-", "#")) or ": " in t or t != t.strip():
        return '"' + t.replace('"', "'") + '"'
    return t
