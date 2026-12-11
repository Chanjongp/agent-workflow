"""지식 문서(명세 · ADR · CIR)와 색인의 frontmatter 키 · 표 행을 줄 단위로 고친다.

`frontmatter.dump` 는 frontmatter 전체를 다시 쓰므로 주석 줄과 키 순서가 바뀐다.
연결 필드 하나 · 상태 하나를 고칠 때는 이 모듈로 그 키의 줄만 바꾸고 나머지 바이트를 그대로 둔다.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import frontmatter, markdown, style
from .contracts.spec import strip_lead_comments

LEAD_LINE_RE = re.compile(r"^\s*(<!--.*-->)?\s*$")
SLUG_STRIP_RE = re.compile(r"[^a-z0-9]+")
# 색인 표 머리 중 style pack [columns] 에 없는 것. 정규화한 머리 → 열 키.
INDEX_ALIASES = {
    "제목": "title", "title": "title", "도메인": "domain", "domain": "domain",
    "승인일": "approved", "approved": "approved", "작성일": "date", "date": "date",
    "의도": "intent", "intent": "intent", "판정자": "decided_by", "decided by": "decided_by", "decided_by": "decided_by",
}


class DocError(ValueError):
    """문서 꼴이 기대와 다르다(사용 오류)."""


# ---------- frontmatter ----------

def fm_bounds(lines: list[str]) -> tuple[int, int]:
    """frontmatter 의 여는 줄 · 닫는 줄 번호. 앞의 빈 줄 · 한 줄 HTML 주석은 건너뛴다."""
    i = 0
    while i < len(lines) and lines[i].strip() != frontmatter.DELIM and LEAD_LINE_RE.match(lines[i]):
        i += 1
    if i >= len(lines) or lines[i].strip() != frontmatter.DELIM:
        raise DocError("frontmatter 가 없다")
    for j in range(i + 1, len(lines)):
        if lines[j].strip() == frontmatter.DELIM:
            return i, j
    raise DocError("frontmatter 닫는 --- 가 없다")


def read_fm(text: str) -> tuple[dict, str]:
    """(frontmatter, 본문). 앞의 HTML 주석 줄은 무시한다."""
    try:
        return frontmatter.split(strip_lead_comments(text))
    except frontmatter.FrontmatterError as exc:
        raise DocError(f"frontmatter: {exc}") from exc


def _render(key: str, value) -> list[str]:
    if isinstance(value, list):
        if not value:
            return [f"{key}: []\n"]
        return [f"{key}:\n"] + [f"  - {frontmatter._dump_scalar(v)}\n" for v in value]
    return [f"{key}: {frontmatter._dump_scalar(value)}".rstrip() + "\n"]


def set_key(text: str, key: str, value) -> str:
    """frontmatter 키 하나를 바꾼다. value 가 None 이면 키를 지운다. 없던 키는 닫는 줄 앞에 더한다."""
    lines = text.splitlines(keepends=True)
    start, end = fm_bounds(lines)
    key_re = re.compile(rf"^{re.escape(key)}:(\s|$)")
    for i in range(start + 1, end):
        if key_re.match(lines[i]):
            j = i + 1
            while j < end and lines[j].startswith((" ", "\t")):
                j += 1
            new = [] if value is None else _render(key, value)
            return "".join(lines[:i] + new + lines[j:])
    if value is None:
        return text
    return "".join(lines[:end] + _render(key, value) + lines[end:])


def add_to_list(text: str, key: str, value: str) -> tuple[str, bool]:
    """목록 키에 값 하나를 더한다(이미 있으면 그대로). (새 글, 바뀌었나)."""
    data, _ = read_fm(text)
    current = data.get(key)
    values = [] if current is None else (list(current) if isinstance(current, list) else [current])
    if str(value) in [str(v) for v in values]:
        return text, False
    return set_key(text, key, values + [value]), True


# ---------- 본문 절 · 표 ----------

def section_span(lines: list[str], contract: str, key: str) -> tuple[int, int] | None:
    """`##` 절 하나의 (제목 줄 다음, 다음 `##` 제목) 줄 번호. 코드 펜스 안은 보지 않는다."""
    aliases = style.section_aliases(contract)
    in_fence = False
    start = None
    for i, line in enumerate(lines):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^##\s+(.*?)\s*#*\s*$", line.rstrip("\n"))
        if m and not line.startswith("###"):
            if start is not None:
                return start, i
            if aliases.get(markdown.normalize_title(m.group(1))) == key:
                start = i + 1
    return (start, len(lines)) if start is not None else None


def table_span(lines: list[str], lo: int, hi: int, required: list[str], contract: str | None = None
               ) -> tuple[int, int, list[str]] | None:
    """lo~hi 안에서 필수 열 키를 모두 가진 첫 표의 (머리 줄, 끝 줄 다음, 열 키 목록)."""
    aliases = style.column_aliases(contract=contract)
    i = lo
    while i + 1 < hi:
        if _is_row(lines[i]) and _is_sep(lines[i + 1]):
            header = markdown.split_row(lines[i])
            norm = [markdown.normalize_title(h) for h in header]
            keys = [aliases.get(n) or INDEX_ALIASES.get(n, n) for n in norm]
            j = i + 2
            while j < hi and _is_row(lines[j]):
                j += 1
            if all(r in keys for r in required):
                return i, j, keys
            i = j
            continue
        i += 1
    return None


def _is_row(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and s.count("|") >= 2


def _is_sep(line: str) -> bool:
    return _is_row(line) and all(re.fullmatch(r":?-{3,}:?", c.strip()) for c in markdown.split_row(line))


def render_row(cells: list[str]) -> str:
    safe = [str(c).replace("\n", " ").replace("|", "\\|").strip() for c in cells]
    return "| " + " | ".join(safe) + " |\n"


def row_cells(line: str, width: int) -> list[str]:
    cells = markdown.split_row(line)
    return cells + [""] * (width - len(cells))


# ---------- 색인 ----------

def slugify(text: str) -> str:
    return SLUG_STRIP_RE.sub("-", text.lower()).strip("-")


def load_index(path: Path, template: Path) -> str:
    if path.exists():
        return path.read_text(encoding="utf-8")
    return template.read_text(encoding="utf-8")


def _index_table(lines: list[str], header_has: list[str]) -> tuple[int, int, list[str]]:
    found = table_span(lines, 0, len(lines), header_has)
    if found is None:
        raise DocError(f"색인에 열 {header_has} 를 가진 표가 없다")
    return found


def index_ids(text: str, header_has: list[str]) -> list[str]:
    lines = text.splitlines(keepends=True)
    try:
        start, end, keys = _index_table(lines, header_has)
    except DocError:
        return []
    col = keys.index("id")
    return [row_cells(lines[k], len(keys))[col] for k in range(start + 2, end)]


def upsert_index_row(text: str, header_has: list[str], values: dict[str, str]) -> str:
    """색인 표에서 `id` 가 같은 행을 바꾸거나, 번호 순서 자리에 새 행을 넣는다.

    values 의 키는 열 키(id · file · status 등)다. 표에 없는 열은 무시하고, values 에 없는 열은 옛 값을 둔다.
    """
    lines = text.splitlines(keepends=True)
    start, end, keys = _index_table(lines, header_has)
    rid = values["id"]
    col = keys.index("id")
    insert_at = end
    for k in range(start + 2, end):
        cells = row_cells(lines[k], len(keys))
        if cells[col] == rid:
            new = [values.get(key, cells[n]) for n, key in enumerate(keys)]
            lines[k] = render_row(new)
            return "".join(lines)
        if insert_at == end and cells[col] > rid:
            insert_at = k
    new = [values.get(key, "") for key in keys]
    lines.insert(insert_at, render_row(new))
    return "".join(lines)


def remove_index_row(text: str, header_has: list[str], rid: str) -> str:
    lines = text.splitlines(keepends=True)
    try:
        start, end, keys = _index_table(lines, header_has)
    except DocError:
        return text
    col = keys.index("id")
    kept = [ln for k, ln in enumerate(lines) if not (start + 2 <= k < end and row_cells(ln, len(keys))[col] == rid)]
    return "".join(kept)


def max_file_number(root: Path, prefix: str) -> int:
    """root 아래(하위 폴더 포함) `<prefix>-NNNN-*.md` · `<prefix>-NNNN.md` 파일의 가장 큰 번호."""
    pattern = re.compile(rf"^{re.escape(prefix)}-([0-9]{{4}})(?:-.*)?\.md$")
    best = 0
    if root.exists():
        for f in root.rglob(f"{prefix}-*.md"):
            m = pattern.match(f.name)
            if m:
                best = max(best, int(m.group(1)))
    return best


def allocate_number(index_text: str, root: Path, prefix: str, next_key: str, header_has: list[str]) -> dict:
    """다음 번호. 색인 next 값과 파일 최대 + 1 이 다르면 파일 쪽을 따른다. 색인 행에 있는 번호도 다시 쓰지 않는다."""
    data, _ = read_fm(index_text)
    raw = data.get(next_key)
    try:
        index_next = int(str(raw)) if raw not in (None, "") else None
    except ValueError:
        index_next = None
    file_next = max_file_number(root, prefix) + 1
    row_max = 0
    for rid in index_ids(index_text, header_has):
        m = re.fullmatch(rf"{re.escape(prefix)}-([0-9]{{4}})", rid)
        if m:
            row_max = max(row_max, int(m.group(1)))
    number = max(file_next, row_max + 1)
    return {
        "number": number,
        "id": f"{prefix}-{number:04d}",
        "index_next": index_next,
        "file_next": file_next,
        "mismatch": index_next != number,
    }
