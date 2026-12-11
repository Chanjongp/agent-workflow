"""skills/ 와 roles/ 의 형식을 검사한다.

- 스킬: Agent Skills 필수 필드(name · description)만으로 읽혀야 한다. 런타임 전용 필드는 생성기만 붙인다.
- SKILL.md 크기 상한: 줄 수와 글자 수 둘 다(긴 내용은 references/ 로 뺀다).
- 역할: roles/<역할>.md frontmatter 의 필수 필드.
"""

import re
import unittest

import _path  # noqa: F401
from awf import REPO_ROOT, frontmatter

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
STANDARD_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
MAX_LINES = 250
MAX_CHARS = 12000
ROLE_FIELDS = {"name", "description", "stage", "tier", "skill", "capabilities"}
ROLE_TIERS = {"deep", "standard"}


def skill_dirs():
    root = REPO_ROOT / "skills"
    return sorted(p for p in root.iterdir() if p.is_dir()) if root.exists() else []


class SkillFormatTest(unittest.TestCase):
    def test_skills(self):
        for d in skill_dirs():
            with self.subTest(skill=d.name):
                skill = d / "SKILL.md"
                self.assertTrue(skill.exists(), "SKILL.md 가 없다")
                text = skill.read_text(encoding="utf-8")
                data, body = frontmatter.split(text)
                self.assertEqual(data.get("name"), d.name, "name 은 폴더 이름과 같아야 한다")
                self.assertRegex(d.name, NAME_RE)
                self.assertLessEqual(len(d.name), 64)
                desc = data.get("description") or ""
                self.assertTrue(1 <= len(desc) <= 1024, "description 은 1~1024자")
                extra = set(data) - STANDARD_FIELDS
                self.assertFalse(extra, f"표준 밖 필드: {extra}")
                lines = text.count("\n") + 1
                self.assertLessEqual(lines, MAX_LINES, f"{lines}줄 > {MAX_LINES}")
                self.assertLessEqual(len(text), MAX_CHARS, f"{len(text)}자 > {MAX_CHARS}")
                for ref in re.findall(r"\]\((references/[^)#]+)", body):
                    self.assertTrue((d / ref).exists(), f"없는 참조 {ref}")


class RoleFormatTest(unittest.TestCase):
    def test_roles(self):
        root = REPO_ROOT / "roles"
        roles = sorted(root.glob("*.md")) if root.exists() else []
        for f in roles:
            if f.name == "README.md":
                continue
            with self.subTest(role=f.name):
                data, _ = frontmatter.split(f.read_text(encoding="utf-8"))
                missing = ROLE_FIELDS - set(data)
                self.assertFalse(missing, f"필수 필드 없음: {missing}")
                self.assertEqual(data["name"], f.stem)
                self.assertIn(data["tier"], ROLE_TIERS)
                self.assertTrue((REPO_ROOT / "skills" / data["skill"] / "SKILL.md").exists(), "skill 이 없다")


if __name__ == "__main__":
    unittest.main()
