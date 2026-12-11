"""check-terms.py 기준선(--baseline · --write-baseline) 테스트. 모든 파일은 임시 폴더에 쓴다."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _path  # noqa: F401
from awf import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "check-terms.py"


class CheckTermsBaselineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.terms = self.root / "terms.txt"
        self.terms.write_text("zebrafoo\n", encoding="utf-8")
        self.doc = self.root / "doc.md"
        self.doc.write_text("첫 줄 zebrafoo\n", encoding="utf-8")
        self.base = self.root / "baseline.txt"

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, *extra):
        return subprocess.run([sys.executable, str(SCRIPT), "--terms", str(self.terms), *extra, str(self.doc)],
                              capture_output=True, text=True)

    def test_baseline_hides_known_and_shows_new(self):
        self.assertEqual(self.run_check().returncode, 1)
        w = self.run_check("--write-baseline", str(self.base))
        self.assertEqual(w.returncode, 0)
        self.assertEqual(self.run_check("--baseline", str(self.base)).returncode, 0, "기준선에 있는 지적은 통과")
        self.doc.write_text("새 줄\n첫 줄 zebrafoo\n또 zebrafoo\n", encoding="utf-8")
        r = self.run_check("--baseline", str(self.base))
        self.assertEqual(r.returncode, 1, "줄이 옮겨진 것은 통과, 하나 더 생긴 것은 새 지적")
        self.assertEqual(len(r.stdout.splitlines()), 1)
        self.assertIn("기준선 1건 제외", r.stderr)
        self.doc.write_text("깨끗하다\n", encoding="utf-8")
        r = self.run_check("--baseline", str(self.base))
        self.assertEqual(r.returncode, 0)
        self.assertIn("이제 없는 것 1건", r.stderr)

    def test_scans_plugin_source_and_diagram(self):
        for name in ("worker.ts", "board.awboard", "layers.svg"):
            with self.subTest(name=name):
                path = self.root / name
                path.write_text("zebrafoo\n", encoding="utf-8")
                result = subprocess.run([sys.executable, str(SCRIPT), "--terms", str(self.terms), str(path)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"{name}:1:", result.stdout)


if __name__ == "__main__":
    unittest.main()
