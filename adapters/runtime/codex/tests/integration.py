"""실제 aw 명령과 합성 Codex 프로세스로 역할 연결을 확인한다."""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from awf import REPO_ROOT

SESSION = "019a0000-0000-7000-8000-000000000001"


class CodexRuntimeTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory(prefix="aw codex "))
        self.root = Path(temp).resolve()
        self.project = self.root / "sample"
        self.project.mkdir()
        self.profile = self.project / ".agent-workflow" / "profile.toml"
        self.profile.parent.mkdir()
        self.state = self.root / "state"
        self.profile.write_text(
            f'version = 1\n[project]\nname = "sample"\n[runtime]\ntargets = ["codex"]\n'
            f'[paths]\nstate_dir = "{self.state}"\n[models]\ndeep = {{ codex = "sample-deep" }}\n'
            '[efforts]\nimplement = { codex = "high" }\n', encoding="utf-8")
        self.codex_home = self.root / "codex-home"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(("AW_", "CODEX_"))}
        self.env.update(AW_PROFILE=str(self.profile), CODEX_HOME=str(self.codex_home),
                        PATH=str(self.bin) + os.pathsep + self.env["PATH"])

    def aw(self, *args, code=0, stdin=None, cwd=None):
        cmd = [sys.executable, str(REPO_ROOT / "scripts" / "aw.py"), *args]
        result = subprocess.run(cmd, cwd=cwd or self.project, env=self.env, input=stdin,
                                capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout

    def generate(self):
        return self.aw("agents", "gen", "--target", str(self.project))

    def fake_codex(self):
        path = self.bin / "codex"
        path.write_text(f"""#!{sys.executable}
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
text = sys.stdin.read()
cwd = Path.cwd()
entry = dict(args=args, cwd=str(cwd), role=os.environ.get("AW_CODEX_ROLE"),
             profile=os.environ.get("AW_PROFILE"), state=os.environ.get("AW_STATE"),
             parent=[k for k in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "AW_SESSION") if k in os.environ])
with open(Path(os.environ["CODEX_HOME"]).parent / "calls.jsonl", "a") as calls:
    calls.write(json.dumps(entry) + "\\n")
if text == "missing session":
    print("Error: thread/resume: no rollout found for thread id {SESSION}", file=sys.stderr)
    sys.exit(1)
print(json.dumps({{"type": "thread.started", "thread_id": "{SESSION}"}}))
if text == "fail":
    sys.exit(8)
print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 126, "cached_input_tokens": 125, "output_tokens": 8}}}}))
Path(args[args.index("--output-last-message") + 1]).write_text(text, encoding="utf-8")
""", encoding="utf-8")
        path.chmod(0o755)

    def test_generation_merges_hooks_and_preserves_manual_roles(self):
        folder = self.project / ".codex"
        agents = folder / "agents"
        agents.mkdir(parents=True)
        mine = agents / "aw-review.toml"
        mine.write_text("# manual\n", encoding="utf-8")
        hooks = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "true"}]}]}}
        (folder / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")
        first = self.generate()
        self.assertIn("ROLE_FILES=4/5", first)
        self.assertIn("WARN=codex-hook-review-required", first)
        self.assertEqual(mine.read_text(encoding="utf-8"), "# manual\n")
        impl = tomllib.loads((agents / "aw-implement.toml").read_text(encoding="utf-8"))
        self.assertEqual(impl["model"], "sample-deep")
        self.assertEqual(impl["model_reasoning_effort"], "high")
        self.assertIn("stage-implement/SKILL.md", impl["developer_instructions"])
        actual = (folder / "hooks.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(actual)["hooks"]["PreToolUse"][0], hooks["hooks"]["PreToolUse"][0])
        self.assertIn("RESTART=no", self.generate())
        self.assertEqual((folder / "hooks.json").read_text(encoding="utf-8"), actual)

    def test_capture_uses_last_cumulative_count_once(self):
        self.profile.with_name("profile.local.toml").write_text(
            '[runtime]\ntargets = ["claude-code", "codex"]\n[runtime.layers]\nrunner = "codex"\n',
            encoding="utf-8")
        transcript = self.root / "sample.jsonl"
        def event(kind, second, **extra):
            return {"type": "event_msg", "timestamp": f"2026-12-09T00:00:0{second}Z",
                    "payload": {"type": kind, **extra}}
        rows = [{"type": "session_meta", "payload": {"id": SESSION}}, event("task_started", 1),
                event("token_count", 2, info={"total_token_usage": {"input_tokens": 20}}),
                event("token_count", 3, info={"total_token_usage": {
                    "input_tokens": 40, "cached_input_tokens": 9, "output_tokens": 7}}),
                event("task_complete", 4)]
        transcript.write_text("".join(json.dumps(row) + "\n" for row in rows))
        for _ in range(2):
            out = json.loads(self.aw("usage", "W-0001", "--capture", "L3", "--transcript", str(transcript), "--rework"))
            self.assertEqual(out["sessions"], 1)
            self.assertEqual(out["layers"]["L3"]["rework"]["uncached"], 31)
            self.assertEqual(out["total"]["duration_ms"], 3000)
            self.assertNotIn(SESSION, str(out))
        partial = json.loads(self.aw("usage", "W-0002", "--capture", "L4", "--runtime", "codex",
                                     "--transcript", str(transcript),
                                     "--since", "2026-12-09T00:00:02.5Z", "--until", "2026-12-09T00:00:03.5Z"))
        self.assertEqual(partial["total"]["input"], 20)
        self.assertEqual(partial["total"]["duration_ms"], 1000)

    def test_external_profile_uses_workspace_role_before_launch(self):
        self.fake_codex()
        self.generate()
        outside = self.root / "experiment" / "profile.toml"
        outside.parent.mkdir()
        outside.write_text(self.profile.read_text())
        self.env["AW_PROFILE"] = str(outside)
        args = ("--role", "review", "--workspace", str(self.project))
        result = self.aw("runtime", "check_role", *args, cwd=self.root)
        self.assertIn(f"DEFINITION={self.project}/.codex/agents/aw-review.toml", result)
        self.assertFalse((self.root / "calls.jsonl").exists())
        self.assertIn("SESSION=", self.aw("runtime", "spawn_role", *args, "--instance", "review-1",
                                         "--input", "review", cwd=self.root))
        self.assertEqual(json.loads((self.root / "calls.jsonl").read_text())["profile"], str(outside))

    def test_spawn_and_resume_use_one_session_in_linked_workspace(self):
        self.fake_codex()
        local = self.profile.with_name("profile.local.toml")
        local.write_text('[runtime]\ntargets = ["claude-code", "codex"]\n'
                         '[runtime.layers]\nrunner = "claude-code"\nrole = "codex"\n', encoding="utf-8")
        state = self.state / "items" / "W-0001.json"
        git = ["git", "-C", str(self.project)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "--allow-empty", "-qm", "fixture"], check=True)
        workspace = self.root / "worktree"
        subprocess.run([*git, "worktree", "add", "-q", "-b", "fixture", str(workspace)], check=True)
        first = self.root / "input.txt"
        first.write_text(f"ROLE: implement\nSTATE: {state}\nstart", encoding="utf-8")
        invocation = ("runtime", "spawn_role", "--role", "implement", "--instance", "implement-w-0001-1",
                      "--workspace", str(workspace), "--tier", "deep", "--input", "@" + str(first))
        del self.env["AW_PROFILE"]
        self.assertIn("PROFILE=ok", self.aw("profile", "check", cwd=workspace))
        self.assertIn("ERROR=no-role", self.aw(*invocation, code=2, cwd=workspace))
        self.generate()
        checked = self.aw("runtime", "check_role", "--role", "implement", "--workspace", str(workspace),
                          cwd=workspace)
        self.assertIn(f"DEFINITION={self.project}/.codex/agents/aw-implement.toml", checked)
        self.assertFalse((self.root / "calls.jsonl").exists())
        spawned = dict(line.split("=", 1) for line in self.aw(*invocation, cwd=workspace).splitlines())
        self.assertEqual(spawned["SESSION"], SESSION)
        self.assertEqual(spawned["TOKENS"], "126")
        self.assertEqual(Path(spawned["OUTPUT"]).read_text(encoding="utf-8"), first.read_text(encoding="utf-8"))
        self.assertTrue((workspace / ".codex").is_dir())
        local.write_text(local.read_text().replace('role = "codex"', 'role = "claude-code"'), encoding="utf-8")
        self.assertIn("EXISTING=yes", self.aw(*invocation, cwd=workspace))
        followup = self.root / "message.txt"
        followup.write_text("follow up\nsecond line", encoding="utf-8")
        resumed = dict(line.split("=", 1) for line in self.aw(
            "runtime", "resume_role", "--instance", "implement-w-0001-1",
            "--message", "@" + str(followup), cwd=workspace).splitlines())
        self.assertEqual(resumed["RESUMED"], "yes")
        self.assertEqual(Path(resumed["OUTPUT"]).read_text(encoding="utf-8"), followup.read_text(encoding="utf-8"))
        self.assertNotEqual(resumed["OUTPUT"], spawned["OUTPUT"])
        totals = json.loads(self.aw("usage", "W-0001"))
        self.assertEqual(totals["sessions"], 1)
        self.assertEqual(totals["total"]["uncached"], 2)
        self.assertEqual(totals["layers"]["L3a"]["output"], 16)
        self.assertEqual(totals["total"]["calls"], 2)
        start, resume = [json.loads(line) for line in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertIn("--model=sample-deep", start["args"])
        self.assertIn('model_reasoning_effort="high"', resume["args"])
        self.assertEqual(resume["args"][-3:], ["resume", SESSION, "-"])
        for call in (start, resume):
            self.assertEqual(call["cwd"], str(workspace))
            self.assertEqual(call["profile"], str(self.profile))
            self.assertEqual(call["role"], "implement")
            self.assertEqual(call["state"], str(state))
        self.assertIn("REASON=codex-session-missing", self.aw(
            "runtime", "resume_role", "--instance", "implement-w-0001-1", "--message", "missing session"))
        self.assertIn("RESUMED=no", self.aw("runtime", "resume_role", "--instance", "missing", "--message", "x"))

    def test_headless_rework_is_separate_from_normal_calls(self):
        self.fake_codex()
        self.profile.with_name("profile.local.toml").write_text(
            '[runtime]\ntargets = ["claude-code", "codex"]\n[runtime.layers]\nrole = "codex"\n',
            encoding="utf-8")
        # 잘못된 어댑터를 골라도 실제 런타임은 실행하지 않는다.
        other = self.bin / "claude"
        other.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        other.chmod(0o755)
        self.assertIn("AVAILABLE=unknown", self.aw("runtime", "tool_available", "--tool", "browser"))
        command = ("runtime", "headless_run", "--workspace", str(self.project), "--out-dir", str(self.root),
                   "--key", "W-0001", "--layer", "L3a", "--prompt", "review")
        self.aw(*command)
        self.aw(*command, "--rework", "--resume", SESSION)
        layer = json.loads(self.aw("usage", "W-0001"))["layers"]["L3a"]
        self.assertEqual((layer["sessions"], layer["calls"], layer["rework"]["calls"]), (1, 2, 1))
        self.assertEqual((layer["output"], layer["rework"]["output"]), (16, 8))

    def test_child_session_does_not_inherit_parent_sessions(self):
        self.fake_codex()
        self.env.update(CLAUDE_CODE_SESSION_ID="parent-claude", CODEX_THREAD_ID=SESSION, AW_SESSION="parent")
        self.aw("runtime", "headless_run", "--workspace", str(self.project), "--out-dir", str(self.root),
                "--prompt", "x")
        call = json.loads((self.root / "calls.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(call["parent"], [])

    def test_headless_failure_does_not_reuse_the_previous_output(self):
        self.fake_codex()
        command = ("runtime", "headless_run", "--workspace", str(self.project), "--out-dir", str(self.root))
        self.assertIn("OUTPUT=", self.aw(*command, "--prompt", "first"))
        failed = self.aw(*command, "--prompt", "fail", code=1)
        self.assertIn("EXIT=8", failed)
        self.assertIn("ERROR=runtime", failed)
        self.assertNotIn("OUTPUT=", failed)
        self.assertIn("ERROR=usage", self.aw(*command, "--prompt", "first", "--resume=--last", code=2))

    def test_manual_launch_records_profile_and_uses_safe_quoting(self):
        receipt = self.root / "receipt.json"
        self.env["CODEX_THREAD_ID"] = SESSION
        plan = ("runtime", "launch_session", "--workspace", str(self.project),
                "--prompt", "sample", "--receipt", str(receipt))
        preview = self.aw(*plan, "--dry-run")
        self.assertIn("LAUNCHED=dry-run", preview)
        self.assertFalse(receipt.exists())
        out = self.aw(*plan, "--model", "sample-deep", "--effort", "medium")
        self.assertIn("SURFACE=manual", out)
        self.assertIn("--model=sample-deep", out)
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual(saved["from_session"], SESSION)
        self.assertEqual(saved["runtime"], "codex")
        self.assertIn("STATE=working", self.aw("runtime", "session_state"))

    def test_context_uses_latest_request_and_role_limit(self):
        self.env["CODEX_THREAD_ID"] = SESSION
        self.env["AW_CODEX_ROLE"] = "implement"
        sessions = self.codex_home / "sessions"
        sessions.mkdir(parents=True)
        transcript = sessions / f"rollout-2026-12-12T00-00-00-{SESSION}.jsonl"
        events = [{"type": "turn_context", "payload": {"model": "sample-deep"}}]
        for tokens in (150, 280):
            events.append({"type": "event_msg", "payload": {"type": "token_count", "info": {
                "model_context_window": 1000, "last_token_usage": {"input_tokens": tokens,
                                                                    "cached_input_tokens": 120},
                "total_token_usage": {"input_tokens": 2000}}}})
        transcript.write_text("".join(json.dumps(e) + "\n" for e in events) + "{\n", encoding="utf-8")
        out = self.aw("context-usage", "--threshold-pct", "40", "--subagent-tokens", "250")
        self.assertIn("CONTEXT_TOKENS=280", out)
        self.assertIn("CONTEXT_PCT=28", out)
        self.assertIn("HANDOFF_AT=250", out)
        self.assertIn("HANDOFF=yes", out)

    def test_hook_enforces_shell_and_all_patch_paths(self):
        item = self.state / "items" / "W-0001.json"
        item.parent.mkdir(parents=True)
        item.write_text(json.dumps({"status": "active", "workspace": str(self.project)}), encoding="utf-8")
        self.env.update(AW_STATE=str(item), AW_CODEX_ROLE="implement")
        commit = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(self.project),
                  "tool_input": {"command": "git commit --dry-run"}}
        command = ("hook", "guard", "--runtime", "codex")
        self.assertIn("vcs.commit", self.aw(*command, stdin=json.dumps(commit)))
        patch = {**commit, "tool_name": "apply_patch"}
        patch["tool_input"] = {"command": "*** Begin Patch\n*** Add File: allowed.txt\n+sample\n*** End Patch\n"}
        # 테스트 프로젝트와 work_dir 을 분리해 메인 체크아웃 판정과 독립적으로 경로 정책을 확인한다.
        self.env["AW_CODEX_ROLE"] = "review"
        item.write_text(json.dumps({"status": "active", "work_dir": str(self.root)}), encoding="utf-8")
        self.assertEqual(self.aw(*command, stdin=json.dumps(patch)), "")
        patch["tool_input"]["command"] = (
            "*** Begin Patch\n*** Update File: allowed.txt\n*** Move to: /aw-scope/outside.txt\n*** End Patch\n")
        denied = self.aw(*command, stdin=json.dumps(patch))
        self.assertEqual(json.loads(denied)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.profile.write_text("invalid = [\n", encoding="utf-8")
        self.assertIn("profile", self.aw(*command, stdin=json.dumps(commit)))
