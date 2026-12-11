"""inline 오케스트레이터(backend/v1) 테스트: Run · Task · 워커 · 메시지 · 게이트 · 인박스 · 판단 슬롯 · 동시 ID.

모든 파일은 임시 폴더 안에 쓴다(AW_PROFILE 로 임시 profile 을 가리킨다).
"""

import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _path  # noqa: F401
from awf import REPO_ROOT, fsutil, profile
from awf.backend_inline import BackendError, InlineBackend
from awf.contracts import gate as gate_contract

AW = [sys.executable, str(REPO_ROOT / "scripts" / "aw.py")]

CARD = """STAGE: analyze W-0001 완료 버튼 문구
CARD done | 작업 항목을 쓰고 AC 2개를 정했다
CARD why_ask | 요청 원문에 아이콘 이야기가 없다
CARD evidence | none
CARD rollbacks | 0 · handoff 0"""
D1 = "D-1 | 문구를 바꿀까 | 1) 바꾼다 / 2) 둔다 | 1 | 사용자가 헷갈린다 | 1 → 문구 1개 / 2 → 그대로"
D2 = "D-2 | 아이콘도 바꿀까 | 1) 바꾼다 / 2) 둔다 | 2 | 범위가 커진다 | outcome: unstated"
APPROVAL = "approval W-0002 로그인 안내 — 계획 REC-0001 을 읽고 구현 착수를 판정해 주세요."


def launch(item="W-0001", extra=""):
    """TASK 줄 없는 기동 명세(task create 가 TASK 를 넣는다)."""
    return f"ROUTE: standard\nKEY: {item}\nITEM: {item}\n{extra}"


def _take_ids(seq_dir: str, n: int, out) -> None:
    out.put([fsutil.next_number(seq_dir, "task") for _ in range(n)])


class BackendTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "proj" / ".agent-workflow").mkdir(parents=True)
        self.profile_path = root / "proj" / ".agent-workflow" / "profile.toml"
        self.profile_path.write_text(
            f'version = 1\n[project]\nname = "todo"\n[paths]\nstate_dir = "{root / "state"}"\n'
            f'work_dir = "{root / "work"}/{{slug}}"\n[time]\nzone = "Asia/Seoul"\n', encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"AW_PROFILE": str(self.profile_path),
                                                "AW_NOW": "2026-12-09T10:00:00+09:00", "AW_SESSION": ""})
        self.env.start()
        self.prof = profile.load(self.profile_path)
        self.b = InlineBackend(self.prof, "s-1")
        self.run = self.b.run_open(title="둘째 주")["RUN"]

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def other(self, session="s-2"):
        return InlineBackend(self.prof, session)

    def assertCode(self, code, error, fn, *a, **kw):
        with self.assertRaises(BackendError) as ctx:
            fn(*a, **kw)
        self.assertEqual((ctx.exception.code, ctx.exception.error), (code, error), ctx.exception.reason)
        return ctx.exception

    def started_task(self, item="W-0001", stage="analyze", **kw):
        task = self.b.task_create(item=item, stage=stage, title="완료 버튼 문구", spec=launch(item), **kw)["TASK"]
        worker = self.b.worker_start(task)["WORKER"]
        return task, worker

    def ask_gates(self, task, lines=(D1, D2), item="W-0001"):
        qid = self.b.msg_ask("\n".join([CARD, *lines]), task=task)["QID"]
        ids = []
        for row in self.b.build_gates(item=item, kind="decision", text="\n".join([CARD, *lines]), qid=qid):
            ids.append(self.b.gate_create(row)["GATE"])
        return qid, ids


class RunTest(BackendTestBase):
    def test_open_current_use_generation(self):
        self.assertTrue(self.run.startswith("run-20261209-1000"))
        data = self.b.run_json(self.run)
        self.assertEqual(data["objective"].split()[0], "todo")
        self.assertEqual(self.b.run_current(), {"RUN": self.run, "GENERATION": 1})
        self.assertEqual(self.other().run_current()["RUN"], "none")
        out = self.other().run_use(self.run)
        self.assertEqual((out["GENERATION"], out["PREVIOUS"]), (2, "s-1"))
        self.assertEqual(self.b.run_current()["RUN"], "none")
        self.assertEqual(self.b.run_use(self.run)["GENERATION"], 3)
        self.assertEqual(self.b.run_generation(self.run), {"GENERATION": 3, "COORDINATOR": "s-1"})

    def test_other_run_conflict_and_force(self):
        self.b.task_create(item="W-0001", stage="analyze")
        self.assertCode(3, "other-run", self.other().run_open, title="x")
        second = self.other().run_open(title="x", force=True)["RUN"]
        self.assertTrue(second.endswith("-2"))
        self.assertEqual(self.b.run_open(title="y")["RUN"][:17], "run-20261209-1000")

    def test_op_key_and_no_session(self):
        b = InlineBackend(self.prof, None)
        self.assertCode(2, "no-session", b.run_open, title="x")
        first = self.b.run_open(title="z", op_key="k1", force=True)
        again = self.b.run_open(title="z", op_key="k1", force=True)
        self.assertEqual(first["RUN"], again["RUN"])

    def test_list_open_order(self):
        self.assertEqual(self.b.run_list_open(), [])
        self.b.task_create(item="W-0001", stage="analyze")
        rows = self.b.run_list_open()
        self.assertEqual([r["run"] for r in rows], [self.run])
        self.assertEqual(rows[0]["open_tasks"], 1)


class TaskWorkerTest(BackendTestBase):
    def test_task_create_update_final(self):
        task = self.b.task_create(item="W-0001", stage="analyze", due="2026-12-11", exempt=True)["TASK"]
        self.assertEqual(task, "task-0001")
        rec = self.b.task_get(task)
        self.assertEqual((rec["status"], rec["exempt"], rec["version"]), ("ready", True, 1))
        gate_task = self.b.task_create(item="W-0002", stage="approval", exempt=True)["TASK"]
        self.assertEqual((self.b.task_get(gate_task)["status"], self.b.task_get(gate_task)["exempt"]), ("blocked", False))
        self.b.task_update(task, status="completed", result="done")
        self.assertCode(3, "final", self.b.task_update, task, status="ready")
        self.assertEqual(self.b.task_update(task, result="done — 다시 적음")["STATUS"], "completed")
        self.assertCode(2, "usage", self.b.task_create, item="W-0003", stage="implement")
        self.assertEqual(self.b.task_create(item="W-0004", stage="run", op_key="op1")["TASK"],
                         self.b.task_create(item="W-0004", stage="run", op_key="op1")["TASK"])
        self.assertEqual([t["id"] for t in self.b.task_list(status="blocked")], [gate_task])

    def test_worker_busy_and_liveness_after_takeover(self):
        task, worker = self.started_task()
        self.assertEqual(self.b.task_get(task)["status"], "dispatched")
        self.assertCode(3, "busy", self.b.worker_start, task)
        self.assertEqual(self.b.worker_show(task=task)["liveness"], "alive")
        self.other().run_use(self.run)
        self.assertEqual(self.b.worker_show(worker=worker)["liveness"], "exited")
        self.assertEqual(self.other().worker_start(task)["RUN_HERE"], "yes")
        missing = self.b.task_create(item="W-0005", stage="run", run=self.run)["TASK"]
        self.assertEqual(self.b.worker_show(task=missing)["liveness"], "missing")
        self.assertEqual(self.b.worker_release(worker)["RELEASED"], "yes")
        self.assertEqual(self.b.worker_release(worker)["RELEASED"], "already")

    def test_worker_read_ledger_tail(self):
        work = Path(self.tmp.name) / "work" / "w-0001"
        work.mkdir(parents=True)
        (work / "ledger.md").write_text("a\nb\nc\n", encoding="utf-8")
        task = self.b.task_create(item="W-0001", stage="run", spec=launch(extra=f"WORK_DIR: {work}\n"))["TASK"]
        worker = self.b.worker_start(task)["WORKER"]
        self.assertEqual(self.b.worker_read(worker, lines=2), "b\nc")


class MessageTest(BackendTestBase):
    def test_ask_reply_send_inbox(self):
        task, worker = self.started_task()
        qid = self.b.msg_ask("D-1 | …", task=task)["QID"]
        self.assertTrue(qid.startswith("ask-"))
        self.assertCode(3, "waiting-reply", self.b.msg_send, "comments C-0001\n", task=task)
        inbox = self.b.msg_inbox(include_handled=False, mark_handled=True)
        self.assertEqual([m["id"] for m in inbox], [qid])
        self.assertEqual(self.b.msg_inbox(include_handled=False), [])
        self.b.msg_reply(qid, "D-1: 2")
        out = self.b.msg_send("comments C-0001\n", task=task)
        self.assertEqual(out["TO"], worker)
        sent = self.b.msg_inbox(to=worker)
        self.assertEqual([m["type"] for m in sent], ["reply", "message"])
        self.assertEqual(sent[1]["subject"], "comments")
        self.assertIsNotNone(self.b.worker_show(worker=worker)["last_activity"])

    def test_reply_to_exited_worker_is_inactive(self):
        task, _ = self.started_task()
        qid = self.b.msg_ask("Q-1 | …", task=task)["QID"]
        self.other().run_use(self.run)
        self.assertCode(3, "inactive", self.other().msg_reply, qid, "Q-1: 1")
        self.assertCode(3, "inactive", self.other().msg_send, "align\n", task=task)

    def test_worker_done_updates_task(self):
        task, worker = self.started_task(stage="run")
        out = self.b.msg_worker_done("DONE\nHEAD=abc\n", task=task)
        self.assertEqual(out["OUTCOME"], "succeeded")
        t = self.b.task_get(task)
        self.assertEqual((t["status"], t["result"]), ("completed", "done"))
        self.assertEqual(self.b.worker_show(worker=worker)["liveness"], "exited")
        task2, _ = self.started_task(item="W-0002", stage="run")
        self.b.msg_worker_done("BLOCKED 검사 환경이 없다\n", task=task2)
        t2 = self.b.task_get(task2)
        self.assertEqual((t2["status"], t2["result"]), ("failed", "failed — BLOCKED 검사 환경이 없다"))
        self.assertCode(2, "usage", self.b.msg_worker_done, "끝\n", task=task2)
        task3, _ = self.started_task(item="W-0003")
        self.b.msg_worker_done("DESIGN\n", task=task3)
        self.assertEqual(self.b.task_get(task3)["result"], "design-stop")

    def test_ask_without_worker(self):
        task = self.b.task_create(item="W-0001", stage="analyze")["TASK"]
        self.assertCode(2, "no-worker", self.b.msg_ask, "D-1 | …", task=task)


class GateTest(BackendTestBase):
    def test_create_records_validate_and_block_task(self):
        task, _ = self.started_task(due="2026-12-20")
        qid, ids = self.ask_gates(task)
        self.assertEqual(len(ids), 2)
        for gid in ids:
            rec = json.loads((Path(self.prof["paths"]["state_dir"]) / "runs" / self.run / "gates" / f"{gid}.json")
                             .read_text(encoding="utf-8"))
            self.assertEqual(rec["version"], 1)
            self.assertEqual(rec["run"], self.run)
            self.assertEqual((rec["qid"], rec["task"], rec["due"], rec["stage"]), (qid, task, "2026-12-20", "analyze"))
            view = {k: v for k, v in rec.items() if k not in ("version", "run", "op_key")}
            self.assertEqual(gate_contract.validate_record(view), [])
        first = self.b.gate_list()[0]
        self.assertEqual(first["question"], "decision W-0001 D-1 문구를 바꿀까 — 권장 1 — 사용자가 헷갈린다")
        self.assertEqual(first["outcomes"], ["문구 1개", "그대로"])
        self.assertNotIn("outcomes", self.b.gate_list()[1])
        self.assertEqual(self.b.task_get(task)["status"], "blocked")

    def test_duplicate_checks(self):
        task, _ = self.started_task()
        qid, ids = self.ask_gates(task)
        again = [self.b.gate_create(r) for r in self.b.build_gates(item="W-0001", kind="decision",
                                                                  text="\n".join([CARD, D1, D2]), qid=qid)]
        self.assertEqual([a["GATE"] for a in again], ids)
        self.assertEqual({a["EXISTING"] for a in again}, {"yes"})
        rows = self.b.build_gates(item="W-0002", kind="approval", text=APPROVAL)
        first = self.b.gate_create(rows[0])
        self.assertEqual(self.b.gate_create(rows[0]), {"GATE": first["GATE"], "EXISTING": "yes"})
        round2 = self.b.build_gates(item="W-0002", kind="approval", text=APPROVAL, round_=2)[0]
        self.assertEqual(self.b.gate_create(round2)["EXISTING"], "no")

    def test_fixed_options_and_kind_checks(self):
        rows = self.b.build_gates(item="W-0002", kind="approval", text=APPROVAL, options=["승인", "보류"])
        err = self.assertCode(2, "invalid-gate", self.b.gate_create, rows[0])
        self.assertTrue(any("고정값" in v for v in err.extra["violations"]))
        rows = self.b.build_gates(item="W-0002", kind="approval", text="로그인 안내 — 계획을 읽고 판정해 주세요.")
        self.assertEqual(rows[0]["options"], ["approve", "revise-plan", "hold"])
        self.assertTrue(rows[0]["question"].startswith("approval W-0002 "))
        task, _ = self.started_task()
        qid = self.b.msg_ask(D1, task=task)["QID"]
        rows = self.b.build_gates(item="W-0001", kind="input", text=D1, qid=qid)
        self.assertCode(2, "invalid-gate", self.b.gate_create, rows[0])
        rows = self.b.build_gates(item="W-0001", kind="verify-skip", stage="verify",
                                  text="Q-1 | 검증을 건너뛸까 | 1) 건너뛴다 / 2) 한다 | 2 | 화면이 안 바뀐다 | outcome: unstated",
                                  qid=qid)
        self.assertCode(2, "invalid-gate", self.b.gate_create, rows[0])
        rows = self.b.build_gates(item="W-0001", kind="verify-skip", stage="verify",
                                  text="Q-1 | 검증을 건너뛸까 | 1) skip / 2) run | 2 | 화면이 안 바뀐다 | outcome: unstated",
                                  qid=qid)
        self.assertEqual(self.b.gate_create(rows[0])["EXISTING"], "no")
        self.assertCode(2, "usage", self.b.build_gates, item="W-0001", kind="decision", text="질문만 있다", qid=qid)

    def test_review_without_head_gets_unclassified(self):
        task, _ = self.started_task(stage="run")
        line = "R-3 | src/todo/list.py:88 — 판정이 화면 쪽에 있다 | 1) 반영 / 2) 무시 | 2 | 두 곳이 바뀐다 | outcome: unstated"
        qid = self.b.msg_ask(line, task=task)["QID"]
        row = self.b.build_gates(item="W-0001", kind="review", stage="ship", text=line, qid=qid)[0]
        self.assertTrue(row["question"].startswith("review W-0001 R-3 [unclassified] "))
        self.assertEqual(self.b.gate_create(row)["EXISTING"], "no")

    def test_resolve_bundle_answer_and_answered_at(self):
        task, _ = self.started_task()
        qid, (g1, g2) = self.ask_gates(task)
        out = self.b.gate_resolve(g1, "2")
        self.assertEqual((out["BUNDLE_DONE"], out["ANSWER"]), ("no", ""))
        out = self.b.gate_resolve(g2, "바꾼다")
        self.assertEqual((out["BUNDLE_DONE"], out["ANSWER"]), ("yes", "D-1: 2 / D-2: 1"))
        err = self.assertCode(3, "already-resolved", self.b.gate_resolve, g1, "1")
        self.assertEqual(err.extra["RESOLUTION"], "2")
        self.b.msg_reply(qid, out["ANSWER"])
        self.assertTrue(all(g.get("answered_at") for g in self.b.gate_list(status="resolved")))
        self.assertCode(2, "invalid-gate", self.b.gate_resolve,
                        self.b.gate_create(self.b.build_gates(item="W-0001", kind="decision",
                                                              text=D1.replace("D-1", "D-3"), qid=qid)[0])["GATE"], "7")

    def test_supervisor_resolution_by_number(self):
        gid = self.b.gate_create(self.b.build_gates(item="W-0002", kind="approval", text=APPROVAL)[0])["GATE"]
        out = self.b.gate_resolve(gid, "2")
        self.assertEqual((out["RESOLUTION"], out["BUNDLE_DONE"], out["ANSWER"]), ("revise-plan", "yes", "revise-plan"))

    def test_inbox_order(self):
        def make(item, kind, created, due=None, qid=None, text=None, task=None, stage=None):
            rows = self.b.build_gates(item=item, kind=kind, text=text or f"{kind} {item} 질문 — 판정해 주세요.",
                                      qid=qid, due=due, stage=stage, task=task)
            out = []
            for r in rows:
                r["created_at"] = created
                out.append(self.b.gate_create(r)["GATE"])
            return out

        merge = make("W-0005", "merge", "2026-12-09T08:00:00+09:00")
        task, _ = self.started_task(item="W-0003", stage="run")
        qid = self.b.msg_ask(D1, task=task)["QID"]
        later_worker = make("W-0003", "decision", "2026-12-09T09:30:00+09:00", qid=qid,
                            text="\n".join([CARD.replace("W-0001", "W-0003"), D1, D2]))
        stall_task = self.b.task_create(item="W-0006", stage="stall")["TASK"]
        stall = make("W-0006", "stall", "2026-12-09T09:10:00+09:00", text="stall W-0006 x — 멈췄습니다.",
                     task=stall_task, stage="implement")
        soon = make("W-0007", "approval", "2026-12-09T09:50:00+09:00", due="2026-12-10")
        groups = self.b.inbox(self.b.gate_list())
        order = [[g["id"] for g in grp] for grp in groups]
        self.assertEqual(order, [soon, stall, later_worker, merge])
        self.assertEqual([self.b.rank(grp[0]) for grp in groups], [0, 1, 1, 2])

    def test_move_workerless_gate_and_retry(self):
        task = self.b.task_create(item="W-0002", stage="approval", spec="approval 질문")["TASK"]
        gid = self.b.gate_create(self.b.build_gates(item="W-0002", kind="approval", text=APPROVAL, task=task)[0])["GATE"]
        wtask, _ = self.started_task()
        _, (wg, _) = self.ask_gates(wtask)
        new_run = self.other().run_open(title="새 주", force=True)["RUN"]
        nb = self.other()
        self.assertCode(4, "worker-gate", nb.gate_move, wg, new_run)
        prepared = nb.task_create(item="W-0002", stage="approval", spec="approval 질문", moved_from=task)["TASK"]
        out = nb.gate_move(gid, new_run)
        self.assertEqual(out["TASK"], prepared)
        self.assertEqual(out["FROM"], gid)
        old = self.b.gate_list(status="resolved", run=self.run)
        self.assertEqual(old[0]["resolution"], f"moved -> {out['GATE']}")
        self.assertEqual(self.b.task_get(task)["result"], "moved")
        new_gates = nb.gate_list(run=new_run)
        self.assertEqual(len(new_gates), 1)
        self.assertEqual(new_gates[0]["created_at"], old[0]["created_at"])
        self.assertCode(3, "already-resolved", nb.gate_move, gid, new_run)

    def test_move_resumes_after_gate_written(self):
        task = self.b.task_create(item="W-0002", stage="approval")["TASK"]
        gid = self.b.gate_create(self.b.build_gates(item="W-0002", kind="approval", text=APPROVAL, task=task)[0])["GATE"]
        new_run = self.other().run_open(title="새 주", force=True)["RUN"]
        nb = self.other()
        new_task = nb.task_create(item="W-0002", stage="approval", moved_from=task)["TASK"]
        row = dict(self.b.gate_list()[0])
        fields = {k: row[k] for k in ("kind", "source", "item", "stage", "question", "options", "created_at")}
        fields.update({"task": new_task, "moved_from": gid})
        written = nb.gate_create(fields, run=new_run)["GATE"]
        out = nb.gates_move_from(self.run)
        self.assertEqual((out["MOVED"], out["GATES"]), (1, [written]))
        self.assertEqual(len(nb.gate_list(run=new_run)), 1)

    def test_slots(self):
        t1, _ = self.started_task(item="W-0001")
        self.started_task(item="W-0002", exempt=True)
        self.b.task_create(item="W-0003", stage="run", status="pending")
        approval_task = self.b.task_create(item="W-0004", stage="approval")["TASK"]
        self.b.gate_create(self.b.build_gates(item="W-0004", kind="approval", text=APPROVAL.replace("W-0002", "W-0004"),
                                              task=approval_task)[0])
        out = self.b.slots()
        self.assertEqual((out["USED"], out["LIMIT"], out["FREE"], out["WAITING"]), (1, 5, 4, 1))
        self.assertEqual(out["ITEMS"], ["W-0001"])
        env_task = self.b.task_create(item="W-0005", stage="environment")["TASK"]
        self.b.gate_create(self.b.build_gates(item="W-0005", kind="environment", stage="checks",
                                              text="environment W-0005 checks — 데이터베이스가 없다. 사람이 풀어야 이어 갑니다.",
                                              task=env_task)[0])
        self.assertEqual(self.b.slots()["ITEMS"], ["W-0001", "W-0005"])


class IntegrationFixTest(BackendTestBase):
    """INT-A: 기동 명세 TASK 줄(A1) · 판단 슬롯(A2) · 답 뒤 dispatched(A3) · environment context(A4)."""

    def test_launch_spec_gets_task_line(self):
        task = self.b.task_create(item="W-0001", stage="analyze", spec=launch(extra="TITLE: 문구\n"))["TASK"]
        spec = self.b.task_get(task)["spec"]
        self.assertEqual(spec.splitlines()[:3], ["ROUTE: standard", "KEY: W-0001", f"TASK: {task}"])
        from awf.contracts import dispatch
        self.assertEqual(dispatch.validate(spec), [])
        again = self.b.task_create(item="W-0001", stage="analyze", spec=spec, retry_of=task)["TASK"]
        self.assertIn(f"TASK: {again}", self.b.task_get(again)["spec"])
        self.assertEqual(self.b.task_get(again)["spec"].count("TASK:"), 1)
        before = len(self.b.task_list(all_runs=True))
        err = self.assertCode(2, "invalid-spec", self.b.task_create, item="new-x", stage="direct",
                              spec="ROUTE: direct\nKEY: new-x\nITEM: W-0001\n")
        self.assertTrue(err.extra["violations"])
        self.assertEqual(len(self.b.task_list(all_runs=True)), before)
        gate_task = self.b.task_create(item="W-0002", stage="approval", spec=APPROVAL)["TASK"]
        self.assertEqual(self.b.task_get(gate_task)["spec"], APPROVAL)
        ex = self.b.task_create(item="W-0005", stage="analyze", spec=launch("W-0005", "EXEMPT: yes\n"))["TASK"]
        self.assertTrue(self.b.task_get(ex)["exempt"])
        self.assertCode(2, "usage", self.b.task_create, item="W-0006", stage="analyze", exempt=True,
                        spec=launch("W-0006", "EXEMPT: no\n"))

    def test_slots_latest_task_and_exempt_judgment(self):
        old = self.b.task_create(item="W-0001", stage="run", spec=launch())["TASK"]
        self.b.worker_start(old)
        self.b.task_create(item="W-0001", stage="run", spec=launch(), handoff_n=1, status="pending")
        out = self.b.slots()
        self.assertEqual((out["ITEMS"], out["WAITING"]), ([], 1))
        task, _ = self.started_task(item="W-0002", exempt=True)
        self.assertEqual(self.b.slots()["ITEMS"], [])
        env_task = self.b.task_create(item="W-0002", stage="environment")["TASK"]
        self.b.gate_create(self.b.build_gates(item="W-0002", kind="environment", stage="checks",
                                              text="environment W-0002 checks — 도구가 없다. 사람이 풀어야 이어 갑니다.",
                                              task=env_task)[0])
        self.assertEqual(self.b.slots()["ITEMS"], [])
        qid = self.b.msg_ask(D1, task=task)["QID"]
        ids = [self.b.gate_create(r)["GATE"] for r in self.b.build_gates(item="W-0002", kind="decision", text=D1, qid=qid)]
        self.assertEqual(self.b.slots()["ITEMS"], ["W-0002"])
        self.b.gate_resolve(ids[0], "1")
        self.assertEqual(self.b.slots()["ITEMS"], [])

    def test_reply_unblocks_task_after_all_gates(self):
        task, _ = self.started_task()
        qid, (g1, g2) = self.ask_gates(task)
        self.assertEqual(self.b.task_get(task)["status"], "blocked")
        self.b.gate_resolve(g1, "1")
        out = self.b.gate_resolve(g2, "1")
        reply = self.b.msg_reply(qid, out["ANSWER"])
        self.assertEqual((reply["TASK"], reply["TASK_STATUS"]), (task, "dispatched"))
        self.assertEqual(self.b.task_get(task)["status"], "dispatched")
        task2, _ = self.started_task(item="W-0003")
        qid2 = self.b.msg_ask(D1, task=task2)["QID"]
        first = self.b.gate_create(self.b.build_gates(item="W-0003", kind="decision", text=D1, qid=qid2)[0])["GATE"]
        other = self.b.gate_create(self.b.build_gates(item="W-0003", kind="input", task=task2, stage="analyze",
                                                      text="Q-1 | 범위를 넓힐까 | 1) 넓힌다 / 2) 둔다 | 2 | 범위 | outcome: unstated",
                                                      qid="ask-9999")[0])["GATE"]
        self.b.gate_resolve(first, "1")
        self.assertEqual(self.b.msg_reply(qid2, "D-1: 1")["TASK_STATUS"], "blocked")
        self.assertEqual(self.b.gate_errors(self.b._load(other)), [], "pending 게이트에는 answered_at 을 쓰지 않는다")
        self.b.gate_resolve(other, "2")
        self.b.task_update(task2, result="inspect — 사람이 본다")
        self.assertEqual(self.b._unblock(task2), "blocked")

    def test_environment_context_options(self):
        text = "environment new-x intake — 작업 공간을 만들지 못했다. 사람이 풀어야 이어 갑니다."
        row = self.b.build_gates(item="new-x", kind="environment", stage="intake", text=text, context="intake")[0]
        self.assertEqual(row["options"], ["fix-myself", "abort"])
        gid = self.b.gate_create(row)["GATE"]
        self.assertEqual(self.b.gate_list()[0]["context"], "intake")
        self.assertEqual(self.b.gate_resolve(gid, "2")["RESOLUTION"], "abort")
        row = self.b.build_gates(item="W-0009", kind="environment", stage="checks", text=text.replace("new-x intake", "W-0009 checks"))[0]
        self.assertEqual(row["options"], ["fix-myself", "skip", "abort"])
        bad = self.b.build_gates(item="W-0008", kind="environment", stage="align", context="align-conflict",
                                 text="environment W-0008 align — 충돌. 사람이 풀어야 이어 갑니다.",
                                 options=["fix-myself", "skip", "abort"])[0]
        self.assertCode(2, "invalid-gate", self.b.gate_create, bad)
        self.assertCode(2, "usage", self.b.build_gates, item="W-0008", kind="environment", text=text, context="x")
        self.assertCode(2, "usage", self.b.build_gates, item="W-0008", kind="approval", text=APPROVAL, context="intake")


class ConcurrencyTest(unittest.TestCase):
    def test_next_number_unique_across_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = multiprocessing.get_context("spawn")
            out = ctx.Queue()
            procs = [ctx.Process(target=_take_ids, args=(tmp, 50, out)) for _ in range(2)]
            for p in procs:
                p.start()
            got = out.get(timeout=60) + out.get(timeout=60)
            for p in procs:
                p.join(timeout=60)
            self.assertEqual(sorted(got), list(range(1, 101)))


class CliTest(BackendTestBase):
    def aw(self, *args):
        env = {**os.environ, "AW_PROFILE": str(self.profile_path), "AW_SESSION": "s-1"}
        return subprocess.run([*AW, *args], capture_output=True, text=True, cwd=self.tmp.name, env=env)

    def kv(self, r):
        return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line and line[:1].isupper())

    def test_cli_flow(self):
        tmp = Path(self.tmp.name)
        r = self.aw("run", "current")
        self.assertEqual(self.kv(r)["RUN"], self.run, r.stderr)
        r = self.aw("task", "create", "--item", "W-0001", "--stage", "analyze", "--title", "완료 버튼 문구",
                    "--due", "2026-12-20")
        task = self.kv(r)["TASK"]
        self.assertEqual(self.aw("task", "start", task).returncode, 0)
        (tmp / "q.txt").write_text("\n".join([CARD, D1, D2]) + "\n", encoding="utf-8")
        qid = self.kv(self.aw("msg", "ask", task, "q.txt"))["QID"]
        r = self.aw("gates", "create", "--item", "W-0001", "--kind", "decision", "--question-file", "q.txt",
                    "--qid", qid)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = self.kv(r)
        self.assertEqual((out["DUPLICATE"], out["COUNT"]), ("no,no", "2"))
        r = self.aw("gates", "create", "--item", "W-0001", "--kind", "decision", "--question-file", "q.txt",
                    "--qid", qid)
        self.assertEqual(self.kv(r)["DUPLICATE"], "yes,yes")
        r = self.aw("gates", "list")
        self.assertIn("SLOTS judgment=1/5 waiting_tasks=0", r.stdout)
        self.assertIn("NEXT: group=1 item=W-0001 questions=D-1,D-2", r.stdout)
        r = self.aw("gates", "next")
        self.assertIn("CARD why_ask", r.stdout)
        g1, g2 = out["GATE"].split(",")
        self.assertEqual(self.kv(self.aw("gates", "resolve", g1, "2"))["BUNDLE_DONE"], "no")
        res = self.kv(self.aw("gates", "resolve", g2, "1"))
        self.assertEqual(res["ANSWER"], "D-1: 2 / D-2: 1")
        r = self.aw("gates", "resolve", g2, "2")
        self.assertEqual(r.returncode, 3)
        self.assertIn("ERROR=already-resolved", r.stdout)
        self.assertEqual(self.aw("msg", "reply", qid, res["ANSWER"]).returncode, 0)
        r = self.aw("task", "update", task, "title=x")
        self.assertEqual(r.returncode, 2)
        (tmp / "done.txt").write_text("DONE plan\n", encoding="utf-8")
        self.assertEqual(self.kv(self.aw("msg", "done", task, "done.txt"))["OUTCOME"], "succeeded")
        r = self.aw("task", "update", task, "status=ready")
        self.assertEqual(r.returncode, 3)
        r = self.aw("slots")
        self.assertEqual(self.kv(r)["USED"], "0")
        r = self.aw("run", "use", self.run)
        self.assertEqual(self.kv(r)["GENERATION"], "2")

    def test_cli_task_create_writes_task_line(self):
        tmp = Path(self.tmp.name)
        spec = tmp / "spec.txt"
        spec.write_text(launch(), encoding="utf-8")
        r = self.aw("task", "create", "--item", "W-0001", "--stage", "analyze", "--spec", str(spec))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = self.kv(r)
        self.assertEqual(out["SPEC"], str(spec))
        self.assertIn(f"TASK: {out['TASK']}", spec.read_text(encoding="utf-8"))
        bad = tmp / "bad.txt"
        bad.write_text("ROUTE: standard\nKEY: W-0002\n", encoding="utf-8")
        r = self.aw("task", "create", "--item", "W-0002", "--stage", "analyze", "--spec", str(bad))
        self.assertEqual(r.returncode, 2)
        self.assertIn("ERROR=invalid-spec", r.stdout)
        self.assertNotIn("TASK:", bad.read_text(encoding="utf-8"))
        q = tmp / "env.txt"
        q.write_text("environment W-0003 intake — 작업 공간을 만들지 못했다. 사람이 풀어야 이어 갑니다.\n", encoding="utf-8")
        r = self.aw("gates", "create", "--item", "W-0003", "--kind", "environment", "--stage", "intake",
                    "--question-file", str(q), "--context", "intake")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.aw("gates", "next")
        self.assertIn("1) fix-myself", r.stdout)
        self.assertNotIn("skip", r.stdout)


if __name__ == "__main__":
    unittest.main()
