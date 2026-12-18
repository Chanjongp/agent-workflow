import datetime
import json
import unittest

from _awcli import AwCase

from awf import metrics

UTC = datetime.timezone.utc
HEAD = "| time | stage | status | summary | writes | next |\n| --- | --- | --- | --- | --- | --- |\n"


def row(time, stage, status, nxt="-"):
    return {"time": time, "stage": stage, "status": status, "summary": "-", "writes": "-", "next": nxt}


class StageSecondsTest(unittest.TestCase):
    start = datetime.datetime(2026, 12, 9, 10, 0, 30, tzinfo=UTC)

    def test_gap_goes_to_row_stage_and_wait_after_gate(self):
        rows = [row("2026-12-09 10:00", "intake", "start"),
                row("2026-12-09 10:20", "analyze", "needs_decision", "decision 게이트"),
                row("2026-12-09 11:20", "analyze", "done", "approval 게이트"),
                row("2026-12-09 11:50", "implement", "start"),
                row("2026-12-09 12:10", "implement", "done", "checks")]
        stages, wait = metrics.stage_seconds(rows, self.start, UTC)
        self.assertEqual(stages, {"intake": 0, "analyze": 1200, "implement": 1200})
        self.assertEqual(wait, 3600 + 1800)

    def test_short_time_takes_previous_year_and_wraps(self):
        rows = [row("12-31 23:00", "implement", "start"), row("01-01 01:00", "implement", "done")]
        start = datetime.datetime(2026, 12, 31, 22, 0, tzinfo=UTC)
        self.assertEqual(metrics.stage_seconds(rows, start, UTC), ({"implement": 3600 + 7200}, 0))

    def test_human_turn_in_next_is_wait(self):
        rows = [row("2026-12-09 10:00", "implement", "failed", "사람이 직접 이어 감"),
                row("2026-12-09 12:00", "analyze", "start")]
        self.assertEqual(metrics.stage_seconds(rows, self.start, UTC), ({"implement": 0}, 7200))

    def test_dst_boundary_uses_elapsed_time(self):
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("America/New_York")
        rows = [row("2026-10-31 23:00", "implement", "start"), row("2026-11-01 03:00", "implement", "done")]
        start = datetime.datetime(2026, 10, 31, 23, 0, tzinfo=tz)
        self.assertEqual(metrics.stage_seconds(rows, start, tz), ({"implement": 18000}, 0))

    def test_unreadable_time_is_skipped(self):
        rows = [row("어제", "implement", "start"), row("2026-12-09 10:10", "implement", "done")]
        self.assertEqual(metrics.stage_seconds(rows, self.start, UTC), ({"implement": 600}, 0))


class GateMetricsTest(unittest.TestCase):
    def test_overlapping_gates_wait_once(self):
        rows = [{"kind": "decision", "created_at": "2026-12-09T10:00:00+00:00", "resolved_at": "2026-12-09T11:00:00+00:00"},
                {"kind": "decision", "created_at": "2026-12-09T10:30:00+00:00", "resolved_at": "2026-12-09T11:30:00+00:00"},
                {"kind": "merge", "created_at": "2026-12-09T13:00:00+00:00", "resolved_at": "2026-12-09T13:10:00+00:00"},
                {"kind": "review", "created_at": "2026-12-09T14:00:00+00:00", "resolved_at": None}]
        out = metrics.gate_metrics(rows)
        self.assertEqual((out["count"], out["wait_s"]), (4, 5400 + 600))
        self.assertEqual(out["by_kind"], {"decision": 2, "merge": 1, "review": 1})
        self.assertEqual(out["waits_s"], {"decision": [3600, 3600], "merge": [600]})

    def test_naive_time_is_not_compared(self):
        rows = [{"kind": "merge", "created_at": "2026-12-09T10:00:00", "resolved_at": "2026-12-09T11:00:00+00:00"}]
        self.assertIsNone(metrics.gate_metrics(rows)["wait_s"])

    def test_no_resolved_gate_is_unmeasured(self):
        self.assertIsNone(metrics.gate_metrics([])["wait_s"])


class MetricsCliTest(AwCase):
    def setUp(self):
        super().setUp()
        self.ok("state", "init", "W-0004", "--route", "standard", "--title", "로그인 실패 안내 문구")
        self.ok("state", "init", "W-0005", "--route", "direct", "--title", "할 일 정렬 문구")

    def collect(self, *args) -> dict:
        return json.loads(self.ok("metrics", *args, "--json"))

    def test_reask_is_counted_per_stage(self):
        bad = self.write("bad.md", "STATUS: partial\nSTAGE: implement\n")
        for _ in range(2):
            self.assertEqual(self.aw("report", "apply", "W-0004", bad)[0], 1)
        self.assertEqual(self.aw("report", "apply", "W-0004", bad, "--stage", "ship")[0], 1)
        data = json.loads(self.state_file("W-0004").read_text(encoding="utf-8"))
        self.assertEqual(data["reasks"], {"implement": 2, "ship": 1})
        self.assertEqual(self.ok("validate", "state", self.state_file("W-0004")).strip()[:2], "OK")
        out = self.collect()
        by_key = {i["key"]: i for i in out["items"]}
        self.assertEqual(by_key["W-0004"]["reask_total"], 3)
        self.assertIsNone(by_key["W-0005"]["reask_total"])  # 칸이 없으면 0 이 아니라 미측정
        self.assertEqual((out["summary"]["reask_measured_items"], out["summary"]["reask_total"]), (1, 3))

    def test_triage_reask_is_counted(self):
        line = "R-1 | src/x.py — 머리 없음 | 1) 반영 / 2) 무시 | 1 | 근거 | 1 → 고친다 / 2 → 그대로\n"
        out = self.kv(self.ok("triage", "W-0004", self.write("r.md", line)))
        self.assertEqual(out["NEXT"], "reask")
        data = json.loads(self.state_file("W-0004").read_text(encoding="utf-8"))
        self.assertEqual(data["reasks"], {"triage": 1})

    def test_triage_by_other_run_is_not_counted_and_still_answers(self):
        self.ok("state", "resume", "W-0004", "--run-key", "task-1", "--force")
        line = "R-1 | src/x.py — 머리 없음 | 1) 반영 / 2) 무시 | 1 | 근거 | 1 → 고친다 / 2 → 그대로\n"
        out = self.kv(self.ok("triage", "W-0004", self.write("r.md", line), "--run-key", "task-9"))
        self.assertEqual(out["NEXT"], "reask")
        self.assertNotIn("reasks", json.loads(self.state_file("W-0004").read_text(encoding="utf-8")))

    def test_report_reask_by_other_run_is_refused(self):
        self.ok("state", "resume", "W-0004", "--run-key", "task-1", "--force")
        bad = self.write("bad.md", "STATUS: partial\nSTAGE: implement\n")
        self.assertEqual(self.aw("report", "apply", "W-0004", bad, "--run-key", "task-9")[0], 3)

    def test_finished_item_lead_and_filters(self):
        self.ok("state", "done", "W-0005")
        path = self.state_file("W-0005")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["created_at"] = "2026-12-08T10:00:00+00:00"
        data["finished_at"] = "2026-12-08T11:00:00+00:00"
        data["updated_at"] = data["finished_at"]
        path.write_text(json.dumps(data), encoding="utf-8")
        out = self.collect()
        self.assertEqual((out["routes"]["direct"]["finished"], out["routes"]["direct"]["lead_s_median"]), (1, 3600))
        self.assertEqual(self.collect("--since", "2026-12-09")["summary"]["items"], 1)
        text = self.kv(self.ok("metrics"))
        self.assertEqual((text["DIRECT_FINISHED"], text["STANDARD_FINISHED"]), ("1", "0"))

    def test_broken_state_files(self):
        (self.root / "state" / "items" / "W-9.json").write_text("{", encoding="utf-8")
        (self.root / "state" / "items" / "W-8.json").write_text("[]", encoding="utf-8")
        self.assertEqual(self.collect()["summary"]["items"], 2)
        self.assertEqual(self.aw("metrics", "W-9")[0], 2)

    def test_gates_ledger_and_routes(self):
        self.ok("ledger", "add", "W-0004", "--stage", "analyze", "--status", "needs_decision",
                "--summary", "D-1 질문", "--next", "decision 게이트")
        snap = self.root / "state" / "eval" / "gates.jsonl"
        snap.parent.mkdir(parents=True)
        snap.write_text(json.dumps({"item": "W-0004", "kind": "decision", "created_at": "2026-12-09T10:00:00+00:00",
                                    "resolved_at": "2026-12-09T10:30:00+00:00"}) + "\n", encoding="utf-8")
        out = self.collect()
        self.assertTrue(out["gates_snapshot"])
        self.assertEqual(sorted(out["routes"]), ["direct", "standard"])
        item = next(i for i in out["items"] if i["key"] == "W-0004")
        self.assertEqual((item["gates"]["count"], item["gates"]["wait_s"]), (1, 1800))
        self.assertIsNone(item["lead_s"])  # 끝나지 않은 항목
        self.assertIsNone(item["tokens"])  # 사용량 기록 없음
        self.assertEqual(out["summary"]["gate_kinds"], {"decision": {"count": 1, "wait_s_median": 1800, "wait_s_sum": 1800}})
        self.assertIn("GATE_KIND decision | scope=all count=1 wait_s_median=1800 wait_s_sum=1800", self.ok("metrics"))
        self.assertEqual(self.collect("--route", "direct")["summary"]["items"], 1)
        self.assertEqual(self.collect("W-0004")["summary"]["items"], 1)

    def test_without_snapshot_gate_values_are_unmeasured(self):
        out = self.collect()
        self.assertFalse(out["gates_snapshot"])
        self.assertIsNone(out["items"][0]["gates"])
        text = self.kv(self.ok("metrics"))
        self.assertEqual((text["GATES_SNAPSHOT"], text["ITEMS"], text["GATE_WAIT_SHARE"]), ("no", "2", "-"))


if __name__ == "__main__":
    unittest.main()
