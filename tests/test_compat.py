"""호환성 테스트: 기준선(직전 릴리스)의 사용자 쪽 파일이 지금 코드에서 통과하는지 본다(ADR 0019 의 16번, ADR 0020).

기준선은 tests/compat/baseline/ 이고 scripts/compat-snapshot.py 로 만든다. 담는 것:
- 계약 정상 예시(contracts/<이름>/v1/examples/valid/)
- 샘플 profile(examples/sample-project/.agent-workflow/profile.toml)
- 샘플 보드 상태(examples/sample-board/state/items/*.json)

여기서 실패하면 core 를 깨는 변경이다. 의도한 변경이면 ADR · CHANGELOG 의 옮기는 방법과 함께 다음 릴리스에서 기준선을 다시 만든다.
"""

import re
import subprocess
import sys
import unittest

import _path  # noqa: F401
from awf import REPO_ROOT, contracts

BASELINE = REPO_ROOT / "tests" / "compat" / "baseline"
REASON_RE = re.compile(r"^(<!-- reason:.*-->|# reason:.*)\n")


def strip_reason(text: str) -> str:
    return REASON_RE.sub("", text, count=1)


class CompatBaselineTest(unittest.TestCase):
    def test_baseline_exists(self):
        self.assertTrue((BASELINE / "SOURCE").is_file(), "기준선이 없다: scripts/compat-snapshot.py <ref>")

    def test_contract_examples(self):
        root = BASELINE / "contracts"
        known = set(contracts.available())
        checked = 0
        for f in sorted(root.glob("*/v1/examples/valid/*")):
            name = f.relative_to(root).parts[0]
            with self.subTest(contract=name, example=f.name):
                self.assertIn(name, known, f"계약 {name}/v1 이 사라졌다")
                errors = contracts.validate_text(name, strip_reason(f.read_text(encoding="utf-8")))
                self.assertEqual(errors, [], f"기준선 {name}/{f.name} 가 지금 코드에서 거부된다")
                checked += 1
        self.assertGreater(checked, 0)

    def test_sample_profile(self):
        path = BASELINE / "examples" / "sample-project" / ".agent-workflow" / "profile.toml"
        self.assertEqual(contracts.validate_file("profile", path), [])
        # 기본값을 채우고 경로를 펼치는 쪽(aw profile show)도 그대로 돌아야 한다.
        out = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "aw.py"), "--profile", str(path),
                              "profile", "show", "--json"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_sample_board_state(self):
        items = sorted((BASELINE / "examples" / "sample-board" / "state" / "items").glob("*.json"))
        self.assertTrue(items)
        for f in items:
            with self.subTest(item=f.name):
                self.assertEqual(contracts.validate_file("state", f), [])


if __name__ == "__main__":
    unittest.main()
