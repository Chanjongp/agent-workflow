"""지원 Python 판 정책(ADR 0020)을 확인한다."""

import ast
import subprocess
import sys
import unittest

import _path  # noqa: F401
import awf
from awf import REPO_ROOT


class PythonSupportTest(unittest.TestCase):
    def test_policy_values(self):
        self.assertEqual(awf.MIN_PYTHON, (3, 11))
        self.assertEqual(awf.OFFICIAL_PYTHON, (3, 13))

    def test_python_supported(self):
        self.assertFalse(awf.python_supported((3, 9, 6)))
        self.assertFalse(awf.python_supported((3, 10, 14)))
        self.assertTrue(awf.python_supported((3, 11, 0)))
        self.assertTrue(awf.python_supported((3, 13, 1)))
        self.assertTrue(awf.python_supported(sys.version_info))

    def test_init_readable_by_old_python(self):
        # awf/__init__.py 는 낮은 판에서도 문법 오류 없이 읽혀 안내를 내야 한다.
        source = (REPO_ROOT / "scripts" / "awf" / "__init__.py").read_text(encoding="utf-8")
        ast.parse(source, "awf/__init__.py", feature_version=(3, 6))

    def test_ci_matrix_covers_policy(self):
        ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for minor in range(awf.MIN_PYTHON[1], awf.OFFICIAL_PYTHON[1] + 1):
            self.assertIn(f'"3.{minor}"', ci, f"CI 가 3.{minor} 을 돌려야 한다")

    def test_aw_runs(self):
        out = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "aw.py"), "--help"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == "__main__":
    unittest.main()
