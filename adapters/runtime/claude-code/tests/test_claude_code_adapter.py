"""claude-code 런타임 어댑터: agents gen · context-usage · hook guard · 명령 줄 생성.

실제 런타임을 띄우지 않는다. 파일은 모두 임시 폴더에 쓰고, profile 은 AW_PROFILE 로 가리킨다.
가드 판정기(awf.guard)는 가짜 모듈로 대신한다.
도구 전용 이름이 들어가므로 이 파일은 어댑터 폴더에 두고, tests/test_runtime_claude_code.py 가 불러 돌린다.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_SCRIPTS = str(Path(__file__).resolve().parents[4] / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import awf  # noqa: E402
import awf.profile  # noqa: E402,F401
from awf import adapters  # noqa: E402
from awf.cli import agents as cli_agents  # noqa: E402
from awf.cli import context_usage as cli_context_usage  # noqa: E402
from awf.cli import hook as cli_hook  # noqa: E402

RT = adapters.load_runtime("claude-code")

ROLE_IMPLEMENT = """---
name: implement
description: 계획대로 고치고 범위별 검사를 돌린다
stage: implement
tier: deep
skill: stage-implement
capabilities: [read, edit, shell]
---
구현 역할 견본 본문.
"""

ROLE_SHIP = """---
name: ship
description: "리뷰를 받고 커밋 · 전달물을 만든다: 견본"
stage: ship
tier: standard
skill: stage-ship
capabilities:
  - read
  - shell
  - tracker
guard_role: ship
---
전달 역할 견본 본문.
"""

ROLE_VERIFY_BROWSER = """---
name: verify
description: 수용 기준을 확인한다
stage: verify
tier: standard
skill: stage-verify
capabilities: [read, shell, browser]
---
검증 역할 견본 본문.
"""


def run_cli(argv: list[str], stdin: str = "") -> tuple[int, str, str]:
    """이 어댑터의 CLI 묶음만 등록한 파서로 돌린다(다른 묶음의 작업 중 상태와 떼어 놓는다)."""
    ap = argparse.ArgumentParser(prog="aw")
    ap.add_argument("--profile")
    sub = ap.add_subparsers(dest="group", required=True)
    for module in (cli_agents, cli_context_usage, cli_hook):
        module.register(sub)
    args = ap.parse_args(argv)
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "stdin", io.StringIO(stdin)), contextlib.redirect_stdout(out), \
            contextlib.redirect_stderr(err):
        code = int(args.func(args) or 0)
    return code, out.getvalue(), err.getvalue()


def kv(text: str) -> dict:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and line.split("=", 1)[0].isupper())


def frontmatter_lines(text: str) -> list[str]:
    lines = text.splitlines()
    assert lines[0] == "---", "첫 줄이 --- 가 아니다"
    end = lines.index("---", 1)
    return lines[1:end]


def top_keys(text: str) -> dict:
    out = {}
    for line in frontmatter_lines(text):
        if line.startswith((" ", "#")) or ":" not in line:
            continue
        key, value = line.split(":", 1)
        out[key] = value.strip()
    return out


class Workspace:
    """임시 폴더 안의 대상 프로젝트 · profile · 역할 폴더."""

    def __init__(self, root: Path, verify_kind: str = "cli", with_model: bool = True):
        self.root = root
        self.project = root / "proj"
        self.roles = root / "roles"
        self.state = root / "state"
        (self.project / ".agent-workflow").mkdir(parents=True)
        self.roles.mkdir()
        models = '[models]\ndeep = { claude-code = "opus" }\n' if with_model else ""
        self.profile = self.project / ".agent-workflow" / "profile.toml"
        self.profile.write_text(
            "version = 1\n[project]\nname = \"sample\"\n"
            f"[paths]\nstate_dir = \"{self.state}\"\nwork_dir = \"{root}/work/{{slug}}\"\n"
            f"knowledge_dir = \"{root}/notes\"\nworktree_root = \"{root}/wt\"\n"
            f"[verify]\nkind = \"{verify_kind}\"\n{models}",
            encoding="utf-8",
        )

    def role(self, name: str, text: str) -> None:
        (self.roles / f"{name}.md").write_text(text, encoding="utf-8")

    def prof(self) -> dict:
        return awf.profile.load(self.profile)


class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        env = {k: v for k, v in os.environ.items() if k not in ("AW_PROFILE", "CLAUDE_CODE_SESSION_ID")}
        env["CLAUDE_CONFIG_DIR"] = str(self.tmp / "cc-config")
        self._env = mock.patch.dict(os.environ, env, clear=True)
        self._env.start()
        self._cwd = os.getcwd()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self._cwd)
        self._env.stop()
        self._tmp.cleanup()


class AgentsGenTest(TempCase):
    def setUp(self):
        super().setUp()
        self.ws = Workspace(self.tmp)
        self.ws.role("implement", ROLE_IMPLEMENT)
        self.ws.role("ship", ROLE_SHIP)
        (self.ws.roles / "README.md").write_text("# 역할\n", encoding="utf-8")
        self.agents = self.ws.project / ".claude" / "agents"

    def gen(self, *extra):
        return run_cli(["agents", "gen", "--runtime", "claude-code", "--target", str(self.ws.project),
                        "--roles-dir", str(self.ws.roles), *extra])

    def test_cli_role_from_another_runtime_reuses_the_installed_agent(self):
        local = self.ws.profile.with_name("profile.local.toml")
        local.write_text('[runtime]\ntargets = ["codex", "claude-code"]\nlayers = { role = "claude-code" }\n'
                         '[efforts]\nimplement = { claude-code = "medium" }\n', encoding="utf-8")
        fake = self.tmp / "claude"
        fake.write_text(f"""#!{sys.executable}
import json, sys
from pathlib import Path
with Path("calls").open("a") as f:
    print(json.dumps(sys.argv[1:]), file=f)
print(json.dumps(dict(session_id="sample-id", result=sys.stdin.read())))
""", encoding="utf-8")
        fake.chmod(0o755)
        env = dict(os.environ, PATH=str(self.tmp) + os.pathsep + os.environ["PATH"], AW_PROFILE=str(self.ws.profile))

        def aw(*args, code=0):
            p = subprocess.run([sys.executable, str(awf.REPO_ROOT / "scripts/aw.py"), *args],
                               cwd=self.ws.project, env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(p.returncode, code, p.stdout + p.stderr)
            return kv(p.stdout)

        start = ("runtime", "spawn_role", "--role", "implement", "--instance", "implement-w-0001-1",
                 "--input", "작업 입력", "--tier", "deep")
        self.assertEqual(aw(*start, code=2)["ERROR"], "no-role")
        self.assertEqual(aw("agents", "gen", "--target", str(self.ws.project),
                            "--roles-dir", str(self.ws.roles))["GUARD"], "attached")
        self.assertTrue((self.agents / "aw-implement.md").is_file())
        first = aw(*start)
        self.assertEqual(Path(first["OUTPUT"]).read_text(), "작업 입력")
        local.write_text('[runtime]\ntargets = ["codex", "claude-code"]\n', encoding="utf-8")
        self.assertEqual(aw(*start)["EXISTING"], "yes")
        transcript = RT.projects_dir() / "sample" / "sample-id.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text(assistant((100, 200, 300)), encoding="utf-8")
        usage = aw("context-usage", "--target", "instance:" + first["INSTANCE"], "--subagent-tokens", "500")
        self.assertEqual((usage["CONTEXT_TOKENS"], usage["HANDOFF"]), ("600", "yes"))
        result = aw("runtime", "resume_role", "--instance", first["INSTANCE"], "--message", "작업 답변")
        self.assertEqual(result["RESUMED"], "yes")
        self.assertEqual(Path(result["OUTPUT"]).read_text(), "작업 답변")
        calls = [json.loads(line) for line in (self.ws.project / "calls").read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertEqual([call[call.index(k) + 1] for k in ("--agent", "--model", "--effort")],
                             ["aw-implement", "opus", "medium"])
            self.assertNotIn("작업 답변", call)
        self.assertEqual(calls[1][calls[1].index("--resume") + 1], "sample-id")

    def test_cli_role_uses_the_main_definition_only_for_a_linked_workspace(self):
        self.assertEqual(self.gen()[0], 0)
        git = ["git", "-C", str(self.ws.project)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "--allow-empty", "-qm", "fixture"], check=True)
        workspace = self.tmp / "linked"
        subprocess.run([*git, "worktree", "add", "-q", "-b", "fixture", str(workspace)], check=True)
        prof = self.ws.prof()
        self.assertEqual(RT._agent_root(prof, workspace, "implement"), self.ws.project)
        self.assertIsNone(RT._agent_root(prof, self.ws.project, "implement"))
        with self.assertRaises(RT.BackendError):
            RT._agent_root(prof, self.tmp, "implement")
        with self.assertRaises(ValueError):
            RT._agent_root(prof, workspace, "../other")

    def test_generates_frontmatter(self):
        code, out, err = self.gen()
        self.assertEqual(code, 0, err)
        result = kv(out)
        self.assertEqual(result["ROLE_FILES"], "2/2")
        self.assertEqual(result["GUARD"], "attached")
        self.assertEqual(result["RESTART"], "yes")

        impl = (self.agents / "aw-implement.md").read_text(encoding="utf-8")
        lines = frontmatter_lines(impl)
        self.assertTrue(lines[0].startswith(RT.GENERATED_MARK))
        self.assertIn("직접 고치지 말 것", lines[0])
        self.assertIn("roles/implement.md", lines[0])
        keys = top_keys(impl)
        self.assertEqual(keys["name"], "aw-implement")
        self.assertEqual(json.loads(keys["description"]), "계획대로 고치고 범위별 검사를 돌린다")
        tools = [t.strip() for t in keys["tools"].split(",")]
        for t in ("Read", "Grep", "Glob", "Edit", "Write", "NotebookEdit", "Bash", "Skill"):
            self.assertIn(t, tools)
        self.assertNotIn("AskUserQuestion", tools)
        self.assertNotIn("Agent", tools, "spawn 능력이 없으면 하위 역할을 띄우지 못한다")
        self.assertEqual(json.loads(keys["model"]), "opus")
        self.assertIn('  - "stage-implement"', lines)
        self.assertIn("  PreToolUse:", lines)
        self.assertIn(f"    - matcher: {json.dumps(RT.GUARD_MATCHER)}", lines)
        command = next(json.loads(l.split("command:", 1)[1]) for l in lines if "command:" in l)
        self.assertIn("hook guard --runtime claude-code --role implement", command)
        self.assertTrue(command.startswith(shlex.quote(sys.executable) + " "),
                        "훅은 PATH 의 python3 가 아니라 agents gen 을 돌린 실행 파일로 aw 를 부른다")
        self.assertIn(f"--profile {self.ws.profile}", command)
        self.assertTrue(impl.rstrip().endswith("구현 역할 견본 본문."))

        ship = (self.agents / "aw-ship.md").read_text(encoding="utf-8")
        keys = top_keys(ship)
        tools = [t.strip() for t in keys["tools"].split(",")]
        self.assertNotIn("Edit", tools)
        self.assertNotIn("Write", tools)
        self.assertIn("Bash", tools)
        self.assertNotIn("model", keys, "standard 등급 모델이 profile 에 없으면 지정하지 않는다")
        self.assertEqual(json.loads(keys["description"]), "리뷰를 받고 커밋 · 전달물을 만든다: 견본")
        self.assertIn("--role ship", ship)
        self.assertIn("  PostToolUse:", lines := frontmatter_lines(impl))
        commands = [json.loads(l.split("command:", 1)[1]) for l in lines if "command:" in l]
        self.assertTrue(any("hook context --runtime claude-code --role implement" in c for c in commands),
                        "역할 정의에 인계 훅이 붙는다")
        self.assertEqual(result["CONTEXT_HOOK"], "attached")
        self.assertNotIn("effort", keys, "efforts 가 profile 에 없으면 지정하지 않는다")

    def test_effort_per_role(self):
        with self.ws.profile.open("a", encoding="utf-8") as f:
            f.write('[efforts]\nship = { claude-code = "medium" }\nimplement = { claude-code = "huge" }\n')
        code, out, err = self.gen()
        self.assertEqual(code, 0, err)
        ship = top_keys((self.agents / "aw-ship.md").read_text(encoding="utf-8"))
        self.assertEqual(json.loads(ship["effort"]), "medium")
        impl = top_keys((self.agents / "aw-implement.md").read_text(encoding="utf-8"))
        self.assertNotIn("effort", impl, "모르는 노력 수준은 쓰지 않는다")
        self.assertIn("implement:effort-form:huge", out)

    def test_regenerate_overwrites_generated_and_keeps_handwritten(self):
        self.gen()
        impl = self.agents / "aw-implement.md"
        first = impl.read_text(encoding="utf-8")
        impl.write_text(first.replace("구현 역할 견본 본문.", "손댄 본문"), encoding="utf-8")
        hand = self.agents / "aw-ship.md"
        hand.write_text("---\nname: aw-ship\ndescription: 손으로 쓴 정의\n---\n본문\n", encoding="utf-8")

        code, out, err = self.gen()
        self.assertEqual(code, 0, err)
        result = kv(out)
        self.assertEqual(result["RESTART"], "no")
        self.assertEqual(result["ROLE_FILES"], "1/2")
        self.assertEqual(result["SKIPPED"], "aw-ship.md")
        self.assertEqual(impl.read_text(encoding="utf-8"), first)
        self.assertIn("손으로 쓴 정의", hand.read_text(encoding="utf-8"))

    def test_bad_role_is_partial_failure(self):
        self.ws.role("broken", "---\nname: broken\n---\n본문\n")
        code, out, _ = self.gen()
        self.assertEqual(code, 5)
        self.assertEqual(kv(out)["ROLE_FILES"], "2/3")
        self.assertIn("bad-role:broken.md", kv(out)["WARN"])

    def test_skill_link_warning(self):
        code, out, _ = self.gen()
        self.assertIn("implement:skill-not-linked:stage-implement", kv(out)["WARN"])
        skill = self.ws.project / ".claude" / "skills" / "stage-implement"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: stage-implement\ndescription: x\n---\n", encoding="utf-8")
        code, out, _ = self.gen()
        self.assertNotIn("implement:skill-not-linked", kv(out)["WARN"])

    def test_missing_target_is_usage_error(self):
        code, _, err = run_cli(["agents", "gen", "--runtime", "claude-code", "--roles-dir", str(self.ws.roles)])
        self.assertEqual(code, 2)
        self.assertIn("--target", err)


class BrowserCapabilityTest(TempCase):
    def test_browser_uses_disallowed_tools(self):
        ws = Workspace(self.tmp, verify_kind="browser")
        ws.role("verify", ROLE_VERIFY_BROWSER)
        RT.gen_agents(ws.roles, ws.project, ws.prof())
        keys = top_keys((ws.project / ".claude" / "agents" / "aw-verify.md").read_text(encoding="utf-8"))
        self.assertNotIn("tools", keys, "browser 도구 이름은 프로젝트가 정하므로 허용 목록을 두지 않는다")
        denied = [t.strip() for t in keys["disallowedTools"].split(",")]
        self.assertIn("Edit", denied)
        self.assertIn("Agent", denied)
        self.assertNotIn("Bash", denied)

    def test_spawn_capability_maps_to_subagent_tool(self):
        tools, denied, warns = RT.tools_for(["read", "shell", "tracker", "spawn"], None)
        self.assertIn("Agent", tools)
        self.assertEqual((denied, warns), ([], []))
        roles, bad = RT.read_roles(Path(RT.REPO_ROOT) / "roles")
        self.assertEqual(bad, [])
        caps = {r["name"]: r["capabilities"] for r in roles}
        self.assertIn("spawn", caps["ship"])
        self.assertIn("spawn", caps["analyze"])
        self.assertNotIn("spawn", caps["implement"])

    def test_browser_dropped_when_verify_is_not_browser(self):
        ws = Workspace(self.tmp, verify_kind="cli")
        ws.role("verify", ROLE_VERIFY_BROWSER)
        RT.gen_agents(ws.roles, ws.project, ws.prof())
        keys = top_keys((ws.project / ".claude" / "agents" / "aw-verify.md").read_text(encoding="utf-8"))
        self.assertIn("tools", keys)
        self.assertNotIn("disallowedTools", keys)


def assistant(tokens: tuple[int, int, int], model="claude-sample-1", sidechain=False) -> str:
    usage = dict(zip(RT.USAGE_KEYS, tokens), output_tokens=5)
    return json.dumps({"type": "assistant", "isSidechain": sidechain,
                       "message": {"role": "assistant", "model": model, "usage": usage}})


class ContextUsageTest(TempCase):
    def setUp(self):
        super().setUp()
        self.ws = Workspace(self.tmp)
        os.environ["AW_PROFILE"] = str(self.ws.profile)
        self.cache = self.ws.state / "runtime" / "claude-code"

    def transcript(self, lines: list[str], path: Path | None = None) -> Path:
        path = path or self.tmp / "t.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def sample(self, tokens=(10, 100000, 20000)) -> Path:
        return self.transcript([
            json.dumps({"type": "user", "message": {"role": "user", "content": "x"}}),
            assistant((1, 1, 1)),
            "{깨진 줄",
            assistant(tokens),
            assistant((900000, 0, 0), sidechain=True),
            assistant((0, 0, 0), model="<synthetic>"),
        ])

    def usage(self, *extra) -> tuple[int, dict]:
        code, out, _ = run_cli(["context-usage", "--runtime", "claude-code", *extra])
        return code, kv(out)

    def test_self_uses_the_running_session_instead_of_the_first_target(self):
        self.ws.profile.with_name("profile.local.toml").write_text(
            '[runtime]\ntargets = ["codex", "claude-code"]\nlayers = { supervisor = "claude-code" }\n')
        self.transcript([assistant((100, 200, 300))], RT.projects_dir() / "sample" / "supervisor.jsonl")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "supervisor", "CODEX_THREAD_ID": ""}):
            code, out, _ = run_cli(["context-usage", "--target", "self"])
            self.assertEqual((code, kv(out)["CONTEXT_TOKENS"]), (0, "600"))
            _, forced, _ = run_cli(["context-usage", "--runtime", "codex", "--target", "self"])
            self.assertEqual(kv(forced)["CONTEXT_PCT"], "unknown")

    def test_percentage_with_known_window(self):
        code, r = self.usage("--transcript", str(self.sample()), "--window", "200000")
        self.assertEqual(code, 0)
        self.assertEqual(r["CONTEXT_TOKENS"], "120010")
        self.assertEqual(r["CONTEXT_PCT"], "60")
        self.assertEqual(r["WINDOW_SOURCE"], "known")
        self.assertEqual(r["HANDOFF_AT"], "80000")
        self.assertEqual(r["HANDOFF"], "yes")
        self.assertEqual(r["MODEL"], "claude-sample-1")

    def test_assumed_window_below_threshold(self):
        code, r = self.usage("--transcript", str(self.sample()))
        self.assertEqual((code, r["WINDOW_SOURCE"], r["CONTEXT_WINDOW"]), (0, "assumed", "1000000"))
        self.assertEqual(r["CONTEXT_PCT"], "12")
        self.assertEqual(r["HANDOFF_AT"], "400000")
        self.assertEqual(r["HANDOFF"], "no")
        _, r = self.usage("--transcript", str(self.sample()), "--unknown-window-tokens", "100000")
        self.assertEqual((r["HANDOFF_AT"], r["HANDOFF"]), ("100000", "yes"))

    def test_threshold_from_argument(self):
        _, r = self.usage("--transcript", str(self.sample()), "--window", "200000", "--threshold-pct", "70")
        self.assertEqual((r["HANDOFF_AT"], r["HANDOFF"]), ("140000", "no"))

    def test_window_from_statusline_cache(self):
        line = json.dumps({"model": {"id": "claude-sample-1", "display_name": "Sample"},
                           "context_window": {"context_window_size": 200000, "total_input_tokens": 50000},
                           "rate_limits": {"five_hour": {"used_percentage": 23.5, "resets_at": 1}}})
        code, out, _ = run_cli(["hook", "statusline", "--runtime", "claude-code"], stdin=line)
        self.assertEqual((code, out.strip()), (0, "Sample 25%"))
        self.assertEqual(json.loads((self.cache / "windows.json").read_text())["claude-sample-1"]["window"], 200000)
        _, r = self.usage("--transcript", str(self.sample()))
        self.assertEqual((r["WINDOW_SOURCE"], r["CONTEXT_WINDOW"], r["HANDOFF"]), ("known", "200000", "yes"))
        quota = RT.usage_limits(self.ws.prof())
        self.assertEqual((quota["QUOTA_USED_PCT"], quota["QUOTA_WINDOW"]), (23, "five_hour"))

    def test_observed_after_large_usage(self):
        big = self.sample(tokens=(0, 195000, 0))
        _, r = self.usage("--transcript", str(big))
        self.assertEqual(r["WINDOW_SOURCE"], "assumed")
        self.assertIn("claude-sample-1", json.loads((self.cache / "windows-seen.json").read_text()))
        _, r = self.usage("--transcript", str(self.sample()))
        self.assertEqual((r["WINDOW_SOURCE"], r["CONTEXT_WINDOW"]), ("observed", "1000000"))

    def test_broken_and_missing_transcript(self):
        broken = self.transcript(["{깨짐", "not json", json.dumps({"type": "assistant", "message": "x"})])
        code, r = self.usage("--transcript", str(broken))
        self.assertEqual(code, 0)
        self.assertEqual((r["CONTEXT_PCT"], r["HANDOFF"], r["REASON"]), ("unknown", "unknown", "no-usage"))
        code, r = self.usage("--transcript", str(self.tmp / "none.jsonl"))
        self.assertEqual((code, r["CONTEXT_PCT"], r["REASON"]), (0, "unknown", "transcript-not-found"))

    def test_self_session_and_instance(self):
        code, r = self.usage()
        self.assertEqual((code, r["REASON"]), (0, "no-session-id"))
        projects = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "-proj"
        sid = "11111111-2222-3333-4444-555555555555"
        self.transcript([assistant((0, 300000, 0))], projects / f"{sid}.jsonl")
        sub = projects / sid / "subagents"
        self.transcript([assistant((0, 150000, 0), sidechain=True)], sub / "agent-a1.jsonl")
        (sub / "agent-a1.meta.json").write_text(json.dumps({"agentType": "aw-implement",
                                                            "name": "implement-w-0001-1"}))
        os.environ["CLAUDE_CODE_SESSION_ID"] = sid
        _, r = self.usage()
        self.assertEqual((r["CONTEXT_TOKENS"], r["HANDOFF_AT"], r["HANDOFF"]), ("300000", "400000", "no"))
        _, r = self.usage("--target", f"session:{sid}")
        self.assertEqual(r["CONTEXT_TOKENS"], "300000")
        _, r = self.usage("--target", "instance:implement-w-0001-1", "--subagent-tokens", "120000")
        self.assertEqual((r["CONTEXT_TOKENS"], r["HANDOFF_AT"], r["HANDOFF"]), ("150000", "120000", "yes"))
        _, r = self.usage("--target", "instance:none")
        self.assertEqual(r["REASON"], "transcript-not-found")

    def test_bad_target_is_usage_error(self):
        code, _ = self.usage("--target", "elsewhere")
        self.assertEqual(code, 2)


class FakeGuard:
    """awf.guard 의 공개 함수 꼴만 흉내 낸다."""

    def __init__(self, allowed_root: Path):
        self.allowed_root = str(allowed_root)
        self.calls = []

    def check_bash(self, role, command, prof=None):
        self.calls.append(("bash", role, command))
        self.last_prof = prof
        if "git commit" in command:
            return False, f"{role} 은 vcs.commit 을 할 수 없다"
        return True, ""

    def check(self, role, action, path=None, prof=None):
        self.calls.append(("check", role, action, path))
        if path and path.startswith(self.allowed_root):
            return True, ""
        return False, f"{path} 은 쓰기 루트 밖이다"


class HookGuardTest(TempCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeGuard(self.tmp / "ws")
        self._patches = [mock.patch.dict(sys.modules, {"awf.guard": self.fake}),
                         mock.patch.object(awf, "guard", self.fake, create=True)]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        super().tearDown()

    def hook(self, payload, *args) -> tuple[int, str, str]:
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        return run_cli(["hook", "guard", "--runtime", "claude-code", *args], stdin=raw)

    def payload(self, tool, tool_input, **extra):
        return {"session_id": "s1", "transcript_path": "/x.jsonl", "cwd": str(self.tmp),
                "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input, **extra}

    def assert_denied(self, out: str, needle: str = "") -> None:
        data = json.loads(out)
        spec = data["hookSpecificOutput"]
        self.assertEqual(spec["hookEventName"], "PreToolUse")
        self.assertEqual(spec["permissionDecision"], "deny")
        self.assertTrue(spec["permissionDecisionReason"].startswith("[aw-guard] "))
        self.assertIn(needle, spec["permissionDecisionReason"])

    def test_bash_allow_and_deny(self):
        code, out, _ = self.hook(self.payload("Bash", {"command": "ls"}), "--role", "implement")
        self.assertEqual((code, out), (0, ""))
        code, out, _ = self.hook(self.payload("Bash", {"command": "git commit -m x"}), "--role", "implement")
        self.assertEqual(code, 0)
        self.assert_denied(out, "vcs.commit")
        self.assertEqual(self.fake.calls[-1], ("bash", "implement", "git commit -m x"))
        self.assertEqual(self.fake.last_prof["_cwd"], str(self.tmp), "훅 입력 cwd 를 가드에 넘긴다")

    def test_write_tools_use_path(self):
        inside = str(self.tmp / "ws" / "a.py")
        code, out, _ = self.hook(self.payload("Write", {"file_path": inside, "content": "x"}), "--role", "implement")
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(self.fake.calls[-1], ("check", "implement", "fs.write", inside))
        nb = str(self.tmp / "else" / "n.ipynb")
        code, out, _ = self.hook(self.payload("NotebookEdit", {"notebook_path": nb, "new_source": ""}),
                                 "--role", "implement")
        self.assert_denied(out, "쓰기 루트 밖")
        code, out, _ = self.hook(self.payload("Edit", {"old_string": "a", "new_string": "b"}), "--role", "implement")
        self.assert_denied(out, "경로가 없다")

    def test_role_from_agent_type(self):
        self.hook(self.payload("Bash", {"command": "ls"}, agent_id="a1", agent_type="aw-ship"))
        self.assertEqual(self.fake.calls[-1][1], "ship")

    def test_no_role_and_unguarded_tool_pass(self):
        code, out, _ = self.hook(self.payload("Bash", {"command": "git commit -m x"}))
        self.assertEqual((code, out), (0, ""))
        code, out, _ = self.hook(self.payload("Read", {"file_path": "/etc/hosts"}), "--role", "implement")
        self.assertEqual((code, out), (0, ""))
        code, out, _ = self.hook(self.payload("Bash", {"command": "x"}, agent_type="Explore"))
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(self.fake.calls, [])

    def test_bad_input_and_bad_profile_deny(self):
        code, out, _ = self.hook("{깨진 입력", "--role", "implement")
        self.assertEqual(code, 0)
        self.assert_denied(out, "JSON")
        bad = self.tmp / "bad.toml"
        bad.write_text("version = 1\n[limits]\nno_such_key = 1\n", encoding="utf-8")
        os.environ["AW_PROFILE"] = str(bad)
        code, out, _ = self.hook(self.payload("Bash", {"command": "ls"}), "--role", "implement")
        self.assert_denied(out, "profile")

    def test_missing_guard_module_denies(self):
        saved = awf.__dict__.pop("guard", None)
        try:
            with mock.patch.dict(sys.modules, {"awf.guard": None}):
                out, code = RT.hook_guard(json.dumps(self.payload("Bash", {"command": "ls"})), role="implement")
        finally:
            if saved is not None:
                awf.guard = saved
        self.assertEqual(code, 0)
        self.assert_denied(out, "awf.guard")


class HookContextTest(TempCase):
    SID = "11111111-2222-3333-4444-555555555555"

    def setUp(self):
        super().setUp()
        self.ws = Workspace(self.tmp)
        os.environ["AW_PROFILE"] = str(self.ws.profile)
        self.projects = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "-proj"
        self.main = self.projects / f"{self.SID}.jsonl"
        self.states = self.ws.state / "runtime" / "claude-code" / "hook-context"
        self.n = 0
        # profile 이 없으면 상태 파일을 시스템 임시 폴더에 쓴다. 시험에서는 이 임시 폴더로 돌린다.
        patcher = mock.patch.object(tempfile, "tempdir", str(self.tmp / "systmp"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, path: Path, tokens: int, sidechain=False, pad: int = 0) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps({"type": "user", "message": {"content": "x" * 200}})] * pad
        lines.append(assistant((0, tokens, 0), sidechain=sidechain))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def event(self, **extra) -> str:
        self.n += 1
        data = {"hook_event_name": "PostToolUse", "session_id": self.SID, "transcript_path": str(self.main),
                "cwd": str(self.tmp), "tool_name": "Read", "tool_input": {}, "tool_use_id": f"toolu_{self.n}"}
        data.update(extra)
        return json.dumps(data)

    def hook(self, *args, **extra) -> tuple[int, str]:
        code, out, _ = run_cli(["hook", "context", "--runtime", "claude-code", *args], stdin=self.event(**extra))
        return code, out.strip()

    def notice(self, out: str) -> str:
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["hookEventName"], "PostToolUse")
        return data["additionalContext"]

    def test_outside_session_untouched(self):
        self.write(self.main, 900000)
        for _ in range(12):
            code, out = self.hook()
            self.assertEqual((code, out), (0, ""))
        code, out = self.hook(tool_name="Skill", tool_input={"skill": "other"})
        self.assertEqual((code, out), (0, ""))
        self.assertFalse(self.states.exists(), "역할 밖 세션에는 상태 파일도 잠금 파일도 만들지 않는다")
        # 역할이 아닌 서브에이전트도 건드리지 않는다.
        code, out = self.hook(agent_id="a1", agent_type="general-purpose")
        self.assertEqual((code, out), (0, ""))
        self.assertFalse(self.states.exists())

    def test_runner_latch_by_skill_then_interval(self):
        self.write(self.main, 300000)
        code, out = self.hook()
        self.assertEqual(out, "")
        code, out = self.hook(tool_name="Skill", tool_input={"skill": "run-item"})
        self.assertEqual((code, out), (0, ""), "스킬을 부른 때 한 번 재고 기준 아래면 조용하다")
        self.write(self.main, 450000)
        outs = [self.hook()[1] for _ in range(5)]
        self.assertEqual(outs[:4], [""] * 4, "handoff_check_every(5) 호출 전에는 재지 않는다")
        text = self.notice(outs[4])
        self.assertIn(RT.CONTEXT_REASON_PREFIX, text)
        self.assertIn("run-item", text)
        self.assertIn("답을 기다리는 질문이 있으면", text)
        outs = [self.hook()[1] for _ in range(10)]
        self.assertEqual(outs[:9], [""] * 9, "넘은 뒤에는 handoff_remind_every(10) 호출마다 다시 알린다")
        self.assertIn("run-item", self.notice(outs[9]))
        st = json.loads((self.states / f"{self.SID}-main.json").read_text())
        self.assertEqual((st["scope"], st["notices"]), ("runner", 2))
        outs = [self.hook()[1] for _ in range(20)]
        self.assertEqual(outs[:19], [""] * 19, "알릴 때마다 재알림 간격이 두 배로 는다")
        self.assertIn("40번 뒤", self.notice(outs[19]))
        self.write(self.main, 100000)  # 인계 뒤처럼 줄면 알림 수를 되돌린다
        outs = [self.hook()[1] for _ in range(40)]
        self.assertEqual(outs, [""] * 40)
        self.assertEqual(json.loads((self.states / f"{self.SID}-main.json").read_text())["notices"], 0)

    def test_supervise_latch_by_slash_prompt_and_scope_flag(self):
        self.write(self.main, 450000)
        code, out, _ = run_cli(["hook", "context", "--runtime", "claude-code"], stdin=json.dumps(
            {"hook_event_name": "UserPromptSubmit", "session_id": self.SID, "transcript_path": str(self.main),
             "prompt": "/supervise resume"}))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["hookEventName"], "UserPromptSubmit")
        self.assertIn("감독 인계", data["additionalContext"])
        other = "99999999-2222-3333-4444-555555555555"
        self.write(self.projects / f"{other}.jsonl", 450000)
        code, out = self.hook("--scope", "supervise", session_id=other,
                              transcript_path=str(self.projects / f"{other}.jsonl"))
        self.assertIn("새 러너를 더 띄우지 않는다", self.notice(out))

    def test_role_subagent_uses_own_transcript_and_token_limit(self):
        self.write(self.main, 900000)  # 부모 기록은 크지만 역할은 자기 기록으로 잰다
        sub = self.projects / self.SID / "subagents" / "agent-ab12.jsonl"
        self.write(sub, 150000, sidechain=True)
        code, out = self.hook("--role", "implement", agent_id="ab12", agent_type="aw-implement")
        self.assertEqual(out, "")
        self.write(sub, 210000, sidechain=True)  # 400000 보다 작지만 subagent_handoff_tokens(200000) 를 넘었다
        for _ in range(4):
            self.assertEqual(self.hook("--role", "implement", agent_id="ab12", agent_type="aw-implement")[1], "")
        text = self.notice(self.hook("--role", "implement", agent_id="ab12", agent_type="aw-implement")[1])
        self.assertIn("stage-implement", text)
        self.assertIn("needs_decision", text)
        self.assertIn("CONTEXT_HANDOFF 가 없으면 인계하지 않고", text)
        review = self.projects / self.SID / "subagents" / "agent-cd34.jsonl"
        self.write(review, 250000, sidechain=True)
        text = self.notice(self.hook(agent_id="cd34", agent_type="aw-review")[1])
        self.assertIn("지적을", text, "역할 이름은 훅 입력의 agent_type 에서도 찾는다")

    def test_duplicate_hook_for_same_call_counts_once(self):
        sub = self.projects / self.SID / "subagents" / "agent-ab12.jsonl"
        self.write(sub, 250000, sidechain=True)
        payload = self.event(agent_id="ab12", agent_type="aw-implement")
        outs = [run_cli(["hook", "context", "--runtime", "claude-code", *a], stdin=payload)[1].strip()
                for a in (["--role", "implement"], [])]
        self.assertTrue(outs[0])
        self.assertEqual(outs[1], "", "정의 훅과 설정 훅이 같은 호출에 걸려도 한 번만 알린다")
        st = json.loads((self.states / f"{self.SID}-ab12.json").read_text())
        self.assertEqual(st["calls"], 1)

    def test_fails_open(self):
        for raw in ("{깨짐", "[]", json.dumps({"hook_event_name": "PostToolUse", "session_id": "../x"})):
            code, out, _ = run_cli(["hook", "context", "--runtime", "claude-code", "--scope", "runner"], stdin=raw)
            self.assertEqual((code, out), (0, ""))
        # 기록이 없으면 재지 못하고 조용히 지나간다.
        code, out = self.hook("--scope", "runner", transcript_path=str(self.tmp / "none.jsonl"))
        self.assertEqual((code, out), (0, ""))
        # profile 이 깨져도 막지 않는다.
        self.ws.profile.write_text("version = 1\n[limits]\nhandoff_context_pct = 999\n", encoding="utf-8")
        self.write(self.main, 450000)
        code, out = self.hook("--scope", "runner")
        self.assertEqual(code, 0)
        self.assertTrue((self.tmp / "systmp" / "aw-hook-context" / f"{self.SID}-main.json").is_file(),
                        "profile 을 못 쓰면 기본값과 임시 폴더로 잰다")
        self.assertIn("run-item", self.notice(out))
        # TOML 문법이 깨져도 막지 않는다(기본값으로 잰다).
        self.ws.profile.write_text("version = 1\n[limits\n", encoding="utf-8")
        code, out = self.hook("--scope", "runner")
        self.assertEqual(code, 0)
        # 모르는 런타임
        code, out, _ = run_cli(["hook", "context", "--runtime", "nope"], stdin=self.event())
        self.assertEqual((code, out), (0, ""))

    def test_parallel_calls_interleaved_count_once(self):
        sub = self.projects / self.SID / "subagents" / "agent-ab12.jsonl"
        self.write(sub, 10000, sidechain=True)
        payloads = [self.event(agent_id="ab12", agent_type="aw-implement") for _ in range(2)]
        for payload in payloads + payloads:  # u1, u2, u1, u2
            run_cli(["hook", "context", "--runtime", "claude-code"], stdin=payload)
        st = json.loads((self.states / f"{self.SID}-ab12.json").read_text())
        self.assertEqual(st["calls"], 2)

    def test_unknown_aw_agent_and_role_name(self):
        sub = self.projects / self.SID / "subagents" / "agent-ef56.jsonl"
        self.write(sub, 250000, sidechain=True)
        code, out = self.hook(agent_id="ef56", agent_type="aw-foo")
        self.assertEqual((code, out), (0, ""), "aw- 로 시작해도 역할 정의가 없으면 대상이 아니다")
        self.assertFalse(self.states.exists())
        role = {"name": "review", "guard_role": "ship", "description": "d", "tier": "deep", "skill": "stage-ship",
                "capabilities": ["read"], "body": "", "source": Path("review.md")}
        text, _ = RT.render_agent(role, self.ws.prof())
        self.assertIn("hook guard --runtime claude-code --role ship", text)
        self.assertIn("hook context --runtime claude-code --role review", text,
                      "인계 훅은 가드 역할이 아니라 역할 이름으로 지시문을 고른다")

    def test_prune_old_states(self):
        old = self.states / "old-main.json"
        old.parent.mkdir(parents=True)
        old.write_text("{}")
        Path(str(old) + ".lock").write_text("")
        past = 1_000_000
        os.utime(old, (past, past))
        os.utime(str(old) + ".lock", (past, past))
        self.write(self.main, 10000)
        live = self.states / "live-main.json"
        live.write_text("{}")
        Path(str(live) + ".lock").write_text("")
        os.utime(str(live) + ".lock", (past, past))  # 잠금 파일은 mtime 이 바뀌지 않는다
        self.hook("--scope", "runner")
        self.assertFalse(old.exists())
        self.assertFalse(Path(str(old) + ".lock").exists())
        self.assertTrue(Path(str(live) + ".lock").exists(), "쓰고 있는 세션의 잠금 파일은 지우지 않는다")
        self.assertTrue((self.states / f"{self.SID}-main.json").is_file())

    def test_tail_read_matches_full_read(self):
        big = self.write(self.tmp / "big.jsonl", 123456, pad=8000)
        self.assertGreater(big.stat().st_size, 1 << 20)
        self.assertEqual(RT.last_usage(big, 1 << 20), RT.last_usage(big))
        side_only = self.tmp / "side.jsonl"
        side_only.write_text("\n".join([assistant((0, 5, 0))] + [assistant((0, 7, 0), sidechain=True)] * 20000)
                             + "\n", encoding="utf-8")
        self.assertEqual(RT.last_usage(side_only, 4096)[0], 5, "끝부분에 본 대화 줄이 없으면 처음부터 읽는다")
        sub = self.tmp / "s" / "subagents" / "agent-x.jsonl"
        sub.parent.mkdir(parents=True)
        sub.write_text(side_only.read_text(), encoding="utf-8")
        self.assertEqual(RT.last_usage(sub, 4096)[0], 7, "서브에이전트 기록은 끝부분의 곁가지 줄을 쓴다")


class RealGuardTest(TempCase):
    """실제 awf.guard 와 함수 꼴이 맞는지 본다(판정 세부는 가드 테스트의 몫)."""

    def test_real_guard(self):
        ws = Workspace(self.tmp)
        prof = ws.prof()
        base = {"hook_event_name": "PreToolUse", "cwd": str(self.tmp)}
        out, code = RT.hook_guard(json.dumps({**base, "tool_name": "Bash", "tool_input": {"command": "ls"}}),
                                  role="implement", prof=prof)
        self.assertEqual((out, code), ("", 0))
        out, code = RT.hook_guard(json.dumps({**base, "tool_name": "Bash",
                                              "tool_input": {"command": "git commit -m x"}}),
                                  role="implement", prof=prof)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
        out, code = RT.hook_guard(json.dumps({**base, "tool_name": "Write",
                                              "tool_input": {"file_path": str(self.tmp / "x.py"), "content": ""}}),
                                  role="implement", prof=prof)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")


class CommandLineTest(TempCase):
    def test_model_for(self):
        ws = Workspace(self.tmp)
        prof = ws.prof()
        self.assertEqual(RT.model_for(prof, "deep"), {"MODEL": "opus", "EFFORT": "", "MODEL_SOURCE": "profile"})
        self.assertEqual(RT.model_for(prof, "standard")["MODEL_SOURCE"], "default")
        self.assertEqual(RT.model_for(prof, "deep", override="claude-sample-1")["MODEL_SOURCE"], "argument")
        self.assertIn("WARN", RT.model_for(prof, "deep", override="bad model"))
        with self.assertRaises(ValueError):
            RT.model_for(prof, "huge")

    def test_session_id_and_state(self):
        env = {"CLAUDE_CODE_SESSION_ID": "s-1"}
        self.assertEqual(RT.session_id(env), "s-1")
        self.assertIsNone(RT.session_id({}))
        self.assertEqual(RT.session_state(env=env), {"SESSION": "s-1", "STATE": "working"})
        self.assertEqual(RT.session_state("bg-9", env=env)["STATE"], "unknown")
        self.assertEqual(RT.session_state(env={})["STATE"], "unknown")

    def test_headless_cmd(self):
        cmd = RT.build_headless_cmd(model="opus", effort="high", max_turns=3, resume="abc-123", name="impl",
                                    schema_text='{"type":"object"}')
        self.assertEqual(cmd[:4], ["claude", "-p", "--output-format", "json"])
        for pair in (["--model", "opus"], ["--effort", "high"], ["--max-turns", "3"], ["--resume", "abc-123"],
                     ["-n", "impl"], ["--json-schema", '{"type":"object"}']):
            i = cmd.index(pair[0])
            self.assertEqual(cmd[i:i + 2], pair)
        self.assertNotIn("--continue", cmd)
        self.assertNotIn("--bare", cmd)
        self.assertEqual(RT.build_resume_cmd("abc-123")[-2:], ["--resume", "abc-123"])
        with self.assertRaises(ValueError):
            RT.build_headless_cmd(resume="a b")

    def test_headless_run_with_fake_runner(self):
        prompt = self.tmp / "p.md"
        prompt.write_text("hello", encoding="utf-8")
        result = json.dumps({"session_id": "s-9", "result": "STAGE=implement",
                             "usage": {"input_tokens": 3, "cache_read_input_tokens": 4}})

        def runner(cmd, **kw):
            self.assertEqual(kw["stdin"].read(), b"hello")
            # 부모 세션 변수를 넘기면 새 세션의 context-usage --target self 가 부모를 잰다.
            self.assertFalse(set(RT.PARENT_SESSION_ENV) & set(kw["env"]))
            self.assertEqual(kw["env"]["PATH"], os.environ["PATH"])
            return mock.Mock(returncode=0, stdout=result.encode())

        parent = dict.fromkeys(RT.PARENT_SESSION_ENV, "parent-session")
        with mock.patch.dict(os.environ, parent):
            out = RT.headless_run(str(prompt), str(self.tmp), str(self.tmp / "rt"), name="impl", runner=runner)
        self.assertEqual((out["SESSION"], out["EXIT"], out["TOKENS"]), ("s-9", 0, 7))
        self.assertEqual(Path(out["OUTPUT"]).read_text(encoding="utf-8"), "STAGE=implement")

    def test_spawn_and_resume_args(self):
        agents = self.tmp / "agents"
        agents.mkdir()
        with self.assertRaises(RT.RoleNotInstalled):
            RT.spawn_role_args("implement", "implement-w-0001-1", "ROLE=implement", agents_dir=agents)
        (agents / "aw-implement.md").write_text("x")
        args = RT.spawn_role_args("implement", "implement-w-0001-1", "ROLE=implement", model="opus",
                                  agents_dir=agents)
        self.assertEqual((args["subagent_type"], args["name"], args["model"]),
                         ("aw-implement", "implement-w-0001-1", "opus"))
        self.assertNotIn("model", RT.spawn_role_args("implement", "i", "x", model="claude-sample-1"))
        self.assertEqual(RT.resume_role_args("i", "D-1=1"), {"to": "i", "message": "D-1=1"})

    def test_launch_session(self):
        prompt = self.tmp / "p.md"
        prompt.write_text("resume run-0001", encoding="utf-8")
        receipt = self.tmp / "receipt.json"
        cmd = RT.build_launch_cmd("go", name="sup", op_key="abcdef123", model="opus")
        self.assertEqual(cmd, ["claude", "--bg", "-n", "sup-abcdef", "--model", "opus", "go"])

        out = RT.launch_session(str(self.tmp), str(prompt), str(receipt), surface="manual", name="sup", op_key="k1")
        self.assertEqual((out["LAUNCHED"], out["SURFACE"]), ("no", "manual"))
        self.assertIn("claude -n sup-k1", out["MANUAL"])
        self.assertTrue(receipt.exists())

        out = RT.launch_session(str(self.tmp), str(prompt), str(receipt), name="sup", op_key="k2", dry_run=True)
        self.assertEqual(out["LAUNCHED"], "dry-run")
        self.assertIn("interactive-unsupported", out["WARN"])

        agents = [{"id": "11111111", "name": "sup-k3", "startedAt": 1},
                  {"id": "7e7cb0c5", "name": "sup-k3", "startedAt": 2},
                  {"id": "22222222", "name": "other", "startedAt": 3}]

        def runner(cmd, **kw):
            if cmd[1:3] == ["agents", "--json"]:
                return mock.Mock(returncode=0, stdout=json.dumps(agents))
            self.assertFalse(set(RT.PARENT_SESSION_ENV) & set(kw["env"]))
            # 실측: --bg 출력의 마지막 낱말이 ID 가 아니다
            return mock.Mock(returncode=0, stdout="Started background session\n")

        env = {"CLAUDE_CODE_SESSION_ID": "old-1"}
        with mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "parent-thread", "AW_SESSION": "parent"}):
            out = RT.launch_session(str(self.tmp), str(prompt), str(receipt), surface="background", name="sup",
                                    op_key="k3", env=env, runner=runner, sleep=lambda s: None)
        self.assertEqual((out["LAUNCHED"], out["NEW_SESSION"]), ("yes", "7e7cb0c5"))
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual((saved["from_session"], saved["new_session"], saved["op_key"]),
                         ("old-1", "7e7cb0c5", "k3"))
        self.assertNotIn("launching", saved)

        def must_not_run(cmd, **kw):
            raise AssertionError("다시 띄우면 안 된다")

        out = RT.launch_session(str(self.tmp), str(prompt), str(receipt), name="sup", op_key="k3", env=env,
                                runner=must_not_run)
        self.assertEqual((out["LAUNCHED"], out["NEW_SESSION"]), ("already", "7e7cb0c5"))


    def test_parse_launch_id_only_short_id(self):
        self.assertEqual(RT.parse_launch_id("started 7e7cb0c5\n"), "7e7cb0c5")
        self.assertEqual(RT.parse_launch_id("Started background session\n"), "")
        self.assertEqual(RT.parse_launch_id(""), "")

    def test_launch_not_found_then_recovered(self):
        prompt = self.tmp / "p.md"
        prompt.write_text("x", encoding="utf-8")
        receipt = self.tmp / "receipt.json"
        listed = []
        sleeps = []

        def runner(cmd, **kw):
            if cmd[1:3] == ["agents", "--json"]:
                return mock.Mock(returncode=0, stdout=json.dumps(listed))
            return mock.Mock(returncode=0, stdout="Started background session\n")

        out = RT.launch_session(str(self.tmp), str(prompt), str(receipt), surface="background", name="sup",
                                op_key="k9", runner=runner, sleep=sleeps.append)
        self.assertEqual((out["LAUNCHED"], out["ERROR"]), ("no", "unconfirmed-launch"))
        self.assertEqual(len(sleeps), 4)
        self.assertTrue(json.loads(receipt.read_text(encoding="utf-8"))["launching"])

        def must_not_launch(cmd, **kw):
            if cmd[1:3] == ["agents", "--json"]:
                return runner(cmd, **kw)
            raise AssertionError("다시 띄우면 안 된다")

        out = RT.launch_session(str(self.tmp), str(prompt), str(receipt), name="sup", op_key="k9",
                                runner=must_not_launch)
        self.assertEqual(out["ERROR"], "unconfirmed-launch")
        listed.append({"id": "7e7cb0c5", "name": "sup-k9", "startedAt": 5})
        out = RT.launch_session(str(self.tmp), str(prompt), str(receipt), name="sup", op_key="k9",
                                runner=must_not_launch)
        self.assertEqual((out["LAUNCHED"], out["NEW_SESSION"]), ("already", "7e7cb0c5"))
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual((saved["new_session"], saved["prompt_outcome"]), ("7e7cb0c5", "delivered"))
        self.assertNotIn("launching", saved)

    def test_find_session_id_bad_output(self):
        def runner(cmd, **kw):
            return mock.Mock(returncode=0, stdout="not json")

        self.assertEqual(RT.find_session_id("sup", runner=runner, tries=2, sleep=lambda s: None), "")


class LoaderTest(unittest.TestCase):
    def test_load_runtime(self):
        self.assertIs(adapters.load_runtime("claude-code"), RT)
        self.assertIn("claude-code", adapters.names("runtime"))
        with self.assertRaises(adapters.AdapterError):
            adapters.load_runtime("no-such")
        with self.assertRaises(adapters.AdapterError):
            adapters.load_runtime("../x")


if __name__ == "__main__":
    unittest.main()
