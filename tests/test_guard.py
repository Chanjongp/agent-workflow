"""쓰기 가드(guard-policy/v1) 단위 테스트: 정책 읽기 · 행위 판정 · 셸 명령 분류."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _path  # noqa: F401
from awf import REPO_ROOT, guard
from awf.contracts import guard_policy

AW = [sys.executable, str(REPO_ROOT / "scripts" / "aw.py")]


class GuardTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.workspace = root / "ws"
        self.work_dir = root / "work"
        self.capture = self.workspace / "captures"
        for p in (self.workspace, self.work_dir, self.capture):
            p.mkdir(parents=True)
        self.state = {"version": 1, "key": "W-0001", "status": "active", "workspace": str(self.workspace),
                      "work_dir": str(self.work_dir), "branch": "task/w-0001-done"}
        self.scratch = root / "scratch"
        self.scratch.mkdir()
        self.prof = {"_state": self.state, "_cwd": str(self.workspace), "_capture_dir": str(self.capture),
                     "_tmp_base": [str(self.scratch)],
                     "vcs": {"remote": "origin"}, "guard": {"policy": "", "deny_commands": ["make reset-db"]},
                     "commands": {"env_down": "make env-down"},
                     "checks": [{"name": "unit", "run": "python3 -m unittest"}]}
        self.env = mock.patch.dict(os.environ, {"AW_STATE": "", "AW_CAPTURE_DIR": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class PolicyTest(GuardTestBase):
    def test_default_policy_is_valid_and_has_fixes(self):
        policy = guard.load_policy(None)
        self.assertEqual(guard_policy.validate_data({k: v for k, v in policy.items() if not k.startswith("_")}), [])
        self.assertIn("analyze", policy["tracker"]["write"]["set_decision"])
        self.assertIn("planner", policy["tracker"]["write"]["create_item"])

    def test_deny_commands_merge_profile_and_env_down(self):
        deny = guard.load_policy(self.prof)["_deny_commands"]
        self.assertIn("make reset-db", deny)
        self.assertIn("make env-down", deny)

    def test_invalid_project_policy_is_not_replaced(self):
        bad = Path(self.tmp.name) / "bad.toml"
        bad.write_text("version = 1\n", encoding="utf-8")
        prof = {**self.prof, "guard": {"policy": str(bad)}}
        with self.assertRaises(guard.PolicyError):
            guard.load_policy(prof)
        ok, reason = guard.check("implement", "vcs.read", None, prof)
        self.assertFalse(ok)
        self.assertIn("정책", reason)


class CheckTest(GuardTestBase):
    def test_role_table(self):
        self.assertFalse(guard.check("implement", "vcs.commit", None, self.prof)[0])
        self.assertTrue(guard.check("ship", "vcs.commit", None, self.prof)[0])
        self.assertFalse(guard.check("analyze", "vcs.add", None, self.prof)[0])
        self.assertFalse(guard.check("verify", "tracker.write_direct", None, self.prof)[0])
        self.assertTrue(guard.check("verify", "tracker.write", None, self.prof)[0])

    def test_common_deny_and_forbidden_forms(self):
        ok, reason = guard.check("ship", "state.write", None, self.prof)
        self.assertFalse(ok)
        self.assertIn("모든 역할", reason)
        self.assertFalse(guard.check("ship", "vcs.add_all", None, self.prof)[0])
        self.assertFalse(guard.check("ship", "vcs.unknown", None, self.prof)[0])

    def test_unknown_role_is_not_guarded(self):
        self.assertEqual(guard.check("runner", "state.write", None, self.prof), (True, ""))
        self.assertEqual(guard.check("supervisor", "vcs.branch", None, self.prof), (True, ""))

    def test_write_roots(self):
        self.assertTrue(guard.check("implement", "fs.write", str(self.workspace / "a.py"), self.prof)[0])
        self.assertFalse(guard.check("analyze", "fs.write", str(self.workspace / "a.py"), self.prof)[0])
        self.assertTrue(guard.check("analyze", "fs.write", str(self.work_dir / "plan.md"), self.prof)[0])
        self.assertTrue(guard.check("verify", "fs.write", str(self.capture / "sc01.png"), self.prof)[0])
        self.assertFalse(guard.check("ship", "fs.write", str(self.capture / "sc01.png"), self.prof)[0])
        self.assertTrue(guard.check("ship", "fs.write", str(self.scratch / "x.txt"), self.prof)[0])
        self.assertFalse(guard.check("implement", "fs.write", "/etc/hosts", self.prof)[0])

    def test_relative_path_uses_cwd(self):
        self.assertTrue(guard.check("implement", "fs.write", "src/a.py", self.prof)[0])
        prof = {**self.prof, "_cwd": str(self.work_dir)}
        self.assertFalse(guard.check("implement", "vcs.add", None, prof)[0])

    def test_tree_actions_only_in_workspace(self):
        self.assertTrue(guard.check("ship", "vcs.commit", str(self.workspace), self.prof)[0])
        ok, reason = guard.check("ship", "vcs.commit", str(self.work_dir), self.prof)
        self.assertFalse(ok)
        self.assertIn("작업 공간 밖", reason)

    def test_no_state_denies_writes(self):
        prof = {k: v for k, v in self.prof.items() if k != "_state"}
        ok, reason = guard.check("implement", "fs.write", str(self.workspace / "a.py"), prof)
        self.assertFalse(ok)
        self.assertIn("상태 파일", reason)
        self.assertTrue(guard.check("implement", "vcs.read", None, prof)[0])

    def test_state_found_from_state_dir(self):
        state_dir = Path(self.tmp.name) / "state"
        (state_dir / "items").mkdir(parents=True)
        (state_dir / "items" / "W-0001.json").write_text(json.dumps(self.state), encoding="utf-8")
        prof = {k: v for k, v in self.prof.items() if k != "_state"}
        prof["paths"] = {"state_dir": str(state_dir)}
        self.assertTrue(guard.check("implement", "fs.write", str(self.workspace / "a.py"), prof)[0])

    def test_main_checkout_is_not_a_root(self):
        prof = {**self.prof, "_project_root": str(self.workspace)}
        self.assertFalse(guard.check("implement", "fs.write", str(self.workspace / "a.py"), prof)[0])

    def test_profile_in_worktree_still_allows_workspace_writes(self):
        main = self.workspace.with_name("main")
        prof = {**self.prof, "_project_root": str(self.workspace), "_main_checkout": str(main)}
        self.assertTrue(guard.check("implement", "fs.write", str(self.workspace / "a.py"), prof)[0])
        self.assertFalse(guard.check("implement", "fs.write", str(main / "a.py"), prof)[0])


class ClassifyTest(unittest.TestCase):
    CASES = [
        ("git status && git log --oneline", ["vcs.read", "vcs.read"]),
        ("git diff a HEAD -- . | git patch-id --stable", ["vcs.read", "vcs.read"]),
        ("git add src/a.py tests/test_a.py", ["vcs.add"]),
        ("git add -A", ["vcs.add_all"]),
        ("git add .", ["vcs.add_all"]),
        ("git commit -m 'msg'", ["vcs.commit"]),
        ("git push origin task/w-0001", ["vcs.push"]),
        ("git push --force origin task/w-0001", ["vcs.push_force"]),
        ("git push --force-with-lease origin task/w-0001", ["vcs.push", "vcs.push_force_lease"]),
        ("git push origin a b", ["vcs.push_multi"]),
        ("git push origin --delete x", ["vcs.push_multi"]),
        ("git rebase origin/main", ["vcs.rebase"]),
        ("git rebase -i HEAD~2", ["vcs.rebase_interactive"]),
        ("git checkout -- a.py", ["vcs.restore"]),
        ("git checkout main", ["vcs.branch"]),
        ("git switch -c x", ["vcs.branch"]),
        ("git reset --soft HEAD~1", ["vcs.restore"]),
        ("git reset --hard", ["vcs.branch"]),
        ("git stash", ["vcs.restore"]),
        ("git stash pop", ["vcs.branch"]),
        ("git stash list", ["vcs.read"]),
        ("git branch -a", ["vcs.read"]),
        ("git branch -D x", ["vcs.branch"]),
        ("git merge x", ["vcs.branch"]),
        ("git pull", ["vcs.branch"]),
        ("git fetch origin", ["vcs.read"]),
        ("git worktree list", ["vcs.read"]),
        ("git worktree add ../x", ["vcs.branch"]),
        ("git config user.name", ["vcs.read"]),
        ("git config user.name x", ["vcs.branch"]),
        ("git rm a.py", ["vcs.rm_mv_apply"]),
        ("git apply fix.patch", ["vcs.rm_mv_apply"]),
        ("git apply --check fix.patch", ["vcs.read"]),
        ("python3 scripts/aw.py state set W-0001 stage=ship", ["state.write"]),
        ("aw state get W-0001 stage", []),
        ("aw tracker push W-0001 body.md --role ship", ["tracker.write"]),
        ("echo hi > /dev/null", []),
        ("ls -la | grep x", []),
    ]

    def test_cases(self):
        for command, want in self.CASES:
            with self.subTest(command=command):
                self.assertEqual([a for a, _ in guard.classify_bash(command)], want)

    def test_paths(self):
        self.assertEqual(guard.classify_bash("echo x > out.txt"), [("fs.write", "out.txt")])
        self.assertEqual(guard.classify_bash("cd /w && touch a b"), [("fs.write", "/w/a"), ("fs.write", "/w/b")])
        self.assertEqual(guard.classify_bash("sed -i 's/a/b/' f.py"), [("fs.write", "f.py")])
        self.assertEqual(guard.classify_bash("cp a.txt /tmp/b.txt"), [("fs.write", "/tmp/b.txt")])
        self.assertEqual(guard.classify_bash("mv a b"), [("fs.write", "a"), ("fs.write", "b")])
        self.assertEqual(guard.classify_bash("git -C /w/ws commit -m x"), [("vcs.commit", "/w/ws")])

    def test_heredoc_body_is_not_a_command(self):
        command = "cat > note.md <<'EOF'\ngit push --force origin main\nrm -rf /\nEOF"
        self.assertEqual(guard.classify_bash(command), [("fs.write", "note.md")])

    def test_nested_shell(self):
        self.assertEqual([a for a, _ in guard.classify_bash("bash -c 'git add -A'")], ["vcs.add_all"])

    def test_adapter_rules(self):
        rules = [("tool issue edit", "tracker.write_direct")]
        self.assertEqual(guard.classify_bash("tool issue edit 12 --body x", rules), [("tracker.write_direct", None)])


class CheckBashTest(GuardTestBase):
    def test_deny_commands(self):
        ok, reason = guard.check_bash("implement", "make reset-db && echo ok", self.prof)
        self.assertFalse(ok)
        self.assertIn("make reset-db", reason)
        self.assertFalse(guard.check_bash("verify", "make env-down", self.prof)[0])

    def test_push_only_item_branch_and_remote(self):
        self.assertTrue(guard.check_bash("ship", "git push origin task/w-0001-done", self.prof)[0])
        ok, reason = guard.check_bash("ship", "git push origin main", self.prof)
        self.assertFalse(ok)
        self.assertIn("항목 브랜치", reason)
        self.assertFalse(guard.check_bash("ship", "git push upstream task/w-0001-done", self.prof)[0])
        self.assertFalse(guard.check_bash("implement", "git push origin task/w-0001-done", self.prof)[0])

    def test_whole_tree_add_and_state_write(self):
        self.assertFalse(guard.check_bash("ship", "git add -A && git commit -m x", self.prof)[0])
        self.assertTrue(guard.check_bash("ship", "git add a.py && git commit -m x", self.prof)[0])
        self.assertFalse(guard.check_bash("ship", "python3 scripts/aw.py state set W-0001 stage=ship", self.prof)[0])

    def test_checks_run_command(self):
        self.assertTrue(guard.check_bash("implement", "python3 -m unittest discover -s tests", self.prof)[0])
        self.assertFalse(guard.check_bash("verify", "python3 -m unittest discover -s tests", self.prof)[0])

    def test_write_outside_roots(self):
        self.assertFalse(guard.check_bash("analyze", "echo x > src/a.py", self.prof)[0])
        self.assertTrue(guard.check_bash("analyze", f"echo x > {self.work_dir}/plan.md", self.prof)[0])

    def test_unknown_role_allowed(self):
        self.assertEqual(guard.check_bash("runner", "git checkout -b x", self.prof), (True, ""))


class GuardCliTest(GuardTestBase):
    def run_aw(self, *args):
        env = {**os.environ, "AW_PROFILE": "", "AW_STATE": ""}
        env.pop("AW_PROFILE")
        return subprocess.run([*AW, *args], capture_output=True, text=True, cwd=self.tmp.name, env=env)

    def test_check_exit_codes(self):
        state = Path(self.tmp.name) / "state.json"
        state.write_text(json.dumps(self.state), encoding="utf-8")
        r = self.run_aw("guard", "check", "--role", "implement", "--action", "vcs.commit")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("ALLOW=no", r.stdout)
        r = self.run_aw("guard", "check", "--role", "implement", "--action", "fs.write",
                        "--path", str(self.workspace / "a.py"), "--state", str(state))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_aw("guard", "bash", "--role", "ship", "--state", str(state), "--cwd", str(self.workspace),
                        "--", "git", "add", "-A")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("ACTIONS=vcs.add_all", r.stdout)


if __name__ == "__main__":
    unittest.main()
