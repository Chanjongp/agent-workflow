import unittest

from _awcli import AwCase

from awf import contracts
from awf.ledger import VERDICTS, pick_verdict


class PickVerdictTest(unittest.TestCase):
    def test_worst_wins(self):
        self.assertEqual(pick_verdict(["synced", "pending", "unverifiable"]), "pending")
        self.assertEqual(pick_verdict(["retire", "ledger-behind", "synced"]), "ledger-behind")
        self.assertEqual(pick_verdict(["synced", "code-drift", "ledger-behind"]), "code-drift")
        self.assertEqual(pick_verdict(["unverifiable", "synced"]), "unverifiable")

    def test_order_matches_contract(self):
        self.assertEqual(VERDICTS, ["code-drift", "ledger-behind", "retire", "pending", "unverifiable", "synced"])
        for i, worse in enumerate(VERDICTS):
            for better in VERDICTS[i:]:
                self.assertEqual(pick_verdict([better, worse]), worse)

    def test_rejects_unknown_and_empty(self):
        with self.assertRaises(ValueError):
            pick_verdict(["synced", "drifted"])
        with self.assertRaises(ValueError):
            pick_verdict([])


class LedgerCliTest(AwCase):
    def setUp(self):
        super().setUp()
        self.ok("state", "init", "W-0004", "--route", "standard", "--title", "로그인 실패 안내 문구")
        self.ledger = self.work("W-0004") / "ledger.md"

    def rows(self) -> list[str]:
        return [ln for ln in self.ledger.read_text(encoding="utf-8").splitlines() if ln.startswith("| 2026")]

    def test_add_appends_and_validates(self):
        out = self.kv(self.ok("ledger", "add", "W-0004", "--stage", "analyze", "--status", "done",
                              "--summary", "결정 반영 | 계획 게시", "--writes", "W-0004 · body · local:items/W-0004.md",
                              "--writes", "W-0004 · record · local:items/W-0004.records/0002.md",
                              "--next", "approval 게이트"))
        self.assertEqual(out["LEDGER"], str(self.ledger))
        self.assertEqual(contracts.validate_file("ledger", self.ledger), [])
        rows = self.rows()
        self.assertEqual(len(rows), 2)
        self.assertIn("결정 반영 \\| 계획 게시", rows[1])
        self.assertIn("local:items/W-0004.md; W-0004 · record", rows[1])
        self.assertTrue(rows[1].startswith("| 2026-12-09 10:00 | analyze | done |"))

    def test_special_summary(self):
        self.ok("ledger", "add", "W-0004", "--stage", "checks", "--status", "done",
                "--summary", "checks skipped — 이 프로젝트에 lint 검사가 없다", "--next", "ship")
        code, _, err = self.aw("ledger", "add", "W-0004", "--stage", "ship", "--status", "done",
                               "--summary", "verify n/a")
        self.assertEqual(code, 2, err)
        self.assertEqual(len(self.rows()), 2)

    def test_bad_row_not_written(self):
        before = self.ledger.read_text(encoding="utf-8")
        self.assertEqual(self.aw("ledger", "add", "W-0004", "--stage", "e2e", "--status", "done",
                                 "--summary", "x")[0], 2)
        self.assertEqual(self.aw("ledger", "add", "W-0004", "--stage", "verify", "--status", "partial",
                                 "--summary", "x")[0], 2)
        self.assertEqual(self.aw("ledger", "add", "W-0004", "--stage", "verify", "--status", "done",
                                 "--summary", "x", "--writes", "코멘트 남김")[0], 2)
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), before)

    def test_head_follows_state(self):
        self.ok("state", "set", "W-0004", "change_ref=C-0002", "link_relation=closes", "verified_sha=3f2a91c",
                "branch=task/w-0004-login-copy")
        self.ok("ledger", "add", "W-0004", "--stage", "verify", "--status", "done", "--summary", "SC 2개 통과",
                "--next", "security 게이트")
        text = self.ledger.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# ledger — W-0004 로그인 실패 안내 문구\n"))
        for line in ("- change: C-0002 (closes)", "- verified_sha: 3f2a91c", "- branch: task/w-0004-login-copy"):
            self.assertIn(line, text)
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(contracts.validate_file("ledger", self.ledger), [])

    def test_show(self):
        out = self.ok("ledger", "show", "W-0004")
        self.assertIn("| time | stage | status | summary | writes | next |", out)
        self.ledger.unlink()
        self.assertEqual(self.aw("ledger", "show", "W-0004")[0], 1)


if __name__ == "__main__":
    unittest.main()
