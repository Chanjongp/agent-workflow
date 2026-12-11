"""저장소 글이 문체 팩의 표기 규칙(낫표 금지)을 지키는지 본다. 조사 기록 원본(docs/research/logs/)은 뺀다."""

import re
import unittest

import _path  # noqa: F401
from awf import REPO_ROOT

CORNER = re.compile("[" + "".join(chr(c) for c in (0x300C, 0x300D, 0x300E, 0x300F)) + "]")
SUFFIXES = {".md", ".py", ".toml", ".json", ".txt"}
SKIP = ("docs/research/logs/",)


class NoCornerBracketsTest(unittest.TestCase):
    def test_no_corner_brackets(self):
        hits = []
        for f in REPO_ROOT.rglob("*"):
            rel = f.relative_to(REPO_ROOT).as_posix()
            if not f.is_file() or f.suffix not in SUFFIXES or rel.startswith(SKIP) or ".git/" in rel:
                continue
            for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if CORNER.search(line):
                    hits.append(f"{rel}:{n}")
        self.assertEqual(hits, [], "낫표가 있다")


if __name__ == "__main__":
    unittest.main()
