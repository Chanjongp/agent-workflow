"""생존 감시(aw health) 테스트: 발견 다섯 가지와 끝 줄. 모든 파일은 임시 폴더 안에 쓴다."""

import json
import os
import subprocess
import unittest
from unittest import mock

from test_backend_inline import AW, APPROVAL, D1, BackendTestBase

from awf import health, state
from awf.tracker_local import LocalTracker


class HealthTest(BackendTestBase):
    def at(self, when):
        return mock.patch.dict(os.environ, {"AW_NOW": when})

    def kinds(self, out):
        return [(f["kind"], f["id"]) for f in out["findings"]]

    def test_ok_when_nothing_is_old(self):
        self.started_task()
        out = health.check(self.prof, self.b)
        self.assertEqual((out["health"], out["count"]), ("ok", 0))

    def test_stalled_and_waiting_runner(self):
        task, worker = self.started_task(retry_of="task-0099")
        waiting, _ = self.started_task(item="W-0002")
        self.b.msg_ask(D1, task=waiting)
        with self.at("2026-12-09T10:15:00+09:00"):
            self.assertEqual(self.kinds(health.check(self.prof, self.b)), [("UNGATED_ASK", "ask-0001")])
        with self.at("2026-12-09T10:30:00+09:00"):
            out = health.check(self.prof, self.b)
        self.assertEqual(self.kinds(out), [("STALLED", task), ("UNGATED_ASK", "ask-0001")])
        stalled = out["findings"][0]
        self.assertEqual((stalled["worker"], stalled["retry_of"], stalled["item"]), (worker, "task-0099", "W-0001"))
        self.assertTrue(health.line(stalled).startswith(f"STALLED {task} item=W-0001 "))

    def test_unreplied_bundle(self):
        task, _ = self.started_task()
        qid, (g1, g2) = self.ask_gates(task)
        self.b.gate_resolve(g1, "1")
        self.assertEqual(self.kinds(health.check(self.prof, self.b)), [])
        ans = self.b.gate_resolve(g2, "2")["ANSWER"]
        out = health.check(self.prof, self.b)
        self.assertEqual(self.kinds(out), [("ANSWER_UNSENT", g1)])
        self.assertEqual((out["findings"][0]["qid"], out["findings"][0]["gates"]), (qid, f"{g1},{g2}"))
        self.b.msg_reply(qid, ans)
        self.assertEqual(health.check(self.prof, self.b)["health"], "ok")

    def test_supervisor_hold_does_not_replace_runner_state(self):
        from awf import progress
        key = "W-0002"
        state.init(self.prof, key, route="standard", title="문구")
        state.set_values(self.prof, key, [("stage", "security"), ("status", "waiting")])
        task = self.b.task_create(item=key, stage="merge", change="C-0001")["TASK"]
        text = "merge W-0002 C-0001 — 검사를 통과했습니다. 판정해 주세요."
        gate = self.b.gate_create(self.b.build_gates(item=key, kind="merge", text=text, task=task)[0])["GATE"]
        self.assertEqual(progress.snapshot(self.b, key, self.run)["current"], ["merge/pending"])
        self.b.gate_resolve(gate, "hold")
        self.b.task_update(task, status="blocked", result="hold")
        out = progress.snapshot(self.b, key, self.run)
        self.assertEqual(out["current"], ["merge/blocked/hold"])
        self.assertEqual(out["history"][0]["resolution"], "hold")
        self.assertEqual(out["runner"]["stage"], "security")
        self.assertEqual(state.read(self.prof, key)["status"], "waiting")

    def test_unavailable_change_is_a_finding(self):
        self.b.task_create(item="W-0002", stage="security", change="57")
        self.prof["tracker"]["kind"] = "github"
        with mock.patch.object(health, "open_tracker") as opened:
            opened.return_value.change_status.return_value = {"STATE": "unknown"}
            out = health.check(self.prof, self.b)
            opened.return_value.change_status.assert_called_once_with("57")
        self.assertEqual(self.kinds(out), [("CHANGE_UNCHECKED", "57")])
        self.assertEqual(out["health"], "findings")

    def test_merged_and_closed_changes(self):
        t = LocalTracker(self.prof)
        merged = t._create("change", {"item": "W-0002", "key": "W-0002", "status": "merged",
                                      "merged_at": "2026-12-09T09:00:00+09:00"}, "본문\n")
        closed = t._create("change", {"item": "W-0003", "key": "W-0003", "status": "closed"}, "본문\n")
        sec = self.b.task_create(item="W-0002", stage="security", change=merged)["TASK"]
        merge_task = self.b.task_create(item="W-0003", stage="merge")["TASK"]
        q = f"merge W-0003 {closed} — CI · 리뷰 · 보안 확인을 통과했습니다. rebase 로 머지한 뒤 판정해 주세요."
        gate = self.b.gate_create(self.b.build_gates(item="W-0003", kind="merge", text=q, task=merge_task)[0])["GATE"]
        appr = self.b.task_create(item="W-0004", stage="approval")["TASK"]
        self.b.gate_create(self.b.build_gates(item="W-0004", kind="approval", text=APPROVAL.replace("W-0002", "W-0004"),
                                              task=appr)[0])
        out = health.check(self.prof, self.b)
        self.assertEqual(self.kinds(out), [("MERGED_OPEN", sec), ("CLOSED_OPEN", merge_task)])
        self.assertEqual(out["findings"][1]["gate"], gate)
        self.assertEqual(out["findings"][0]["merged_at"], "2026-12-09T09:00:00+09:00")
        self.b.task_update(sec, status="completed", result="merged")
        self.assertEqual(self.kinds(health.check(self.prof, self.b)), [("CLOSED_OPEN", merge_task)])

    def test_finished_runner_without_next_task_or_gate(self):
        item = "W-0012"
        task, _ = self.started_task(item=item)
        state.init(self.prof, item, "standard", run_key=task)
        state.set_values(self.prof, item, [("stage", "checks"), ("status", "waiting")], run_key=task)
        self.b.msg_worker_done("DONE\n", task=task)
        # 감독이 보고를 이미 읽었고 이 Run 에 열린 Task 가 없어도 찾는다.
        self.b.msg_inbox(run=self.run, to="coordinator", mark_handled=True)
        out = health.check(self.prof, self.b)
        self.assertEqual(self.kinds(out), [("FOLLOWUP_MISSING", task)])
        self.assertEqual((out["findings"][0]["item"], out["findings"][0]["stage"]), (item, "checks"))

        card = (f"STAGE: ship {item}\nCARD done | 검사 통과\nCARD why_ask | 출고 승인 필요\n"
                "CARD evidence | msg-0010\nCARD rollbacks | 0 · handoff 0")
        row = self.b.build_gates(item=item, kind="continuation", text="검사를 마친 변경을 출고할까요?",
                                 stage="ship", card=card)[0]
        gate = self.b.gate_create(row, op_key=f"continuation:{task}")["GATE"]
        self.assertEqual(self.b.gate_create(row, op_key=f"continuation:{task}")["GATE"], gate)
        self.assertEqual(self.b.gate_list()[0]["options"], ["proceed", "defer"])
        self.assertEqual(self.b.slots()["USED"], 0)
        self.assertEqual(self.kinds(health.check(self.prof, self.b)), [])

        self.started_task(item=item)
        self.assertEqual(self.b.gate_resolve(gate, "1")["ANSWER"], "proceed")
        self.assertEqual(self.kinds(health.check(self.prof, self.b)), [])

    def test_finished_item_and_separate_runner_do_not_need_followup(self):
        for item in ("W-0008", "W-0009"):
            task, _ = self.started_task(item=item)
            self.b.msg_worker_done("DONE plan\n", task=task)
            if item == "W-0008":
                state.init(self.prof, item, "standard", run_key=task)
                state.done(self.prof, item, run_key=task)
            else:
                state.init(self.prof, item, "standard", run_key="manual")
        self.assertEqual(self.kinds(health.check(self.prof, self.b)), [])

    def test_prepared_approval_without_gate_is_found_until_held(self):
        item = "W-0013"
        task, _ = self.started_task(item=item, stage="analyze")
        state.init(self.prof, item, "standard", run_key=task)
        self.b.msg_worker_done("DONE plan\n", task=task)
        approval = self.b.task_create(item=item, stage="approval")["TASK"]
        self.assertEqual(self.kinds(health.check(self.prof, self.b)), [("FOLLOWUP_MISSING", task)])
        self.b.task_update(approval, result="hold — 다음 검토까지 보류")
        self.assertEqual(self.kinds(health.check(self.prof, self.b)), [])

    def test_cli_lines_and_json(self):
        task, _ = self.started_task()
        env = {**os.environ, "AW_PROFILE": str(self.profile_path), "AW_SESSION": "s-1",
               "AW_NOW": "2026-12-09T11:00:00+09:00"}
        r = subprocess.run([*AW, "health"], capture_output=True, text=True, cwd=self.tmp.name, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertTrue(lines[0].startswith(f"STALLED {task} "))
        self.assertEqual(lines[-1], "HEALTH=findings 1")
        r = subprocess.run([*AW, "health", "--json"], capture_output=True, text=True, cwd=self.tmp.name, env=env)
        data = json.loads(r.stdout)
        self.assertEqual((data["health"], data["count"], data["findings"][0]["kind"]), ("findings", 1, "STALLED"))
        self.b.msg_worker_done("DONE plan\n", task=task)
        r = subprocess.run([*AW, "health"], capture_output=True, text=True, cwd=self.tmp.name, env=env)
        self.assertEqual(r.stdout.strip(), "HEALTH=ok")


class WatchTest(BackendTestBase):
    def watch(self, make=None, **kw):
        lines = []
        kw.setdefault("interval", 600)
        kw.setdefault("max_minutes", 30)
        ticks = iter(range(0, 100000, 600))
        value = health.watch(self.prof, make or (lambda: self.b), out=lines.append, sleep=lambda s: None,
                             clock=lambda: next(ticks), is_watch=lambda pid: False, **kw)
        return value, lines

    def test_found_once_then_timeout(self):
        task, _ = self.started_task()
        with mock.patch.dict(os.environ, {"AW_NOW": "2026-12-09T11:00:00+09:00"}):
            value, lines = self.watch()
            self.assertEqual(value, "found")
            self.assertTrue(lines[0].startswith(f"STALLED {task} "))
            self.assertEqual(lines[-1], "HEALTH_WATCH=found")
            seen = json.loads((health.watch_dir(self.prof) / "seen.json").read_text(encoding="utf-8"))
            self.assertIn(f"STALLED {task}", seen)
            value, lines = self.watch()
        self.assertEqual((value, lines), ("timeout", ["HEALTH_WATCH=timeout"]), "이미 알린 발견은 다시 알리지 않는다")
        self.assertFalse((health.watch_dir(self.prof) / "watch.pid").exists(), "끝나면 잠금 파일을 지운다")

    def test_not_coordinator_after_handover(self):
        calls = {"n": 0}

        def make():
            calls["n"] += 1
            return self.b if calls["n"] < 3 else self.other()

        self.other().run_use(self.run)  # s-2 가 넘겨받는다. s-1 의 run current 는 이제 none
        value, _ = self.watch(make=lambda: self.b)
        self.assertEqual(value, "timeout", "시작 때 코디네이터가 아니면 확인하지 않는다")
        self.b.run_use(self.run)
        value, lines = self.watch(make=make)
        self.assertEqual((value, lines[-1]), ("not-coordinator", "HEALTH_WATCH=not-coordinator"))

    def test_errors_end_watch(self):
        from awf.backend_base import BackendError

        class Broken:
            def run_current(self):
                raise BackendError(1, "source", "읽지 못했다")

        with mock.patch("sys.stderr"):
            value, lines = self.watch(make=Broken)
        self.assertTrue(value.startswith("error "), value)
        self.assertTrue(lines[-1].startswith("HEALTH_WATCH=error "))

    def test_looks_like_watch(self):
        aw = "/home/u/agent-workflow/bin/aw"
        self.assertTrue(health.looks_like_watch(f"/usr/bin/python3 {aw} health --watch --interval 300"))
        self.assertTrue(health.looks_like_watch(
            f"/opt/homebrew/Cellar/python@3.11/Frameworks/Python.framework/Versions/3.11/Resources/Python.app/"
            f"Contents/MacOS/Python {aw} health --watch"), "macOS python 은 대문자로 보인다")
        self.assertFalse(health.looks_like_watch(f"/bin/zsh -c python3 {aw} health --watch"))
        self.assertFalse(health.looks_like_watch(f"/usr/bin/python3 {aw} health"))

    def test_take_lock_signals_only_watch_process(self):
        lock = health.watch_dir(self.prof) / "watch.pid"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("424242", encoding="utf-8")
        with mock.patch("os.kill") as kill:
            health.take_lock(self.prof, is_watch=lambda pid: False)
            kill.assert_not_called()
            lock.write_text("424242", encoding="utf-8")
            health.take_lock(self.prof, is_watch=lambda pid: pid == 424242)
            kill.assert_called_once()
        self.assertEqual(lock.read_text(encoding="utf-8"), str(os.getpid()))
        health.release_lock(lock)
        self.assertFalse(lock.exists())

    def test_cli_watch_found(self):
        task, _ = self.started_task()
        env = {**os.environ, "AW_PROFILE": str(self.profile_path), "AW_SESSION": "s-1",
               "AW_NOW": "2026-12-09T11:00:00+09:00"}
        r = subprocess.run([*AW, "health", "--watch", "--interval", "1", "--max-minutes", "1"], capture_output=True,
                           text=True, cwd=self.tmp.name, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "HEALTH_WATCH=found")
        self.assertTrue(r.stdout.startswith(f"STALLED {task} "))


if __name__ == "__main__":
    unittest.main()
