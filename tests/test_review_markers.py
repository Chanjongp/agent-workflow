"""R 게이트의 리뷰 회차 · 출처 표지(ADR 0035) 테스트: 카드 줄 · 카드 명령 · 게이트 칸 · 게이트 eval 특징.

모든 파일은 임시 폴더에 쓴다. 예시는 가상의 할 일 앱이다.
"""

import datetime
import json
import unittest

import _path  # noqa: F401
from awf import adapters, evalset
from awf.contracts import gate
from test_backend_inline import BackendTestBase
from test_runner import RunnerCase

R_LINE = ("R-2 | [test/Minor] tests/test_list.py:14 — 빈 목록 경계 테스트가 하나뿐이다 | 1) 경계 테스트 추가 / 2) 무시 "
          "| 1 | 경계가 두 개다 | 1 → 테스트 1개 추가 / 2 → 그대로")
D_LINE = "D-1 | 문구를 바꿀까 | 1) 바꾼다 / 2) 둔다 | 1 | 사용자가 헷갈린다 | 1 → 문구 1개 / 2 → 그대로"
CARD = ("STAGE: ship W-0001 할 일 목록이 비었을 때 안내\nCARD done | 리뷰 2회차를 받았다\nCARD why_ask | 안이 둘이다\n"
        "CARD evidence | C-0004\nCARD rollbacks | review=1 · handoff 0\n")


class CardLineTest(unittest.TestCase):
    def test_review_line_on_r_card(self):
        text = CARD + "CARD review | round=2 · origin=review\n" + R_LINE + "\n"
        self.assertEqual(gate.validate_card(text), [])
        self.assertEqual(gate.review_marker(text), {"review_round": 2, "origin": "review"})

    def test_mixed_r_and_d_card_and_unverified_are_valid(self):
        mixed = CARD + "CARD review | round=2 · origin=review\n" + R_LINE + "\n" + D_LINE + "\n"
        self.assertEqual(gate.validate_card(mixed), [])
        unknown = CARD + "CARD review | unverified\n" + R_LINE + "\n"
        self.assertEqual(gate.validate_card(unknown), [])
        self.assertEqual(gate.review_marker(unknown), {})

    def test_bad_value_and_non_r_card_are_rejected(self):
        bad = CARD + "CARD review | round=0 · origin=pr\n" + R_LINE + "\n"
        self.assertTrue(any("CARD review 꼴" in e for e in gate.validate_card(bad)))
        self.assertEqual(gate.review_marker(bad), {})
        on_d = CARD + "CARD review | round=1 · origin=review\n" + D_LINE + "\n"
        self.assertTrue(any("R 질문을 담은" in e for e in gate.validate_card(on_d)))

    def test_order_after_auto_handled(self):
        text = CARD + "CARD review | round=2 · origin=review\nCARD auto_handled | R-1 applied\n" + R_LINE + "\n"
        self.assertTrue(any("순서" in e for e in gate.validate_card(text)))

    def test_record_fields_only_on_review_gates(self):
        rec = {"id": "gate-0001", "kind": "decision", "source": "worker", "item": "W-0001", "stage": "analyze",
               "qid": "ask-0001", "question_id": "D-1", "task": "task-0001",
               "question": "decision W-0001 D-1 문구를 바꿀까", "options": ["바꾼다", "둔다"], "recommend": 1,
               "created_at": "2026-12-09T10:00:00+09:00", "status": "pending", "review_round": 2}
        self.assertTrue(any("review 게이트에만" in e for e in gate.validate_record(rec)))


class CardCommandTest(RunnerCase):
    def test_card_command_writes_review_line(self):
        out = self.ok("card", self.key, "--stage", "ship", "--done", "리뷰 2회차", "--why", "안이 둘이다",
                      "--evidence", "C-0004", "--auto", "CARD auto_handled | R-1 applied",
                      "--review-round", "2", "--origin", "review")
        self.assertEqual(out.splitlines()[-2:], ["CARD auto_handled | R-1 applied", "CARD review | round=2 · origin=review"])
        self.assertEqual(gate.validate_card(out), [])
        code, _, err = self.aw("card", self.key, "--stage", "ship", "--review-round", "2")
        self.assertEqual(code, 2, err)

    def test_origin_alone_takes_round_from_state(self):
        self.ok("state", "set", self.key, "rollbacks.review=1")
        out = self.ok("card", self.key, "--stage", "ship", "--origin", "change-comment")
        self.assertEqual(out.splitlines()[-1], "CARD review | round=2 · origin=change-comment")


class GateFieldsTest(BackendTestBase):
    def test_build_gates_copies_marker_and_backend_keeps_it(self):
        task, _ = self.started_task(stage="run")
        text = CARD + "CARD review | round=2 · origin=change-comment\n" + R_LINE + "\n"
        qid = self.b.msg_ask(text, task=task)["QID"]
        row = self.b.build_gates(item="W-0001", kind="review", stage="ship", text=text, qid=qid)[0]
        self.assertEqual((row["review_round"], row["origin"]), (2, "change-comment"))
        gid = self.b.gate_create(row)["GATE"]
        stored = next(g for g in self.b.gate_list(status="all") if g["id"] == gid)
        self.assertEqual((stored["review_round"], stored["origin"]), (2, "change-comment"))
        self.b.gate_resolve(gid, "1")
        resolved = next(g for g in self.b.gate_list(status="resolved") if g["id"] == gid)
        r = evalset.features(resolved, ref_prefix="inline:x", readable=True, comment_followups={"W-0001": 0})
        self.assertEqual((r["round"], r["origin"]), (2, "change-comment"))

    def test_mixed_question_marks_only_the_review_gate(self):
        task, _ = self.started_task(stage="run")
        text = CARD + "CARD review | round=3 · origin=review\n" + R_LINE + "\n" + D_LINE + "\n"
        qid = self.b.msg_ask(text, task=task)["QID"]
        r_row = self.b.build_gates(item="W-0001", kind="review", stage="ship", text=text, qid=qid, question_id="R-2")[0]
        d_row = self.b.build_gates(item="W-0001", kind="decision", stage="ship", text=text, qid=qid, question_id="D-1")[0]
        self.assertEqual((r_row["review_round"], r_row["origin"]), (3, "review"))
        self.assertNotIn("review_round", d_row)
        self.assertEqual(self.b.gate_create(r_row)["EXISTING"], "no")
        self.assertEqual(self.b.gate_create(d_row)["EXISTING"], "no")

    def test_without_marker_fields_stay_empty(self):
        task, _ = self.started_task(stage="run")
        text = CARD + R_LINE + "\n"
        qid = self.b.msg_ask(text, task=task)["QID"]
        row = self.b.build_gates(item="W-0001", kind="review", stage="ship", text=text, qid=qid)[0]
        self.assertNotIn("review_round", row)
        gid = self.b.gate_create(row)["GATE"]
        stored = next(g for g in self.b.gate_list(status="all") if g["id"] == gid)
        self.assertIsNone(stored.get("review_round"))


class OrcaRecordTest(unittest.TestCase):
    def test_orca_gate_mark_keeps_fields(self):
        orca = adapters.load("orchestrator", "orca")
        b = orca.OrcaBackend.__new__(orca.OrcaBackend)
        b.tz = datetime.timezone.utc
        meta = {"kind": "review", "source": "worker", "item": "W-0001", "stage": "ship", "qid": "ask-0001",
                "question_id": "R-2", "options": ["경계 테스트 추가", "무시"], "recommend": 1,
                "review_round": 3, "origin": "change-comment", "created_at": "2026-12-10T09:00:00+09:00"}
        holders = {"t-1": {"id": "t-1", "spec": "게이트\n\n<!-- aw:gate " + json.dumps(meta, ensure_ascii=False) + " -->\n"}}
        raw = {"id": "g-1", "task_id": "t-1", "status": "resolved", "resolution": "1",
               "resolved_at": "2026-12-10T00:10:00Z"}
        rec = b._gate_rec(raw, "run-1", holders, {})
        self.assertEqual((rec["review_round"], rec["origin"], rec["resolution"]), (3, "change-comment", "1"))


if __name__ == "__main__":
    unittest.main()
