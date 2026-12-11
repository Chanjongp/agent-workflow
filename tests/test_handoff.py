import os
import unittest

from _awcli import AwCase

from awf import REPO_ROOT

EXAMPLES = REPO_ROOT / "contracts" / "handoff" / "v1" / "examples"


class HandoffPathTest(AwCase):
    def setUp(self):
        super().setUp()
        self.ok("state", "init", "W-0012", "--route", "standard")
        self.dir = self.work("W-0012") / "handoffs"

    def path(self, scope, *extra) -> dict:
        return self.kv(self.ok("handoff", "path", "W-0012", "--scope", scope, *extra))

    def touch(self, *names):
        self.dir.mkdir(parents=True, exist_ok=True)
        for n in names:
            (self.dir / n).write_text("x\n", encoding="utf-8")

    def test_role_rounds_follow_state(self):
        self.assertEqual(self.path("role:analyze")["HANDOFF_PATH"], str(self.dir / "analyze-1-h1.md"))
        self.ok("state", "set", "W-0012", "rollbacks.decision=1", "rollbacks.checks=1", "rollbacks.verify=1",
                "verify_run=2")
        self.assertEqual(self.path("role:analyze")["ROUND"], "2")
        self.assertEqual(self.path("role:implement")["ROUND"], "3")
        self.assertEqual(self.path("role:ship")["ROUND"], "1")
        self.assertEqual(self.path("role:verify")["ROUND"], "2")
        self.assertEqual(self.path("role:review", "--round", "2c1")["HANDOFF_PATH"],
                         str(self.dir / "review-2c1-h1.md"))

    def test_m_and_chain_guard(self):
        self.touch("implement-1-h1.md", "implement-1-h2.md", "implement-12-h1.md", "ship-1-h1.md")
        out = self.path("role:implement")
        self.assertEqual((out["HANDOFF_PATH"], out["CHAIN"], out["LIMIT"]),
                         (str(self.dir / "implement-1-h3.md"), "2", "no"))
        self.touch("implement-1-h3.md")
        out = self.path("role:implement")
        self.assertEqual((out["HANDOFF_PATH"], out["CHAIN"], out["LIMIT"]),
                         (str(self.dir / "implement-1-h4.md"), "3", "yes"))

    def test_review_round_suffix_counts_separately(self):
        self.touch("review-2-h1.md", "review-2c1-h1.md", "review-2c1-h2.md")
        self.assertEqual(self.path("role:review", "--round", "2")["CHAIN"], "1")
        self.assertEqual(self.path("role:review", "--round", "2c1")["CHAIN"], "2")

    def test_runner_and_supervisor(self):
        runner_dir = self.root / "state" / "handoffs" / "W-0012"
        self.assertEqual(self.path("runner")["HANDOFF_PATH"], str(runner_dir / "runner-w1.md"))
        runner_dir.mkdir(parents=True)
        (runner_dir / "runner-w1.md").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.path("runner")["HANDOFF_PATH"], str(runner_dir / "runner-w2.md"))

        run_dir = self.root / "state" / "runs" / "run-1"
        out = self.kv(self.ok("handoff", "path", "run-1", "--scope", "supervisor"))
        self.assertEqual(out["HANDOFF_PATH"], str(run_dir / "handoff.md"))
        run_dir.mkdir(parents=True)
        (run_dir / "handoff.md").write_text("old\n", encoding="utf-8")
        out = self.kv(self.ok("handoff", "path", "run-1", "--scope", "supervisor", "--rotate"))
        self.assertEqual(out["ARCHIVED"], str(run_dir / "handoff-20261209T100000.md"))
        self.assertFalse((run_dir / "handoff.md").exists())
        self.assertEqual(out["CHAIN"], "1")

    def test_followup_rounds(self):
        self.ok("state", "set", "W-0012", "rollbacks.checks=1", "rollbacks.review=1")
        self.assertEqual(self.aw("handoff", "path", "W-0012", "--scope", "role:implement", "--followup", "security")[0], 2)
        for kind in ("security", "regenerate", "rebase"):
            self.ok("state", "incr", "W-0012", f"followups_count.{kind}")
        self.assertEqual(self.path("role:implement", "--followup", "security")["ROUND"], "3s1")
        self.assertEqual(self.path("role:implement", "--followup", "regenerate")["HANDOFF_PATH"],
                         str(self.dir / "implement-3g1-h1.md"))
        self.assertEqual(self.path("role:review", "--followup", "rebase")["ROUND"], "2r1")
        self.assertEqual(self.path("role:implement", "--round", "3g1")["ROUND"], "3g1")
        self.assertEqual(self.aw("handoff", "path", "W-0012", "--scope", "role:verify", "--followup", "rebase")[0], 2)
        self.assertEqual(self.aw("handoff", "path", "W-0012", "--scope", "role:implement", "--followup", "rebase",
                                 "--round", "3")[0], 2)

    def test_session_chain_guard(self):
        # AW_NOW = 2026-12-09T10:00:00Z. 인계 파일 수정 시각을 이 세션이 뜬 시각으로 본다
        out = self.path("runner")
        self.assertEqual(out["CHAIN_GUARD"], "no")
        self.assertNotIn("SESSION_AGE_MIN", out)
        runner_dir = self.root / "state" / "handoffs" / "W-0012"
        runner_dir.mkdir(parents=True)
        recent = runner_dir / "runner-w1.md"
        recent.write_text("x\n", encoding="utf-8")
        stamp = 1796810400  # 2026-12-09T10:00:00Z
        os.utime(recent, (stamp - 5 * 60, stamp - 5 * 60))
        out = self.path("runner")
        self.assertEqual((out["CHAIN_GUARD"], out["SESSION_AGE_MIN"], out["SESSION_FROM"]), ("yes", "5", str(recent)))
        os.utime(recent, (stamp - 25 * 60, stamp - 25 * 60))
        self.assertEqual(self.path("runner")["CHAIN_GUARD"], "no")
        self.assertNotIn("CHAIN_GUARD", self.path("role:implement"))

        run_dir = self.root / "state" / "runs" / "run-1"
        run_dir.mkdir(parents=True)
        (run_dir / "handoff.md").write_text("old\n", encoding="utf-8")
        os.utime(run_dir / "handoff.md", (stamp - 60, stamp - 60))
        out = self.kv(self.ok("handoff", "path", "run-1", "--scope", "supervisor", "--rotate"))
        self.assertEqual((out["CHAIN_GUARD"], out["SESSION_AGE_MIN"]), ("yes", "1"))

    def test_bad_scope_and_round(self):
        self.assertEqual(self.aw("handoff", "path", "W-0012", "--scope", "role:deploy")[0], 2)
        self.assertEqual(self.aw("handoff", "path", "W-0012", "--scope", "role:review", "--round", "x")[0], 2)

    def test_check(self):
        code, out, _ = self.aw("handoff", "check", *sorted((EXAMPLES / "valid").glob("*.md")))
        self.assertEqual(code, 0, out)
        for bad in sorted((EXAMPLES / "invalid").glob("*.md")):
            self.assertEqual(self.aw("handoff", "check", bad)[0], 1, bad.name)


if __name__ == "__main__":
    unittest.main()
