"""contracts/<이름>/v1/examples 의 정상 예시는 통과하고 위반 예시는 거부되는지 본다.

예시 파일 첫 줄이 `<!-- reason: … -->` 또는 `# reason: …` 이면 설명 줄로 보고 떼어 낸 뒤 검증한다.
"""

import re
import unittest

import _path  # noqa: F401
from awf import REPO_ROOT, contracts

REASON_RE = re.compile(r"^(<!-- reason:.*-->|# reason:.*)\n")


def strip_reason(text: str) -> str:
    return REASON_RE.sub("", text, count=1)


class ContractExamplesTest(unittest.TestCase):
    def test_examples(self):
        checked = 0
        for name in contracts.available():
            base = REPO_ROOT / "contracts" / name / "v1" / "examples"
            valid = sorted((base / "valid").glob("*")) if (base / "valid").exists() else []
            invalid = sorted((base / "invalid").glob("*")) if (base / "invalid").exists() else []
            with self.subTest(contract=name, what="예시가 있다"):
                self.assertTrue(valid, f"{name}: 정상 예시가 없다")
                self.assertTrue(invalid, f"{name}: 위반 예시가 없다")
            for f in valid:
                with self.subTest(contract=name, example=f.name):
                    errors = contracts.validate_text(name, strip_reason(f.read_text(encoding="utf-8")))
                    self.assertEqual(errors, [], f"{name}/{f.name} 는 통과해야 한다")
                    checked += 1
            for f in invalid:
                with self.subTest(contract=name, example=f.name):
                    errors = contracts.validate_text(name, strip_reason(f.read_text(encoding="utf-8")))
                    self.assertTrue(errors, f"{name}/{f.name} 는 거부되어야 한다")
                    checked += 1
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
