#!/usr/bin/env python3
"""저장소 안에 금지어가 있는지 찾는다(정결성 검사).

사용:
  python3 scripts/check-terms.py --terms <금지어 파일> [--adapter-terms <파일>] [--hashed <sha256 파일>]
                                 [--baseline <기준선 파일>] [--write-baseline <기준선 파일>] [경로 ...]

- --terms: 한 줄에 하나. 저장소 어디에도 나오면 안 되는 말. ASCII 말은 단어 경계로, 그 밖은 부분 문자열로 찾는다.
- --adapter-terms: adapters/ · .orca-plugin/ · docs/research/ 밖에서 금지하는 말(도구 · 백엔드 이름).
- --hashed: 사람 이름 같은 말의 SHA-256(NFC) 목록. 원문 없이, 글 속 낱말 조각의 해시와 비교한다.
- --baseline: 이미 알고 두기로 한 지적 목록. 한 줄에 `<경로>: <지적>`(줄 번호 없음, 줄이 옮겨져도 맞는다).
  같은 경로 · 지적이 기준선에 적힌 수까지는 출력하지 않는다. 그보다 많거나 새 지적만 낸다.
  금지어가 그대로 들어가므로 금지어 목록처럼 저장소 밖에 둔다.
- --write-baseline: 지금 찾은 것을 기준선 파일로 쓰고 종료 0. 기준선에 넣을 지적인지 사람이 먼저 확인한다.
경로를 주지 않으면 저장소 전체에서 Git 메타데이터와 생성 파일 폴더를 제외하고 본다.
기준선 밖의 지적이 있으면 종료 코드 1.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import re
import sys
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ADAPTER_ALLOWED = ("adapters/", ".orca-plugin/", "docs/research/")
TEXT_SUFFIXES = {
    ".md", ".py", ".toml", ".json", ".txt", ".sh", ".html", ".yml", ".yaml", "",
    ".ts", ".tsx", ".js", ".mjs", ".svg", ".awboard",
}
GENERATED_DIRS = {".git", ".orca", "node_modules", "__pycache__"}
HANGUL_RUN = re.compile(r"[가-힣]{2,}")
LATIN_RUN = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{1,}")


def load_lines(path: str | None) -> list[str]:
    if not path:
        return []
    return [ln.strip() for ln in Path(path).expanduser().read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")]


def term_pattern(term: str) -> re.Pattern:
    if term.isascii():
        return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])")
    return re.compile(re.escape(term))


def sha(text: str) -> str:
    return hashlib.sha256(unicodedata.normalize("NFC", text).encode()).hexdigest()


def hashed_hits(line: str, hashes: set[str]) -> list[str]:
    """한글 덩어리의 모든 2~4글자 조각과 라틴 낱말을 해시해 비교한다. 원문은 돌려주지 않는다."""
    hits = []
    for m in HANGUL_RUN.finditer(line):
        run = m.group(0)
        for n in (2, 3, 4):
            for i in range(len(run) - n + 1):
                if sha(run[i:i + n]) in hashes:
                    hits.append(f"이름 해시 일치(열 {m.start() + i + 1})")
    for m in LATIN_RUN.finditer(line):
        for piece in {m.group(0), m.group(0).lower()}:
            if sha(piece) in hashes:
                hits.append(f"이름 해시 일치(열 {m.start() + 1})")
    return hits


def files(paths: list[str]) -> list[Path]:
    roots = [Path(p) for p in paths] if paths else [REPO]
    out = []
    for root in roots:
        candidates = [root] if root.is_file() else root.rglob("*")
        for f in candidates:
            if f.suffix in TEXT_SUFFIXES and GENERATED_DIRS.isdisjoint(f.parts) and f.is_file():
                out.append(f)
    return sorted(out)


def baseline_key(rel: str, hit: str) -> str:
    return f"{rel}: {hit}"


def main() -> int:
    ap = argparse.ArgumentParser(description="금지어 검사")
    ap.add_argument("--terms")
    ap.add_argument("--adapter-terms")
    ap.add_argument("--hashed")
    ap.add_argument("--baseline", help="이미 아는 지적 목록(저장소 밖)")
    ap.add_argument("--write-baseline", help="지금 찾은 것을 이 파일에 기준선으로 쓴다")
    ap.add_argument("paths", nargs="*")
    args = ap.parse_args()
    terms = [(t, term_pattern(t)) for t in load_lines(args.terms)]
    adapter_terms = [(t, term_pattern(t)) for t in load_lines(args.adapter_terms)]
    hashes = set(load_lines(args.hashed))
    known = collections.Counter(load_lines(args.baseline))
    found, skipped, current = 0, 0, []
    for f in files(args.paths):
        rel = f.resolve().relative_to(REPO).as_posix() if f.resolve().is_relative_to(REPO) else str(f)
        in_adapter = rel.startswith(ADAPTER_ALLOWED)
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            hits = [t for t, p in terms if p.search(line)]
            if not in_adapter:
                hits += [f"(어댑터 밖) {t}" for t, p in adapter_terms if p.search(line)]
            hits += hashed_hits(line, hashes)
            for h in hits:
                key = baseline_key(rel, h)
                current.append(key)
                if known[key] > 0:
                    known[key] -= 1
                    skipped += 1
                    continue
                print(f"{rel}:{n}: {h}")
                found += 1
    if args.write_baseline:
        out = Path(args.write_baseline).expanduser()
        out.write_text("# check-terms 기준선: 이미 알고 두기로 한 지적. 한 줄에 <경로>: <지적>\n"
                       + "".join(f"{k}\n" for k in current), encoding="utf-8")
        print(f"기준선을 썼다: {out} ({len(current)}건)", file=sys.stderr)
        return 0
    gone = sum(known.values())
    print(f"찾은 것: {found}건" + (f" (기준선 {skipped}건 제외)" if args.baseline else "")
          + (f" · 기준선에만 있고 이제 없는 것 {gone}건(기준선을 다시 쓸 수 있다)" if gone else ""), file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
