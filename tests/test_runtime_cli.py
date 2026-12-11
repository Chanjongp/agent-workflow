"""aw runtime(세션 연산 · 넘겨받음 확인) 테스트: inline profile 에서는 런타임 어댑터가 세션 연산을 낸다."""

import json
import os
import subprocess
import unittest

from test_backend_inline import AW, BackendTestBase

from awf import session as session_mod


class RuntimeCliInlineTest(BackendTestBase):
    def aw(self, *args, session="s-1"):
        env = {**os.environ, "AW_PROFILE": str(self.profile_path), "AW_SESSION": session}
        return subprocess.run([*AW, "runtime", *args], capture_output=True, text=True, cwd=self.tmp.name, env=env)

    def test_provider_is_runtime_adapter_for_inline(self):
        name, mod = session_mod.provider(self.prof)
        self.assertEqual(name, self.prof["runtime"]["targets"][0])
        self.assertTrue(callable(mod.launch_session))

    def test_layer_preferences_apply_to_new_sessions_and_manual_command(self):
        with self.profile_path.open("a", encoding="utf-8") as f:
            f.write('\n[models]\nplan = { claude-code = "sonnet" }\n'
                    '\n[efforts]\nplan = { claude-code = "medium" }\n')
        self.profile_path.with_name("profile.local.toml").write_text(
            '[models]\nplan = { claude-code = "opus" }\n', encoding="utf-8")
        launch = ("launch_session", "--workspace", self.tmp.name, "--prompt", "plan-decompose SPEC-0001",
                  "--receipt", os.path.join(self.tmp.name, "plan-session.json"))
        manual = self.aw(*launch, "--layer", "plan", "--surface", "manual")
        self.assertEqual(manual.returncode, 0, manual.stdout + manual.stderr)
        self.assertIn("--model opus --effort medium", manual.stdout)

        override = self.aw(*launch, "--layer", "plan", "--model", "sonnet", "--effort", "low", "--dry-run")
        self.assertEqual(override.returncode, 0, override.stdout + override.stderr)
        self.assertIn("--model sonnet --effort low", override.stdout)

        default = self.aw(*launch, "--layer", "record", "--dry-run")
        self.assertEqual(default.returncode, 0, default.stdout + default.stderr)
        self.assertNotIn("--model", default.stdout)
        self.assertNotIn("--effort", default.stdout)

    def test_dry_run_takeover_and_manual_close(self):
        receipt = os.path.join(self.tmp.name, "state", "runs", self.run, "launch-receipt.json")
        p = self.aw("launch_session", "--workspace", self.tmp.name, "--prompt", "resume", "--receipt", receipt,
                    "--run", self.run, "--dry-run")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("LAUNCHED=dry-run", p.stdout)
        self.assertIn("TAKEOVER=not-launched", self.aw("takeover", "--run", self.run, "--receipt", receipt).stdout)
        os.makedirs(os.path.dirname(receipt), exist_ok=True)
        with open(receipt, "w", encoding="utf-8") as f:
            json.dump({"from_session": "s-1", "new_session": "s-2", "generation_at_launch": 1,
                       "launched_at": "2026-12-09T10:00:00+09:00"}, f)
        self.other("s-2").run_use(self.run)
        p = self.aw("close_session", "--run", self.run, "--receipt", receipt)
        self.assertIn("TAKEOVER=done", p.stdout)
        self.assertIn("CLOSED=manual", p.stdout)
        p = self.aw("launch_session", "--workspace", self.tmp.name, "--prompt", "x", "--receipt", receipt,
                    "--retry-op", "op-1")
        self.assertEqual(p.returncode, 2)
        self.assertIn("ERROR=usage", p.stdout)


    def test_lost_launch_recovered_from_agents_list(self):
        receipt = os.path.join(self.tmp.name, "state", "runs", self.run, "launch-receipt.json")
        os.makedirs(os.path.dirname(receipt), exist_ok=True)
        with open(receipt, "w", encoding="utf-8") as f:
            json.dump({"from_session": "s-1", "new_session": "", "new_session_name": "sup-abcdef",
                       "surface": "background", "launching": True}, f)
        bin_dir = os.path.join(self.tmp.name, "fakebin")
        os.makedirs(bin_dir)
        fake = os.path.join(bin_dir, "claude")
        with open(fake, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n[ \"$1\" = agents ] || exit 9\n"
                    "echo '[{\"id\": \"7e7cb0c5\", \"name\": \"sup-abcdef\", \"startedAt\": 1}]'\n")
        os.chmod(fake, 0o755)
        env = {**os.environ, "AW_PROFILE": str(self.profile_path), "AW_SESSION": "s-1",
               "PATH": bin_dir + os.pathsep + os.environ["PATH"]}
        p = subprocess.run([*AW, "runtime", "launch_session", "--workspace", self.tmp.name, "--prompt", "x",
                            "--receipt", receipt], capture_output=True, text=True, cwd=self.tmp.name, env=env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("LAUNCHED=already", p.stdout)
        self.assertIn("NEW_SESSION=7e7cb0c5", p.stdout)
        with open(receipt, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["new_session"], "7e7cb0c5")
        self.assertNotIn("launching", saved)


if __name__ == "__main__":
    unittest.main()
