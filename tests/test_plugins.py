"""플러그인 설치 감지와 링크 설치 겹침(ADR 0019 의 4번 · ADR 0021)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _path  # noqa: F401
import awf.profile
from awf import REPO_ROOT, adapters, plugins

AW = [sys.executable, str(REPO_ROOT / "scripts" / "aw.py")]
LINK = [sys.executable, str(REPO_ROOT / "scripts" / "link-skills.py")]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.proj = root / "proj"
        (self.proj / ".agent-workflow").mkdir(parents=True)
        (self.proj / ".agent-workflow" / "profile.toml").write_text(
            'version = 1\n[runtime]\ntargets = ["claude-code", "codex"]\n', encoding="utf-8")
        self.claude = root / "claude-home"
        self.codex = root / "codex-home"
        self.claude.mkdir()
        self.codex.mkdir()
        self.env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.claude), "CODEX_HOME": str(self.codex)}
        self.env.pop("AW_PROFILE", None)
        self.env.pop("AW_PROFILE_LOCAL", None)

    def tearDown(self):
        self.tmp.cleanup()

    def claude_install(self, scope="project", project=None, enabled=None):
        (self.claude / "plugins").mkdir(exist_ok=True)
        entry = {"scope": scope, "installPath": "/x", "version": "0.1.0"}
        if scope != "user":
            entry["projectPath"] = str(project or self.proj)
        data = {"version": 2, "plugins": {"agent-workflow@agent-workflow": [entry]}}
        (self.claude / "plugins" / "installed_plugins.json").write_text(json.dumps(data), encoding="utf-8")
        if enabled is not None:
            (self.proj / ".claude").mkdir(exist_ok=True)
            (self.proj / ".claude" / "settings.local.json").write_text(
                json.dumps({"enabledPlugins": {"agent-workflow@agent-workflow": enabled}}), encoding="utf-8")

    def codex_install(self, enabled=True):
        (self.codex / "config.toml").write_text(
            f'[plugins."agent-workflow@agent-workflow"]\nenabled = {"true" if enabled else "false"}\n', encoding="utf-8")


class DetectTest(Fixture):
    def test_nothing_installed(self):
        self.assertEqual(plugins.installs("claude-code", self.proj, env=self.env), [])
        self.assertEqual(plugins.installs("codex", self.proj, env=self.env), [])
        self.assertEqual(plugins.installs("unknown-runtime", self.proj, env=self.env), [])

    def test_claude_project_scope_matches_only_that_project(self):
        self.claude_install("project")
        self.assertEqual(plugins.installs("claude-code", self.proj, env=self.env),
                         ["agent-workflow@agent-workflow(scope=project)"])
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        self.assertEqual(plugins.installs("claude-code", other, env=self.env), [])

    def test_claude_user_scope_matches_all(self):
        self.claude_install("user")
        self.assertEqual(plugins.installs("claude-code", self.proj, env=self.env),
                         ["agent-workflow@agent-workflow(scope=user)"])

    def test_claude_disabled_is_ignored(self):
        self.claude_install("project", enabled=False)
        self.assertEqual(plugins.installs("claude-code", self.proj, env=self.env), [])

    def test_codex(self):
        self.codex_install()
        self.assertEqual(plugins.installs("codex", self.proj, env=self.env),
                         ["agent-workflow@agent-workflow(scope=user)"])
        self.codex_install(enabled=False)
        self.assertEqual(plugins.installs("codex", self.proj, env=self.env), [])

    def test_broken_records_are_ignored(self):
        (self.claude / "plugins").mkdir()
        (self.claude / "plugins" / "installed_plugins.json").write_text("{", encoding="utf-8")
        (self.codex / "config.toml").write_text("[[", encoding="utf-8")
        self.assertEqual(plugins.installs("claude-code", self.proj, env=self.env), [])
        self.assertEqual(plugins.installs("codex", self.proj, env=self.env), [])


class LinkSkillsTest(Fixture):
    def test_refuses_runtime_with_plugin(self):
        self.claude_install("project")
        out = subprocess.run([*LINK, str(self.proj), "--runtime", "all"], capture_output=True, text=True, env=self.env)
        self.assertEqual(out.returncode, 1)
        self.assertIn("겹침   claude-code", out.stderr)
        self.assertFalse((self.proj / ".claude" / "skills" / "supervise").exists())
        self.assertTrue((self.proj / ".agents" / "skills" / "supervise").is_symlink(), "codex 는 플러그인이 없어 링크한다")

    def test_links_without_plugin(self):
        out = subprocess.run([*LINK, str(self.proj)], capture_output=True, text=True, env=self.env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue((self.proj / ".claude" / "skills" / "supervise").is_symlink())


class ProfileCheckTest(Fixture):
    def check(self):
        return subprocess.run([*AW, "--profile", str(self.proj / ".agent-workflow" / "profile.toml"), "profile", "check"],
                              capture_output=True, text=True, env=self.env)

    def test_warns_on_dual_install(self):
        subprocess.run([*LINK, str(self.proj), "--runtime", "codex"], check=True, capture_output=True, env=self.env)
        self.codex_install()
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("PROFILE=ok", out.stdout)
        self.assertIn("WARN=dual-install:codex:agent-workflow@agent-workflow(scope=user)", out.stdout)

    def test_no_warning_for_plugin_only(self):
        self.claude_install("project")
        self.codex_install()
        out = self.check()
        self.assertEqual(out.returncode, 0)
        self.assertNotIn("WARN=", out.stdout)


class AgentsGenSkillNameTest(Fixture):
    def gen(self):
        rt = adapters.load_runtime("claude-code")
        prof = awf.profile.load(self.proj / ".agent-workflow" / "profile.toml")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude)}):
            result = rt.gen_agents(REPO_ROOT / "roles", self.proj, prof)
        text = (self.proj / ".claude" / "agents" / "aw-implement.md").read_text(encoding="utf-8")
        return result, text

    def test_plugin_install_uses_prefixed_skill(self):
        self.claude_install("project")
        result, text = self.gen()
        self.assertIn('  - "agent-workflow:stage-implement"', text)
        self.assertFalse([w for w in result["WARN"] if "skill-not-linked" in w])

    def test_linked_install_uses_bare_skill(self):
        subprocess.run([*LINK, str(self.proj)], check=True, capture_output=True, env=self.env)
        _, text = self.gen()
        self.assertIn('  - "stage-implement"', text)

    def test_neither_warns(self):
        result, text = self.gen()
        self.assertIn('  - "stage-implement"', text)
        self.assertIn("implement:skill-not-linked:stage-implement", result["WARN"])


if __name__ == "__main__":
    unittest.main()
