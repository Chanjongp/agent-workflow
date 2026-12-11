"""본문 가드(guard-policy/v1 본문 수정 규칙) 단위 테스트."""

import unittest

import _path  # noqa: F401
from awf import bodyguard

BASE = """## 문제와 기대 결과

할 일을 끝낸 뒤 버튼 문구가 바뀌지 않는다.

## 수용 기준

- [ ] AC-01 완료 버튼을 누르면 문구가 끝냄으로 바뀐다.
- [ ] AC-02 끝낸 할 일은 목록 아래로 간다.

## 결정 필요

<!-- aw:begin:decisions -->
| ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과 | 결정 |
| --- | --- | --- | --- | --- | --- | --- |
| D-1 | 끝낸 할 일을 숨길까 | 1) 숨긴다 / 2) 보인다 | 2 | 되돌리기 쉽다 | outcome: unstated | |
<!-- aw:end:decisions -->

사람이 쓴 메모 줄.
"""

OUTSIDE_TABLE = """## 결정 필요

| ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과 |
| --- | --- | --- | --- | --- | --- |
| D-1 | 끝낸 할 일을 숨길까 | 1) 숨긴다 / 2) 보인다 | 2 | 되돌리기 쉽다 | outcome: unstated |

끝.
"""


class BodyGuardTest(unittest.TestCase):
    def test_same_body_passes(self):
        self.assertEqual(bodyguard.check(BASE, BASE), [])

    def test_inside_block_edit_passes(self):
        new = BASE.replace("| D-1 | 끝낸 할 일을 숨길까", "| D-1 | 끝낸 할 일을 접을까")
        self.assertEqual(bodyguard.check(BASE, new), [])

    def test_new_block_with_blank_lines_passes(self):
        new = BASE + "\n<!-- aw:begin:verify -->\n### SC-01 / AC-01 — 끝낸다\n<!-- aw:end:verify -->\n"
        self.assertEqual(bodyguard.check(BASE, new), [])

    def test_removed_block_is_violation(self):
        start = BASE.index("<!-- aw:begin:decisions -->")
        end = BASE.index("<!-- aw:end:decisions -->") + len("<!-- aw:end:decisions -->")
        new = BASE[:start] + BASE[end:]
        self.assertTrue(bodyguard.check(BASE, new))

    def test_outside_edit_is_violation(self):
        new = BASE.replace("사람이 쓴 메모 줄.", "에이전트가 바꾼 줄.")
        errors = bodyguard.check(BASE, new)
        self.assertEqual(len(errors), 1)
        self.assertIn("허용하지 않은 수정", errors[0])

    def test_outside_delete_and_add_are_violations(self):
        self.assertTrue(bodyguard.check(BASE, BASE.replace("사람이 쓴 메모 줄.\n", "")))
        self.assertTrue(bodyguard.check(BASE, BASE + "\n덧붙인 줄.\n"))

    def test_ac_check_passes_and_uncheck_fails(self):
        checked = BASE.replace("- [ ] AC-01", "- [x] AC-01")
        self.assertEqual(bodyguard.check(BASE, checked), [])
        self.assertTrue(bodyguard.check(checked, BASE))

    def test_ac_check_disallowed_when_policy_narrows(self):
        checked = BASE.replace("- [ ] AC-01", "- [x] AC-01")
        self.assertTrue(bodyguard.check(BASE, checked, ["marker-block"]))

    def test_marker_block_disallowed_when_policy_narrows(self):
        new = BASE.replace("| D-1 | 끝낸 할 일을 숨길까", "| D-1 | 끝낸 할 일을 접을까")
        self.assertTrue(bodyguard.check(BASE, new, ["ac-check"]))

    def test_decision_fill_outside_block(self):
        filled = OUTSIDE_TABLE.replace("| 선택지별 결과 |\n| --- | --- | --- | --- | --- | --- |",
                                       "| 선택지별 결과 | 결정 |\n| --- | --- | --- | --- | --- | --- | --- |")
        filled = filled.replace("outcome: unstated |", "outcome: unstated | 2 — 게이트 gate-0001 |")
        self.assertEqual(bodyguard.check(OUTSIDE_TABLE, filled), [])
        changed = filled.replace("2 — 게이트 gate-0001", "1 — 게이트 gate-0001")
        self.assertTrue(bodyguard.check(filled, changed))

    def test_decision_fill_empty_cell_and_row_add(self):
        filled = OUTSIDE_TABLE.replace("| 선택지별 결과 |\n| --- | --- | --- | --- | --- | --- |",
                                       "| 선택지별 결과 | 결정 |\n| --- | --- | --- | --- | --- | --- | --- |")
        filled = filled.replace("outcome: unstated |", "outcome: unstated | |")
        answered = filled.replace("outcome: unstated | |", "outcome: unstated | 2 — 사람 |")
        self.assertEqual(bodyguard.check(filled, answered), [])
        row = "| D-2 | 정렬을 바꿀까 | 1) 바꾼다 / 2) 둔다 | 2 | 범위 | outcome: unstated | |\n"
        added = answered.replace("| 2 — 사람 |\n", "| 2 — 사람 |\n" + row)
        self.assertEqual(bodyguard.check(answered, added), [])
        bad_row = row.replace("D-2", "Q-1")
        self.assertTrue(bodyguard.check(answered, answered.replace("| 2 — 사람 |\n", "| 2 — 사람 |\n" + bad_row)))
        no_rows = "\n".join(line for line in answered.splitlines() if not line.startswith("| D-1")) + "\n"
        self.assertTrue(bodyguard.check(answered, no_rows))

    def test_decision_fill_disallowed_when_policy_narrows(self):
        filled = BASE.replace("outcome: unstated | |", "outcome: unstated | 2 — 사람 |")
        outside = filled.replace("<!-- aw:begin:decisions -->\n", "").replace("<!-- aw:end:decisions -->\n", "")
        original = BASE.replace("<!-- aw:begin:decisions -->\n", "").replace("<!-- aw:end:decisions -->\n", "")
        self.assertEqual(bodyguard.check(original, outside), [])
        self.assertTrue(bodyguard.check(original, outside, ["marker-block", "ac-check"]))

    def test_broken_markers_in_new_body(self):
        new = BASE.replace("<!-- aw:end:decisions -->\n", "")
        self.assertTrue(bodyguard.check(BASE, new))

    def test_judge_scope_before_conflict(self):
        bad = BASE.replace("사람이 쓴 메모 줄.", "바꾼 줄.")
        code, _ = bodyguard.judge(BASE, bad, "sha256:a", "sha256:b")
        self.assertEqual(code, 4)
        good = BASE.replace("- [ ] AC-02", "- [x] AC-02")
        self.assertEqual(bodyguard.judge(BASE, good, "sha256:a", "sha256:b")[0], 3)
        self.assertEqual(bodyguard.judge(BASE, good, "sha256:a", "sha256:a")[0], 0)

    def test_marker_is_content_hash(self):
        self.assertEqual(bodyguard.updated_marker("a"), bodyguard.updated_marker("a"))
        self.assertNotEqual(bodyguard.updated_marker("a"), bodyguard.updated_marker("b"))
        self.assertRegex(bodyguard.updated_marker("a"), r"^sha256:[0-9a-f]{12}$")


if __name__ == "__main__":
    unittest.main()
