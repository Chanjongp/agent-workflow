"""설계 원본 변환: egm · markdown-prd 견본 → spec/v1 초안. 빠진 절은 Q-n 으로 돌려준다."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import _path  # noqa: F401
from awf import REPO_ROOT, design, frontmatter
from awf.contracts import decision, spec

import aw

EXAMPLES = {name: REPO_ROOT / "adapters" / "design-source" / name / "examples" for name in ("egm", "markdown-prd")}
TODAY = "2026-12-10"


def convert(name: str, example: str):
    text = (EXAMPLES[name] / example).read_text(encoding="utf-8")
    return design.convert_text(name, text, source_ref=example, today=TODAY)


class ConvertTest(unittest.TestCase):
    def test_adapters_listed(self):
        self.assertTrue({"egm", "markdown-prd"} <= set(design.names()))

    def test_complete_examples_pass_spec_validator(self):
        for name in EXAMPLES:
            with self.subTest(source=name):
                text, questions, errors = convert(name, "complete.md")
                self.assertEqual(errors, [], text)
                data, _ = frontmatter.split(text)
                self.assertEqual(data["status"], "draft")
                self.assertEqual(data["source"], name)
                self.assertEqual(data["source_ref"], "complete.md")
                self.assertNotIn("approved", data)
                if name == "markdown-prd":
                    self.assertEqual(questions, [])

    def test_egm_normalizes_added_sections(self):
        text, questions, errors = convert("egm", "complete.md")
        self.assertEqual(errors, [])
        # AC-1 → AC-01, 체크박스 없음, 단계 A · B → S1 · S2, 작업 항목 칸 비움, ① → 1)
        self.assertIn("- AC-01: ", text)
        self.assertNotIn("- [ ]", text)
        self.assertIn("| S2 | 사용자가 공유 링크를 끈다 | AC-03 | S1 |", text)
        self.assertIn("착수 순서: S1 → S2", text)
        self.assertNotIn("#12", text)
        self.assertIn("1) 같은 링크 / 2) 새 링크 | 2 |", text)
        self.assertIn("outcome: unstated", text)
        # 파일 단위 구현 상세 · 작성자 줄 · 꼬리 표기는 옮기지 않는다
        self.assertNotIn("src/share/link.py", text)
        self.assertNotIn("Author", text)
        self.assertNotIn("Drafted with", text)
        # 열린 질문 하나 · 비운 작업 항목 칸 하나가 질문으로 나온다
        self.assertEqual(len(questions), 2)
        self.assertTrue(any("열린 질문" in q for q in questions))
        self.assertTrue(any("S1: #12" in q for q in questions))

    def test_missing_sections_become_questions(self):
        cases = {
            "egm": {"acceptance", "steps", "boundaries"},
            "markdown-prd": {"problem", "non_goals", "acceptance", "steps", "boundaries", "alternatives"},
        }
        for name, keys in cases.items():
            with self.subTest(source=name):
                text, questions, errors = convert(name, "missing-sections.md")
                asked = {k for k in spec.REQUIRED_SECTIONS if any(f"({k}) 절" in q for q in questions)}
                self.assertEqual(asked, keys)
                self.assertTrue(errors)  # 빠진 절은 자리표시자로 채우지 않으므로 검증은 실패한다
                self.assertNotIn("<", text.split("---", 2)[2].replace("<!--", ""))
                for q in questions:
                    self.assertTrue(q.startswith("Q-"), q)
                    self.assertEqual(decision.validate_question_line(q), [], q)
                self.assertEqual([q.split(" | ")[0] for q in questions], [f"Q-{i}" for i in range(1, len(questions) + 1)])

    def test_prd_open_question_list(self):
        _text, questions, _errors = convert("markdown-prd", "missing-sections.md")
        self.assertTrue(any("쿠폰 두 장" in q for q in questions))


class ConvertCliTest(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = aw.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_convert_writes_draft_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "spec.md"
            src = str(EXAMPLES["markdown-prd"] / "complete.md")
            code, out, _ = self.run_cli("design", "convert", "--from", "markdown-prd", src, "-o", str(target))
            self.assertEqual(code, 0, out)
            self.assertIn("QUESTIONS=0", out)
            self.assertIn("VALID=yes", out)
            self.assertEqual(spec.validate(target.read_text(encoding="utf-8")), [])
            target.write_text(target.read_text(encoding="utf-8") + "\n사람이 고친 줄\n", encoding="utf-8")
            code, _out, err = self.run_cli("design", "convert", "--from", "markdown-prd", src, "-o", str(target))
            self.assertEqual(code, 3, err)
            self.assertIn("사람이 고친 줄", target.read_text(encoding="utf-8"))

    def test_convert_with_questions_exits_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "spec.md"
            src = str(EXAMPLES["egm"] / "missing-sections.md")
            code, out, _ = self.run_cli("design", "convert", "--from", "egm", src, "-o", str(target))
            self.assertEqual(code, 1)
            self.assertIn("Q-1 | ", out)
            self.assertIn("QUESTIONS=3", out)
            self.assertTrue(target.exists())


if __name__ == "__main__":
    unittest.main()
