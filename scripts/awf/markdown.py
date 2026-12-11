"""마크다운 본문을 절(heading)과 표로 나눈다. 계약 검증기가 쓴다."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")


@dataclass
class Section:
    level: int
    title: str
    lines: list[str] = field(default_factory=list)
    start_line: int = 0

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def non_empty(self) -> bool:
        return any(line.strip() and not line.strip().startswith("<!--") for line in self.lines)


def sections(body: str, level: int | None = None) -> list[Section]:
    """본문을 heading 단위로 나눈다. level 을 주면 그 깊이의 heading 만 경계로 쓴다.

    코드 펜스 안의 # 은 heading 으로 보지 않는다.
    """
    result: list[Section] = []
    current = Section(level=0, title="", start_line=1)
    in_fence = False
    for n, line in enumerate(body.splitlines(), start=1):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            current.lines.append(line)
            continue
        m = None if in_fence else _HEADING_RE.match(line)
        if m and (level is None or len(m.group(1)) == level):
            result.append(current)
            current = Section(level=len(m.group(1)), title=m.group(2).strip(), start_line=n)
            continue
        current.lines.append(line)
    result.append(current)
    return [s for s in result if s.level or s.non_empty()]


def find_section(secs: list[Section], titles: set[str]) -> Section | None:
    for sec in secs:
        if normalize_title(sec.title) in titles:
            return sec
    return None


def normalize_title(title: str) -> str:
    """heading 비교용: 앞 번호(`1.`, `2)`), 꾸밈 기호, 공백 차이를 없앤다."""
    t = re.sub(r"^[0-9]+[.)]\s*", "", title.strip())
    t = re.sub(r"[`*]", "", t)
    t = re.sub(r"(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])", "", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def tables(text: str) -> list[tuple[list[str], list[dict[str, str]]]]:
    """본문 안의 파이프 표를 모두 찾아 (머리, 행 목록) 으로 돌려준다. 행의 키는 normalize_title 한 열 이름."""
    found: list[tuple[list[str], list[dict[str, str]]]] = []
    lines = text.splitlines()
    in_fence = False
    i = 0
    while i < len(lines):
        if _FENCE_RE.match(lines[i]):
            in_fence = not in_fence
            i += 1
            continue
        if not in_fence and _is_row(lines[i]) and i + 1 < len(lines) and _is_sep(lines[i + 1]):
            header = split_row(lines[i])
            rows: list[dict[str, str]] = []
            j = i + 2
            while j < len(lines) and _is_row(lines[j]):
                cells = split_row(lines[j])
                cells += [""] * (len(header) - len(cells))
                rows.append({normalize_title(h): c for h, c in zip(header, cells)})
                j += 1
            found.append((header, rows))
            i = j
            continue
        i += 1
    return found


def table_with_columns(text: str, required: list[str]) -> tuple[list[str], list[dict[str, str]]] | None:
    """필수 열을 모두 가진 첫 표의 (머리, 행) 을 돌려준다. 열 이름 비교는 normalize_title 로 한다."""
    want = [normalize_title(c) for c in required]
    for header, rows in tables(text):
        norm = [normalize_title(h) for h in header]
        if all(w in norm for w in want):
            return header, rows
    return None


def split_row(line: str) -> list[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    cells, buf, k = [], [], 0
    while k < len(inner):
        ch = inner[k]
        if ch == "\\" and k + 1 < len(inner) and inner[k + 1] == "|":
            buf.append("|")
            k += 2
            continue
        if ch == "|":
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        k += 1
    cells.append("".join(buf).strip())
    return cells


def _is_row(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and s.count("|") >= 2


def _is_sep(line: str) -> bool:
    s = line.strip()
    return _is_row(s) and all(re.fullmatch(r":?-{3,}:?", c.strip()) for c in split_row(s))
