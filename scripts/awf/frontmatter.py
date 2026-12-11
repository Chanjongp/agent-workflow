"""문서 머리의 frontmatter 를 읽고 쓴다.

표준 라이브러리만 쓰므로 YAML 전체가 아니라 아래 부분집합만 받는다.

- `key: value` (값은 문자열 · 정수 · true/false · 빈 값)
- `key: [a, b]` (한 줄 목록)
- `key:` 다음 줄부터 `  - item` (여러 줄 목록)

이 밖의 문법을 만나면 FrontmatterError 를 낸다. 계약 문서는 이 부분집합만 쓴다.
"""

from __future__ import annotations

import re

DELIM = "---"
_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_\-]*):(?:\s+(.*))?$")


class FrontmatterError(ValueError):
    pass


def _scalar(raw: str):
    raw = raw.strip()
    if raw == "":
        return None
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    if raw in ("true", "false"):
        return raw == "true"
    if re.fullmatch(r"-?[0-9]+", raw):
        return int(raw)
    return raw


def _inline_list(raw: str) -> list:
    inner = raw.strip()[1:-1].strip()
    if not inner:
        return []
    return [_scalar(part) for part in inner.split(",")]


def split(text: str) -> tuple[dict, str]:
    """(frontmatter dict, 본문) 을 돌려준다. frontmatter 가 없으면 빈 dict."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != DELIM:
        return {}, text
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == DELIM)
    except StopIteration as exc:
        raise FrontmatterError("frontmatter 닫는 --- 가 없다") from exc
    data: dict = {}
    current_list_key: str | None = None
    for n, line in enumerate(lines[1:end], start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t")):
            item = line.strip()
            if current_list_key is None or not item.startswith("- "):
                raise FrontmatterError(f"{n}행: 지원하지 않는 들여쓰기 문법")
            data[current_list_key].append(_scalar(item[2:]))
            continue
        m = _KEY_RE.match(line)
        if not m:
            raise FrontmatterError(f"{n}행: key: value 꼴이 아니다")
        key, raw = m.group(1), m.group(2)
        if key in data:
            raise FrontmatterError(f"{n}행: 키 {key} 가 두 번 나온다")
        if raw is None or raw.strip() == "":
            data[key] = []
            current_list_key = key
            continue
        current_list_key = None
        raw = raw.strip()
        data[key] = _inline_list(raw) if raw.startswith("[") and raw.endswith("]") else _scalar(raw)
    # 값 없이 끝난 키는 목록이 아니라 빈 값이다.
    for key, value in list(data.items()):
        if value == [] and not _has_list_items(lines[1:end], key):
            data[key] = None
    body = "\n".join(lines[end + 1:])
    if text.endswith("\n"):
        body += "\n"
    return data, body


def _has_list_items(lines: list[str], key: str) -> bool:
    for i, line in enumerate(lines):
        if line.startswith(f"{key}:"):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            return nxt.startswith((" ", "\t")) and nxt.strip().startswith("- ")
    return False


def _dump_scalar(value) -> str:
    if value is None:
        return ""
    if value is True:
        return "true"
    if value is False:
        return "false"
    text = str(value)
    if text == "" or text.strip() != text or text.startswith(("[", "-", "#")) or ": " in text:
        return '"' + text.replace('"', "'") + '"'
    return text


def dump(data: dict, body: str) -> str:
    out = [DELIM]
    for key, value in data.items():
        if isinstance(value, list):
            if not value:
                out.append(f"{key}: []")
            else:
                out.append(f"{key}:")
                out.extend(f"  - {_dump_scalar(v)}" for v in value)
        else:
            rendered = _dump_scalar(value)
            out.append(f"{key}: {rendered}".rstrip())
    out.append(DELIM)
    return "\n".join(out) + "\n" + body.lstrip("\n")
