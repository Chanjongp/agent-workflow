"""명세 저장소: 번호 · specs_dir 이동 · MOVED.md · 색인 · 연결 필드."""

import os
import re
import tempfile
import unittest
from pathlib import Path

import _path  # noqa: F401
from awf import REPO_ROOT, docedit, frontmatter, profile, specstore
from awf.contracts import spec

EXAMPLE = REPO_ROOT / "contracts" / "spec" / "v1" / "examples" / "valid" / "approved-order-export.md"


def approved_draft() -> str:
    """정상 예시에서 연결 필드를 뺀 승인 초안."""
    text = re.sub(r"^<!--.*-->\n", "", EXAMPLE.read_text(encoding="utf-8"))
    text = text.replace("parent: W-0010\n", "").replace("items:\n  - W-0012\n", "").replace("| W-0012 |", "| |")
    assert spec.validate(text) == [], spec.validate(text)
    return text


class KnowledgeCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        conf = self.root / "proj" / ".agent-workflow" / "profile.toml"
        conf.parent.mkdir(parents=True)
        conf.write_text(
            'version = 1\n[project]\nname = "shop"\n[paths]\n'
            f'knowledge_dir = "{self.root}/notes"\nwork_dir = "{self.root}/work/{{slug}}"\nstate_dir = "{self.root}/state"\n',
            encoding="utf-8")
        self._old = os.environ.get("AW_PROFILE")
        os.environ["AW_PROFILE"] = str(conf)
        self.prof = profile.load()
        self.specs = Path(self.prof["paths"]["specs_dir"])

    def tearDown(self):
        if self._old is None:
            os.environ.pop("AW_PROFILE", None)
        else:
            os.environ["AW_PROFILE"] = self._old
        self._tmp.cleanup()

    def draft(self, slug: str = "order-export", text: str | None = None) -> Path:
        path = self.root / "work" / slug / "spec.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if text is not None else approved_draft(), encoding="utf-8")
        return path


class IntakeTest(KnowledgeCase):
    def test_next_id_starts_at_one(self):
        self.assertEqual(specstore.next_id(self.prof)["id"], "SPEC-0001")

    def test_intake_numbers_moves_and_indexes(self):
        draft = self.draft()
        out = specstore.intake(self.prof, draft, date="2026-12-10")
        target = self.specs / "orders" / "SPEC-0001-order-export.md"
        self.assertEqual(out["spec"], "SPEC-0001")
        self.assertEqual(Path(out["path"]), target)
        self.assertFalse(draft.exists())
        moved = (draft.parent / "MOVED.md").read_text(encoding="utf-8").splitlines()
        self.assertEqual(moved[0], f"MOVED: {target}")
        self.assertEqual(moved[1], "DATE: 2026-12-10")
        self.assertTrue(moved[2].startswith("REASON: "))
        new_text = target.read_text(encoding="utf-8")
        self.assertEqual(spec.validate(new_text), [])
        self.assertEqual(frontmatter.split(new_text)[0]["id"], "SPEC-0001")
        index = (self.specs / "_index.md").read_text(encoding="utf-8")
        self.assertEqual(frontmatter.split(index)[0]["next_spec"], 2)
        self.assertIn("| SPEC-0001 | 주문 목록 CSV 내보내기 | approved | orders | 2026-11-04 | orders/SPEC-0001-order-export.md |", index)
        second = specstore.intake(self.prof, self.draft("order-export-2"), domain="orders")
        self.assertEqual(second["spec"], "SPEC-0002")
        self.assertEqual(specstore.find_spec(self.prof, "SPEC-0002"), Path(second["path"]))

    def test_intake_refuses_draft(self):
        text = approved_draft().replace("status: approved\napproved: 2026-11-04\n", "status: draft\n")
        draft = self.draft(text=text)
        with self.assertRaises(specstore.SpecError) as ctx:
            specstore.intake(self.prof, draft)
        self.assertEqual(ctx.exception.code, 1)
        self.assertTrue(draft.exists())
        self.assertFalse(self.specs.exists())

    def test_files_win_over_index_next(self):
        self.specs.mkdir(parents=True)
        (self.specs / "_index.md").write_text(
            (REPO_ROOT / "templates" / "knowledge" / "specs-index.md").read_text(encoding="utf-8"), encoding="utf-8")
        (self.specs / "SPEC-0007-old.md").write_text("old\n", encoding="utf-8")
        info = specstore.next_id(self.prof)
        self.assertEqual((info["id"], info["mismatch"]), ("SPEC-0008", True))
        out = specstore.intake(self.prof, self.draft())
        self.assertEqual((out["spec"], out["index_fixed"]), ("SPEC-0008", "yes"))
        self.assertEqual(frontmatter.split((self.specs / "_index.md").read_text(encoding="utf-8"))[0]["next_spec"], 9)


class LinkTest(KnowledgeCase):
    def setUp(self):
        super().setUp()
        self.path = Path(specstore.intake(self.prof, self.draft())["path"])

    def test_link_fills_step_cell_and_items(self):
        out = specstore.link(self.path, step="S1", item="W-0012")
        self.assertEqual(out["linked"], "yes")
        text = self.path.read_text(encoding="utf-8")
        self.assertEqual(spec.validate(text), [])
        self.assertEqual(frontmatter.split(text)[0]["items"], ["W-0012"])
        self.assertIn("| S1 | 운영자가 이번 달 주문을 CSV 로 내려받는다 | AC-01, AC-02 | - | W-0012 |", text)
        self.assertEqual(specstore.link(self.path, step="S1", item="W-0012")["linked"], "already")
        specstore.link(self.path, parent="W-0010")
        self.assertEqual(frontmatter.split(self.path.read_text(encoding="utf-8"))[0]["parent"], "W-0010")

    def test_link_keeps_other_lines(self):
        before = self.path.read_text(encoding="utf-8").splitlines()
        specstore.link(self.path, step="S2", item="W-0013")
        after = self.path.read_text(encoding="utf-8").splitlines()
        changed = [b for b in before if b not in after]
        self.assertEqual(len(changed), 1)  # 단계 표 S2 행 하나만 바뀌고, items 줄은 더해진다
        self.assertTrue(changed[0].startswith("| S2 |"))

    def test_link_conflicts(self):
        specstore.link(self.path, step="S1", item="W-0012")
        with self.assertRaises(specstore.SpecError) as ctx:
            specstore.link(self.path, step="S1", item="W-0099")
        self.assertEqual(ctx.exception.code, 3)
        with self.assertRaises(specstore.SpecError) as ctx:
            specstore.link(self.path, step="S2", item="W-0012")
        self.assertEqual(ctx.exception.code, 3)
        with self.assertRaises(specstore.SpecError) as ctx:
            specstore.link(self.path, step="S9", item="W-0013")
        self.assertEqual(ctx.exception.code, 2)
        with self.assertRaises(specstore.SpecError):
            specstore.link(self.path, step="S2", item="notes/W-0013.md")

    def test_link_refuses_draft(self):
        text = docedit.set_key(self.path.read_text(encoding="utf-8"), "status", "draft")
        text = docedit.set_key(text, "approved", None)
        self.path.write_text(text, encoding="utf-8")
        with self.assertRaises(specstore.SpecError) as ctx:
            specstore.link(self.path, step="S1", item="W-0012")
        self.assertEqual(ctx.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
