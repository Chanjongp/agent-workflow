"""plan.validate_against: 계획의 T-nn ↔ 작업 항목 AC 대응을 본다.

정상 예시끼리 짝을 지어 통과를 확인하고, 한 줄씩 바꿔 거부를 확인한다.
"""

import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path

import _path  # noqa: F401
from awf import REPO_ROOT
from awf.contracts import plan, work_item

import aw

EXAMPLES = REPO_ROOT / "contracts"
REASON_RE = re.compile(r"^(<!-- reason:.*-->|# reason:.*)\n")


def example(contract: str, name: str) -> str:
    text = (EXAMPLES / contract / "v1" / "examples" / "valid" / name).read_text(encoding="utf-8")
    return REASON_RE.sub("", text, count=1)


PAIRS = [
    ("plan-file.md", "task-from-spec.md"),
    ("tracker-record.md", "fix-defect.md"),
    ("plain-en.md", "research-plain-en.md"),
]


class PlanAgainstItemTest(unittest.TestCase):
    def test_valid_pairs(self):
        for plan_name, item_name in PAIRS:
            with self.subTest(plan=plan_name, item=item_name):
                self.assertEqual(plan.validate_against(example("plan", plan_name), example("work-item", item_name)), [])

    def test_task_points_to_unknown_ac(self):
        plan_text = example("plan", "plan-file.md").replace("(AC-01, AC-02)", "(AC-01, AC-09)")
        errors = plan.validate_against(plan_text, example("work-item", "task-from-spec.md"))
        self.assertTrue(any("AC-09" in e for e in errors), errors)

    def test_item_ac_not_covered(self):
        plan_text = example("plan", "plan-file.md")
        plan_text = plan_text.replace("(AC-02)", "(AC-01)").replace("(AC-01, AC-02)", "(AC-01)")
        errors = plan.validate_against(plan_text, example("work-item", "task-from-spec.md"))
        self.assertEqual(errors, ["AC-02: 이 AC 를 맡는 작업(T-nn)이 없다"])

    def test_tracker_body_without_frontmatter(self):
        """다른 트래커에서 받은 본문(frontmatter 없음)도 AC 를 읽는다."""
        item = example("work-item", "fix-defect.md")
        body = item.split("---\n", 2)[2]
        self.assertEqual(work_item.validate_body(body), [])
        self.assertEqual(plan.validate_against(example("plan", "tracker-record.md"), body), [])

    def test_item_without_acceptance(self):
        errors = plan.validate_against(example("plan", "plan-file.md"), "## 문제와 기대 결과\n\n본문만 있다.\n")
        self.assertTrue(errors)

    def test_plan_without_tasks(self):
        errors = plan.validate_against("## 구현 계획\n\n- 접근: 없음\n", example("work-item", "task-from-spec.md"))
        self.assertTrue(errors)


class ValidateCliTest(unittest.TestCase):
    """aw validate plan --against · aw validate work-item --body-only."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def file(self, name: str, text: str) -> str:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def run_cli(self, *argv) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = aw.main(["validate", *argv])
        return code, out.getvalue()

    def test_plan_against_item(self):
        item = self.file("item.md", example("work-item", "task-from-spec.md"))
        good = self.file("plan.md", example("plan", "plan-file.md"))
        self.assertEqual(self.run_cli("plan", good, "--against", item)[0], 0)
        bad = self.file("bad.md", example("plan", "plan-file.md").replace("(AC-01, AC-02)", "(AC-01, AC-09)"))
        code, out = self.run_cli("plan", bad, "--against", item)
        self.assertEqual(code, 1)
        self.assertIn("AC-09", out)
        self.assertEqual(self.run_cli("work-item", item, "--against", item)[0], 2)

    def test_work_item_body_only(self):
        body = self.file("body.md", example("work-item", "fix-defect.md").split("---\n", 2)[2])
        self.assertEqual(self.run_cli("work-item", body)[0], 1)
        self.assertEqual(self.run_cli("work-item", body, "--body-only"), (0, f"OK   {body}\n"))
        whole = self.file("whole.md", example("work-item", "fix-defect.md"))
        self.assertEqual(self.run_cli("work-item", whole, "--body-only")[0], 0)
        broken = self.file("broken.md", "## 문제와 기대 결과\n\n본문만 있다.\n")
        self.assertEqual(self.run_cli("work-item", broken, "--body-only")[0], 1)
        self.assertEqual(self.run_cli("plan", body, "--body-only")[0], 2)


if __name__ == "__main__":
    unittest.main()
