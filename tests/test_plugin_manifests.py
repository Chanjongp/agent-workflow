"""런타임 플러그인 매니페스트(ADR 0019 의 8번 · ADR 0021)와 aw 실행기를 확인한다."""

import json
import os
import re
import subprocess
import unittest

import _path  # noqa: F401
from awf import PLUGIN_NAME, REPO_ROOT

SEMVER = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")


def load(rel: str) -> dict:
    return json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))


class ManifestTest(unittest.TestCase):
    def test_names_and_versions_match(self):
        claude = load(".claude-plugin/plugin.json")
        codex = load(".codex-plugin/plugin.json")
        self.assertEqual(claude["name"], PLUGIN_NAME)
        self.assertEqual(codex["name"], PLUGIN_NAME)
        self.assertRegex(claude["version"], SEMVER)
        self.assertEqual(claude["version"], codex["version"], "두 매니페스트의 버전은 같아야 한다")

    def test_both_point_to_skills(self):
        codex = load(".codex-plugin/plugin.json")
        self.assertEqual(codex["skills"], "./skills/")
        self.assertNotIn("skills", load(".claude-plugin/plugin.json"), "Claude Code 는 skills/ 를 기본으로 읽는다")

    def test_marketplaces_list_repo_root(self):
        claude = load(".claude-plugin/marketplace.json")
        self.assertEqual([(p["name"], p["source"]) for p in claude["plugins"]], [(PLUGIN_NAME, "./")])
        codex = load(".agents/plugins/marketplace.json")
        self.assertEqual([(p["name"], p["source"]) for p in codex["plugins"]],
                         [(PLUGIN_NAME, {"source": "local", "path": "./"})])

    def test_no_profile_dependent_payload(self):
        # 역할 정의 · 훅은 profile 값이 들어가므로 플러그인에 싣지 않는다(ADR 0019 의 6번).
        for name in ("agents", "hooks", "commands"):
            self.assertFalse((REPO_ROOT / name).exists(), f"루트에 {name}/ 를 두면 플러그인이 싣는다")
        self.assertNotIn("hooks", load(".claude-plugin/plugin.json"))


class LauncherTest(unittest.TestCase):
    def test_launcher_runs_aw(self):
        aw = REPO_ROOT / "scripts" / "aw"
        self.assertTrue(os.access(aw, os.X_OK), "scripts/aw 에 실행 권한이 있어야 한다")
        out = subprocess.run([str(aw), "--help"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("agent-workflow CLI", out.stdout)

    def test_launcher_reports_missing_python(self):
        out = subprocess.run(["/bin/sh", str(REPO_ROOT / "scripts" / "aw"), "--help"], capture_output=True,
                             text=True, env={"PATH": "/nonexistent", "AW_PYTHON": ""})
        self.assertEqual(out.returncode, 2)
        self.assertIn("3.11", out.stderr)


if __name__ == "__main__":
    unittest.main()
