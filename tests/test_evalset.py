"""게이트 eval(ADR 0034) 테스트: 판정 정책 매개변수화 · 스냅숏 특징 · 권장 따름 · 재생 · 후보 풀 · 후보 기록 · CLI.

모든 파일은 임시 폴더에 쓴다. 게이트는 가상의 할 일 앱 예시다.
"""

import io
import json
import unittest
from unittest import mock

import _path  # noqa: F401
from _awcli import AwCase
from awf import evalset, runner
from awf.cli import eval as eval_cli

CARD = ("STAGE: ship W-0001 할 일 목록이 비었을 때 안내\nCARD done | 리뷰 1회차를 받았다\n"
        "CARD why_ask | 안이 둘이다\nCARD evidence | none\nCARD rollbacks | 0 · handoff 0")


def gate(i, qid="R-1", head="defect/Minor", options=("반영", "다르게 반영", "무시"), rec=1, res="1",
         item="W-0001", status="resolved", rnd=None, created="2026-12-01T10:00:00+09:00", run="run-20261201-1000"):
    kind = {"R": "review", "D": "decision", "Q": "input"}[qid[0]]
    mark = f"[{head}] " if qid.startswith("R-") and head else ""
    g = {"id": f"gate-{i:04d}", "kind": kind, "source": "worker", "item": item,
         "stage": "ship" if kind == "review" else "analyze", "qid": f"ask-{i:04d}", "question_id": qid,
         "task": "task-0001", "question": f"{kind} {item} {qid} {mark}src/todo/list.py:1 — 빈 목록 안내가 없다",
         "options": list(options), "recommend": rec, "outcomes": [f"결과 {n}" for n in range(1, len(options) + 1)],
         "card": CARD, "created_at": created, "status": status, "run": run}
    if status == "resolved":
        g.update({"resolution": res, "resolved_at": "2026-12-01T10:05:00+09:00"})
    if rnd is not None:
        g["review_round"] = rnd
    return g


def row(g, followups=None):
    return evalset.features(g, ref_prefix=f"inline:{g['run']}", readable=True,
                            comment_followups={"W-0001": 0} if followups is None else followups)


def question(cls="defect", sev="Minor", options=("plan-1", "plan-2", "ignore"), rec=1, outcomes="stated"):
    return {"cls": cls, "severity": sev, "options": list(options), "recommend": rec, "unclassified": False,
            "outcomes": outcomes}


class PolicyTest(unittest.TestCase):
    def test_default_policy_keeps_rule_4(self):
        self.assertEqual(runner._judge("R-1", question(), 1, 3, False), ("gate", "4"))
        self.assertEqual(runner._judge("R-1", question(options=("plan-1", "ignore")), 1, 3, False)[0], "auto_apply")

    def test_multi_plan_auto_opens_rule_4_only_for_listed_classes(self):
        policy = runner.TriagePolicy(multi_plan_auto=frozenset({"defect/Minor", "test/*"}))
        self.assertEqual(runner._judge("R-1", question(), 1, 3, False, policy)[0], "auto_apply")
        self.assertEqual(runner._judge("R-1", question(cls="test", sev="Major"), 1, 3, False, policy)[0], "auto_apply")
        self.assertEqual(runner._judge("R-1", question(cls="design"), 1, 3, False, policy), ("gate", "4"))
        self.assertEqual(runner._judge("R-1", question(rec=None), 1, 3, False, policy), ("gate", "4"))
        self.assertEqual(runner._judge("R-1", question(outcomes="unstated"), 1, 3, False, policy), ("gate", "4"))
        self.assertEqual(runner._judge("R-1", question(cls="security"), 1, 3, False, policy), ("gate", "3"))


class FeaturesTest(unittest.TestCase):
    def test_review_gate_features_have_no_text(self):
        r = row(gate(1))
        self.assertEqual((r["qtype"], r["cls"], r["severity"], r["n_plans"], r["ignore_options"]),
                         ("R", "defect", "Minor", 2, [3]))
        self.assertEqual((r["choice"], r["choice_kind"], r["follow_rec"], r["parse"], r["origin"]),
                         (1, "index", True, "full", "review"))
        self.assertEqual(r["latency_s"], 300)
        self.assertNotIn("빈 목록", json.dumps(r, ensure_ascii=False))

    def test_keep_like_options_are_marked(self):
        r = row(gate(1, options=("반영", "현재 동작 유지", "무시")))
        self.assertEqual((r["ignore_options"], r["keep_options"]), ([3], [2, 3]))
        self.assertNotIn("유지", json.dumps(r, ensure_ascii=False))

    def test_skips_pending_and_moved(self):
        self.assertIsNone(row(gate(1, status="pending")))
        self.assertIsNone(row(gate(1, res="moved -> run-20261202-0900 gate-0003")))

    def test_origin_unknown_when_item_has_comment_followups(self):
        self.assertEqual(row(gate(1), {"W-0001": 2})["origin"], "unknown")
        self.assertEqual(row(gate(1), {})["origin"], "unknown")

    def test_choice_parsing(self):
        opts = ["반영", "다르게 반영", "무시"]
        self.assertEqual(evalset.parse_choice("무시", opts), (3, "option_text"))
        self.assertEqual(evalset.parse_choice("다르게 반영 — 이름만 바꾼다", opts, legacy=True), (2, "option_prefix"))
        self.assertEqual(evalset.parse_choice("다르게 반영 — 이름만 바꾼다", opts), (None, "free"))
        self.assertEqual(evalset.parse_choice("무시하지 말고 2안으로", opts, legacy=True), (None, "free"))
        self.assertEqual(evalset.parse_choice("1 그리고 테스트도 더한다", opts), (1, "free"))
        self.assertEqual(evalset.parse_choice("", opts), (None, "empty"))
        self.assertEqual(evalset.parse_choice("9", opts), (None, "free"))

    def test_review_without_head_is_partial(self):
        self.assertEqual(row(gate(1, head=None))["parse"], "partial")

    def test_missing_outcomes_mean_unstated_for_backend_and_unknown_for_legacy(self):
        g = {**gate(1), "outcomes": None}
        self.assertTrue(row(g)["outcomes_unstated"])
        legacy = evalset.features(g, ref_prefix="stdin:old:r", readable=False, legacy=True)
        self.assertEqual((legacy["outcomes_unstated"], legacy["parse"]), (None, "partial"))
        rep = evalset.replay([row(g)], runner.TriagePolicy(multi_plan_auto=frozenset({"defect/*"})), 3)
        self.assertEqual(rep["verdicts"], {"gate": 1})

    def test_free_answer_without_number_is_counted(self):
        r = row(gate(1, res="둘 다 아니고 이름만 바꾼다"))
        self.assertEqual((r["choice"], r["choice_kind"], r["follow_rec"], r["parse"]), (None, "free", False, "full"))
        rep = evalset.replay([r], runner.TriagePolicy(multi_plan_auto=frozenset({"defect/*"})), 3)
        self.assertEqual((rep["auto"], rep["free"], rep["correct"]), (1, 1, 0))


class AggregateTest(unittest.TestCase):
    def test_wilson_lower_bound(self):
        self.assertAlmostEqual(evalset.wilson_lower(10, 10), 10 / (10 + 1.96 ** 2), places=4)
        self.assertEqual(evalset.wilson_lower(0, 0), 0.0)

    def test_agree_groups(self):
        rows = [row(gate(1)), row(gate(2, res="2")), row(gate(3, qid="D-1", head=None, options=("가", "나"), rec=2, res="2"))]
        groups = {json.dumps(g["group"], ensure_ascii=False): g for g in evalset.agree(rows, ["qtype", "cls"])}
        self.assertEqual(groups['{"qtype": "R", "cls": "defect"}']["follow"], 1)
        self.assertEqual(groups['{"qtype": "R", "cls": "defect"}']["n"], 2)
        self.assertEqual(groups['{"qtype": "D", "cls": null}']["rate"], 1.0)

    def test_replay_counts_correct_wrong_and_round_sensitivity(self):
        rows = [row(gate(1)), row(gate(2, res="2")), row(gate(3, head="defect/Major", res="1")),
                row(gate(4, head=None))]
        base = evalset.replay(rows, runner.DEFAULT_POLICY, 3)
        self.assertEqual(base["verdicts"], {"gate": 3})
        self.assertEqual(base["skipped"], {"partial": 1})
        self.assertEqual(base["round_sensitive"], 2)
        policy = runner.TriagePolicy(multi_plan_auto=frozenset({"defect/*"}))
        rep = evalset.replay(rows, policy, 3)
        self.assertEqual((rep["auto"], rep["correct"], rep["wrong"]), (3, 2, 1))
        self.assertEqual(rep["wrong_refs"], ["inline:run-20261201-1000:gate-0002"])

    def test_replay_followup_is_deferred_not_wrong(self):
        rep = evalset.replay([row(gate(1, rnd=3))], runner.DEFAULT_POLICY, 3)
        self.assertEqual((rep["verdicts"], rep["followup_deferred"], rep["wrong"]), ({"followup": 1}, 1, 0))

    def test_load_policy_rejects_unknown(self):
        with self.assertRaises(evalset.EvalError):
            evalset.load_policy(self._toml('ignore_words = ["skip"]\n'))
        with self.assertRaises(evalset.EvalError):
            evalset.load_policy(self._toml('multi_plan_auto = ["defect"]\n'))
        policy, follow = evalset.load_policy(self._toml('multi_plan_auto = ["test/*"]\nfollowup_round = 2\n'))
        self.assertEqual((policy.multi_plan_auto, follow), (frozenset({"test/*"}), 2))

    def _toml(self, text):
        import tempfile
        f = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False, encoding="utf-8")
        f.write(text)
        f.close()
        self.addCleanup(lambda: __import__("os").unlink(f.name))
        return f.name

    def test_pool_needs_count_and_items(self):
        rows = [row(gate(1)), row(gate(2, item="W-0002")), row(gate(3, res="3")),
                row(gate(4, head="test/Minor")), row(gate(5, options=("반영", "그대로 둔다"), res="2"))]
        autos = [{"key": "W-0003", "resolution": "auto_apply", "cls": "defect", "severity": "Minor"},
                 {"key": "W-0001", "resolution": "auto_apply", "cls": "defect", "severity": "Minor"}]
        groups = evalset.pool(rows, autos, min_count=3, min_items=2)
        self.assertEqual([(g["cls"], g["total"], g["items"], g["auto"]) for g in groups], [("defect", 4, 3, 2)])


class CandidatesTest(AwCase):
    def test_add_merges_same_theme_and_rejects_pii(self):
        good = {"theme": "빈 목록 경계 테스트 누락", "verifier": "test", "where": "tests/test_list.py",
                "refs": ["inline:run-1:gate-0001"], "items": 2, "gate_reduction": 3, "cost": "S"}
        out = evalset.add_candidates(self.prof(), [good])
        self.assertEqual(out["added"], ["VC-261209-1"])
        again = evalset.add_candidates(self.prof(), [{**good, "refs": ["inline:run-1:gate-0009"], "items": 4}])
        self.assertEqual((again["added"], again["merged"]), ([], ["VC-261209-1"]))
        rows = evalset.read_jsonl(evalset.eval_dir(self.prof()) / evalset.CANDIDATES)
        self.assertEqual((len(rows), rows[0]["items"], len(rows[0]["refs"])), (1, 4, 2))
        with self.assertRaises(evalset.EvalError):
            evalset.add_candidates(self.prof(), [{**good, "theme": "dev@sample.test 에게 묻기"}])
        with self.assertRaises(evalset.EvalError):
            evalset.add_candidates(self.prof(), [{**good, "verifier": "magic"}])
        with self.assertRaises(evalset.EvalError):
            evalset.add_candidates(self.prof(), [{**good, "refs": ["질문 원문을 그대로 넣음"]}])


class FakeBackend:
    def __init__(self, gates):
        self.gates = gates

    def gate_list(self, *, status="pending", run=None, all_runs=False, **_):
        return [g for g in self.gates if (status == "all" or g["status"] == status) and (not run or g["run"] == run)]


class CliTest(AwCase):
    def gates(self):
        return [gate(1), gate(2, res="2"), gate(3, qid="D-1", head=None, options=("가", "나"), rec=2, res="2"),
                gate(4, status="pending")]

    def test_gates_writes_snapshot_without_text_and_counts_new(self):
        fake = FakeBackend(self.gates())
        with mock.patch.object(eval_cli, "backend", return_value=fake):
            code, out, _ = self.aw("eval", "gates", "--count-new")
            self.assertEqual((code, self.kv(out)["NEW"]), (0, "3"))
            kv = self.kv(self.ok("eval", "gates", "--report"))
            self.assertEqual((kv["ROWS"], kv["FULL"], kv["ADDED"], kv["EXCLUDED"]), ("3", "3", "3", "0"))
            snap = (evalset.eval_dir(self.prof()) / evalset.SNAPSHOT).read_text(encoding="utf-8")
            self.assertNotIn("빈 목록", snap)
            self.assertTrue(kv["REPORT"].endswith("-gates.md"))
            code, out, _ = self.aw("eval", "gates", "--count-new")
            self.assertEqual((code, self.kv(out)["NEW"]), (1, "0"))
            # 바인딩마다 표지가 따로 있어 스냅숏 갱신과 상관없이 센다. 0 으로 끝나면 표지를 옮긴다
            code, out, _ = self.aw("eval", "gates", "--count-new", "--binding", "gates-weekly")
            self.assertEqual((code, self.kv(out)["NEW"]), (0, "3"))
            code, out, _ = self.aw("eval", "gates", "--count-new", "--binding", "gates-weekly")
            self.assertEqual((code, self.kv(out)["NEW"]), (1, "0"))
            code, out, _ = self.aw("eval", "gates", "--count-new", "--binding", "verifiers-monthly")
            self.assertEqual((code, self.kv(out)["NEW"]), (0, "3"))
            shown = self.ok("eval", "show", "inline:run-20261201-1000:gate-0001", "stdin:old:run-1:gate-0001")
            self.assertIn("빈 목록", shown)
            self.assertIn("UNREADABLE=stdin:old:run-1:gate-0001", shown)

    def test_policy_replay_and_pool(self):
        policy = self.write("policy.toml", 'multi_plan_auto = ["defect/Minor"]\n')
        with mock.patch.object(eval_cli, "backend", return_value=FakeBackend(self.gates())):
            kv = self.kv(self.ok("eval", "gates", "--policy", policy))
        self.assertEqual((kv["POLICY_AUTO"], kv["POLICY_CORRECT"], kv["POLICY_WRONG"]), ("2", "1", "1"))
        out = self.ok("eval", "pool", "--min-count", "1", "--min-items", "1")
        self.assertIn("GROUP cls=defect total=2", out)

    def test_stdin_accepts_only_valid_gate_records(self):
        bad = {**gate(9), "kind": "nonsense"}
        payload = json.dumps([gate(1), bad], ensure_ascii=False)
        with mock.patch("sys.stdin", io.StringIO(payload)):
            code, out, err = self.aw("eval", "gates", "--from-stdin", "--source", "old")
        self.assertEqual(code, 0, err)
        kv = self.kv(out)
        self.assertEqual((kv["ROWS"], kv["INVALID"]), ("1", "1"))
        rows = evalset.read_jsonl(evalset.eval_dir(self.prof()) / evalset.SNAPSHOT)
        self.assertEqual((rows[0]["ref"], rows[0]["readable"], rows[0]["source"]),
                         ("stdin:old:run-20261201-1000:gate-0001", False, "stdin:old"))
        code, _, err = self.aw("eval", "gates", "--from-stdin")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
