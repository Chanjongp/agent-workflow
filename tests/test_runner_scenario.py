"""시나리오: 임시 profile → state init → role-input → report apply(implement failed 3번) → OVER=yes.

limits.rollback_max = 2 이므로 세 번째 실패에서 되돌리지 않고 rollback-limit 게이트로 간다(state/v1 되돌림 절).
"""

import json
import unittest

from _awcli import AwCase

from awf import contracts
from awf.contracts import decision, gate

FAILED = """검사가 계속 실패한다.

STATUS: failed
STAGE: implement
ARTIFACTS: workspace=/w/ws · branch=task/w-0004-login-copy
CHECKS:
- python3 -m unittest — fail — test_login.LoginTest.test_empty_password
WRITES: none
NOT_DONE: 빈 비밀번호 검사 테스트가 실패한다 ({n}회째)
NEXT_INPUT: python3 -m unittest — AssertionError: 안내 문구가 없다
"""


class RollbackLimitScenario(AwCase):
    key = "W-0004"

    def test_three_failures_hit_the_limit(self):
        init = self.kv(self.ok("state", "init", self.key, "--route", "standard", "--title", "로그인 실패 안내 문구",
                               "--run-key", "task-0001"))
        self.assertEqual(init["CREATED"], "yes")
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=task/w-0004-login-copy", "stage=implement")

        rollback_input = None
        results = []
        for n in (1, 2, 3):
            pairs = [f"ROLLBACK_INPUT=@{rollback_input}"] if rollback_input else []
            block = self.ok("role-input", self.key, "implement", *pairs)
            self.assertEqual(contracts.validate_text("role-input", block), [])
            if n > 1:
                self.assertIn("ROLLBACK_INPUT: checks — 빈 비밀번호 검사 테스트가 실패한다", block)
                self.assertIn(f"implement-{n}-h1.md", block)
            code, out, err = self.aw("report", "apply", self.key,
                                     self.write(f"report-{n}.md", FAILED.format(n=n)), "--stage", "implement",
                                     "--run-key", "task-0001")
            self.assertEqual(code, 0, out + err)
            res = self.kv(out)
            results.append(res)
            rollback_input = res.get("ROLLBACK_INPUT_FILE")

        for n, res in enumerate(results[:2], start=1):
            self.assertEqual((res["STATUS"], res["NEXT"], res["ROLLBACK_KEY"], res["VALUE"], res["OVER"]),
                             ("failed", "implement", "checks", str(n), "no"))
        last = results[2]
        self.assertEqual((last["NEXT"], last["KIND"], last["ROLLBACK_KEY"], last["VALUE"], last["LIMIT"], last["OVER"]),
                         ("gate", "rollback-limit", "checks", "3", "2", "yes"))
        self.assertNotIn("ROLLBACK_INPUT_FILE", last)
        question = last["QUESTION"]
        self.assertTrue(question.startswith("Q-1 | checks 되돌림 3회째 | 1) 한 번 더 / 2) 중단 | 2 |"))
        self.assertEqual(decision.validate_question_line(question), [])

        state_path = self.state_file(self.key)
        st = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual((st["rollbacks"]["checks"], st["stage"], st["status"]), (3, "implement", "failed"))
        self.assertEqual(st["owner"]["run_key"], "task-0001")
        self.assertEqual(contracts.validate_file("state", state_path), [])

        ledger = self.work(self.key) / "ledger.md"
        self.assertEqual(contracts.validate_file("ledger", ledger), [])
        rows = [ln for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.startswith("| 2026")]
        self.assertEqual(len(rows), 4)
        self.assertIn("implement(rollbacks.checks 1)", rows[1])
        self.assertIn("rollback-limit 게이트", rows[3])

        card = self.ok("card", self.key, "--stage", "rollback-limit", "--done", "implement 3회 모두 검사 실패",
                       "--why", "같은 실패가 세 번째다", "--evidence", str(ledger))
        self.assertIn("CARD rollbacks | checks=3 · handoff 0", card)
        self.assertEqual(gate.validate_card(card + question + "\n"), [])


if __name__ == "__main__":
    unittest.main()
