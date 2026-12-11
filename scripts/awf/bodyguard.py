"""본문 가드: 받은 원본과 새 본문을 비교해 guard-policy/v1 본문 수정 규칙 밖의 변경을 찾는다.

계약: contracts/guard-policy/v1/README.md 본문 수정 규칙.

허용 변경(`body.allowed_changes`):
- marker-block: 표식 블록 안의 모든 변경, 새 표식 블록 더하기(앞뒤 빈 줄 2줄 이하)
- ac-check: 블록 밖 `- [ ] AC-nn`(또는 `SC-nn`) → `- [x] …`
- decision-fill: 결정 필요 표 끝에 decision 열 더하기, 비어 있던 decision 칸 채우기
- decision-row-add: 결정 필요 표에 새 `D-n` 행 더하기

판정 순서(쓰기 래퍼): 범위 위반(4)을 먼저 보고, 그다음 갱신 표지 충돌(3)을 본다.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass

from . import style
from .markdown import normalize_title, split_row

ALL_CHANGES = ["marker-block", "ac-check", "decision-fill", "decision-row-add"]

EXIT_OK = 0
EXIT_CONFLICT = 3
EXIT_SCOPE = 4

MARKER_LINE_RE = re.compile(r"^\s*<!--\s*aw:(begin|end):([a-z0-9_-]+)\s*-->\s*$")
CHECK_RE = re.compile(r"^(\s*[-*]\s+)\[( |x|X)\](\s+(?:\*\*)?(?:AC|SC)-[A-Z]?[0-9]{2,}\b.*)$")
D_ID_RE = re.compile(r"^D-[0-9]+$")
SEP_CELL_RE = re.compile(r"^:?-{3,}:?$")
EMPTY_CELLS = {"", "-"}
BLOCK = "\x00aw-block:"


def updated_marker(body: str) -> str:
    """갱신 표지: 본문 바이트 SHA-256 앞 12자리."""
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]


def _norm(body: str) -> list[str]:
    lines = body.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


@dataclass
class _Parsed:
    tokens: list[str]            # 블록 밖 줄 + 블록 자리표시
    lineno: list[int]            # 토큰의 원래 줄 번호(1부터)
    blocks: dict[str, list[str]]  # 블록 이름 → 안쪽 줄
    errors: list[str]


def _parse(body: str) -> _Parsed:
    tokens: list[str] = []
    lineno: list[int] = []
    blocks: dict[str, list[str]] = {}
    errors: list[str] = []
    current: str | None = None
    start = 0
    for n, line in enumerate(_norm(body), start=1):
        m = MARKER_LINE_RE.match(line)
        if m:
            kind, name = m.group(1), m.group(2)
            if kind == "begin":
                if current is not None:
                    errors.append(f"{n}행: 표식 블록 {current} 안에서 {name} 블록이 열린다")
                    continue
                if name in blocks:
                    errors.append(f"{n}행: 표식 블록 {name} 가 두 번 나온다")
                current, start = name, n
                blocks[name] = []
                tokens.append(BLOCK + name)
                lineno.append(n)
            else:
                if current != name:
                    errors.append(f"{n}행: end:{name} 의 짝 begin 이 없다")
                current = None
            continue
        if current is not None:
            blocks[current].append(line)
        else:
            tokens.append(line)
            lineno.append(n)
    if current is not None:
        errors.append(f"{start}행: 표식 블록 {current} 가 닫히지 않았다")
    return _Parsed(tokens, lineno, blocks, errors)


# ---------------------------------------------------------------- 표 문맥

@dataclass
class _Row:
    role: str          # header · sep · row
    table: int         # 표 번호
    cells: list[str]


def _is_row(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and s.count("|") >= 2


def _decision_aliases() -> dict[str, str]:
    return style.column_aliases()


def _table_context(tokens: list[str]) -> tuple[dict[int, _Row], dict[int, dict]]:
    """토큰 번호 → 표 줄 정보, 표 번호 → {decision: bool, dcol: decision 열 번호 또는 None, ids: set}."""
    aliases = _decision_aliases()
    rows: dict[int, _Row] = {}
    tables: dict[int, dict] = {}
    i, t = 0, 0
    while i < len(tokens):
        if _is_row(tokens[i]) and i + 1 < len(tokens) and _is_row(tokens[i + 1]) and \
                all(SEP_CELL_RE.match(c.strip()) for c in split_row(tokens[i + 1])):
            header = split_row(tokens[i])
            keys = [aliases.get(normalize_title(h), normalize_title(h)) for h in header]
            info = {"decision": "id" in keys and "question" in keys,
                    "dcol": keys.index("decision") if "decision" in keys else None,
                    "width": len(header), "ids": set()}
            rows[i] = _Row("header", t, header)
            rows[i + 1] = _Row("sep", t, split_row(tokens[i + 1]))
            j = i + 2
            while j < len(tokens) and _is_row(tokens[j]):
                cells = split_row(tokens[j])
                rows[j] = _Row("row", t, cells)
                if cells:
                    info["ids"].add(cells[0].strip())
                j += 1
            tables[t] = info
            t += 1
            i = j
            continue
        i += 1
    return rows, tables


# ---------------------------------------------------------------- 비교

class _Checker:
    def __init__(self, orig: _Parsed, new: _Parsed, allowed: list[str]):
        self.o, self.n, self.allowed = orig, new, set(allowed)
        self.orow, self.otab = _table_context(orig.tokens)
        self.nrow, self.ntab = _table_context(new.tokens)
        self.new_blocks = {name for name in new.blocks if name not in orig.blocks}
        self.near_new_block = self._near_new_block()
        self.violations: list[str] = []

    def _near_new_block(self) -> set[int]:
        near: set[int] = set()
        toks = self.n.tokens
        for p, tok in enumerate(toks):
            if not tok.startswith(BLOCK) or tok[len(BLOCK):] not in self.new_blocks:
                continue
            for step in (-1, 1):
                q, count = p + step, 0
                while 0 <= q < len(toks) and not toks[q].strip() and count < 2:
                    near.add(q)
                    q += step
                    count += 1
        return near

    # 짝 지은 두 줄(원본 i, 새 k)이 허용 변경인가
    def pair_ok(self, i: int, k: int) -> bool:
        a, b = self.o.tokens[i], self.n.tokens[k]
        if a == b:
            return True
        if a.startswith(BLOCK) or b.startswith(BLOCK):
            return False
        if "ac-check" in self.allowed:
            ma, mb = CHECK_RE.match(a), CHECK_RE.match(b)
            if ma and mb and ma.group(2) == " " and mb.group(2) in "xX" and \
                    ma.group(1) == mb.group(1) and ma.group(3) == mb.group(3):
                return True
        if "decision-fill" in self.allowed:
            return self._decision_fill(i, k)
        return False

    def _decision_fill(self, i: int, k: int) -> bool:
        ra, rb = self.orow.get(i), self.nrow.get(k)
        if not ra or not rb or ra.role != rb.role:
            return False
        ta, tb = self.otab[ra.table], self.ntab[rb.table]
        if not ta["decision"]:
            return False
        a, b = ra.cells, rb.cells
        added_col = ta["dcol"] is None and tb["dcol"] is not None and tb["dcol"] == len(b) - 1
        if added_col and len(b) == len(a) + 1 and b[:-1] == a:
            if ra.role == "sep":
                return bool(SEP_CELL_RE.match(b[-1].strip()))
            return True
        d = ta["dcol"]
        if ra.role == "row" and d is not None and len(a) == len(b) and d < len(a):
            others_same = all(a[x] == b[x] for x in range(len(a)) if x != d)
            return others_same and a[d].strip() in EMPTY_CELLS and b[d].strip() not in EMPTY_CELLS
        if ra.role == "row" and d is not None and len(b) == len(a) + 1 and d == len(a) and b[:-1] == a:
            # 원본 행이 마지막 빈 칸을 생략했다
            return True
        return False

    # 새 줄 k 를 더한 것이 허용 변경인가
    def insert_ok(self, k: int) -> bool:
        tok = self.n.tokens[k]
        if tok.startswith(BLOCK):
            return "marker-block" in self.allowed and tok[len(BLOCK):] in self.new_blocks
        if not tok.strip():
            return "marker-block" in self.allowed and k in self.near_new_block
        if "decision-row-add" in self.allowed:
            row = self.nrow.get(k)
            if row and row.role == "row" and self.ntab[row.table]["decision"] and row.cells:
                rid = row.cells[0].strip()
                orig_ids = set().union(*(t["ids"] for t in self.otab.values() if t["decision"])) \
                    if self.otab else set()
                return bool(D_ID_RE.match(rid)) and rid not in orig_ids
        return False

    def region(self, i1: int, i2: int, k1: int, k2: int) -> None:
        i, k = i1, k1
        while i < i2 or k < k2:
            if i < i2 and k < k2 and self.pair_ok(i, k):
                i, k = i + 1, k + 1
                continue
            if k < k2 and self.insert_ok(k):
                k += 1
                continue
            if i < i2:
                tok = self.o.tokens[i]
                what = f"블록 {tok[len(BLOCK):]}" if tok.startswith(BLOCK) else tok.strip()[:60]
                if k < k2 and not self.n.tokens[k].startswith(BLOCK) and not tok.startswith(BLOCK):
                    self.violations.append(
                        f"원본 {self.o.lineno[i]}행 → 새 {self.n.lineno[k]}행: 허용하지 않은 수정: {what}")
                    k += 1
                else:
                    self.violations.append(f"원본 {self.o.lineno[i]}행: 허용하지 않은 삭제: {what}")
                i += 1
                continue
            tok = self.n.tokens[k]
            what = f"블록 {tok[len(BLOCK):]}" if tok.startswith(BLOCK) else tok.strip()[:60]
            self.violations.append(f"새 {self.n.lineno[k]}행: 허용하지 않은 추가: {what}")
            k += 1

    def run(self) -> list[str]:
        sm = difflib.SequenceMatcher(a=self.o.tokens, b=self.n.tokens, autojunk=False)
        for op, i1, i2, k1, k2 in sm.get_opcodes():
            if op != "equal":
                self.region(i1, i2, k1, k2)
        for name, inner in self.o.blocks.items():
            if name not in self.n.blocks:
                continue
            if inner != self.n.blocks[name] and "marker-block" not in self.allowed:
                self.violations.append(f"표식 블록 {name} 안을 바꿨는데 marker-block 변경이 허용되지 않았다")
        return self.violations


def check(original: str, new: str, allowed: list[str] | None = None) -> list[str]:
    """원본과 새 본문을 비교해 허용 밖 변경을 돌려준다(빈 목록이면 통과)."""
    allowed = list(ALL_CHANGES if allowed is None else allowed)
    orig, nw = _parse(original), _parse(new)
    if nw.errors:
        return [f"새 본문 표식 블록: {e}" for e in nw.errors]
    if orig.errors:
        return [f"원본 표식 블록: {e}" for e in orig.errors]
    return _Checker(orig, nw, allowed).run()


def judge(original: str, new: str, base_updated: str, current_updated: str,
          allowed: list[str] | None = None) -> tuple[int, list[str]]:
    """쓰기 래퍼 판정: (종료 코드, 사유 목록). 범위 위반 4 → 갱신 표지 충돌 3 → 0."""
    violations = check(original, new, allowed)
    if violations:
        return EXIT_SCOPE, violations
    if base_updated != current_updated:
        return EXIT_CONFLICT, [f"받은 뒤 본문이 바뀌었다({base_updated} → {current_updated})"]
    return EXIT_OK, []
