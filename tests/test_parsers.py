import unittest

import _path  # noqa: F401
from awf import frontmatter, markdown
from awf.schema import validate


class FrontmatterTest(unittest.TestCase):
    def test_round_trip(self):
        text = "---\nid: SPEC-0001\nstatus: approved\nrevisions:\n  - r1\n  - r2\nlinks: [W-1, W-2]\nempty:\n---\n본문\n"
        data, body = frontmatter.split(text)
        self.assertEqual(data["id"], "SPEC-0001")
        self.assertEqual(data["revisions"], ["r1", "r2"])
        self.assertEqual(data["links"], ["W-1", "W-2"])
        self.assertIsNone(data["empty"])
        self.assertEqual(body, "본문\n")
        again, body2 = frontmatter.split(frontmatter.dump(data, body))
        self.assertEqual(again, data)
        self.assertEqual(body2, body)

    def test_rejects_nested_mapping(self):
        with self.assertRaises(frontmatter.FrontmatterError):
            frontmatter.split("---\na:\n  b: 1\n---\n")

    def test_no_frontmatter(self):
        self.assertEqual(frontmatter.split("# 제목\n"), ({}, "# 제목\n"))


class MarkdownTest(unittest.TestCase):
    TEXT = "# 제목\n## 1. 수용 기준\n| ID | 내용 |\n| --- | --- |\n| AC-01 | a \\| b |\n```\n# 펜스 안\n```\n## 결정\n"

    def test_sections_skip_fence(self):
        titles = [s.title for s in markdown.sections(self.TEXT)]
        self.assertEqual(titles, ["제목", "1. 수용 기준", "결정"])

    def test_normalize_title(self):
        self.assertEqual(markdown.normalize_title("1. 수용 기준"), "수용 기준")

    def test_table(self):
        header, rows = markdown.table_with_columns(self.TEXT, ["ID", "내용"])
        self.assertEqual(header, ["ID", "내용"])
        self.assertEqual(rows, [{"id": "AC-01", "내용": "a | b"}])


class SchemaTest(unittest.TestCase):
    SCHEMA = {
        "type": "object",
        "required": ["a"],
        "additionalProperties": False,
        "$defs": {"n": {"type": "integer", "minimum": 0}},
        "properties": {"a": {"$ref": "#/$defs/n"}, "b": {"enum": ["x", "y"]}},
    }

    def test_ok(self):
        self.assertEqual(validate({"a": 1, "b": "x"}, self.SCHEMA), [])

    def test_errors(self):
        errors = validate({"a": -1, "b": "z", "c": 1}, self.SCHEMA)
        self.assertEqual(len(errors), 3)

    def test_bool_is_not_integer(self):
        self.assertTrue(validate({"a": True}, self.SCHEMA))


if __name__ == "__main__":
    unittest.main()
