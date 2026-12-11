"""계약 검증기가 함께 쓰는 도구."""

from __future__ import annotations

import re
from pathlib import Path

from .. import frontmatter, markdown, style

PII_PATTERNS = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "이메일 주소"),
    (re.compile(r"(?<![0-9])01[016789]-?[0-9]{3,4}-?[0-9]{4}(?![0-9])"), "휴대폰 번호"),
    (re.compile(r"(?<![0-9])[0-9]{6}-[1-4][0-9]{6}(?![0-9])"), "식별번호 꼴"),
]

AC_ID = re.compile(r"\bAC-[A-Z]?[0-9]{2,}\b")
SC_ID = re.compile(r"\bSC-[0-9]{2,}\b")
T_ID = re.compile(r"\bT-[0-9]{2,}\b")
DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def read(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def pii_errors(text: str) -> list[str]:
    errors = []
    for pattern, what in PII_PATTERNS:
        for m in pattern.finditer(text):
            if m.group(0).endswith(("@example.com", "@example.org")):
                continue
            errors.append(f"개인정보로 보이는 값({what}): {m.group(0)[:4]}…")
    return errors


def split_doc(text: str) -> tuple[dict, str, list[str]]:
    try:
        data, body = frontmatter.split(text)
    except frontmatter.FrontmatterError as exc:
        return {}, text, [f"frontmatter: {exc}"]
    return data, body, []


def keyed_sections(body: str, contract: str, level: int | None = None) -> tuple[dict[str, markdown.Section], list[str]]:
    """절 제목을 절 키로 바꿔 돌려준다. 같은 키가 두 번 나오면 오류."""
    aliases = style.section_aliases(contract)
    out: dict[str, markdown.Section] = {}
    errors: list[str] = []
    for sec in markdown.sections(body, level=level):
        key = aliases.get(markdown.normalize_title(sec.title))
        if key is None:
            continue
        if key in out:
            errors.append(f"절 {key} 가 두 번 나온다")
            continue
        out[key] = sec
    return out, errors


def require_sections(found: dict, keys: list[str]) -> list[str]:
    return [f"필수 절 {k} 가 없다" for k in keys if k not in found]


def keyed_table(text: str, required: list[str], contract: str | None = None) -> tuple[list[str], list[dict[str, str]]] | None:
    """필수 열 키를 모두 가진 첫 표. 행의 키는 열 키로 바꾼다(모르는 열은 정규화한 머리 그대로)."""
    aliases = style.column_aliases(contract=contract)
    for header, rows in markdown.tables(text):
        keys = [aliases.get(markdown.normalize_title(h), markdown.normalize_title(h)) for h in header]
        if all(r in keys for r in required):
            norm_header = [markdown.normalize_title(h) for h in header]
            converted = [{keys[i]: row.get(norm_header[i], "") for i in range(len(header))} for row in rows]
            return keys, converted
    return None


def kv_lines(text: str, sep: str = ":") -> tuple[list[tuple[str, str, list[str]]], list[str]]:
    """`KEY: value` 줄과 그 아래 이어지는 줄(`- ` 또는 두 칸 들여쓰기)을 묶는다.

    돌려주는 값: [(KEY, 첫 줄 값, 이어지는 줄 목록)], 해석 못 한 줄 목록.
    """
    key_re = re.compile(rf"^([A-Z][A-Z0-9_]*){re.escape(sep)}\s?(.*)$")
    items: list[tuple[str, str, list[str]]] = []
    stray: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        m = key_re.match(line)
        if m:
            items.append((m.group(1), m.group(2).strip(), []))
        elif items and (line.startswith("  ") or line.lstrip().startswith("- ") or line.startswith("|") or re.match(r"^(D|Q|R)-[0-9]+ \||^DESIGN \|", line)):
            items[-1][2].append(line)
        else:
            stray.append(line)
    return items, stray


REASON_LINE = re.compile(r"^\s*<!--.*-->\s*$")


def strip_leading_comments(text: str) -> str:
    """앞쪽 빈 줄과 한 줄짜리 HTML 주석(예시 파일의 reason 줄 등)을 뗀다."""
    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines) and (not lines[i].strip() or REASON_LINE.match(lines[i])):
        i += 1
    return "".join(lines[i:])
