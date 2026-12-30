"""orca 오케스트레이터 어댑터 테스트. 가짜 orca CLI(fake_orca.py)를 ORCA_CLI_COMMAND 로 가리킨다.

실제 orca 는 부르지 않는다. 모든 파일은 임시 폴더 안에 쓴다.
"""

import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from awf import REPO_ROOT, adapters, health, profile
from awf.backend_base import BackendBase, BackendError, backend_class, open_backend

orca = adapters.load("orchestrator", "orca")
FAKE = Path(__file__).with_name("fake_orca.py")
AW = [sys.executable, str(REPO_ROOT / "scripts" / "aw.py")]

CARD = """STAGE: analyze W-0001 완료 버튼 문구
CARD done | 작업 항목을 쓰고 AC 2개를 정했다
CARD why_ask | 요청 원문에 아이콘 이야기가 없다
CARD evidence | none
CARD rollbacks | 0 · handoff 0"""
D1 = "D-1 | 문구를 바꿀까 | 1) 바꾼다 / 2) 둔다 | 1 | 사용자가 헷갈린다 | 1 → 문구 1개 / 2 → 그대로"
D2 = "D-2 | 아이콘도 바꿀까 | 1) 바꾼다 / 2) 둔다 | 2 | 범위가 커진다 | outcome: unstated"
APPROVAL = "approval W-0002 로그인 안내 — 계획 REC-0001 을 읽고 구현 착수를 판정해 주세요."
AW_NOW = "2026-12-09T10:00:00+09:00"


def launch(item="W-0001", extra=""):
    return f"ROUTE: standard\nKEY: {item}\nITEM: {item}\n{extra}"


class SerializeTest(unittest.TestCase):
    def test_title_round_trip(self):
        raw = orca.serialize_title("run", "W-0012", "할 일 앱\n완료 버튼", exempt=True, due="2026-12-20", handoff_n=2,
                                   retry_of="task_abc", plan_round=3, change="57", moved_from="task_old")
        self.assertEqual(raw, "run W-0012 할 일 앱 완료 버튼 [exempt] [due:2026-12-20] [handoff:2] [retry:task_abc] "
                              "[plan:3] [change:57] [moved:task_old]")
        f = orca.parse_title(raw)
        self.assertEqual((f["stage"], f["item"], f["title"], f["exempt"], f["due"], f["handoff_n"], f["retry_of"],
                          f["plan_round"], f["change"], f["moved_from"]),
                         ("run", "W-0012", "할 일 앱 완료 버튼", True, "2026-12-20", 2, "task_abc", 3, "57", "task_old"))
        self.assertEqual(orca.parse_title("다른 도구가 만든 Task #1")["stage"], "", "이 꼴이 아닌 제목은 stage 가 없다")

    def test_question_and_time_and_ids(self):
        q = orca.serialize_question({"kind": "decision", "item": "W-1", "stage": "analyze", "question_id": "D-1",
                                     "question": "decision W-1 D-1 문구를 바꿀까 — 권장 1", "qid": "msg_1",
                                     "due": "2026-12-20", "recommend": 1})
        self.assertEqual(q, "decision W-1 analyze D-1 문구를 바꿀까 — 권장 1 [ask:msg_1] [due:2026-12-20] [rec:1]")
        tz = datetime.timezone(datetime.timedelta(hours=9))
        self.assertEqual(orca.to_iso("2026-12-03 05:45:23", tz), "2026-12-03T14:45:23+09:00")
        self.assertEqual(orca.to_iso("2026-12-11T05:53:53Z", tz), "2026-12-11T14:53:53+09:00")
        self.assertEqual(orca.to_iso("모름", tz), "")
        self.assertEqual(orca.find_id({"task": {"id": "task_1"}}, "task"), "task_1")
        self.assertEqual(orca.find_id({"receipt": {"created": "ctx_9"}}, "worker"), "ctx_9")
        self.assertEqual(orca.find_id({"message": {"id": "msg_2"}}, "msg"), "msg_2")
        self.assertIsNone(orca.find_id({"id": "task_1"}, "gate"))
        self.assertEqual(orca.find_generation({"run": {"consumer_generation": 4}}), 4)


class OrcaTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "proj" / ".agent-workflow").mkdir(parents=True)
        self.profile_path = root / "proj" / ".agent-workflow" / "profile.toml"
        self.profile_path.write_text(
            f'version = 1\n[project]\nname = "todo"\n[paths]\nstate_dir = "{root / "state"}"\n'
            f'work_dir = "{root / "work"}/{{slug}}"\n[time]\nzone = "Asia/Seoul"\n'
            f'[orchestrator]\nkind = "orca"\n[models]\ndeep = {{ claude-code = "opus" }}\n', encoding="utf-8")
        self.state = root / "orca-state.json"
        self.env = mock.patch.dict(os.environ, {
            "AW_PROFILE": str(self.profile_path), "AW_NOW": AW_NOW, "AW_SESSION": "",
            "ORCA_CLI_COMMAND": f"{sys.executable} {FAKE}", "FAKE_ORCA_STATE": str(self.state),
            "FAKE_ORCA_NOW": "2026-12-09 01:00:00", "FAKE_ORCA_CALLER": "term_coord", "FAKE_ORCA_DISPATCH": "",
            "ORCA_AGENT_SESSION_ID": "", "ORCA_TERMINAL_HANDLE": ""})
        self.env.start()
        self.prof = profile.load(self.profile_path)
        self.b = self.backend()
        self.run = self.b.run_open(title="둘째 주")["RUN"]

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def backend(self, session="s-1"):
        return orca.OrcaBackend(self.prof, session)

    def fake(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def fake_call(self, *args):
        subprocess.run([sys.executable, str(FAKE), "orchestration", *args, "--json"], capture_output=True, check=True)

    def as_worker(self, worker):
        return mock.patch.dict(os.environ, {"FAKE_ORCA_DISPATCH": worker})

    def at(self, aw_now, fake_now):
        return mock.patch.dict(os.environ, {"AW_NOW": aw_now, "FAKE_ORCA_NOW": fake_now})

    def assertCode(self, code, error, fn, *a, **kw):
        with self.assertRaises(BackendError) as ctx:
            fn(*a, **kw)
        self.assertEqual((ctx.exception.code, ctx.exception.error), (code, error), ctx.exception.reason)
        return ctx.exception

    def started_task(self, item="W-0001", stage="analyze", extra="", **kw):
        task = self.b.task_create(item=item, stage=stage, title="완료 버튼 문구", spec=launch(item, extra), **kw)["TASK"]
        worker = self.b.worker_start(task)["WORKER"]
        return task, worker

    def ask_gates(self, task, worker, lines=(D1, D2), item="W-0001"):
        text = "\n".join([CARD.replace("W-0001", item), *lines])
        with self.as_worker(worker):
            qid = self.b.msg_ask(text, task=task)["QID"]
        ids = [self.b.gate_create(row)["GATE"] for row in self.b.build_gates(item=item, kind="decision", text=text,
                                                                             qid=qid)]
        return qid, ids


class SelectTest(OrcaTestBase):
    def test_backend_class_and_open(self):
        self.assertIs(backend_class("orca"), orca.OrcaBackend)
        self.assertIsInstance(open_backend(self.prof), orca.OrcaBackend)
        self.assertTrue(issubclass(orca.OrcaBackend, BackendBase))


class RunTest(OrcaTestBase):
    def test_project_filter_applies_across_pages(self):
        pages = [{"runs": [{"id": "run_x", "objective": "aw:other"}], "nextCursor": "after-x"},
                 {"runs": [{"id": self.run, "objective": "aw:todo"}]}]
        with mock.patch.object(self.b, "call", side_effect=pages) as call:
            self.assertEqual(self.b._runs(), pages[1]["runs"])
            self.assertEqual(self.b._runs(), pages[1]["runs"])
        self.assertEqual(call.call_args_list, [mock.call("run-list", "--limit", "100"),
                                               mock.call("run-list", "--limit", "100", "--cursor", "after-x")])

    def test_incomplete_lists_are_not_cached(self):
        self.b.PAGE_LIMIT = 2
        first = {"runs": [{"id": self.run, "objective": "aw:todo"}], "nextCursor": "one"}
        for last in (first, {"runs": [], "nextCursor": "two"}, {"runs": None},
                     {"runs": [], "nextCursor": "--full"}):
            with self.subTest(last=last), mock.patch.object(self.b, "call", side_effect=[first, last]):
                self.assertCode(1, "source", self.b._runs)
        self.assertEqual([r["id"] for r in self.b._runs()], [self.run])

    def test_worker_cursor_cycle_stops_the_read(self):
        with mock.patch.object(self.b, "call", return_value={"workers": [], "nextCursor": "same"}) as call:
            self.assertCode(1, "source", self.b._workers, self.run)
        self.assertEqual(call.call_count, 2)

    def test_open_prefix_current_use(self):
        self.assertEqual(self.b.run_json(self.run)["objective"], "aw:todo 둘째 주")
        self.assertTrue(self.b.owns_objective("aw:todo 둘째 주"))
        self.assertFalse(self.b.owns_objective("todo 둘째 주"))
        self.assertEqual(self.b.run_current()["RUN"], self.run)
        self.assertEqual(self.b.current_run_id(), self.run)
        out = self.b.run_use(self.run)
        self.assertEqual((out["RUN"], out["GENERATION"]), (self.run, ""), "orca run-use 결과에 세대가 없다(실측)")
        create = next(c for c in self.fake()["calls"] if c[0] == "run-create")
        self.assertIn("--environment", create)

    def test_open_and_use_record_the_coordinator_session(self):
        ledger = self.prof["paths"]["state_dir"] + "/orca-ledger.json"
        read = lambda: json.loads(Path(ledger).read_text(encoding="utf-8"))["coordinators"]  # noqa: E731
        first = read()[self.run]
        self.assertEqual(first["session"], "s-1")
        self.b.run_use(self.run)
        self.assertEqual(read()[self.run], first, "같은 세션이 다시 이으면 since 를 바꾸지 않는다")
        self.backend("s-2").run_use(self.run)
        self.assertEqual(read()[self.run]["session"], "s-2", "넘겨받은 세션이 감독이다")
        Path(ledger).write_text(json.dumps({"coordinators": ["broken"]}), encoding="utf-8")
        self.backend("s-2").run_use(self.run)
        self.assertEqual(read()[self.run]["session"], "s-2", "손상된 칸은 새로 만든다")
        self.backend(None).run_use(self.run)
        self.assertEqual(read()[self.run]["session"], "s-2", "세션 ID 를 모르면 기록을 바꾸지 않는다")

    def test_other_project_runs_are_not_ours(self):
        self.fake_call("run-create", "--objective", "todo 이전 감독")
        other = next(r for r, v in self.fake()["runs"].items() if v["objective"] == "todo 이전 감독")
        self.assertEqual([r["run"] for r in self.b.run_open_counts()], [self.run])
        self.assertEqual(self.b.run_current()["RUN"], "none", "남의 Run 에 묶여 있으면 지금 Run 이 없다")
        self.assertCode(2, "not-found", self.b.run_json, other)

    def test_other_run_conflict_and_force(self):
        self.started_task()
        self.fake_call("run-create", "--objective", "aw:todo 다른 날")
        self.assertCode(3, "other-run", self.b.run_open, title="셋째 주")
        self.assertTrue(self.b.run_open(title="셋째 주", force=True)["RUN"].startswith("run_"))

    def test_list_open_and_error_mapping(self):
        self.assertEqual(self.b.run_list_open(), [])
        task, _ = self.started_task()
        rows = self.b.run_list_open()
        self.assertEqual((rows[0]["run"], rows[0]["open_tasks"], rows[0]["dispatched"]), (self.run, 1, 1))
        e = self.assertCode(2, "not-found", self.b.call, "run-show", "--id", "run_nope")
        self.assertEqual(e.extra["ORCA_ERROR"], "run_not_found")
        e = self.assertCode(1, "source", self.b.call, "no-such-command")
        self.assertEqual(e.extra["ORCA_ERROR"], "unknown_command")


class TaskTest(OrcaTestBase):
    def test_create_launch_spec_status_and_fields(self):
        task = self.b.task_create(item="W-0001", stage="run", title="완료 버튼", spec=launch(extra="EXEMPT: yes\n"),
                                  due="2026-12-20", retry_of="task_x")["TASK"]
        t = self.b.task_get(task)
        self.assertEqual((t["stage"], t["item"], t["title"], t["status"], t["exempt"], t["due"], t["retry_of"]),
                         ("run", "W-0001", "완료 버튼", "ready", True, "2026-12-20", "task_x"))
        self.assertIn(f"TASK: {task}", t["spec"], "읽을 때 TASK 줄을 넣는다")
        self.assertNotIn("TASK:", self.fake()["tasks"][task]["spec"], "orca 스펙은 고칠 수 없어 TASK 줄 없이 둔다")
        stored = self.fake()["tasks"][task]["spec"]
        self.assertTrue(stored.startswith(orca.RUNNER_HEADER + "\nROUTE: standard"), "러너 지시 주석을 앞에 둔다")
        self.assertTrue(t["spec"].startswith(orca.RUNNER_HEADER) and orca.is_launch_spec(t["spec"]))
        self.assertEqual(orca.dispatch_contract.validate(t["spec"]), [], "주석 줄이 있어도 dispatch/v1 기동 명세다")
        again = self.b.task_create(item="W-0001", stage="analyze", spec="<!-- 이유 한 줄 -->\n" + t["spec"])["TASK"]
        self.assertEqual(self.fake()["tasks"][again]["spec"].count("<!-- aw:"), 1, "러너 지시는 한 번만 붙는다")
        self.assertEqual(t["created_at"], "2026-12-09T10:00:00+09:00")
        gate_task = self.b.task_create(item="W-0002", stage="approval", plan_round=2)["TASK"]
        self.assertEqual((self.b.task_get(gate_task)["status"], self.b.task_get(gate_task)["plan_round"]), ("blocked", 2))
        self.assertCode(2, "invalid-spec", self.b.task_create, item="W-1", stage="run", spec="ROUTE: standard\n")
        self.assertEqual([t["id"] for t in self.b.task_list(stage="run")], [task])

    def test_update_final_and_op_key_replay(self):
        task = self.b.task_create(item="W-0001", stage="analyze", spec=launch(), op_key="k-1")["TASK"]
        again = self.backend().task_create(item="W-0001", stage="analyze", spec=launch(), op_key="k-1")
        self.assertEqual(again, {"TASK": task, "EXISTING": "yes"})
        self.assertEqual(len(self.fake()["tasks"]), 1)
        worker = self.b.worker_start(task, op_key="w-1")["WORKER"]
        self.assertEqual(self.backend().worker_start(task, op_key="w-1")["EXISTING"], "yes")
        self.assertEqual(len(self.fake()["workers"]), 1)
        self.assertFalse([c for c in self.fake()["calls"] if "--retry-request" in c],
                         "호출자의 op_key 를 orca --retry-request 로 넘기지 않는다")
        with self.as_worker(worker):
            self.b.msg_worker_done("DONE\n", task=task, frm=worker)
        self.b.msg_inbox(include_handled=False, mark_handled=True)
        self.assertEqual(self.b.task_get(task)["status"], "completed")
        self.assertCode(3, "final", self.b.task_update, task, status="ready")
        self.assertEqual(orca.OrcaBackend.result_code('{"provenance":"worker_report","body":"HANDOFF 컨텍스트\\n"}'),
                         "handoff")
        self.assertEqual(orca.OrcaBackend.result_code("hold — 사람이 본다"), "hold — 사람이 본다")
        self.assertEqual(orca.OrcaBackend.result_code('{"provenance":"worker_report","body":"작업을 끝냈다.\\n"}'),
                         "report — 작업을 끝냈다.")
        self.assertEqual(self.b.task_update(task, result="done — 고침")["STATUS"], "completed")
        self.assertEqual(self.b.task_get(task)["result"], "done — 고침")


class WorkerTest(OrcaTestBase):
    def test_runner_layer_selects_agent_before_model_tier_and_effort(self):
        self.prof["runtime"] = {"targets": ["claude-code", "codex"], "layers": {"runner": "codex", "role": "claude-code"}}
        self.prof["models"]["runner"] = {"claude-code": "sonnet", "codex": "sample-runner"}
        self.prof["models"]["deep"]["codex"] = "sample-deep"
        self.prof["efforts"]["runner"] = {"claude-code": "low", "codex": "high"}
        self.started_task(stage="run")
        self.started_task(item="W-0002", stage="run", extra="MODELS: runner=deep\n")
        starts = [c for c in self.fake()["calls"] if c[0] == "worker-start"]
        self.assertEqual(len(starts), 2)
        for call, model in zip(starts, ("sample-runner", "sample-deep")):
            self.assertEqual([call[call.index(k) + 1] for k in ("--agent", "--model", "--effort")],
                             ["codex", model, "high"])

    def test_start_uses_runner_preferences_for_first_runtime(self):
        self.prof["runtime"]["targets"] = ["claude-code", "codex"]
        self.prof["models"]["runner"] = {"claude-code": "sonnet", "codex": "codex-sample"}
        self.prof["efforts"]["runner"] = {"claude-code": "medium", "codex": "high"}
        self.started_task(stage="run")
        self.started_task(item="W-0002", stage="run", extra="MODELS: runner=deep\n")
        starts = [c for c in self.fake()["calls"] if c[0] == "worker-start"]
        self.assertEqual(len(starts), 2)
        for call, model in zip(starts, ("sonnet", "opus")):
            self.assertEqual(call[call.index("--agent") + 1], "claude")
            self.assertEqual(call[call.index("--model") + 1], model)
            self.assertEqual(call[call.index("--effort") + 1], "medium")

    def test_start_with_effort_without_model_leaves_task_ready(self):
        self.prof["efforts"]["runner"] = {"claude-code": "medium"}
        task = self.b.task_create(item="W-0001", stage="run", spec=launch())["TASK"]
        self.assertCode(2, "usage", self.b.worker_start, task)
        self.assertEqual(self.b.task_get(task)["status"], "ready")
        self.assertFalse([c for c in self.fake()["calls"] if c[0] == "worker-start"])

    def test_done_survives_restart_and_retries_without_second_send(self):
        task, worker = self.started_task()
        body = "FAILED 테스트\n"
        out = self.backend().msg_worker_done(body, task=task)
        retried = self.backend().msg_worker_done(body, task=task)
        self.assertEqual((retried["MSG"], retried["EXISTING"]), (out["MSG"], "yes"))
        self.assertCode(3, "done-conflict", self.b.msg_worker_done, "FAILED 변경", task=task)
        self.assertCode(3, "dispatch-mismatch", self.b.msg_worker_done, body, task="other", frm=worker)
        calls = [c for c in self.fake()["calls"] if c[0] == "send"]
        self.assertEqual(len(calls), 1)
        self.assertIn(worker, calls[0])

    def test_done_refuses_ambiguous_attempt_and_unknown_delivery(self):
        task, worker = self.started_task()
        self.b._ledger_put("dispatches", ["another"], {"task": task, "run": self.run})
        self.assertCode(3, "ambiguous-dispatch", self.b.msg_worker_done, "FAILED 중단", task=task)
        with mock.patch.object(self.b, "_call_with_file", side_effect=BackendError(1, "source", "timeout")):
            self.assertCode(1, "source", self.b.msg_worker_done, "FAILED 중단", task=task, frm=worker)
        self.assertCode(3, "done-unknown", self.backend().msg_worker_done, "FAILED 중단", task=task, frm=worker)
        self.assertFalse([c for c in self.fake()["calls"] if c[0] == "send"])

    def test_lost_done_response_is_reconciled(self):
        task, worker = self.started_task()
        body = "FAILED 테스트\n"
        with mock.patch.object(orca, "find_id", return_value=None):
            self.assertCode(3, "done-unknown", self.b.msg_worker_done, body, task=task)
        self.assertEqual(self.backend().msg_worker_done(body, task=task)["EXISTING"], "yes")
        self.assertEqual(len([c for c in self.fake()["calls"] if c[0] == "send"]), 1)

    def test_start_args_busy_show_and_done(self):
        ws = Path(self.tmp.name) / "ws"
        task, worker = self.started_task(stage="run", extra=f"WORKSPACE: {ws}\nMODELS: runner=deep\n")
        call = next(c for c in self.fake()["calls"] if c[0] == "worker-start")
        self.assertEqual(call[call.index("--agent") + 1], "claude")
        self.assertEqual(call[call.index("--worktree") + 1], f"path:{ws}")
        self.assertEqual(call[call.index("--model") + 1], "opus")
        self.assertCode(3, "busy", self.b.worker_start, task)
        w = self.b.worker_show(task=task)
        self.assertEqual((w["id"], w["liveness"], w["state"], w["started_at"]),
                         (worker, "alive", "running", "2026-12-09T10:00:00+09:00"))
        self.assertEqual(self.b.worker_show(worker=worker)["task"], task)
        with self.as_worker(worker):
            out = self.b.msg_worker_done("DONE plan\n", task=task, frm=worker)
        self.assertEqual(out["OUTCOME"], "succeeded")
        self.assertFalse([c for c in self.fake()["calls"] if c[0] == "task-update" and task in c],
                         "워커는 task-update 를 부르지 않는다(orca: run_required)")
        self.assertTrue(self.fake()["tasks"][task]["result"].startswith('{"provenance"'))
        t = self.b.task_get(task)
        self.assertEqual((t["status"], t["result"]), ("completed", "done"), "orca 의 보고 JSON 을 result 코드로 읽는다")
        with mock.patch.object(self.b, "call", wraps=self.b.call) as spy:
            self.b.msg_inbox(include_handled=False, mark_handled=True)
        self.assertNotIn("task-update", [c.args[0] for c in spy.call_args_list], "orca 가 채운 result 는 다시 쓰지 않는다")
        w = self.b.worker_show(task=task)
        self.assertEqual((w["liveness"], w["state"]), ("exited", "done"), "터미널이 열려 있어도(live) 끝난 워커다")
        self.assertEqual(self.b.worker_show(worker=worker)["liveness"], "exited", "waitingOnHuman unknown 은 대기가 아니다")
        self.assertEqual(self.b.worker_release(worker)["RELEASED"], "yes")
        self.assertEqual(self.b.worker_release(worker)["RELEASED"], "already")
        self.assertEqual(self.b.worker_read(worker, 2), "line 4\nline 5", "쪽을 끝까지 읽고 끝을 자른다")
        self.assertEqual(self.b.worker_show(task=self.b.task_create(item="W-9", stage="run", spec=launch("W-9"))["TASK"])
                         ["liveness"], "missing")
        self.assertCode(4, "no-worker-stage", self.b.worker_start,
                        self.b.task_create(item="W-0002", stage="approval")["TASK"])

    def test_blocked_report_fails_task(self):
        task, worker = self.started_task()
        with self.as_worker(worker):
            self.b.msg_worker_done("BLOCKED 환경 — 키 없음\n", task=task, frm=worker)
        t = self.b.task_get(task)
        self.assertEqual((t["status"], t["result"]), ("failed", "failed — BLOCKED 환경 — 키 없음"))

    def test_worker_list_pages(self):
        for n in range(3):
            self.started_task(item=f"W-000{n}")
        self.b.PAGE = 2
        with mock.patch.object(self.b, "call", wraps=self.b.call) as spy:
            self.b._cache.clear()
            rows = self.b._workers(self.run)
        self.assertEqual(len(rows), 3)
        self.assertEqual([c.args[0] for c in spy.call_args_list].count("worker-list"), 2, "nextCursor 로 이어 읽는다")
        self.assertNotIn("dispatch-show", [c.args[0] for c in spy.call_args_list], "목록은 dispatch-show 를 부르지 않는다")

    def test_unknown_liveness_is_busy(self):
        task, worker = self.started_task()
        self.fake_call("x-liveness", "--dispatch", worker, "--value", "reconnecting")
        self.assertEqual(self.b.worker_show(task=task)["liveness"], "unknown")
        self.assertCode(3, "busy", self.b.worker_start, task)
        self.fake_call("x-liveness", "--dispatch", worker, "--value", "exited")
        self.assertTrue(self.backend().worker_start(task)["WORKER"].startswith("ctx_"))


class MessageGateTest(OrcaTestBase):
    def test_ask_gates_resolve_reply_bundle(self):
        task, worker = self.started_task()
        qid, (g1, g2) = self.ask_gates(task, worker)
        gates = self.b.gate_list()
        self.assertEqual([g["id"] for g in gates], [g1, g2])
        first = gates[0]
        self.assertEqual((first["kind"], first["source"], first["qid"], first["question_id"], first["task"],
                          first["options"], first["recommend"], first["outcomes"], first["stage"]),
                         ("decision", "worker", qid, "D-1", task, ["바꾼다", "둔다"], 1, ["문구 1개", "그대로"], "analyze"))
        self.assertTrue(first["card"].startswith("STAGE: analyze W-0001"))
        self.assertEqual(self.b.gate_errors({k: v for k, v in first.items() if k not in ("run", "holder")}), [])
        raw = self.fake()["gates"][g1]["question"]
        self.assertTrue(raw.startswith("decision W-0001 analyze D-1 문구를 바꿀까") and raw.endswith(f"[ask:{qid}] [rec:1]"))
        self.assertEqual(self.b.task_get(task)["status"], "dispatched", "워커 Task 는 orca 가 관리한다")
        rows = self.b.build_gates(item="W-0001", kind="decision", text="\n".join([CARD, D1]), qid=qid)
        self.assertEqual(self.b.gate_create(rows[0]), {"GATE": g1, "EXISTING": "yes"})
        self.assertEqual(self.b.slots()["ITEMS"], ["W-0001"])
        self.assertEqual(self.b.gate_resolve(g1, "바꾼다")["BUNDLE_DONE"], "no")
        out = self.b.gate_resolve(g2, "2")
        self.assertEqual((out["BUNDLE_DONE"], out["ANSWER"]), ("yes", "D-1: 1 / D-2: 2"))
        self.assertCode(3, "already-resolved", self.b.gate_resolve, g2, "1")
        e = self.assertCode(3, "already-resolved", self.b.call, "gate-resolve", "--id", g2, "--resolution", "1")
        self.assertEqual(e.extra["ORCA_ERROR"], "answer_conflict")
        self.assertEqual(self.b.task_get(self.b._gate(g1)["holder"])["status"], "completed")
        self.assertIsNone(self.b._gate(g1)["answered_at"])
        reply = self.b.msg_reply(qid, out["ANSWER"])
        self.assertEqual((reply["TASK"], reply["TASK_STATUS"]), (task, "dispatched"))
        self.assertTrue(self.b._gate(g1)["answered_at"])
        inbox = self.b.msg_inbox(to=worker)
        self.assertEqual([(m["type"], m["thread"], m["body"]) for m in inbox], [("reply", qid, "D-1: 1 / D-2: 2")])

    def test_inbox_types_handled_and_send(self):
        task, worker = self.started_task()
        with self.as_worker(worker):
            qid = self.b.msg_ask("\n".join([CARD, D1]), task=task)["QID"]
        self.assertCode(3, "waiting-reply", self.b.msg_send, "comments PR 7", task=task)
        self.b.msg_reply(qid, "D-1: 1")
        self.assertEqual(self.b.msg_send("comments PR 7", task=task)["TO"], worker)
        self.fake_call("x-escalate", "--dispatch", worker)
        inbox = self.b.msg_inbox(include_handled=False, mark_handled=True)
        self.assertEqual([(m["type"], m["from"], m["auto"]) for m in inbox],
                         [("question", worker, False), ("notice", worker, True)])
        self.assertEqual(inbox[0]["item"], "W-0001")
        self.assertEqual(self.b.msg_inbox(include_handled=False), [], "처리함은 어댑터 기록에 남는다")
        self.assertEqual(len(self.backend().msg_inbox(include_handled=True)), 2)
        sent = self.b.msg_inbox(to=worker)
        self.assertEqual([(m["type"], m["subject"]) for m in sent], [("reply", "Re: Question"), ("message", "comments")])
        with self.as_worker(worker):
            self.b.msg_worker_done("DONE\n", task=task, frm=worker)
        self.assertCode(3, "inactive", self.b.msg_send, "comments PR 8", task=task)
        done = [m for m in self.b.msg_inbox() if m["type"] == "done"]
        self.assertEqual((done[0]["from"], done[0]["outcome"]), (worker, "succeeded"))

    def test_session_and_progress_mail(self):
        task, worker = self.started_task()
        with self.as_worker(worker):
            qid = self.b.msg_ask("\n".join([CARD, D1]), task=task)["QID"]
        self.fake_call("x-session-mail", "--dispatch", worker, "--thread", qid)
        self.fake_call("x-session-mail", "--dispatch", worker)
        self.fake_call("x-progress", "--dispatch", worker)
        to_worker = self.b.msg_inbox(to=worker)
        self.assertEqual([(m["type"], m["from"], m["thread"]) for m in to_worker],
                         [("reply", "coordinator", qid), ("message", "coordinator", None)],
                         "채팅 세션 핸들이 워커에게 보낸 메일은 코디네이터가 보낸 것이다")
        notice = [m for m in self.b.msg_inbox() if m["type"] == "notice"]
        self.assertEqual([(m["from"], m["auto"]) for m in notice], [(worker, True)], "워커 터미널 핸들 → 워커")
        with self.at("2026-12-09T10:15:00+09:00", "2026-12-09 01:15:00"):
            out = health.check(self.prof, self.backend())
        self.assertEqual(out["findings"], [], "세션이 보낸 답도 답이다(UNGATED_ASK 아님)")

    def test_resolution_from_orca_screen(self):
        task, worker = self.started_task()
        qid, (g1, g2) = self.ask_gates(task, worker)
        self.fake_call("gate-resolve", "--id", g1, "--resolution", "둔다")
        self.fake_call("gate-resolve", "--id", g2, "--resolution", "바꾼다")
        self.assertEqual(self.b.bundle_answer(self.b._gate(g2))["ANSWER"], "D-1: 2 / D-2: 1",
                         "orca 화면에서 고른 선택지 글을 번호로 읽는다")
        self.assertCode(3, "already-resolved", self.b.gate_resolve, g1, "1")

    def test_supervisor_gate_resolution_and_move(self):
        appr = self.b.task_create(item="W-0002", stage="approval", plan_round=1)["TASK"]
        row = self.b.build_gates(item="W-0002", kind="approval", text=APPROVAL, task=appr, round_=1)[0]
        gate = self.b.gate_create(row)["GATE"]
        g = self.b._gate(gate)
        self.assertEqual((g["source"], g["task"], g["round"], g["stage"]), ("supervisor", appr, 1, "approval"))
        self.assertIn(f"[task:{appr}]", self.fake()["gates"][gate]["question"])
        other = self.b.run_open(title="셋째 주", force=True)["RUN"]
        self.b.run_use(self.run)
        moved = self.b.gate_move(gate, other)
        new = self.b._gate(moved["GATE"])
        self.assertEqual((new["run"], new["moved_from"], new["created_at"], new["kind"]),
                         (other, gate, g["created_at"], "approval"))
        self.assertEqual(self.b.task_get(moved["TASK"])["moved_from"], appr)
        self.assertEqual(self.b._gate(gate)["resolution"], f"moved -> {moved['GATE']}")
        self.assertEqual(self.b.task_get(appr)["result"], "moved")
        self.assertEqual(self.b.gate_move(gate, other), moved, "끝난 옮기기를 다시 부르면 같은 결과다")
        out = self.b.gate_resolve(moved["GATE"], "1")
        self.assertEqual(out["RESOLUTION"], row["options"][0], "감독 게이트는 번호를 선택지 글로 바꾼다")
        self.assertCode(4, "worker-gate", self.b.gate_move, self.ask_gates(*self.started_task())[1][0], other)


class GateMoveRestartTest(OrcaTestBase):
    def test_move_resumes_after_resolve(self):
        appr = self.b.task_create(item="W-0002", stage="approval", plan_round=1)["TASK"]
        gate = self.b.gate_create(self.b.build_gates(item="W-0002", kind="approval", text=APPROVAL, task=appr,
                                                     round_=1)[0])["GATE"]
        other = self.b.run_open(title="셋째 주", force=True)["RUN"]
        with mock.patch.object(orca.OrcaBackend, "_close_holder", side_effect=BackendError(1, "source", "끊김")):
            with self.assertRaises(BackendError):
                self.backend().gate_move(gate, other)
        again = self.backend().gate_move(gate, other)
        self.assertEqual(len([g for g in self.b.gate_list(run=other, status="all")]), 1, "새 게이트는 하나다")
        old = self.b._gate(gate)
        self.assertEqual((old["status"], old["resolution"]), ("resolved", f"moved -> {again['GATE']}"))
        self.assertEqual(self.b.task_get(old["holder"])["status"], "completed")
        self.assertEqual(self.b.task_get(appr)["status"], "completed")


class HealthTest(OrcaTestBase):
    def test_alive_worker_is_not_stalled_and_heartbeat_counts(self):
        task, worker = self.started_task()
        with self.at("2026-12-09T10:30:00+09:00", "2026-12-09 01:30:00"):
            self.assertEqual(health.check(self.prof, self.backend())["findings"], [], "살아 있는 워커는 멈춤이 아니다")
            self.fake_call("x-heartbeat", "--dispatch", worker)
            self.fake_call("x-liveness", "--dispatch", worker, "--value", "exited")
        with self.at("2026-12-09T10:40:00+09:00", "2026-12-09 01:40:00"):
            w = self.backend().worker_show(task=task)
            self.assertEqual(w["last_activity"], "2026-12-09T10:30:00+09:00", "heartbeat 시각이 마지막 활동이다")
            self.assertEqual(health.check(self.prof, self.backend())["findings"], [])
        with self.at("2026-12-09T10:55:00+09:00", "2026-12-09 01:55:00"):
            self.assertEqual([f["kind"] for f in health.check(self.prof, self.backend())["findings"]], ["STALLED"])

    def test_stalled_notice_and_answer_unsent(self):
        task, worker = self.started_task()
        waiting, w2 = self.started_task(item="W-0002")
        qid, (g1,) = self.ask_gates(waiting, w2, lines=(D1,), item="W-0002")
        self.fake_call("x-escalate", "--dispatch", worker)
        self.fake_call("x-exit", "--dispatch", worker)
        with self.at("2026-12-09T10:30:00+09:00", "2026-12-09 01:30:00"):
            b = self.backend()
            out = health.check(self.prof, b)
            self.assertEqual([(f["kind"], f["id"]) for f in out["findings"]], [("STALLED", task)])
            self.assertEqual(out["findings"][0]["liveness"], "exited")
            b.gate_resolve(g1, "1")
            out = health.check(self.prof, self.backend())
            self.assertEqual([(f["kind"], f["id"]) for f in out["findings"]], [("STALLED", task), ("ANSWER_UNSENT", g1)])
            self.backend().msg_reply(qid, "D-1: 1")
            out = health.check(self.prof, self.backend())
        self.assertEqual([f["kind"] for f in out["findings"]], ["STALLED"])


class HealthDeadTerminalTest(OrcaTestBase):
    def test_running_worker_with_dead_terminal_stalls(self):
        task, worker = self.started_task()
        self.fake_call("x-liveness", "--dispatch", worker, "--value", "exited")
        with self.at("2026-12-09T10:30:00+09:00", "2026-12-09 01:30:00"):
            b = self.backend()
            w = b.worker_show(task=task)
            self.assertEqual((w["state"], w["liveness"]), ("running", "exited"))
            out = health.check(self.prof, b)
        self.assertEqual([(f["kind"], f["id"], f["liveness"]) for f in out["findings"]], [("STALLED", task, "exited")])


class CliTest(OrcaTestBase):
    def aw(self, *args):
        env = {**os.environ, "AW_SESSION": self.b.need_session()}
        r = subprocess.run([*AW, *args], capture_output=True, text=True, cwd=self.tmp.name, env=env)
        return r.returncode, r.stdout

    def test_dispatch_review_reaches_supervisor_once(self):
        task, worker = self.started_task(stage="run")
        template = REPO_ROOT / "contracts/dispatch/v1/examples/valid/report-done-execute.md"
        path = Path(self.tmp.name) / "done.md"
        path.write_text(template.read_text().split("\n", 1)[1])
        for _ in range(2):
            code, output = self.aw("msg", "done", task, str(path))
            self.assertEqual(code, 0, output)
        code, output = self.aw("msg", "inbox", "--run", self.run, "--json")
        self.assertEqual(code, 0, output)
        rows = [r for r in json.loads(output) if r["type"] == "done"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["from"], worker)
        self.assertEqual(rows[0]["change_review"], {"record": "321", "major": 0})

    def test_board_answer_is_read_by_the_run_and_replied_to_the_worker_once(self):
        task, worker = self.started_task()
        qid, (gate,) = self.ask_gates(task, worker, lines=(D1,))
        request = {"version": 1, "project": "todo", "run": self.run, "gate": gate, "id": "test-request",
                   "kind": "decision", "choice": "others", "options": ["바꾼다", "둔다"], "reason": "저장으로 변경"}
        directory = Path(self.prof["paths"]["state_dir"]) / "board-decisions" / self.run
        directory.mkdir(parents=True)
        (directory / f"{gate}.json").write_text(json.dumps(request), encoding="utf-8")
        self.fake_call("send", "--to", f"run:{self.run}", "--type", "handoff",
                       "--subject", "aw:board-gate-decision", "--body", "보드 요청을 확인하세요.")
        notice = self.backend().msg_inbox()[-1]
        self.assertEqual((notice["to"], notice["subject"]), ("coordinator", "aw:board-gate-decision"))
        code, requests = self.aw("gates", "requests")
        self.assertEqual((code, json.loads(requests)), (0, [{**request, "status": "pending"}]))
        apply = ("gates", "apply-request", "--run", self.run, gate, request["id"])
        code, out = self.aw(*apply)
        self.assertEqual(code, 0, out)
        self.assertIn(f"QID={qid}", out)
        self.assertIn("BUNDLE_DONE=yes", out)
        self.assertIn("ANSWER=D-1: 저장으로 변경", out)
        self.assertEqual(self.aw("msg", "reply", qid, "D-1: 저장으로 변경")[0], 0)
        self.assertIn("ANSWERED=yes", self.aw(*apply)[1])
        self.assertEqual([m["body"] for m in self.backend().msg_inbox(to=worker)], ["D-1: 저장으로 변경"])

    def test_cli_flow(self):
        spec = Path(self.tmp.name) / "dispatch.txt"
        spec.write_text(launch(), encoding="utf-8")
        code, out = self.aw("task", "create", "--item", "W-0001", "--stage", "analyze", "--spec", str(spec))
        self.assertEqual(code, 0, out)
        task = out.splitlines()[0].split("=", 1)[1]
        self.assertIn(f"TASK: {task}", spec.read_text(encoding="utf-8"), "명세 파일에 TASK 줄을 다시 쓴다")
        code, out = self.aw("task", "start", task)
        self.assertEqual(code, 0, out)
        self.assertNotIn("RUN_HERE", out, "orca 에서는 러너가 따로 뜬다")
        code, out = self.aw("slots")
        self.assertIn("USED=1", out)
        code, out = self.aw("health")
        self.assertEqual((code, out.strip().splitlines()[-1]), (0, "HEALTH=ok"))
        code, out = self.aw("run", "list")
        self.assertIn("aw:todo 둘째 주", out)


if __name__ == "__main__":
    unittest.main()
