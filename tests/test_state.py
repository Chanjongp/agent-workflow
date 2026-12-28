import json
import os
import unittest

from _awcli import AwCase

from awf import contracts


class StateCliTest(AwCase):
    def test_full_commit_id_with_phone_shaped_digits(self):
        self.init()
        digits = "010" + "0" * 8
        sha = "a" * 12 + digits + "b" * 17
        self.ok("state", "set", "W-0004", "verified_sha=" + sha)
        self.assertEqual(self.load()["verified_sha"], sha)
        self.assertEqual(contracts.validate_file("state", self.state_file("W-0004")), [])
        for title in (digits, "ref-" + digits, "a" + digits + "b", sha, sha + " " + digits):
            data = dict(self.load(), item_title=title)
            errors = contracts.validate_text("state", json.dumps(data))
            self.assertTrue(any("휴대폰" in error for error in errors))

    def init(self, key="W-0004", *extra):
        return self.kv(self.ok("state", "init", key, "--route", "standard", "--run-key", "task-0001", *extra))

    def load(self, key="W-0004") -> dict:
        return json.loads(self.state_file(key).read_text(encoding="utf-8"))

    def test_init_creates_valid_state_and_ledger(self):
        out = self.init("W-0004", "--title", "로그인 실패 안내 문구")
        self.assertEqual(out["CREATED"], "yes")
        self.assertEqual(out["STATE"], str(self.state_file("W-0004")))
        self.assertEqual(out["WORK_DIR"], str(self.work("W-0004")))
        self.assertEqual(contracts.validate_file("state", self.state_file("W-0004")), [])
        data = self.load()
        self.assertEqual((data["stage"], data["status"], data["item_id"]), ("intake", "active", "W-0004"))
        self.assertEqual(data["owner"]["run_key"], "task-0001")
        ledger = self.work("W-0004") / "ledger.md"
        self.assertEqual(contracts.validate_file("ledger", ledger), [])
        self.assertIn("| intake | start | 요청 접수, 경로 standard | - | analyze |", ledger.read_text(encoding="utf-8"))

    def test_new_slug_key_has_no_item_id(self):
        request = self.write("request.md", "요청\n")
        self.init("new-login-copy", "--request-file", request)
        data = self.load("new-login-copy")
        self.assertNotIn("item_id", data)
        self.assertEqual(data["request_file"], str(request))

    def test_bad_key_is_usage_error(self):
        code, _, err = self.aw("state", "init", "../x", "--route", "standard")
        self.assertEqual(code, 2, err)

    def test_owner_lock(self):
        self.init()
        code, _, err = self.aw("state", "init", "W-0004", "--route", "standard", "--run-key", "task-0002")
        self.assertEqual(code, 3, err)
        self.assertEqual(self.aw("state", "resume", "W-0004", "--run-key", "task-0002")[0], 3)
        self.assertEqual(self.aw("state", "set", "W-0004", "branch=x", "--run-key", "task-0002")[0], 3)
        out = self.kv(self.ok("state", "resume", "W-0004", "--run-key", "task-0002", "--force"))
        self.assertEqual(out["OWNER"], "task-0002")
        self.assertEqual(self.aw("state", "set", "W-0004", "branch=x", "--run-key", "task-0001")[0], 3)

    def test_same_run_key_reinit_keeps_state(self):
        self.init()
        self.ok("state", "set", "W-0004", "rollbacks.checks=1")
        out = self.init()
        self.assertEqual(out["CREATED"], "no")
        self.assertEqual(self.load()["rollbacks"]["checks"], 1)

    def test_run_key_from_environment(self):
        os.environ["AW_RUN_KEY"] = "task-0009"
        self.ok("state", "init", "W-0004", "--route", "direct")
        self.assertEqual(self.load()["owner"]["run_key"], "task-0009")
        os.environ["AW_RUN_KEY"] = "task-0010"
        self.assertEqual(self.aw("state", "set", "W-0004", "branch=x")[0], 3)

    def test_set_json_literals_and_get(self):
        self.init()
        self.ok("state", "set", "W-0004", "verify_run=2", "change_ref=C-0001", 'followups=["a"]',
                "roles.implement=implement-W-0004-2", "verify_last_sha=null")
        data = self.load()
        self.assertEqual(data["verify_run"], 2)
        self.assertEqual(data["change_ref"], "C-0001")
        self.assertEqual(data["followups"], ["a"])
        self.assertEqual(data["roles"], {"implement": "implement-W-0004-2"})
        self.assertIsNone(data["verify_last_sha"])
        self.assertEqual(self.ok("state", "get", "W-0004", "change_ref").strip(), "C-0001")
        self.assertEqual(self.ok("state", "get", "W-0004", "verify_run").strip(), "2")
        self.assertEqual(json.loads(self.ok("state", "get", "W-0004", "rollbacks"))["checks"], 0)
        self.assertEqual(self.aw("state", "get", "W-0004", "branch")[0], 1)

    def test_invalid_set_is_not_written(self):
        self.init()
        before = self.state_file("W-0004").read_text(encoding="utf-8")
        code, _, err = self.aw("state", "set", "W-0004", "stage=decisions")
        self.assertEqual(code, 2)
        self.assertIn("stage", err)
        self.assertEqual(self.state_file("W-0004").read_text(encoding="utf-8"), before)
        self.assertEqual(self.aw("state", "set", "W-0004", "key=W-0005")[0], 2)
        self.assertEqual(self.aw("state", "set", "W-0004", "owner=null")[0], 2)

    def test_status_change_settles_owner(self):
        self.init()
        self.ok("state", "set", "W-0004", "status=closed")
        data = self.load()
        self.assertIsNone(data["owner"])
        self.assertIn("finished_at", data)
        self.assertEqual(contracts.validate_file("state", self.state_file("W-0004")), [])

    def test_incr_over_limit(self):
        self.init()
        for expected in (1, 2):
            out = self.kv(self.ok("state", "incr", "W-0004", "rollbacks.checks"))
            self.assertEqual((out["VALUE"], out["LIMIT"], out["OVER"]), (str(expected), "2", "no"))
        code, out, _ = self.aw("state", "incr", "W-0004", "rollbacks.checks")
        self.assertEqual(code, 1)
        self.assertEqual(self.kv(out)["OVER"], "yes")
        self.assertEqual(self.load()["rollbacks"]["checks"], 3)

    def test_incr_review_has_no_limit(self):
        self.init()
        for _ in range(4):
            out = self.kv(self.ok("state", "incr", "W-0004", "rollbacks.review"))
        self.assertEqual((out["VALUE"], out["OVER"]), ("4", "no"))

    def test_incr_unknown_rollback_key_rejected(self):
        self.init()
        self.assertEqual(self.aw("state", "incr", "W-0004", "rollbacks.e2e")[0], 2)

    def test_incr_creates_nested_counter(self):
        self.init()
        out = self.kv(self.ok("state", "incr", "W-0004", "followups_count.rebase"))
        self.assertEqual((out["VALUE"], out["LIMIT"], out["OVER"]), ("1", "", "no"))
        self.assertEqual(self.kv(self.ok("state", "incr", "W-0004", "followups_count.regenerate"))["VALUE"], "1")
        self.assertEqual(self.load()["followups_count"], {"rebase": 1, "regenerate": 1})
        # 계약 밖 키는 검증에서 거부되고 쓰지 않는다
        self.assertEqual(self.aw("state", "incr", "W-0004", "followups_count.other")[0], 2)
        self.assertEqual(self.aw("state", "incr", "W-0004", "version")[0], 2)

    def test_append(self):
        self.init()
        self.assertEqual(self.kv(self.ok("state", "append", "W-0004", "handoffs", "/w/h1.md"))["COUNT"], "1")
        self.assertEqual(self.kv(self.ok("state", "append", "W-0004", "handoffs", "/w/h2.md"))["COUNT"], "2")
        self.assertEqual(self.aw("state", "append", "W-0004", "rollbacks", "x")[0], 2)

    def test_done_releases_owner(self):
        self.init()
        self.assertEqual(self.kv(self.ok("state", "done", "W-0004"))["DONE"], "W-0004")
        data = self.load()
        self.assertEqual((data["stage"], data["status"], data["owner"]), ("done", "done", None))
        self.assertEqual(contracts.validate_file("state", self.state_file("W-0004")), [])
        self.assertEqual(self.aw("state", "resume", "W-0004")[0], 3)
        self.assertEqual(self.aw("state", "init", "W-0004", "--route", "standard")[0], 3)

    def test_resume_sets_active(self):
        self.init()
        self.ok("state", "set", "W-0004", "status=waiting")
        out = self.kv(self.ok("state", "resume", "W-0004", "--run-key", "task-0001"))
        self.assertEqual((out["STAGE"], out["STATUS"]), ("intake", "active"))

    def test_list_and_path(self):
        self.init("W-0001")
        self.init("W-0002")
        out = self.ok("state", "list")
        self.assertIn("| W-0001 | standard | intake | active | task-0001 |", out)
        self.assertEqual(self.kv(out)["COUNT"], "2")
        self.assertEqual(self.ok("state", "path", "W-0002").strip(), str(self.state_file("W-0002")))

    def test_missing_state(self):
        self.assertEqual(self.aw("state", "get", "W-0404")[0], 2)

    def test_no_temp_files_left(self):
        self.init()
        self.ok("state", "set", "W-0004", "branch=x")
        names = [p.name for p in self.state_file("W-0004").parent.iterdir()]
        self.assertFalse([n for n in names if n.endswith(".tmp")], names)


if __name__ == "__main__":
    unittest.main()
