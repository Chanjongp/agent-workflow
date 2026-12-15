import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from _awcli import AwCase
from awf import profile as profile_mod
from awf import publish


class ProfileCliTest(AwCase):
    def test_show_json_expands_paths(self):
        data = json.loads(self.ok("profile", "show", "--json", "--slug", "W-0004"))
        self.assertEqual(data["paths"]["work_dir"], str(self.root / "work" / "W-0004"))
        self.assertEqual(data["limits"]["rollback_max"], 2)
        self.assertEqual(data["checks"][0]["name"], "unit")

    def test_show_key_values(self):
        out = self.kv(self.ok("profile", "show"))
        self.assertEqual(out["PROFILE"], str(self.profile_path))
        self.assertEqual(out["LIMITS_ROLLBACK_MAX"], "2")
        self.assertEqual(out["LIMITS_REVIEW_AUTO_TRIAGE"], "true")
        self.assertEqual(out["PATHS_STATE_DIR"], str(self.root / "state"))
        self.assertEqual(json.loads(out["CHECKS"])[1]["when"], "docs/**")

    def test_check(self):
        self.assertEqual(self.kv(self.ok("profile", "check"))["PROFILE"], "ok")
        self.profile_path.write_text(self.profile_path.read_text(encoding="utf-8")
                                     + "\n[limits]\nreview_rounds_before_followup = 3\n", encoding="utf-8")
        code, out, _ = self.aw("profile", "check")
        self.assertEqual(code, 1)
        self.assertIn("PROFILE=fail", out)

    def test_supervision_and_implement_keys(self):
        data = json.loads(self.ok("profile", "show", "--json"))
        limits = data["limits"]
        self.assertEqual((limits["stall_grace_min"], limits["ask_grace_min"], limits["watch_interval_s"],
                          limits["watch_max_min"], limits["split_files"]), (20, 10, 300, 115, 12))
        self.assertEqual(data["implement"]["blocker_patterns"], ["TODO", "FIXME", "XXX", ".skip(", ".only("])
        self.profile_path.write_text(self.profile_path.read_text(encoding="utf-8").replace(
            "[time]", "[implement]\nblocker_patterns = [\"HACK\"]\n\n[commands]\nenv_stop = \"make stop\"\n"
                      "cleanup = \"make prune-workspaces\"\n\n[time]"), encoding="utf-8")
        self.assertEqual(self.kv(self.ok("profile", "check"))["PROFILE"], "ok")
        self.assertEqual(json.loads(self.ok("profile", "show", "--json"))["implement"]["blocker_patterns"], ["HACK"])

    def test_bad_profile_stops_other_commands(self):
        self.profile_path.write_text("version = 2\n", encoding="utf-8")
        self.assertEqual(self.aw("state", "list")[0], 2)

    def test_missing_profile(self):
        os.environ["AW_PROFILE"] = str(self.root / "nowhere.toml")
        self.assertEqual(self.aw("profile", "check")[0], 2)

    def test_explicit_profile_argument(self):
        os.environ.pop("AW_PROFILE")
        out = self.kv(self.ok("--profile", self.profile_path, "profile", "show"))
        self.assertEqual(out["PROJECT_NAME"], "sample")

    def _write_local(self, folder, text):
        path = folder / "profile.local.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_local_overrides_personal_keys(self):
        local = self._write_local(self.profile_path.parent,
                                  '[models]\ndeep = { claude-code = "opus" }\n\n[efforts]\nship = { claude-code = "medium" }\n'
                                  '\n[limits]\nhandoff_context_pct = 60\n')
        data = json.loads(self.ok("profile", "show", "--json"))
        self.assertEqual(data["models"]["deep"], {"claude-code": "opus"})
        self.assertEqual(data["efforts"], {"ship": {"claude-code": "medium"}, "change-review": {"claude-code": "medium"}})
        self.assertEqual(data["limits"]["handoff_context_pct"], 60)
        self.assertEqual(data["limits"]["rollback_max"], 2)
        self.assertEqual(data["checks"][0]["name"], "unit")
        self.assertEqual(self.kv(self.ok("profile", "show"))["PROFILE_LOCAL"], str(local))
        self.assertEqual(self.kv(self.ok("profile", "check"))["LOCAL"], str(local))

    def test_layer_runtimes_merge_per_key_and_must_be_installed(self):
        with self.profile_path.open("a", encoding="utf-8") as f:
            f.write('\n[runtime]\ntargets = ["codex", "claude-code"]\n'
                    '[runtime.layers]\nrunner = "codex"\nplan = "claude-code"\n')
        local = self._write_local(self.profile_path.parent, '[runtime]\nlayers = { runner = "claude-code" }\n')
        data = json.loads(self.ok("profile", "show", "--json"))
        self.assertEqual(data["runtime"], {"targets": ["codex", "claude-code"],
                                           "layers": {"runner": "claude-code", "plan": "claude-code"}})
        for bad in ('targets = ["codex"]', 'layers = { unknown = "codex" }', 'layers = { role = "other" }'):
            local.write_text(f"[runtime]\n{bad}\n", encoding="utf-8")
            code, message, _ = self.aw("profile", "check")
            self.assertEqual(code, 1)
            self.assertIn("$.runtime.layers", message)

    def test_change_review_defaults_and_personal_override(self):
        data = json.loads(self.ok("profile", "show", "--json"))
        self.assertEqual(data["change_review"], {"enabled": True, "runtime": "claude-code"})
        self.assertEqual(data["models"]["change-review"], {"claude-code": "claude-opus-5-5"})
        self.assertEqual(data["efforts"]["change-review"], {"claude-code": "medium"})
        self._write_local(self.profile_path.parent,
                          '[models]\nchange-review = { claude-code = "sonnet" }\n\n'
                          '[efforts]\nchange-review = { claude-code = "high" }\n')
        self.assertEqual(self.kv(self.ok("profile", "check"))["PROFILE"], "ok")
        data = json.loads(self.ok("profile", "show", "--json"))
        self.assertEqual(data["models"]["change-review"], {"claude-code": "sonnet"})
        self.assertEqual(data["efforts"]["change-review"], {"claude-code": "high"})

    def test_change_review_switch_is_team_policy(self):
        self.profile_path.write_text(self.profile_path.read_text(encoding="utf-8")
                                     + "\n[change_review]\nenabled = false\n", encoding="utf-8")
        self.assertEqual(self.kv(self.ok("profile", "check"))["PROFILE"], "ok")
        self.assertFalse(json.loads(self.ok("profile", "show", "--json"))["change_review"]["enabled"])
        self._write_local(self.profile_path.parent, "[change_review]\nenabled = true\n")
        self.assertEqual(self.aw("profile", "check")[0], 1)

    def test_local_rejects_team_policy_keys(self):
        self._write_local(self.profile_path.parent, "[auto_merge]\nenabled = true\n")
        code, out, _ = self.aw("profile", "check")
        self.assertEqual(code, 1)
        self.assertIn("auto_merge: 개인 profile 에는 쓸 수 없다", out)
        self.assertEqual(self.aw("state", "list")[0], 2)

    def test_local_value_checked_against_schema(self):
        self._write_local(self.profile_path.parent, '[limits]\nhandoff_context_pct = "high"\n')
        self.assertEqual(self.aw("profile", "check")[0], 1)

    def test_local_from_env(self):
        other = self._write_local(self.root, '[time]\nzone = "Asia/Seoul"\n')
        os.environ["AW_PROFILE_LOCAL"] = str(other)
        self.assertEqual(json.loads(self.ok("profile", "show", "--json"))["time"]["zone"], "Asia/Seoul")
        os.environ["AW_PROFILE_LOCAL"] = str(self.root / "nowhere.toml")
        self.assertEqual(self.aw("profile", "show")[0], 2)

    def test_env_local_wins_over_file(self):
        self._write_local(self.profile_path.parent, '[time]\nzone = "Europe/Paris"\n')
        os.environ["AW_PROFILE_LOCAL"] = str(self._write_local(self.root, '[time]\nzone = "Asia/Seoul"\n'))
        self.assertEqual(json.loads(self.ok("profile", "show", "--json"))["time"]["zone"], "Asia/Seoul")

    def test_env_local_same_as_file_still_wins(self):
        main_local = self._write_local(self.profile_path.parent, '[time]\nzone = "Europe/Paris"\n')
        os.environ["AW_PROFILE_LOCAL"] = str(main_local)
        other = self.root / "extra.toml"
        other.write_text('[time]\nzone = "Asia/Seoul"\n', encoding="utf-8")
        data = json.loads(self.ok("profile", "show", "--json"))
        self.assertEqual(data["_local_paths"], [str(main_local)])
        self.assertEqual(data["time"]["zone"], "Europe/Paris")

    def test_local_env_folder_is_usage_error(self):
        os.environ["AW_PROFILE_LOCAL"] = str(self.root)
        self.assertEqual(self.aw("profile", "show")[0], 2)
        self.assertEqual(self.aw("profile", "check")[0], 1)

    @unittest.skipUnless(shutil.which("git"), "git 이 없다")
    def test_worktree_reads_main_checkout_local(self):
        main = self.profile_path.parent.parent
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(main)]
        subprocess.run(git + ["init", "-q", "-b", "main"], check=True)
        subprocess.run(git + ["add", ".agent-workflow/profile.toml"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "profile"], check=True)
        wt = self.root / "wt"
        subprocess.run(git + ["worktree", "add", "-q", "-b", "wt", str(wt)], check=True)
        local = self._write_local(self.profile_path.parent, '[models]\nstandard = { claude-code = "sonnet" }\n')
        os.environ["AW_PROFILE"] = str(wt / ".agent-workflow" / "profile.toml")
        data = json.loads(self.ok("profile", "show", "--json"))
        self.assertEqual(data["models"]["standard"], {"claude-code": "sonnet"})
        self.assertEqual(data["_local_paths"], [str(local)])
        self.assertEqual(data["_project_root"], str(wt))

        wt_local = self._write_local(wt / ".agent-workflow", "[limits]\njudgment_slots = 2\n")
        self._write_local(self.profile_path.parent, "[limits]\njudgment_slots = 1\n")
        self.assertEqual(json.loads(self.ok("profile", "show", "--json"))["limits"]["judgment_slots"], 2)
        os.environ["AW_PROFILE_LOCAL"] = str(local)
        data = json.loads(self.ok("profile", "show", "--json"))
        self.assertEqual(data["_local_paths"], [str(wt_local), str(local)])
        self.assertEqual(data["limits"]["judgment_slots"], 1)

    @unittest.skipUnless(shutil.which("git"), "git 이 없다")
    def test_worktree_reads_personal_rules_beside_local_file(self):
        main = self.profile_path.parent.parent
        self.profile_path.write_text(self.profile_path.read_text(encoding="utf-8").replace(
            "[paths]", '[paths]\nauthoring_rules = ["team.md"]'), encoding="utf-8")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(main)]
        subprocess.run(git + ["init", "-q", "-b", "main"], check=True)
        subprocess.run(git + ["add", ".agent-workflow/profile.toml"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "profile"], check=True)
        wt = self.root / "wt"
        subprocess.run(git + ["worktree", "add", "-q", "-b", "wt", str(wt)], check=True)
        mine = self.profile_path.parent / "my-rules.md"
        mine.write_text("aw-title-prefix: [개인]\n", encoding="utf-8")
        self._write_local(self.profile_path.parent, '[paths]\nauthoring_rules = [".agent-workflow/my-rules.md"]\n')
        os.environ["AW_PROFILE"] = str(wt / ".agent-workflow" / "profile.toml")
        rules = json.loads(self.ok("profile", "show", "--json"))["paths"]["authoring_rules"]
        self.assertEqual([Path(r).resolve() for r in rules], [(wt / "team.md").resolve(), mine.resolve()])
        (wt / "team.md").write_text("aw-labels: ui\n", encoding="utf-8")
        self.assertEqual(publish.rules(profile_mod.load()), {"aw-labels": "ui", "aw-title-prefix": "[개인]"})

        outside = self.root / "personal" / "mine.toml"
        outside.parent.mkdir()
        outside.write_text('[paths]\nauthoring_rules = ["rules.md", "~/r.md"]\n', encoding="utf-8")
        os.environ["AW_PROFILE_LOCAL"] = str(outside)
        rules = json.loads(self.ok("profile", "show", "--json"))["paths"]["authoring_rules"]
        self.assertEqual(rules[-2:], [str(outside.parent / "rules.md"), str(Path("~/r.md").expanduser())])


if __name__ == "__main__":
    unittest.main()
