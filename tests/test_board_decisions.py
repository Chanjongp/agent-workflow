"""보드 판정을 감독 CLI에서 기록하고 재개하는 흐름."""

import json
import os
import subprocess
from pathlib import Path

from test_backend_inline import AW, BackendTestBase

from awf import board_decisions, health


class BoardDecisionTest(BackendTestBase):
    def record(self, kind, choice, reason, stage):
        item = "W-0002"
        card = (f"STAGE: {stage} {item}\nCARD done | 검사 완료\nCARD why_ask | 사용자 판정\n"
                "CARD evidence | 보고 위치\nCARD rollbacks | 0 · handoff 0")
        row = self.b.build_gates(item=item, kind=kind, text="계속할까요?", stage=stage, card=card)[0]
        gate = self.b.gate_create(row)["GATE"]
        return self.save(gate, kind, choice, reason, row["options"])

    def save(self, gate, kind, choice, reason, options):
        path = Path(self.prof["paths"]["state_dir"]) / "board-decisions" / self.run / f"{gate}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "id": "board-request", "project": self.prof["project"]["name"], "run": self.run,
                "gate": gate, "kind": kind, "choice": choice, "reason": reason}
        if choice == "others":
            data["options"] = options
        path.write_text(json.dumps(data), encoding="utf-8")
        return gate, path, data

    def cli(self, *args, session="s-1"):
        env = {**os.environ, "AW_PROFILE": str(self.profile_path), "AW_SESSION": session}
        return subprocess.run([*AW, "gates", *args], capture_output=True, text=True, cwd=self.tmp.name, env=env)

    def test_records_revision_reason_and_can_resume_completed_resolution(self):
        gate, path, data = self.record("approval", "revise-plan", "빈 화면 기준을 계획에 추가", "approval")
        request = data["id"]
        self.assertEqual(health.check(self.prof, self.b)["findings"][0]["kind"], "BOARD_DECISION")
        listed = self.cli("requests", "--run", self.run)
        self.assertEqual(json.loads(listed.stdout)[0]["status"], "pending")
        denied = self.cli("apply-request", "--run", self.run, gate, request, session="other")
        self.assertEqual(denied.returncode, 3)
        applied = self.cli("apply-request", "--run", self.run, gate, request)
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        self.assertEqual(self.b.gate_list(status="resolved")[0]["resolution"], f"revise-plan: {data['reason']}")
        self.assertIn("APPLIED=already", self.cli("apply-request", "--run", self.run, gate, request).stdout)
        self.assertEqual(json.loads(self.cli("requests").stdout)[0]["status"], "resolved")
        self.assertEqual(self.cli("acknowledge", "--run", self.run, gate, request).returncode, 0)
        self.assertFalse(path.exists())
        self.assertEqual(json.loads((path.parent / "handled" / f"{request}.json").read_text())["reason"], data["reason"])

    def test_defer_keeps_the_gate_pending(self):
        gate, _path, data = self.record("continuation", "defer", "다음 검토 때 다시 확인", "ship")
        self.assertIn("APPLIED=deferred", self.cli("apply-request", "--run", self.run, gate, data["id"]).stdout)
        self.assertEqual(self.cli("acknowledge", "--run", self.run, gate, data["id"]).returncode, 0)
        self.assertEqual([g["id"] for g in self.b.gate_list()], [gate])
        self.assertEqual(board_decisions.pending(self.prof, self.run), [])

    def test_others_on_supervisor_gate_never_becomes_approval(self):
        gate, path, data = self.record("approval", "others", "1", "approval")
        self.assertEqual(json.loads(self.cli("requests").stdout)[0]["reason"], "1")
        self.assertIn("APPLIED=review", self.cli("apply-request", "--run", self.run, gate, data["id"]).stdout)
        self.assertEqual([g["id"] for g in self.b.gate_list()], [gate])
        self.assertEqual(self.cli("acknowledge", "--run", self.run, gate, data["id"]).returncode, 0)
        self.assertFalse(path.exists())
        self.assertEqual([g["id"] for g in self.b.gate_list()], [gate])

    def test_worker_others_returns_bundle_once_and_can_recover_before_reply(self):
        task, _ = self.started_task()
        qid, (first, last) = self.ask_gates(task)
        gates = {g["id"]: g for g in self.b.gate_list()}
        def apply(gate):
            return self.cli("apply-request", "--run", self.run, gate, "board-request").stdout

        self.save(first, "decision", "others", "새 문구를 한 줄로 줄인다", gates[first]["options"])
        self.assertIn("BUNDLE_DONE=no", apply(first))
        self.save(last, "decision", "others", gates[last]["options"][1], gates[last]["options"])
        expected = "D-1: 새 문구를 한 줄로 줄인다 / D-2: 2"
        for output in (apply(last), apply(last)):
            self.assertIn("BUNDLE_DONE=yes", output)
            self.assertIn(f"QID={qid}", output)
            self.assertIn(f"ANSWER={expected}", output)
        self.b.msg_reply(qid, expected)
        for gate in (first, last):
            output = apply(gate)
            self.assertIn("ANSWERED=yes", output)
            self.assertNotIn("ANSWER=", output)

    def test_invalid_and_stale_others_requests_do_not_resolve_gates(self):
        gate, path, data = self.record("security", "others", "추가 확인", "security")
        for fields in ({"reason": "  "}, {"reason": "x" * 501}, {"reason": "x\0"}, {"kind": "unknown"},
                       {"options": None}, {"options": ["ok", 1]}):
            path.write_text(json.dumps({**data, **fields}), encoding="utf-8")
            self.assertEqual(board_decisions.pending(self.prof, self.run), [])
        path.write_text(json.dumps({**data, "options": list(reversed(data["options"]))}), encoding="utf-8")
        self.assertEqual(json.loads(self.cli("requests").stdout)[0]["status"], "stale")
        self.assertEqual(self.cli("apply-request", "--run", self.run, gate, data["id"]).returncode, 3)
        self.assertEqual([g["id"] for g in self.b.gate_list()], [gate])

    def test_ambiguous_free_text_goes_to_supervisor_review(self):
        numeric = {"kind": "input", "options": ["줄이기", "1"], "choice": "others"}
        self.assertIsNone(board_decisions.resolution({**numeric, "reason": "1"}))
        self.assertEqual(board_decisions.resolution({**numeric, "reason": "2"}), "2")
        for text in ("1 / D-2: 2", "첫 줄\n둘째 줄", "100", "²"):
            self.assertIsNone(board_decisions.resolution({
                "kind": "input", "options": ["한 줄", "두 줄"], "choice": "others", "reason": text,
            }))

    def test_runner_standard_question_takes_only_option_numbers(self):
        for kind in board_decisions.NUMBERED_KINDS:
            request = {"kind": kind, "options": ["once-more", "stop"], "choice": "others"}
            self.assertEqual(board_decisions.resolution({**request, "reason": "stop"}), "2")
            self.assertEqual(board_decisions.resolution({**request, "reason": " 1 "}), "1")
            self.assertIsNone(board_decisions.resolution({**request, "reason": "중단하고 원인만 남겨 주세요"}))
            gate = {"kind": kind, "options": request["options"], "status": "pending"}
            pending = {**request, "gate": "g-1", "reason": "중단하고 원인만 남겨 주세요"}
            self.assertEqual(board_decisions.gate_status(pending, {"g-1": gate}), "pending")
