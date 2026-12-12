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
        path = Path(self.prof["paths"]["state_dir"]) / "board-decisions" / self.run / f"{gate}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "id": "board-request", "project": self.prof["project"]["name"], "run": self.run,
                "gate": gate, "kind": kind, "choice": choice, "reason": reason}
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
