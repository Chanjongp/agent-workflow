import json
import unittest

from _awcli import AwCase

from awf import REPO_ROOT, contracts, runner
from awf.contracts import decision, gate

IMPLEMENT_DONE = """구현을 마쳤다.

STATUS: done
STAGE: implement
ARTIFACTS:
- workspace=/w/ws
- branch=task/w-0004-login-copy
- changed=src/login.py, tests/test_login.py
- ui_change=no
CHECKS:
- python3 -m unittest — pass
- blocker-patterns — pass
WRITES: none
NOT_DONE: none
NEXT_INPUT: ship — task/w-0004-login-copy
"""

VERIFY_FAILED = """STATUS: failed
STAGE: verify
ARTIFACTS: change=C-0002 · head=3f2a91c · run=1
CHECKS:
- SC-01/AC-01 — pass
- SC-02/AC-02 — fail — 빈 비밀번호에서 안내가 나오지 않는다
WRITES: W-0004 · record · local:items/W-0004.records/0003.md
NOT_DONE: SC-02 실패
NEXT_INPUT: 실패 SC-02 · 재현: 비밀번호 칸을 비우고 로그인 · 원인 추정: 빈 값 검사 분기 누락
"""

D_LINE = ("D-1 | 잠긴 계정에도 같은 안내를 보일까 | 1) 같은 안내 / 2) 잠김 안내 따로 | 2 | 할 행동이 다르다 | "
          "1 → 문구 1개 / 2 → 문구 2개")


def report(status, stage, artifacts="none", checks="none", writes="none", not_done="none", decisions=None,
           next_input="다음 단계"):
    lines = [f"STATUS: {status}", f"STAGE: {stage}", f"ARTIFACTS: {artifacts}", f"CHECKS: {checks}",
             f"WRITES: {writes}", f"NOT_DONE: {not_done}"]
    if decisions:
        lines += ["DECISIONS:"] + decisions
    lines.append(f"NEXT_INPUT: {next_input}")
    return "\n".join(lines) + "\n"


def r_line(n, head, options="1) 반영 / 2) 무시", rec="1", outcomes="1 → 고친다 / 2 → 그대로"):
    return f"R-{n} | {head} | {options} | {rec} | 근거 | {outcomes}"


class GlobTest(unittest.TestCase):
    def test_patterns(self):
        cases = [("src/**/*.py", "src/a.py", True), ("src/**/*.py", "src/x/y/z.py", True),
                 ("src/**/*.py", "tests/a.py", False), ("*.md", "docs/a.md", False), ("*.md", "a.md", True),
                 ("docs/**", "docs/a/b.md", True), ("src/[ab].py", "src/b.py", True),
                 ("src/[!ab].py", "src/b.py", False), ("src/?.py", "./src/c.py", True)]
        for pattern, path, want in cases:
            self.assertEqual(runner.match_glob(pattern, path), want, (pattern, path))


class RunnerCase(AwCase):
    key = "W-0004"
    route = "standard"

    def setUp(self):
        super().setUp()
        self.ok("state", "init", self.key, "--route", self.route, "--title", "로그인 실패 안내 문구",
                "--run-key", "task-0001")

    def state(self) -> dict:
        return json.loads(self.state_file(self.key).read_text(encoding="utf-8"))

    def apply(self, text, *extra, code=0) -> dict:
        path = self.write("report.md", text)
        rc, out, err = self.aw("report", "apply", self.key, path, *extra)
        self.assertEqual(rc, code, out + err)
        return self.kv(out)

    def ledger_rows(self) -> list[str]:
        text = (self.work(self.key) / "ledger.md").read_text(encoding="utf-8")
        return [ln for ln in text.splitlines() if ln.startswith("| 2026")]


class RoleInputTest(RunnerCase):
    def role_input(self, role, *pairs, code=0) -> str:
        rc, out, err = self.aw("role-input", self.key, role, *pairs)
        self.assertEqual(rc, code, out + err)
        if code == 0:
            self.assertEqual(contracts.validate_text("role-input", out), [])
        return out

    def test_item_rules_merge_team_and_personal(self):
        self.profile_path.write_text(self.profile_path.read_text().replace(
            "[paths]", '[paths]\nauthoring_rules = ["team.md"]'))
        self.profile_path.with_name("profile.local.toml").write_text(
            '[paths]\nauthoring_rules = ["my rules.md", "team.md"]')
        line = next(v for v in self.role_input("analyze").splitlines() if v.startswith("ITEM_RULES:"))
        self.assertEqual(json.loads(line.split(": ", 1)[1]),
                         [str(self.root / "proj" / p) for p in ("team.md", "my rules.md")])
        self.apply(report("done", "analyze", "item=W-0004 · plan=plan.md · plan_record=123 · "
                          "design_doc=/notes/SPEC-0002-login.md · step=S1"))
        self.assertEqual((self.state()["spec_ref"], self.state()["step"]), ("SPEC-0002", "S1"))

    def test_analyze_uses_item(self):
        out = self.role_input("analyze", "MODE=analyze-first")
        self.assertTrue(out.startswith("ROLE: analyze\nITEM: W-0004\n"))
        self.assertIn("INPUT: W-0004\n", out)
        self.assertIn(f"STATE: {self.state_file(self.key)}\n", out)
        self.assertIn(f"CONTEXT_HANDOFF: pct=40 tokens=200000 file={self.work(self.key)}/handoffs/analyze-1-h1.md",
                      out)

    def test_implement_fills_from_state_and_files(self):
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=task/w-0004")
        (self.work(self.key) / "plan.md").write_text("# plan\n", encoding="utf-8")
        out = self.role_input("implement", "CONTEXT_HANDOFF=")
        self.assertIn("WORKSPACE: /w/ws\nBRANCH: task/w-0004\n", out)
        self.assertIn(f"APPROVED_PLAN: {self.work(self.key)}/plan.md", out)
        self.assertNotIn("CONTEXT_HANDOFF", out)

    def test_implement_needs_workspace(self):
        _, _, err = self.aw("role-input", self.key, "implement")
        self.assertIn("WORKSPACE", err)

    def test_ship_needs_checks_gate(self):
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=task/w-0004", "rollbacks.review=1")
        self.role_input("ship", code=2)
        gate_file = self.write("gate.txt", "pass\npython3 -m unittest — pass\n")
        out = self.role_input("ship", f"CHECKS_GATE=@{gate_file}")
        self.assertIn("CHECKS_GATE: pass\n- python3 -m unittest — pass\n", out)
        self.assertIn("REVIEW_ROUND: 2\nREVIEW_MODELS: first deep / delta standard\n", out)

    def test_ship_reads_checks_gate_file(self):
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=task/w-0004-login-copy")
        self.ok("checks", "gate", self.key, self.write("impl.md", IMPLEMENT_DONE))
        out = self.role_input("ship", "REVIEW_ROUND=1c1")
        self.assertIn("CHECKS_GATE: pass\n- python3 -m unittest — pass\n- blocker-patterns — pass\n", out)
        self.assertIn("REVIEW_ROUND: 1c1\n", out)

    def test_verify_from_state(self):
        self.ok("state", "set", self.key, "workspace=/w/ws", "change_ref=C-0002", "verify_last_sha=3f2a91c",
                "verify_run=2", "plan_ref=local:items/W-0004.records/0002.md")
        self.role_input("verify", code=2)
        out = self.role_input("verify", "RERUN_SCOPE=AC-02 — 바뀐 파일 하나", "PREVIOUS_RUN=/w/verify/run-1.md")
        for line in ("CHANGE: C-0002", "EXPECTED_HEAD: 3f2a91c", "RUN: 2",
                     "PLAN_RECORD: local:items/W-0004.records/0002.md"):
            self.assertIn(line + "\n", out)

    def test_bad_extra_key(self):
        self.assertEqual(self.aw("role-input", self.key, "analyze", "mode=x")[0], 2)

    def test_followup_rounds(self):
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=task/w-0004", "rollbacks.checks=1",
                "rollbacks.review=1")
        # followups_count 가 0 이면 회차를 만들지 않는다
        self.assertEqual(self.aw("role-input", self.key, "implement", "--followup", "comment")[0], 2)
        self.ok("state", "incr", self.key, "followups_count.comment")
        self.ok("state", "incr", self.key, "followups_count.regenerate")
        out = self.role_input("implement", "--followup", "comment")
        self.assertIn(f"file={self.work(self.key)}/handoffs/implement-3c1-h1.md", out)
        out = self.role_input("implement", "--followup", "regenerate")
        self.assertIn("implement-3g1-h1.md", out)
        gate_file = self.write("gate.txt", "pass\n")
        out = self.role_input("ship", f"CHECKS_GATE=@{gate_file}", "--followup", "comment")
        self.assertIn("REVIEW_ROUND: 2c1\n", out)
        self.assertIn("ship-1-h1.md", out)
        self.assertEqual(self.aw("role-input", self.key, "verify", "--followup", "comment")[0], 2)

    def test_ship_align_mode(self):
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=task/w-0004", "stage=align",
                "pre_rebase_sha=3f2a91c")
        # 정렬 ship 은 검사 게이트 파일이 없어도 뜬다
        out = self.role_input("ship")
        self.assertIn("MODE: align\nPRE_REBASE_SHA: 3f2a91c\n", out)
        self.assertNotIn("CHECKS_GATE", out)
        self.role_input("ship", "PRE_REBASE_SHA=xyz", code=2)
        self.role_input("ship", "MODE=", code=2)

    def test_product_copy(self):
        self.profile_path.write_text(self.profile_path.read_text(encoding="utf-8")
                                     + '\n[style]\nproduct_copy = true\n', encoding="utf-8")
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=b")
        self.assertIn("COPY_RULES: ko-ste-lite\n", self.role_input("implement"))


class DirectRoleInputTest(RunnerCase):
    key = "new-login-copy"
    route = "direct"

    def test_direct_analyze(self):
        request = self.write("request.md", "요청\n")
        self.ok("state", "init", self.key, "--route", "direct", "--request-file", request, "--run-key", "task-0001")
        out = self.ok("role-input", self.key, "analyze")
        self.assertEqual(contracts.validate_text("role-input", out), [])
        self.assertIn(f"INPUT: {request}\nTITLE: 로그인 실패 안내 문구\nMODE: direct\n"
                      f"ANALYSIS: {self.work(self.key)}/analysis.md\n", out)


class ReportApplyTest(RunnerCase):
    def test_implement_done_goes_to_checks(self):
        out = self.apply(IMPLEMENT_DONE)
        self.assertEqual((out["STATUS"], out["NEXT"], out["DECISIONS"]), ("done", "checks", "0"))
        st = self.state()
        self.assertEqual((st["stage"], st["status"], st["branch"]), ("checks", "active", "task/w-0004-login-copy"))
        self.assertEqual(len(self.ledger_rows()), 2)
        self.assertIn("| implement | done | branch=task/w-0004-login-copy", self.ledger_rows()[1])
        self.assertEqual(contracts.validate_file("ledger", self.work(self.key) / "ledger.md"), [])

    def test_analyze_done_standard_waits_for_approval(self):
        text = report("done", "analyze", artifacts="item=W-0004 · title=로그인 · plan=/w/plan.md · "
                      "plan_record=local:items/W-0004.records/0002.md",
                      writes="W-0004 · body · local:items/W-0004.md", next_input="approval — 문구 2개 · 위험 0건")
        out = self.apply(text)
        self.assertEqual((out["NEXT"], out["DISPATCH"]), ("approval", "DONE"))
        st = self.state()
        self.assertEqual((st["stage"], st["status"], st["plan_ref"]),
                         ("approval", "waiting", "local:items/W-0004.records/0002.md"))
        self.assertIn("approval 게이트", self.ledger_rows()[-1])
        # 계획 수정 뒤 완료만 DONE plan
        out = self.apply(text.replace("approval — 문구 2개 · 위험 0건", "approval — 계획 수정 반영"))
        self.assertEqual((out["NEXT"], out["DISPATCH"]), ("approval", "DONE plan"))

    def test_analyze_needs_decision_then_done_is_first_done(self):
        self.apply(report("needs_decision", "analyze", decisions=[D_LINE]))
        out = self.apply(report("done", "analyze", artifacts="item=W-0004 · plan=/w/plan.md"))
        self.assertEqual(out["DISPATCH"], "DONE")

    def test_implement_ui_change_sticks(self):
        self.apply(IMPLEMENT_DONE.replace("ui_change=no", "ui_change=yes"))
        self.assertTrue(self.state()["ui_change"])
        self.apply(IMPLEMENT_DONE)
        self.assertTrue(self.state()["ui_change"])

    def test_done_missing_artifacts_reasks(self):
        out = self.apply(report("done", "analyze", artifacts="title=x"), code=1)
        self.assertEqual((out["NEXT"], out["MISSING"]), ("reask", "item,plan"))
        self.assertEqual(len(self.ledger_rows()), 1)

    def test_ship_dispatch_to_supervisor(self):
        from awf.contracts import dispatch
        template = (REPO_ROOT / "contracts/dispatch/v1/examples/valid/report-done-execute.md").read_text()
        for artifacts, checks, expected in [
            (" · change_review=321 · change_review_major=2", "none", {"record": "321", "major": 2}),
            ("", "change-review — n/a — 꺼짐", {"major": None, "reason": "꺼짐"}),
        ]:
            out = self.apply(report("done", "ship", artifacts="change=C-0007 · head=9c41e0a" + artifacts,
                                    checks=checks))
            text = template.replace("321 major=0", out["CHANGE_REVIEW"])
            self.assertEqual(dispatch.validate(text), [])
            self.assertEqual(dispatch.review_summary(text), expected)
        for bad in ["321 major=-1", "321 major=0\nCHANGE_REVIEW=322 major=0", "n/a — "]:
            self.assertIsNone(dispatch.review_summary(template.replace("321 major=0", bad)))

    def test_ship_done_then_verify_done(self):
        out = self.apply(report("done", "ship", artifacts="change=C-0002 · head=3f2a91c · link=close",
                                next_input="verify — expected_head=3f2a91c"))
        self.assertEqual(out["NEXT"], "verify")
        out = self.apply(report("done", "verify", artifacts="change=C-0002 · head=3f2a91c · run=1 · verified=3f2a91c",
                                checks="SC-01/AC-01 — pass — ui"))
        self.assertEqual((out["NEXT"], out["DISPATCH"]), ("security", "DONE"))
        st = self.state()
        self.assertEqual((st["change_ref"], st["link_relation"], st["verified_sha"], st["verify_run"]),
                         ("C-0002", "closes", "3f2a91c", 1))
        self.assertEqual((st["stage"], st["status"]), ("security", "waiting"))

    def test_ship_proposes_verify_skip(self):
        out = self.apply(report("done", "ship", artifacts="change=C-0002 · head=3f2a91c",
                                next_input="verify n/a — 문구 상수만 바뀌었다"))
        self.assertEqual((out["NEXT"], out["KIND"]), ("gate", "verify-skip"))
        self.assertEqual(decision.validate_question_line(out["QUESTION"]), [])
        self.assertIn("문구 상수만 바뀌었다", out["QUESTION"])

    def test_needs_decision_from_analyze(self):
        out = self.apply(report("needs_decision", "analyze", decisions=[D_LINE], next_input="결정 답 → analyze"))
        self.assertEqual((out["NEXT"], out["KIND"], out["DECISIONS"], out["ROLLBACK_KEY"]),
                         ("gate", "decision", "1", ""))
        self.assertEqual(self.state()["status"], "waiting")
        self.assertIn("| D-1 질문 |", self.ledger_rows()[-1])

    def test_needs_decision_from_implement_counts_decision_rollback(self):
        out = self.apply(report("needs_decision", "implement", decisions=[D_LINE]))
        self.assertEqual((out["ROLLBACK_KEY"], out["VALUE"], out["OVER"], out["NEXT"]), ("decision", "1", "no", "gate"))
        self.assertEqual(self.state()["rollbacks"]["decision"], 1)

    def test_review_lines_go_to_triage_even_without_head(self):
        text = report("needs_decision", "ship", artifacts="change=C-0002 · head=3f2a91c",
                      decisions=[r_line(1, "[defect/Major] src/login.py:42 — 빈 값"), r_line(2, "src/x.py — 머리 없음"),
                                 r_line(3, "[weird/Minor] src/y.py:1 — 모르는 분류")])
        out = self.apply(text)
        self.assertEqual((out["NEXT"], out["KIND"], out["DECISIONS"]), ("triage", "review", "3"))
        self.assertEqual(self.state()["change_ref"], "C-0002")

    def test_blocked_stops(self):
        out = self.apply(report("blocked", "implement", not_done="테스트 데이터베이스에 연결하지 못했다",
                                next_input="데이터베이스 기동 — 사람"))
        self.assertEqual(out["NEXT"], "stop")
        self.assertEqual(out["DISPATCH"], "BLOCKED environment — 테스트 데이터베이스에 연결하지 못했다")
        self.assertEqual(self.state()["status"], "blocked")
        self.assertIn("멈춤 — BLOCKED", self.ledger_rows()[-1])

    def test_ship_code_conflict_asks(self):
        out = self.apply(report("blocked", "ship", not_done="정렬 중 충돌",
                                next_input="code conflict: src/a.py, src/b.py"))
        self.assertEqual((out["NEXT"], out["KIND"]), ("gate", "align-conflict"))
        self.assertEqual(decision.validate_question_line(out["QUESTION"]), [])

    def test_verify_failed_rolls_back_with_input_file(self):
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=task/w-0004")
        out = self.apply(VERIFY_FAILED)
        self.assertEqual((out["NEXT"], out["ROLLBACK_KEY"], out["VALUE"], out["LIMIT"], out["OVER"]),
                         ("implement", "verify", "1", "2", "no"))
        self.assertIn("implement(rollbacks.verify 1)", self.ledger_rows()[-1])
        rc, block, err = self.aw("role-input", self.key, "implement", f"ROLLBACK_INPUT=@{out['ROLLBACK_INPUT_FILE']}")
        self.assertEqual(rc, 0, err)
        self.assertIn("ROLLBACK_INPUT: verify — SC-02 실패\n- 실패 SC-02", block)
        self.assertIn("- SC-02/AC-02 — fail — 빈 비밀번호에서 안내가 나오지 않는다", block)

    def test_analyze_failed_does_not_roll_back(self):
        out = self.apply(report("failed", "analyze", not_done="근거 없음", next_input="사람 확인"))
        self.assertEqual((out["NEXT"], out["ROLLBACK_KEY"]), ("stop", ""))
        self.assertTrue(out["DISPATCH"].startswith("FAILED "))
        self.assertEqual(self.state()["status"], "failed")

    def test_invalid_report_reasks_without_ledger(self):
        out = self.apply("STATUS: partial\nSTAGE: implement\n", code=1)
        self.assertEqual(out["NEXT"], "reask")
        self.assertEqual(len(self.ledger_rows()), 1)

    def test_stage_mismatch_reasks(self):
        self.assertEqual(self.apply(IMPLEMENT_DONE, "--stage", "ship", code=1)["NEXT"], "reask")

    def test_owner_checked(self):
        path = self.write("report.md", IMPLEMENT_DONE)
        self.assertEqual(self.aw("report", "apply", self.key, path, "--run-key", "task-0002")[0], 3)


class AlignModeTest(RunnerCase):
    REBASED = "change=C-0002 · head=4be7d02 · old=3f2a91c · conflicts=none"

    def setUp(self):
        super().setUp()
        self.ok("state", "set", self.key, "workspace=/w/ws", "branch=task/w-0004", "change_ref=C-0002",
                "stage=align", "pre_rebase_sha=3f2a91c", "--run-key", "task-0001")

    def ship(self, artifacts, checks="none", *extra):
        return self.apply(report("done", "ship", artifacts=artifacts, checks=checks,
                                 next_input="verify — expected_head=4be7d02"), "--mode", "align", *extra)

    def test_rebase_only_continues_align(self):
        out = self.ship(self.REBASED)
        self.assertEqual((out["NEXT"], out.get("DISPATCH")), ("align", None))
        self.assertEqual(self.state()["stage"], "align")
        self.assertIn("정렬 다음 걸음", self.ledger_rows()[-1])

    def test_regenerate_then_ship(self):
        out = self.apply(IMPLEMENT_DONE, "--mode", "align")
        self.assertEqual((out["NEXT"], out["ROLLBACK_KEY"]), ("ship", ""))
        st = self.state()
        self.assertEqual((st["stage"], st["rollbacks"]["checks"]), ("align", 0))
        self.assertNotIn("ui_change", st)  # 정렬 중 implement 는 화면 변경 표시를 바꾸지 않는다
        out = self.apply(report("failed", "implement", not_done="재생성 실패", next_input="오류 끝"), "--mode", "align")
        self.assertEqual((out["NEXT"], out["ROLLBACK_KEY"]), ("implement", ""))
        self.assertEqual(self.state()["rollbacks"]["checks"], 0)

    def test_same_is_done(self):
        out = self.ship(self.REBASED + " · range_diff=same")
        self.assertEqual((out["NEXT"], out["DISPATCH"], out["RANGE_DIFF"]), ("done", "DONE rebase", "same"))
        self.assertEqual((self.state()["stage"], self.state()["status"]), ("align", "active"))
        self.assertIn("정렬 끝 — DONE rebase RANGE_DIFF=same", self.ledger_rows()[-1])

    def test_changed_follows_ui_change(self):
        self.ok("state", "set", self.key, "ui_change=true")
        out = self.ship(self.REBASED + " · range_diff=changed")
        self.assertEqual((out["NEXT"], out["RANGE_DIFF"]), ("verify", "changed"))
        out = self.apply(report("done", "verify", artifacts="change=C-0002 · head=4be7d02 · run=2 · verified=4be7d02"),
                         "--mode", "align")
        self.assertEqual((out["NEXT"], out["DISPATCH"], out["RANGE_DIFF"]), ("done", "DONE rebase", "changed"))
        self.assertEqual(self.state()["stage"], "align")
        self.ok("state", "set", self.key, "ui_change=false")
        out = self.ship(self.REBASED + " · range_diff=changed")
        self.assertEqual((out["NEXT"], out["DISPATCH"]), ("done", "DONE rebase"))

    def test_human_merged_needs_delta_review(self):
        self.ok("state", "set", self.key, "ui_change=false")
        out = self.ship(self.REBASED + " · range_diff=same", "none", "--human-merged")
        self.assertEqual((out["NEXT"], out["RANGE_DIFF"]), ("review", "changed"))
        out = self.ship("change=C-0002 · head=5aa0b11", "review — pass — round 2r1: Major 0 · Minor 0",
                        "--human-merged")
        self.assertEqual((out["NEXT"], out["DISPATCH"], out["RANGE_DIFF"]), ("done", "DONE rebase", "changed"))

    def test_conflict_keeps_align_stage(self):
        out = self.apply(report("blocked", "ship", not_done="정렬 중 충돌", next_input="code conflict: src/a.py"),
                         "--mode", "align")
        self.assertEqual((out["NEXT"], out["KIND"]), ("gate", "align-conflict"))
        self.assertEqual(self.state()["stage"], "align")

    def test_bad_inputs(self):
        self.apply(report("done", "analyze", artifacts="item=W-0004 · plan=/w/plan.md"), "--mode", "align", code=1)
        out = self.apply(report("done", "ship", artifacts=self.REBASED + " · range_diff=maybe"), "--mode", "align",
                         code=1)
        self.assertEqual(out["NEXT"], "reask")


class ReportLineLimitTest(RunnerCase):
    extra_profile = "\n[limits]\nreport_max_lines = 8\n"

    def test_profile_line_limit(self):
        out = self.apply(IMPLEMENT_DONE, code=1)
        self.assertEqual(out["NEXT"], "reask")


class HandoffReportTest(RunnerCase):
    def handoff_file(self, m: int):
        path = self.work(self.key) / "handoffs" / f"implement-1-h{m}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        text = (REPO_ROOT / "contracts/handoff/v1/examples/valid/role-implement.md").read_text(encoding="utf-8")
        path.write_text(text, encoding="utf-8")
        return path

    def test_missing_file_reasks(self):
        out = self.apply(f"HANDOFF {self.work(self.key)}/handoffs/implement-1-h1.md\nCONTEXT_PCT=41\n", code=1)
        self.assertEqual(out["NEXT"], "reask")

    def test_relaunch_then_limit(self):
        for m in (1, 2):
            path = self.handoff_file(m)
            out = self.apply(f"HANDOFF {path}\nCONTEXT_PCT=41\n")
            self.assertEqual((out["STATUS"], out["NEXT"], out["RESUME_FROM"]), ("handoff", "implement", str(path)))
        self.assertEqual(len(self.state()["handoffs"]), 2)
        path = self.handoff_file(3)
        out = self.apply(f"HANDOFF {path}\nCONTEXT_PCT=41\n")
        self.assertEqual((out["NEXT"], out["KIND"], out["CHAIN"]), ("gate", "handoff-limit", "3"))
        self.assertEqual(decision.validate_question_line(out["QUESTION"]), [])
        self.assertEqual(self.state()["status"], "waiting")


class ChecksGateTest(RunnerCase):
    def test_compare_tracks_unchanged_lines_across_insertions(self):
        before = self.write("src-old/demo.py", "same\nold\n")
        after = self.write("src-new/demo.py", "insert\nsame\nnew\n")
        old = self.write("old", f"{before}:1: error A\n{before}:2: error B\n")
        new = self.write("new", f"{after}:2: error A\n{after}:3: error B\n")
        args = ("checks", "compare", old, new, "--baseline-root", before.parent, "--current-root", after.parent)
        code, text, _ = self.aw(*args)
        self.assertEqual(code, 1)
        self.assertEqual(self.kv(text)["EXISTING"], "1")
        self.assertEqual(self.kv(text)["NEW"], "1")
        old.write_text("../outside:1: error A")
        self.assertEqual(self.aw(*args)[0], 2)

    def test_compare_counts_duplicates_not_just_total_and_never_grants_pass(self):
        old = self.write("old", "/old/a:4: error A\n/old/a:4: error A\n")
        new = self.write("new", "/old/a:4: error A\n/old/a:5: error B\n")
        args = ("checks", "compare", old, new)
        code, text, _ = self.aw(*args)
        self.assertEqual(code, 1)
        self.assertEqual(self.kv(text), {"BASELINE": "2", "CURRENT": "2", "EXISTING": "1", "RESOLVED": "1", "NEW": "1"})
        self.assertNotIn("error B", text)
        self.assertIn("NEW=0", self.ok("checks", "compare", old, old))
        self.assertFalse((self.work(self.key) / "checks-gate.txt").exists())
        self.assertEqual(self.aw("checks", "compare", old, "missing")[0], 2)

    def gate(self, text, *extra, code=0) -> dict:
        rc, out, err = self.aw("checks", "gate", self.key, self.write("impl.md", text), *extra)
        self.assertEqual(rc, code, out + err)
        return self.kv(out)

    def test_pass_writes_gate_file(self):
        out = self.gate(IMPLEMENT_DONE)
        self.assertEqual((out["GATE"], out["MISSING"], out["FAILED"], out["APPLICABLE"]), ("pass", "", "", "unit"))
        self.assertTrue((self.work(self.key) / "checks-gate.txt").exists())
        self.assertEqual(self.state()["rollbacks"]["checks"], 0)

    def test_missing_required_line(self):
        text = IMPLEMENT_DONE.replace("- python3 -m unittest — pass\n", "")
        out = self.gate(text, code=1)
        self.assertEqual((out["GATE"], out["MISSING"]), ("fail", "unit"))
        self.assertIn("필수 검사 줄 없음: unit", out["ROLLBACK_INPUT"])
        self.assertFalse((self.work(self.key) / "checks-gate.txt").exists())

    def test_any_fail_line_fails(self):
        out = self.gate(IMPLEMENT_DONE.replace("blocker-patterns — pass", "blocker-patterns — fail"), code=1)
        self.assertEqual((out["GATE"], out["FAILED"]), ("fail", "blocker-patterns"))

    def test_environment_na_blocks(self):
        text = IMPLEMENT_DONE.replace("python3 -m unittest — pass", "unit — n/a — 환경: 테스트 DB 가 뜨지 않는다")
        out = self.gate(text, code=1)
        self.assertEqual((out["GATE"], out["BLOCKED"]), ("blocked", "unit"))

    def test_na_without_reason_is_missing(self):
        out = self.gate(IMPLEMENT_DONE.replace("python3 -m unittest — pass", "unit — n/a"), code=1)
        self.assertEqual(out["GATE"], "fail")

    def test_changed_outside_when_needs_no_line(self):
        text = IMPLEMENT_DONE.replace("- python3 -m unittest — pass\n", "")
        changed = self.write("changed.txt", "README.md\ndocs/guide.md\n")
        out = self.gate(text, "--changed", changed)
        self.assertEqual((out["GATE"], out["APPLICABLE"], out["CHANGED"]), ("pass", "docs-lint", "2"))


class TriageTest(RunnerCase):
    def test_inline_question_survives_report_and_triage(self):
        finding = r_line(1, "[security/Major] app.py:2 — 접근 범위")
        body = report("needs_decision", "ship", decisions=[finding, "  - " + D_LINE])
        body = body.replace("DECISIONS:\n", "DECISIONS: ")
        # 보고 앞의 예시와 예전 보고는 이번 판정에 섞이지 않는다.
        text = report("needs_decision", "ship", decisions=[r_line(2, "예시")]) + body
        self.assertEqual(self.apply(text)["NEXT"], "triage")
        result, _ = self.triage([text])
        self.assertEqual((result["GATE"], result["REASK"]), ("R-1,D-1", ""))

    def test_unclassified_inline_question_is_reasked(self):
        finding = r_line(3, "app.py:1 — 안내 문구")
        body = report("needs_decision", "ship", decisions=[finding]).replace("DECISIONS:\n", "DECISIONS: ")
        self.assertEqual(self.apply(body)["NEXT"], "triage")
        self.assertEqual(self.triage([body])[0]["REASK"], "R-3")
        self.assertEqual(self.triage(["DECISIONS: " + finding], "--reasked")[0]["GATE"], "R-3")

    def test_ambiguous_questions_do_not_advance_ship(self):
        finding = r_line(1, "[test/Minor] test.py:3 — 빈 목록")
        for rows in ([finding, "- " + finding], ["| " + finding + " |"], [finding.replace("R-1 |", "R-1|")]):
            with self.subTest(rows=rows):
                body = report("needs_decision", "ship", decisions=rows)
                self.assertEqual(self.apply(body, code=1)["NEXT"], "reask")
        self.assertEqual(len(self.ledger_rows()), 1)

    def test_no_judgement_for_missing_or_duplicate_questions(self):
        for text in ("DECISIONS:", D_LINE + "\n" + D_LINE, D_LINE + "\n| R-2 |", "R-1 | 누락"):
            self.assertEqual(self.aw("triage", self.key, self.write("bad.md", text))[0], 2)
        self.assertEqual(json.loads(self.ok("gates", "history", self.key)), [])

    def triage(self, lines, *extra) -> tuple[dict, str]:
        out = self.ok("triage", self.key, self.write("r.md", "\n".join(lines) + "\n"), *extra)
        return self.kv(out), out

    def test_table_rows(self):
        lines = [
            r_line(1, "src/x.py — 머리 없음"),                                                    # 1 reask
            r_line(2, "[security/Major] src/auth.py:3 — 권한"),                                    # 3 gate
            r_line(3, "[design/Major] src/a.py:1 — 둘", "1) A / 2) B / 3) 무시", "1",
                   "1 → a / 2 → b / 3 → c"),                                                       # 4 gate
            r_line(4, "[test/Minor] t.py:1 — 결과 미정", outcomes="outcome: unstated"),            # 4 gate
            r_line(5, "[convention/Minor] src/a.py:2 — 이름", rec="2"),                            # 5 ignore
            r_line(6, "[defect/Major] src/a.py:3 — 무시 권장", rec="2"),                           # 6 gate
            r_line(7, "[defect/Major] src/a.py:4 — 빈 값"),                                       # 8 apply
            D_LINE,
        ]
        out, raw = self.triage(lines)
        self.assertEqual(out["ROUND"], "1")
        self.assertEqual(out["REASK"], "R-1")
        self.assertEqual(out["GATE"], "R-2,R-3,R-4,R-6,D-1")
        self.assertEqual((out["AUTO_IGNORE"], out["AUTO_APPLY"], out["FOLLOWUP"]), ("R-5", "R-7", ""))
        self.assertEqual(out["NEXT"], "reask")
        self.assertIn("CARD auto_handled | R-5 ignored, R-7 applied\n", raw)
        self.assertIn(D_LINE + "\n", raw)

    def test_followup_round(self):
        lines = [r_line(1, "[docs/Minor] README.md:3 — 설명"), r_line(2, "[security/Nit] src/a.py:1 — 표기"),
                 r_line(3, "[defect/Major] src/a.py:4 — 빈 값")]
        out, _ = self.triage(lines, "--round", "3")
        self.assertEqual((out["FOLLOWUP"], out["GATE"], out["AUTO_APPLY"]), ("R-1,R-2", "R-3", ""))
        self.ok("state", "set", self.key, "rollbacks.review=2")
        out, _ = self.triage(lines)
        self.assertEqual((out["ROUND"], out["FOLLOWUP"]), ("3", "R-1,R-2"))

    def test_reasked_forwards_unclassified(self):
        out, raw = self.triage([r_line(1, "src/x.py — 머리 없음")], "--reasked")
        self.assertEqual((out["GATE"], out["NEXT"]), ("R-1", "gate"))
        gate_line = [ln for ln in raw.splitlines() if ln.startswith("R-1 |")][0]
        self.assertIn("| [unclassified] src/x.py — 머리 없음 |", gate_line)
        self.assertEqual(decision.validate_question_line(gate_line), [])

    def test_combined_history_is_idempotent_and_does_not_resolve_gates(self):
        auto = r_line(1, "[defect/Major] src/a.py:4 — 빈 값")
        self.triage([auto])
        self.triage([auto])
        args = ("gates", "delegated", self.key, self.write("question.md", D_LINE),
                "--question-id", "D-1", "--basis-file", self.write("basis", "이번 문구는 권장안을 위임함"))
        self.assertIn("RECORDED=D-1: 2", self.ok(*args))
        self.assertEqual(self.aw(*args, "--run-key", "task-0002")[0], 3)
        history = json.loads(self.ok("gates", "history", self.key))
        self.assertEqual([row["source"] for row in history], ["auto", "delegated"])
        self.assertEqual([row["resolution"] for row in history], ["auto_apply", "2"])
        self.assertIn("위임", history[1]["basis"])
        self.assertEqual(json.loads(self.ok("status", self.key, "--json"))["history"], history)

    def test_only_auto_moves_on(self):
        out, _ = self.triage([r_line(1, "[defect/Major] src/a.py:4 — 빈 값")])
        self.assertEqual(out["NEXT"], "implement")
        out, _ = self.triage([r_line(1, "[nit/Nit] src/a.py:4 — 취향", rec="2")])
        self.assertEqual(out["NEXT"], "verify")

    def test_reads_ship_report(self):
        text = report("needs_decision", "ship", artifacts="change=C-0002 · head=3f2a91c",
                      decisions=[r_line(1, "[defect/Major] src/login.py:42 — 빈 값")])
        out = self.kv(self.ok("triage", self.key, self.write("ship.md", text)))
        self.assertEqual(out["AUTO_APPLY"], "R-1")


class TriageOffTest(RunnerCase):
    extra_profile = "\n[limits]\nreview_auto_triage = false\n"

    def test_all_gate(self):
        out = self.kv(self.ok("triage", self.key, self.write("r.md", r_line(1, "[defect/Major] a.py:1 — x") + "\n")))
        self.assertEqual((out["GATE"], out["AUTO_APPLY"]), ("R-1", ""))


class CardTest(RunnerCase):
    def test_card_from_state(self):
        self.ok("state", "set", self.key, "rollbacks.review=1", "rollbacks.checks=2", 'handoffs=["/w/h1.md"]')
        out = self.ok("card", self.key, "--stage", "ship", "--done", "리뷰 2회차, 지적 3개 중 1개 자동 처리",
                      "--why", "안이 둘이다", "--evidence", "C-0004", "--evidence", "/w/ledger.md",
                      "--auto", "CARD auto_handled | R-1 applied")
        self.assertEqual(gate.validate_card(out), [])
        self.assertEqual(out.splitlines(), [
            "STAGE: ship W-0004 로그인 실패 안내 문구",
            "CARD done | 리뷰 2회차, 지적 3개 중 1개 자동 처리",
            "CARD why_ask | 안이 둘이다",
            "CARD evidence | C-0004 · /w/ledger.md",
            "CARD rollbacks | checks=2, review=1 · handoff 1",
            "CARD auto_handled | R-1 applied",
        ])

    def test_card_defaults_and_extra_rollbacks(self):
        out = self.ok("card", self.key, "--stage", "approval", "--rollback", "plan=1")
        self.assertIn("CARD why_ask | unverified\n", out)
        self.assertIn("CARD rollbacks | plan=1 · handoff 0\n", out)
        self.assertEqual(gate.validate_card(out), [])

    def test_bad_stage_word(self):
        self.assertEqual(self.aw("card", self.key, "--stage", "deploy")[0], 2)


if __name__ == "__main__":
    unittest.main()
