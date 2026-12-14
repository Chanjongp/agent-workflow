"""orca 세션 연산(session.py) · 넘겨받음 확인 · aw runtime CLI 테스트. 가짜 orca CLI(fake_orca.py)만 부른다."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from awf import REPO_ROOT, profile
from awf import session as session_mod
from awf.backend_base import find_session

FAKE = Path(__file__).with_name("fake_orca.py")
AW = [sys.executable, str(REPO_ROOT / "scripts" / "aw.py")]
orca_session = session_mod.orchestrator_session_module("orca")
orca = sys.modules.get("awf_adapter_orchestrator_orca") or __import__("awf").adapters.load("orchestrator", "orca")


class SessionTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "proj" / ".agent-workflow").mkdir(parents=True)
        self.profile_path = self.root / "proj" / ".agent-workflow" / "profile.toml"
        self.profile_path.write_text(
            f'version = 1\n[project]\nname = "todo"\n[paths]\nstate_dir = "{self.root / "state"}"\n'
            f'work_dir = "{self.root / "work"}/{{slug}}"\n[time]\nzone = "Asia/Seoul"\n'
            f'[orchestrator]\nkind = "orca"\n', encoding="utf-8")
        self.state = self.root / "orca-state.json"
        self.env = mock.patch.dict(os.environ, {
            "AW_PROFILE": str(self.profile_path), "AW_SESSION": "",
            "ORCA_CLI_COMMAND": f"{sys.executable} {FAKE}", "FAKE_ORCA_STATE": str(self.state),
            "FAKE_ORCA_NOW": "2026-12-09 01:00:00", "FAKE_ORCA_CALLER": "term_coord", "FAKE_ORCA_DISPATCH": "",
            "ORCA_AGENT_SESSION_ID": "sess-old", "ORCA_TERMINAL_HANDLE": ""})
        self.env.start()
        self.prof = profile.load(self.profile_path)
        self.prompt = self.root / "prompt.txt"
        self.prompt.write_text("/supervise resume RUN\n", encoding="utf-8")
        self.receipt = self.root / "state" / "runs" / "r" / "launch-receipt.json"

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def fake(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def fake_call(self, *args):
        subprocess.run([sys.executable, str(FAKE), *args, "--json"], capture_output=True, check=True)

    def calls(self, cmd):
        return [c for c in self.fake().get("calls", []) if c[0] == cmd]

    def launch(self, **kw):
        kw.setdefault("op_key", "k1")
        return orca_session.launch_session(str(self.root), str(self.prompt), str(self.receipt), **kw)


class LaunchTest(SessionTestBase):
    def test_each_session_layer_selects_its_own_runtime_and_accepts_an_override(self):
        with self.profile_path.open("a", encoding="utf-8") as f:
            f.write('\n[runtime]\ntargets = ["codex", "claude-code"]\n')
            for layer in profile.SESSION_LAYERS:
                f.write(f'\n[models.{layer}]\ncodex = "sample-{layer}"\nclaude-code = "sonnet"\n'
                        f'[efforts.{layer}]\ncodex = "high"\nclaude-code = "medium"\n')
        self.profile_path.with_name("profile.local.toml").write_text(
            '[runtime.layers]\ndesign = "claude-code"\nrunner = "claude-code"\n'
            'supervisor = "claude-code"\nplan = "codex"\n', encoding="utf-8")
        def dry(*args):
            p = subprocess.run([*AW, "runtime", "launch_session", "--workspace", str(self.root),
                                "--prompt", f"@{self.prompt}", "--receipt", str(self.receipt), "--dry-run", *args],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            return p.stdout

        for layer in profile.SESSION_LAYERS:
            out = dry("--layer", layer)
            if layer in ("plan", "record"):
                self.assertIn("--agent codex", out)
                self.assertIn(f"--model sample-{layer} --effort high", out)
            else:
                self.assertIn("--agent claude", out)
                self.assertIn("--model sonnet --effort medium", out)
        override = dry("--layer", "supervisor", "--runtime", "codex")
        self.assertIn("--model sample-supervisor --effort high", override)
        self.assertIn("--agent codex", dry())

    def test_cli_layer_preferences_for_selected_runtime_and_retry(self):
        base = self.profile_path.read_text(encoding="utf-8")
        settings = ('\n[runtime]\ntargets = ["claude-code", "codex"]\n'
                    '\n[models]\ndesign = { claude-code = "sonnet", codex = "codex-sample" }\n'
                    '\n[efforts]\ndesign = { claude-code = "medium", codex = "high" }\n')
        self.profile_path.write_text(base + settings, encoding="utf-8")
        launch = [*AW, "runtime", "launch_session", "--layer", "design", "--workspace", str(self.root),
                  "--prompt", f"@{self.prompt}", "--receipt", str(self.receipt), "--op-key", "design-1"]
        self.fake_call("agent", "x-launch-fail", "--value", "op-design")
        first = subprocess.run([*launch, "--runtime", "codex"], capture_output=True, text=True)
        self.assertEqual(first.returncode, 1, first.stdout + first.stderr)
        self.assertIn("--retry-op op-design", first.stdout)
        self.profile_path.write_text(base + settings.replace("codex-sample", "codex-other"), encoding="utf-8")
        retry = subprocess.run([*launch, "--runtime", "codex", "--retry-op", "op-design"],
                               capture_output=True, text=True)
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertEqual(len(self.calls("agent-launch")), 2)
        for argv in self.calls("agent-launch"):
            self.assertEqual(argv[argv.index("--agent") + 1], "codex")
            self.assertEqual(argv[argv.index("--model") + 1], "codex-sample")
            self.assertEqual(argv[argv.index("--effort") + 1], "high")

    def test_launch_chat_writes_receipt_and_renames(self):
        out = self.launch(name="supervisor", model="opus", effort="high", run="run_1", generation=3)
        self.assertEqual((out["LAUNCHED"], out["SURFACE"], out["ORCA_KIND"], out["PROMPT_OUTCOME"]),
                         ("yes", "interactive", "structured", "delivered"))
        argv = self.calls("agent-launch")[0]
        for pair in (["--agent", "claude"], ["--surface", "chat"], ["--worktree", f"path:{self.root}"],
                     ["--model", "opus"], ["--effort", "high"]):
            i = argv.index(pair[0])
            self.assertEqual(argv[i:i + 2], pair)
        rec = json.loads(self.receipt.read_text(encoding="utf-8"))
        self.assertEqual((rec["from_session"], rec["new_session"], rec["generation_at_launch"], rec["run"]),
                         ("sess-old", out["NEW_SESSION"], 3, "run_1"))
        self.assertNotIn("launching", rec)
        self.assertEqual(self.fake()["agents"][out["NEW_SESSION"]]["name"], "supervisor-k1", "op_key 끝 6자")
        again = self.launch(name="supervisor")
        self.assertEqual((again["LAUNCHED"], again["NEW_SESSION"]), ("already", out["NEW_SESSION"]))
        self.assertEqual(len(self.calls("agent-launch")), 1, "같은 op_key 면 다시 띄우지 않는다")

    def test_background_is_terminal_and_effort_needs_model(self):
        out = self.launch(surface="background", effort="high")
        argv = self.calls("agent-launch")[0]
        self.assertEqual(argv[argv.index("--surface") + 1], "terminal")
        self.assertNotIn("--effort", argv)
        self.assertTrue(any(w.startswith("effort-needs-model") for w in out["WARN"]))
        self.assertEqual(self.fake()["agents"][out["NEW_SESSION"]]["name"], "session-k1", "터미널은 핸들로 이름을 바꾼다")

    def test_lost_reply_retries_with_operation_id_only(self):
        self.fake_call("agent", "x-launch-fail", "--value", "op-lost")
        out = self.launch()
        self.assertEqual((out["LAUNCHED"], out["ERROR"], out["RETRY_OP"]), ("no", "runtime", "op-lost"))
        self.assertTrue(json.loads(self.receipt.read_text(encoding="utf-8"))["launching"])
        again = self.launch()
        self.assertEqual((again["ERROR"], again["RETRY_OP"]), ("unconfirmed-launch", "op-lost"))
        self.assertEqual(len(self.calls("agent-launch")), 1, "응답을 잃으면 새로 띄우지 않는다")
        done = self.launch(retry_op="op-lost")
        self.assertEqual(done["LAUNCHED"], "yes")
        argv = self.calls("agent-launch")[-1]
        self.assertEqual(argv[argv.index("--retry-launch") + 1], "op-lost")

    def test_retry_keeps_generation_at_launch(self):
        self.fake_call("agent", "x-launch-fail", "--value", "op-half", "--created", "yes")
        out = self.launch(run="run_1", generation=1)
        self.assertEqual(out["RETRY_OP"], "op-half")
        first = json.loads(self.receipt.read_text(encoding="utf-8"))
        # 그 사이 새 세션이 넘겨받아 세대가 2 가 됐다. 다시 보내기는 띄우기 전 세대 1 을 지킨다
        done = self.launch(run="run_1", generation=2, retry_op="op-half")
        rec = json.loads(self.receipt.read_text(encoding="utf-8"))
        self.assertEqual(done["LAUNCHED"], "yes")
        self.assertEqual((rec["generation_at_launch"], rec["launched_at"]), (1, first["launched_at"]))
        self.assertEqual(len(self.fake()["agents"]), 1, "응답만 잃은 세션을 다시 띄우지 않는다")

    def test_manual_and_dry_run_do_not_launch(self):
        out = self.launch(surface="manual")
        self.assertEqual((out["LAUNCHED"], out["SURFACE"]), ("no", "manual"))
        self.assertIn("agent launch", out["MANUAL"])
        self.assertIn(f"$(cat {self.prompt})", out["MANUAL"])
        dry = self.launch(dry_run=True, op_key="k2")
        self.assertEqual(dry["LAUNCHED"], "dry-run")
        self.assertIn("<프롬프트>", dry["CMD"])
        self.assertFalse(self.state.exists() and self.calls("agent-launch"))


class StateCloseTest(SessionTestBase):
    def test_session_state_mapping(self):
        sid = self.launch()["NEW_SESSION"]
        self.assertEqual(orca_session.session_state(sid)["STATE"], "working")
        self.fake_call("agent", "x-agent-state", "--id", sid, "--value", "done")
        self.assertEqual(orca_session.session_state(sid)["STATE"], "idle")
        self.fake_call("agent", "x-agent-state", "--id", sid, "--value", "closed")
        self.assertEqual(orca_session.session_state(sid)["STATE"], "closed")
        self.assertEqual(orca_session.session_state("sess-nope")["STATE"], "unknown")
        self.fake_call("agent", "x-agent-state", "--id", sid, "--value", "waiting")
        self.assertEqual(orca_session.session_state(sid)["STATE"], "working", "사람 입력 대기는 턴이 끝난 것이 아니다")
        with mock.patch.dict(os.environ, {"ORCA_AGENT_SESSION_ID": ""}):
            self.assertEqual(orca_session.session_state()["STATE"], "unknown")

    def test_close_conditions(self):
        sid = self.launch()["NEW_SESSION"]
        self.fake_call("agent", "x-agent-state", "--id", sid, "--value", "working")
        spawn = mock.Mock()
        self.assertEqual(orca_session.close_session("sess-other", str(self.receipt), takeover_done=True,
                                                    spawn=spawn)["CLOSED"], "skipped")
        self.assertEqual(orca_session.close_session("sess-old", str(self.receipt), takeover_done=False,
                                                    spawn=spawn)["CLOSED"], "skipped")
        # 옛 세션 자체(sess-old)를 가짜에 채팅으로 등록한다
        st = self.fake()
        st["agents"]["sess-old"] = {"kind": "chat", "state": "working", "handle": None, "name": ""}
        self.state.write_text(json.dumps(st), encoding="utf-8")
        with mock.patch.object(orca_session, "orca_node_runner", return_value=None):
            out = orca_session.close_session("sess-old", str(self.receipt), takeover_done=True, spawn=spawn)
        self.assertEqual(out["CLOSED"], "manual")
        with mock.patch.object(orca_session, "orca_node_runner", return_value=(["node"], {})):
            out = orca_session.close_session("sess-old", str(self.receipt), takeover_done=True, spawn=spawn)
            self.assertEqual((out["CLOSED"], out["KIND"]), ("scheduled", "chat"))
            argv = spawn.call_args.args[0]
            self.assertEqual(argv[argv.index("--kind") + 1], "chat")
            self.assertEqual(json.loads(argv[argv.index("--expect") + 1])["from_session"], "sess-old")
            child_env = spawn.call_args.kwargs["env"]
            self.assertNotIn("ORCA_AGENT_SESSION_ID", child_env, "닫히는 채팅의 신원 변수를 넘기지 않는다")
            again = orca_session.close_session("sess-old", str(self.receipt), takeover_done=True, spawn=spawn)
        self.assertEqual(again["REASON"], "이미 예약했다")
        self.assertEqual(spawn.call_count, 1)

    def test_close_terminal_waits_for_idle(self):
        rec = {"from_session": "term_sess-9"}
        self.receipt.parent.mkdir(parents=True, exist_ok=True)
        self.receipt.write_text(json.dumps(rec), encoding="utf-8")
        st = {"seq": 9, "runs": {}, "bound": {}, "tasks": {}, "workers": {}, "msgs": [], "gates": {}, "receipts": {},
              "calls": [], "agents": {"term_sess-9": {"kind": "terminal", "state": "working",
                                                      "handle": "term_sess-9", "name": ""}}}
        self.state.write_text(json.dumps(st), encoding="utf-8")
        spawn = mock.Mock()
        out = orca_session.close_session("term_sess-9", str(self.receipt), takeover_done=True, spawn=spawn)
        self.assertEqual((out["CLOSED"], out["KIND"]), ("scheduled", "terminal"))
        argv = spawn.call_args.args[0]
        self.assertEqual((argv[argv.index("--kind") + 1], argv[argv.index("--handle") + 1]), ("terminal", "term_sess-9"))
        self.fake_call("agent", "x-agent-state", "--id", "term_sess-9", "--value", "done")
        expect = json.loads(argv[argv.index("--expect") + 1])
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            orca_session.close_when_idle("term_sess-9", str(self.receipt), 60, kind="terminal", handle="term_sess-9",
                                         expect=expect, sleep=lambda s: None)
        self.assertIn(["terminal-close", "--terminal", "term_sess-9", "--tab", "--json"], self.fake()["calls"])

    def test_close_when_idle_guards(self):
        sid = self.launch()["NEW_SESSION"]
        rec = json.loads(self.receipt.read_text(encoding="utf-8"))
        rec["from_session"] = sid
        self.receipt.write_text(json.dumps(rec), encoding="utf-8")
        expect = orca_session.receipt_identity(rec)
        self.fake_call("agent", "x-agent-state", "--id", sid, "--value", "done")

        def run(**kw):
            log = io.StringIO()
            with contextlib.redirect_stdout(log):
                code = orca_session.close_when_idle(sid, str(self.receipt), 60, sleep=lambda s: None, **kw)
            return code, log.getvalue()

        with mock.patch.object(orca_session, "orca_node_runner", return_value=None):
            code, log = run(expect=expect)
        self.assertEqual(code, 1)
        self.assertIn("FAIL", log)
        # 예약 뒤 같은 세션이 새 인계를 했다(영수증 값이 바뀜) → 닫지 않는다
        rec2 = {**rec, "launched_at": "2026-12-09T11:00:00+09:00", "new_session": "sess-later"}
        self.receipt.write_text(json.dumps(rec2), encoding="utf-8")
        code, log = run(expect=expect)
        self.assertEqual(code, 1)
        self.assertIn("REFUSE", log)
        self.assertTrue(log.rstrip().endswith("RESULT closed=no"))
        self.fake_call("agent", "x-agent-state", "--id", sid, "--value", "closed")
        self.assertEqual(run(expect=expect)[0], 0)


class TakeoverTest(SessionTestBase):
    def setUp(self):
        super().setUp()
        self.b = orca.OrcaBackend(self.prof, "sess-old")
        self.run = self.b.run_open(title="인계 시험")["RUN"]

    def state_fn(self, s):
        return orca_session.session_state(s)

    def test_generation_from_full_run_show(self):
        self.assertEqual(self.b.run_generation(self.run)["GENERATION"], 1)
        self.assertEqual(self.b.run_generation(self.run)["COORDINATOR"], "term_coord")

    def test_takeover_pending_then_done(self):
        gen = self.b.run_generation(self.run)["GENERATION"]
        self.assertEqual(session_mod.takeover(self.b, self.run, self.receipt, self.state_fn)["TAKEOVER"],
                         "not-launched")
        self.launch(run=self.run, generation=gen)
        out = session_mod.takeover(self.b, self.run, self.receipt, self.state_fn)
        self.assertEqual((out["TAKEOVER"], out["NEW_SESSION_STATE"]), ("pending", "working"))
        with mock.patch.dict(os.environ, {"FAKE_ORCA_CALLER": "term_new"}):
            orca.OrcaBackend(self.prof, "sess-new").run_use(self.run)
        out = session_mod.takeover(orca.OrcaBackend(self.prof, "sess-old"), self.run, self.receipt, self.state_fn)
        self.assertEqual((out["TAKEOVER"], out["GENERATION"], out["GENERATION_AT_LAUNCH"]), ("done", 2, 1))

    def test_takeover_needs_generation_and_own_receipt(self):
        self.launch(run=self.run, generation=1)
        # 이 세션의 run-current 가 비었어도(orca 재시작 등) 세대가 오르지 않았으면 done 이 아니다
        st = self.fake()
        st["bound"] = {}
        self.state.write_text(json.dumps(st), encoding="utf-8")
        out = session_mod.takeover(self.b, self.run, self.receipt, self.state_fn, me="sess-old")
        self.assertEqual((out["TAKEOVER"], out["CURRENT_RUN"]), ("pending", "none"))
        # 넘겨받은 새 세션이 옛 영수증을 보면 자기가 띄운 것이 아니다
        out = session_mod.takeover(self.b, self.run, self.receipt, self.state_fn, me="sess-new")
        self.assertEqual(out["TAKEOVER"], "not-launched")

    def test_takeover_fails_when_new_session_idles(self):
        sid = self.launch(run=self.run, generation=1)["NEW_SESSION"]
        self.fake_call("agent", "x-agent-state", "--id", sid, "--value", "done")
        ticks = iter(range(0, 1000, 5))
        out = session_mod.takeover(self.b, self.run, self.receipt, self.state_fn, wait_s=120,
                                   sleep=lambda s: None, clock=lambda: next(ticks))
        self.assertEqual(out["TAKEOVER"], "failed")
        self.assertGreaterEqual(out["TAKEOVER_WAIT_S"], 30)

    def test_find_session_prefers_orca_ids(self):
        self.assertEqual(find_session(None, self.prof), "sess-old")
        with mock.patch.dict(os.environ, {"ORCA_AGENT_SESSION_ID": "", "ORCA_TERMINAL_HANDLE": "term_x"}):
            self.assertEqual(find_session(None, self.prof), "term_x")
        with mock.patch.dict(os.environ, {"AW_SESSION": "explicit"}):
            self.assertEqual(find_session(None, self.prof), "explicit")

    def test_cli_launch_takeover_close(self):
        def aw(*args):
            return subprocess.run([*AW, "runtime", *args], capture_output=True, text=True, env=os.environ.copy())

        p = aw("launch_session", "--workspace", str(self.root), "--prompt", "resume RUN", "--receipt",
               str(self.receipt), "--run", self.run, "--op-key", "k9", "--name", "supervisor")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("LAUNCHED=yes", p.stdout)
        rec = json.loads(self.receipt.read_text(encoding="utf-8"))
        self.assertEqual((rec["generation_at_launch"], rec["from_session"]), (1, "sess-old"))
        self.assertEqual(Path(rec["prompt"]).read_text(encoding="utf-8"), "resume RUN")
        p = aw("takeover", "--run", self.run, "--receipt", str(self.receipt))
        self.assertIn("TAKEOVER=pending", p.stdout)
        p = aw("close_session", "--run", self.run, "--receipt", str(self.receipt))
        self.assertIn("TAKEOVER=pending", p.stdout)
        self.assertIn("CLOSED=skipped", p.stdout)
        p = aw("session_state", "--session", rec["new_session"])
        self.assertIn("STATE=working", p.stdout)
        self.fake_call("agent", "x-launch-fail", "--value", "op-z")
        p = aw("launch_session", "--workspace", str(self.root), "--prompt", "x", "--receipt",
               str(self.root / "other.json"), "--op-key", "kz")
        self.assertEqual(p.returncode, 1)
        retry = next(line for line in p.stdout.splitlines() if line.startswith("RETRY="))
        self.assertTrue(retry.endswith("--retry-op op-z"), retry)
        # 같은 세션이 op_key 를 바꿔 다시 불러도 새로 띄우지 않는다
        p = aw("launch_session", "--workspace", str(self.root), "--prompt", "y", "--receipt",
               str(self.receipt), "--run", self.run, "--op-key", "other")
        self.assertIn("LAUNCHED=already", p.stdout)
        p = aw("launch_session", "--workspace", str(self.root), "--prompt", "x", "--receipt",
               str(self.root / "other.json"), "--op-key", "kz2")
        self.assertIn("ERROR=unconfirmed-launch", p.stdout)
        self.assertEqual(len(self.calls("agent-launch")), 2)


if __name__ == "__main__":
    unittest.main()
