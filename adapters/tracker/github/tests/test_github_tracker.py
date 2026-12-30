"""github 트래커 어댑터(tracker/v1) 테스트. 가짜 gh(fake_gh.py)를 AW_GH 로 가리킨다.

모든 파일은 임시 폴더 안에 쓴다. 실제 gh · github 은 부르지 않는다.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from awf import REPO_ROOT, adapters, profile
from awf.tracker_base import TrackerError, open_tracker
from test_tracker_local import BODY

GithubTracker = adapters.load("tracker", "github").GithubTracker

AW = [sys.executable, str(REPO_ROOT / "scripts" / "aw.py")]
FAKE = Path(__file__).with_name("fake_gh.py")
PLAN = "<!-- aw:plan -->\n## 구현 계획\n\n- T-01 문구를 바꾼다\n"
NEW_BLOCK = "\n<!-- aw:begin:ac -->\n- [ ] AC-03 버튼 색은 그대로다.\n<!-- aw:end:ac -->\n"


class GithubTrackerTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = root / "proj"
        self.state_dir = root / "state"
        self.work = root / "work"
        (self.repo / ".agent-workflow").mkdir(parents=True)
        (self.state_dir / "items").mkdir(parents=True)
        self.profile_path = self.repo / ".agent-workflow" / "profile.toml"
        self.profile_path.write_text(
            f'version = 1\n[project]\nname = "todo"\n[paths]\nstate_dir = "{self.state_dir}"\n'
            f'work_dir = "{self.work}/{{slug}}"\n[tracker]\nkind = "github"\nrepo = "o/r"\n', encoding="utf-8")
        self.fake_state = root / "gh.json"
        self.write_fake({
            "login": "me",
            "issues": {
                "42": {"number": 42, "title": "완료 버튼 문구", "body": BODY, "state": "open", "state_reason": None,
                       "labels": [{"name": "spec:SPEC-0001"}, {"name": "step:S1"}], "type": {"name": "Task"},
                       "parent_issue_url": "https://api.github.com/repos/o/r/issues/40",
                       "html_url": "https://github.com/o/r/issues/42"},
                "43": {"number": 43, "title": "PR", "body": "", "state": "open", "labels": [],
                       "pull_request": {"url": "x"}, "html_url": "https://github.com/o/r/pull/43"},
            },
            "comments": {},
        })
        self.env = mock.patch.dict(os.environ, {
            "AW_PROFILE": str(self.profile_path), "AW_KEY": "",
            "AW_GH": f"{sys.executable} {FAKE}", "FAKE_GH_STATE": str(self.fake_state)})
        self.env.start()
        self.prof = profile.load(self.profile_path)
        self.t = open_tracker(self.prof)
        self.set_state("42", item_id="42")

    def aw(self, *args):
        return subprocess.run([*AW, "tracker", *args], capture_output=True, text=True, cwd=self.tmp.name,
                              env=dict(os.environ))

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def write_fake(self, data):
        self.fake_state.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def fake(self):
        return json.loads(self.fake_state.read_text(encoding="utf-8"))

    def remote_body(self, n="42"):
        return self.fake()["issues"][n]["body"]

    def set_remote_body(self, body, n="42"):
        st = self.fake()
        st["issues"][n]["body"] = body
        self.write_fake(st)

    def add_remote_comment(self, body, user="someone", n="42"):
        st = self.fake()
        st["seq"] = st.get("seq", 9000) + 1
        cid = str(st["seq"])
        st["comments"][cid] = {"id": cid, "issue": n, "body": body, "user": user,
                               "created_at": f"2026-12-11T00:00:{st['seq'] % 60:02d}Z",
                               "html_url": f"https://github.com/o/r/issues/{n}#issuecomment-{cid}"}
        self.write_fake(st)
        return cid

    def set_state(self, key, **fields):
        data = {"version": 1, "key": key, "status": "active", "work_dir": str(self.work / key), **fields}
        (self.state_dir / "items" / f"{key}.json").write_text(json.dumps(data), encoding="utf-8")

    def journal(self, key="42"):
        p = self.state_dir / "tracker" / "journal" / f"{key}.jsonl"
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def assertTrackerError(self, code, error, fn, *a, **kw):
        with self.assertRaises(TrackerError) as cm:
            fn(*a, **kw)
        self.assertEqual((cm.exception.code, cm.exception.error), (code, error), cm.exception.reason)
        return cm.exception


class PublishTest(GithubTrackerTestBase):
    def setUp(self):
        super().setUp()
        self.prof["paths"]["specs_dir"] = str(self.repo / "knowledge")
        self.spec = self.repo / "knowledge/SPEC-0001-todo.md"
        self.spec.parent.mkdir()
        from test_decompose import SPEC_3
        self.spec.write_text(SPEC_3.replace("SPEC-0000", "SPEC-0001").replace(
            "domain: tasks", "domain: tasks\nlocal_aliases:\n  - UI_DIR=화면 폴더\n"
            "local_id_patterns:\n  - 지적 K[0-9]+").replace("사용자는 마감을", "사용자는 UI_DIR에서 마감을"))
        self.args = dict(key="new-todo", role="analyze", kind="task", title="완료 문구", body=BODY,
                         spec_ref="SPEC-0001", step="S1")
        self.config = self.prof["tracker"]["github"]

    def board(self, **fake):
        self.config["project"] = {"owner": "o", "number": 1, "map": {"open": "Todo", "in_progress": "Doing",
                                                                      "done": "Done", "closed": "Cancelled"}}
        self.write_fake({**self.fake(), **fake})
        self.t = open_tracker(self.prof)

    def test_preview_and_rules(self):
        self.profile_path.write_text(self.profile_path.read_text().replace(
            "[paths]", '[paths]\nauthoring_rules = ["team.md"]'))
        self.profile_path.with_name("profile.local.toml").write_text('[paths]\nauthoring_rules = ["my rules.md"]')
        draft = self.repo / "draft.md"
        draft.write_text(BODY)
        args = ("create", "--key", "new-test", "--kind", "task", "--title", "버튼 문구", "--body", str(draft))
        self.assertIn("authoring-rules", self.aw(*args).stdout)
        (self.repo / "team.md").write_text("aw-title-prefix: [화면]")
        (self.repo / "my rules.md").write_text("aw-title-prefix: [개인]\naw-labels: ui")
        preview = json.loads(self.aw(*args, "--dry-run").stdout)
        self.assertEqual(preview["meta"]["title"], "[화면] 버튼 문구")
        self.assertEqual(preview["meta"]["labels"], ["ui"])
        self.assertFalse(self.fake().get("calls"))
        self.assertFalse(self.journal("new-test"))
        self.write_fake({**self.fake(), "labels": ["ui"]})
        self.assertEqual(self.aw(*args).returncode, 0)
        self.assertEqual(self.fake()["issues"]["44"]["title"], preview["meta"]["title"])
        self.assertEqual(self.fake()["issues"]["44"]["labels"], [{"name": "ui"}])

    def test_block_all_fields_before_writes(self):
        self.prof["tracker"].update(public_forbidden=["내부[0-9]+"], public_allow=["내부1", ".*SPEC.*"])
        for field, value in [("title", "UI_DIR"), ("body", BODY + "\n지적 K3"), ("labels", ["내부2"]),
                             ("attachments", ["UI_DIR.png#그림"]), ("attachments", ["safe.png#지적 K4"]),
                             ("body", BODY + "\nSPEC-0001"), ("title", str(self.repo / "knowledge/file")),
                             ("body", BODY + "\n/tmp/cache")]:
            exc = self.assertTrackerError(2, "public-leak", self.t.create_item, **{**self.args, field: value})
            self.assertNotIn(str(value), str(exc.extra))
        self.assertFalse(self.fake().get("calls"))
        self.assertFalse(self.journal("new-todo"))
        self.assertEqual(self.t.preview_item(**{**self.args, "title": "내부1"})["warnings"], [])

    def test_no_leak_in_error(self):
        path = self.repo / "draft.md"
        path.write_text(BODY + "\n/private/example/hidden")
        result = self.aw("create", "--key", "new-todo", "--kind", "task", "--title", "문구", "--body", str(path))
        self.assertEqual(result.returncode, 2)
        self.assertIn("RULE=system-path", result.stdout)
        self.assertNotIn("hidden", result.stdout + result.stderr)

    def test_remote_label_and_verification_paths(self):
        kw = dict(key="42", role="verify", rid="42")
        self.assertTrackerError(2, "public-leak", self.t.comment, **kw, body="지적 K2")
        self.assertTrackerError(2, "public-leak", self.t.comment, **kw, body="결과", attachments=["a.png#UI_DIR"])
        self.assertTrackerError(2, "public-leak", self.t.comment, **kw, body="결과", attachments=["../a.png"])
        self.assertFalse(self.fake()["comments"])
        self.assertFalse(self.journal())
        before = self.remote_body().replace("AC-01", "AC-01 UI_DIR", 1)
        self.set_remote_body(before)
        self.t.check_ac(key="42", role="verify", item="42", ids=["AC-01"])
        self.assertIn("UI_DIR", self.remote_body())

    def test_records_and_change(self):
        self.set_state("42", item_id="42", spec_ref="SPEC-0001")
        call = dict(key="42", role="analyze")
        self.assertTrackerError(2, "public-leak", self.t.comment, **call, rid="42", body="지적 K2")
        self.assertTrackerError(2, "public-leak", self.t.set_decision, **call, item="42",
                                qid="D-1", answer="UI_DIR", source="결정")
        self.assertTrackerError(2, "public-leak", self.t.create_change, key="42", role="ship",
                                item=None, title="지적 K4", branch="a", body="공개")
        self.assertTrackerError(2, "public-leak", self.t.create_change, key="42", role="ship",
                                item="42", title="문구", branch="a", body="지적 K4")
        rec = self.t.comment(**call, rid="42", body=PLAN)["RECORD"]
        self.assertTrackerError(2, "public-leak", self.t.edit_comment, **call, record=rec, body=PLAN + "UI_DIR")
        self.assertEqual(self.fake()["comments"][rec]["body"], PLAN)
        self.assertEqual(len(self.journal()), 1)

    def test_only_edited_lines(self):
        self.set_remote_body("기존 SPEC-0001\n" + BODY)
        self.t.pull_body(key="42", rid="42")
        before = self.remote_body()
        kw = dict(key="42", role="analyze", rid="42")
        self.assertTrackerError(2, "public-leak", self.t.push_body, **kw,
                                body=before + NEW_BLOCK.replace("버튼", "SPEC-0001"))
        self.assertEqual(self.remote_body(), before)
        self.t.push_body(**kw, body=before + NEW_BLOCK)
        self.assertTrue(self.remote_body().startswith(before))

    def test_without_labels_resolves_new_key_and_pre_report_comments(self):
        self.config["spec_labels"] = False
        self.write_fake({**self.fake(), "labels": ["spec:SPEC-0001", "step:S1"]})
        self.t.create_item(**self.args, labels=["step:S1"])
        self.assertFalse(self.fake()["issues"]["44"]["labels"])
        self.assertTrackerError(2, "public-leak", self.t.comment, key="new-todo", role="analyze",
                                rid="44", body="지적 K2")
        self.set_state("new-todo", item_id="44", spec_ref="SPEC-0001", step="S1")
        self.assertEqual(self.t.get_item("44")["step"], "S1")
        self.set_state("new-other", item_id="44", spec_ref="SPEC-0002")
        self.assertTrackerError(3, "spec-conflict", self.t.get_item, "44")

    def test_decompose_all_before_first_write(self):
        from awf import decompose
        rule = self.repo / "team.md"
        rule.write_text("aw-title-prefix: [작업]\naw-labels: ui")
        self.prof["paths"]["authoring_rules"] = [str(rule)]
        self.config["spec_labels"] = False
        self.prof["tracker"]["public_forbidden"] = ["알림을 끈다"]
        for dry in (True, False):
            self.assertTrackerError(2, "public-leak", decompose.decompose, self.prof, "SPEC-0001", dry_run=dry)
        self.assertFalse(self.fake().get("calls"))
        self.prof["tracker"]["public_forbidden"] = []
        preview = decompose.decompose(self.prof, "SPEC-0001", dry_run=True)
        for meta, body in preview["items"]:
            self.assertIn("화면 폴더", body)
            self.assertTrue(meta["title"].startswith("[작업]"))
            self.assertEqual(meta["labels"], ["ui"])
        decompose.decompose(self.prof, "SPEC-0001")
        self.assertEqual(self.t.get_item("44")["spec_ref"], "SPEC-0001")
        self.assertEqual(self.t.get_item("45")["step"], "S1")

    def test_preflight(self):
        self.board(scope="read:project")
        self.assertTrackerError(1, "board-scope", self.t.preflight)
        self.board(scope="repo, project")
        self.assertEqual(self.t.preflight()["BOARD"], "readable")
        self.config["project"]["map"]["open"] = "unknown"
        self.assertTrackerError(2, "board-option", self.t.preflight)
        self.board(board_denied=True)
        self.assertTrackerError(1, "board", self.t.preflight)
        self.assertNotIn("board", self.fake())

    def test_assignment_with_partial_board_and_missing_label(self):
        self.config["assignees"] = ["@me", "missing"]
        self.board(fail_add=True)
        result = self.t.create_item(**self.args)
        self.assertEqual(result["ITEM"], "44")
        self.assertEqual(self.fake()["issues"]["44"]["assignees"], ["me"])
        for warning in ("assignee-missing", "board-partial", "kind:task"):
            self.assertIn(warning, result["WARN"])
        self.write_fake({**self.fake(), "fail_add": False})
        kw = dict(key="new-todo", role="supervisor", item="44", status="open")
        self.assertEqual(self.t.sync_board(**kw)["BOARD"], "set")
        self.assertEqual(self.fake()["board"]["44"], "opt-Todo")
        self.assertEqual(self.t.sync_board(**kw)["MARK"], "already")
        self.assertTrackerError(4, "not-allowed", self.t.sync_board, **{**kw, "role": "analyze"})
        st = self.fake()
        st["issues"]["44"]["state"] = "closed"
        self.write_fake(st)
        self.assertTrackerError(3, "conflict", self.t.sync_board, **kw)
        self.assertEqual(self.fake()["issues"]["44"]["state"], "closed")
        self.assertEqual(self.t.sync_board(**{**kw, "status": "done"})["MARK"], "set")

    def test_resume_after_add_does_not_reset_manual_value(self):
        self.board(fail_status=True)
        args = {**self.args, "role": "planner", "key": "SPEC-0001"}
        self.assertIn("board-partial", self.t.create_item(**args)["WARN"])
        self.assertEqual(self.fake()["board"], {"44": None})
        self.write_fake({**self.fake(), "fail_status": False, "board": {"44": "opt-Doing"}})
        self.assertEqual(self.t.create_item(**args)["ITEM"], "44")
        st = self.fake()
        self.assertEqual(st["board"]["44"], "opt-Doing")
        self.assertEqual(sum(c[:2] == ["issue", "create"] for c in st["calls"]), 1)
        self.assertEqual(sum("addProjectV2ItemById" in str(c) for c in st["calls"]), 1)

    def test_retry_only_field_when_already_added(self):
        self.board(fail_status=True)
        self.t.create_item(**self.args)
        self.write_fake({**self.fake(), "fail_status": False})
        result = self.t.sync_board(key="new-todo", item="44", role="supervisor", status="open")
        self.assertEqual(result["MARK"], "set")
        st = self.fake()
        self.assertEqual(st["board"]["44"], "opt-Todo")
        self.assertEqual(sum("addProjectV2ItemById" in str(c) for c in st["calls"]), 1)
        self.assertEqual(sum(c[:2] == ["issue", "create"] for c in st["calls"]), 1)

    def test_board_only_and_label_retry(self):
        self.board()
        kw = dict(key="42", role="supervisor", item="42", status="in_progress")
        self.assertEqual(self.t.set_status(**kw)["MARK"], "set")
        self.assertEqual(self.t.set_status(**kw)["MARK"], "already")
        self.assertEqual(self.t.get_item("42")["status"], "in_progress")
        self.prof["tracker"]["in_progress_label"] = "working"
        self.write_fake({**self.fake(), "board": {"42": "opt-Todo"}, "fail_status": True})
        self.assertEqual(self.t.set_status(**kw)["WARN"], "board-partial")
        self.write_fake({**self.fake(), "fail_status": False})
        self.assertEqual(self.t.set_status(**kw)["ISSUE"], "already")
        self.assertEqual(self.fake()["board"]["42"], "opt-Doing")
        self.assertEqual(self.t.set_status(**{**kw, "status": "done"})["BOARD"], "set")
        self.assertEqual(self.fake()["board"]["42"], "opt-Done")


class CreateTest(GithubTrackerTestBase):
    def create(self, **kw):
        args = dict(key="new-todo", role="analyze", kind="task", title="완료 버튼 문구", body=BODY)
        return self.t.create_item(**{**args, **kw})

    def writes(self):
        return [c for c in self.fake().get("calls", []) if c[:2] == ["issue", "create"]]

    def test_labels_relations_and_ownership(self):
        self.write_fake({**self.fake(), "labels": ["ui", "kind:task", "spec:SPEC-0001", "step:S2", "route:standard"]})
        out = self.create(labels=["ui", "unknown"], parent="#42", depends_on=["42"],
                          spec_ref="SPEC-0001", step="S2", route="standard")
        self.assertEqual(out["ITEM"], "44")
        self.assertEqual(out["LOCATION"], "https://github.com/o/r/issues/44")
        self.assertIn("생략한 라벨 unknown", out["WARN"])
        self.assertIn("no-local-terms", out["WARN"])
        item = self.t.get_item("44")
        self.assertEqual(item["body"], BODY)
        self.assertEqual((item["parent"], item["depends_on"]), ("42", ["42"]))
        self.assertEqual((item["kind"], item["spec_ref"], item["step"], item["route"]),
                         ("task", "SPEC-0001", "S2", "standard"))
        self.assertEqual(self.journal("new-todo")[0]["location"], out["LOCATION"])
        self.assertTrackerError(4, "item-exists", self.create)
        self.assertEqual(len(self.writes()), 1)
        self.assertNotIn(BODY, self.writes()[0])
        self.t.set_decision(key="new-todo", role="analyze", item="44", qid="D-1", answer="1", source="사용자")

    def test_native_type_and_retry_after_verification_failure(self):
        self.write_fake({**self.fake(), "types": ["Task"]})
        with mock.patch.object(self.t, "_issue", side_effect=TrackerError(1, "source", "조회 실패")):
            exc = self.assertTrackerError(1, "source", self.create)
        self.assertEqual(exc.extra["ITEM"], "44")
        self.assertEqual(self.t.get_item("44")["kind"], "task")
        self.assertIn("--type", self.writes()[0])
        exc = self.assertTrackerError(4, "item-exists", self.create)
        self.assertEqual(exc.extra["ITEM"], "44")
        self.assertEqual(len(self.writes()), 1)

    def test_planner_rechecks_dependencies_without_reposting(self):
        args = {"role": "planner", "key": "SPEC-0001", "spec_ref": "SPEC-0001", "step": "S2", "depends_on": ["42"]}
        with mock.patch.object(self.t, "_blockers", return_value=[]):
            exc = self.assertTrackerError(3, "conflict", self.create, **args)
        self.assertEqual(exc.extra["ITEM"], "44")
        self.assertTrackerError(3, "conflict", self.create, title="다른 작업", **args)
        self.assertEqual(self.create(**args)["ITEM"], "44")
        self.assertEqual(len(self.writes()), 1)

    def test_refuse_before_remote_call(self):
        self.assertTrackerError(4, "item-exists", self.create, key="42")
        self.assertTrackerError(4, "not-allowed", self.create, role="verify")
        self.assertTrackerError(2, "invalid-item", self.create, body="x")
        self.assertTrackerError(2, "invalid-item", self.create, step="S1")
        self.assertTrackerError(2, "bad-id", self.create, parent="W-0001")
        self.assertTrackerError(2, "usage", self.create, key="../bad")
        self.assertFalse(self.fake().get("calls"))
        self.assertTrackerError(1, "unsupported", self.create, depends_on=["43"])
        self.assertFalse(self.writes())

    def test_partial_attachment_preserves_issue_and_remote_body(self):
        self.set_state("new-todo")
        root = Path(self.tmp.name)
        (root / "ok.png").write_bytes(b"test")
        exc = self.assertTrackerError(5, "attach-partial", self.create, base_dir=str(root),
                                      body=BODY + "\n![A](./ok.png)\n![B](./bad.png)\n",
                                      attachments=["ok.png#A", "bad.png#B"])
        self.assertEqual((exc.extra["ITEM"], exc.extra["MISSING"]), ("44", ["bad.png"]))
        self.assertEqual(self.journal("new-todo")[0]["id"], "44")
        self.assertIn("user-attachments", self.remote_body("44"))
        self.assertEqual((self.work / "new-todo/pulled/item-44.md").read_text(), self.remote_body("44"))
        self.assertTrackerError(4, "item-exists", self.create)
        self.assertEqual(len(self.writes()), 1)

    def test_unknown_result_blocks_retry_even_with_changed_title(self):
        self.write_fake({**self.fake(), "lost_response": True})
        self.assertTrackerError(1, "create-unknown", self.create)
        self.assertTrackerError(1, "create-unknown", self.create, title="수정")
        self.assertEqual(len(self.writes()), 1)
        self.assertFalse(self.journal("new-todo"))

    def test_timeout_after_issue_creation_keeps_pending_request(self):
        run = subprocess.run

        def lose_response(cmd, **kwargs):
            result = run(cmd, **kwargs)
            if cmd[len(self.t.gh):][:2] == ["issue", "create"]:
                self.assertGreater(kwargs.get("timeout", 0), 0)
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"], output=result.stdout)
            return result

        with mock.patch.object(subprocess, "run", side_effect=lose_response):
            self.assertTrackerError(1, "create-unknown", self.create)
        self.assertTrackerError(1, "create-unknown", self.create)
        self.assertEqual(len(self.writes()), 1)
        self.assertFalse(self.journal("new-todo"))

    def test_read_timeout_omits_command_and_output(self):
        timeout = subprocess.TimeoutExpired(["hidden-arg"], 1, output="hidden-output")
        with mock.patch.object(subprocess, "run", side_effect=timeout):
            error = self.assertTrackerError(1, "source", self.t._run, ["api", "user"])
        self.assertNotIn("hidden", error.reason)

    def test_foreign_url_is_not_accepted(self):
        self.write_fake({**self.fake(), "create_url": "https://github.com/other/repo/issues/42"})
        self.assertTrackerError(1, "create-unknown", self.create)
        self.assertFalse(self.journal("new-todo"))

    def test_concurrent_create(self):
        from concurrent.futures import ThreadPoolExecutor

        def attempt(_):
            try:
                return self.create()["ITEM"]
            except TrackerError as exc:
                return exc.error

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(attempt, range(2)), ["44", "item-exists"])
        self.assertEqual(len(self.writes()), 1)

    def test_create_cli_through_plan_and_approval(self):
        from awf import runner, state
        from test_runner import report

        key = "new-todo"
        state.init(self.prof, key, "standard")
        draft = Path(self.tmp.name) / "draft.md"
        draft.write_text(BODY, encoding="utf-8")
        r = self.aw("create", "--key", key, "--kind", "task", "--title", "버튼", "--body", str(draft))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        output = dict(line.split("=", 1) for line in r.stdout.splitlines())
        n = output["ITEM"]
        check = draft.with_name("item-check.md")
        pulled = self.aw("pull", n, "--key", key, "--out", str(check))
        self.assertEqual(pulled.returncode, 0, pulled.stdout + pulled.stderr)
        self.assertEqual(check.read_text(), BODY)
        plan_file = draft.with_name("plan.md")
        plan_file.write_text(PLAN, encoding="utf-8")
        posted = self.aw("comment", n, str(plan_file), "--key", key, "--role", "analyze")
        self.assertEqual(posted.returncode, 0, posted.stdout + posted.stderr)
        plan = dict(line.split("=", 1) for line in posted.stdout.splitlines())
        text = report("done", "analyze", artifacts=f"item={n} · plan={plan_file} · plan_record={plan['LOCATION']}",
                      writes=f"{n} · body · {output['LOCATION']}", next_input="approval")
        result = runner.apply_report(self.prof, key, text)
        self.assertEqual(result["next"], "approval", result)
        saved = state.read(self.prof, key)
        self.assertEqual((saved["status"], saved["item_id"], saved["plan_ref"]), ("waiting", "44", plan["LOCATION"]))
        self.assertEqual(self.fake()["comments"][plan["RECORD"]]["issue"], n)

    def test_decompose_wait_resume_and_link(self):
        from awf import decompose, specstore
        from test_decompose import SPEC_3

        path = Path(self.tmp.name) / "spec.md"
        path.write_text(SPEC_3.replace("SPEC-0000", "SPEC-0001"), encoding="utf-8")

        def run(**kw):
            return decompose.decompose(self.prof, str(path), **kw)

        self.assertEqual(run(dry_run=True)["decompose"], "dry-run")
        self.assertFalse(self.fake().get("calls"))
        with mock.patch.object(specstore, "link", side_effect=OSError("중단")):
            with self.assertRaises(OSError):
                run()
        self.assertEqual(len(self.writes()), 1)
        out = run(ready_only=True)
        self.assertEqual((out["parent"], out["created"], out["waiting"]), ("44", ["S1:45"], ["S2", "S3"]))
        self.assertTrue(out["warnings"])
        self.assertEqual(run(ready_only=True)["reason"], "waiting")
        with mock.patch.object(GithubTracker, "get_item", side_effect=TrackerError(1, "source", "조회 실패")):
            self.assertTrackerError(1, "source", run, ready_only=True)
        self.assertEqual(len(self.writes()), 2)
        st = self.fake()
        st["issues"]["45"]["state"] = "closed"
        self.write_fake(st)
        self.assertEqual(run(ready_only=True)["created"], ["S2:46"])
        self.assertEqual(run()["created"], ["S3:47"])
        self.assertEqual(run()["reason"], "all-linked")
        self.assertEqual(len(self.writes()), 4)
        self.assertEqual(len(self.journal("SPEC-0001")), 4)
        self.assertEqual([s["item"] for s in specstore.steps(path.read_text())], ["45", "46", "47"])
        self.assertEqual(self.t.get_item("47")["depends_on"], ["46"])
        self.assertEqual(self.t.get_item("46")["parent"], "44")
        self.assertFalse((self.state_dir / "tracker/items").exists())


class ReadTest(GithubTrackerTestBase):
    def test_open_tracker_picks_github(self):
        self.assertIsInstance(self.t, GithubTracker)

    def test_get_item_maps_fields(self):
        item = self.t.get_item("42")
        self.assertEqual(item["id"], "42")
        self.assertEqual(item["kind"], "task")
        self.assertEqual(item["status"], "open")
        self.assertEqual(item["parent"], "40")
        self.assertEqual((item["spec_ref"], item["step"]), ("SPEC-0001", "S1"))
        self.assertTrue(item["updated_at"].startswith("sha256:"))
        self.assertEqual(item["body"], BODY)

    def test_closed_status(self):
        st = self.fake()
        st["issues"]["42"].update(state="closed", state_reason="not_planned")
        self.write_fake(st)
        self.assertEqual(self.t.get_item("42")["status"], "closed")

    def test_pr_number_is_unsupported(self):
        self.assertTrackerError(1, "unsupported", self.t.get_item, "43")

    def test_missing_issue_is_not_found(self):
        self.assertTrackerError(2, "not-found", self.t.get_item, "999")

    def test_bad_id(self):
        self.assertTrackerError(2, "bad-id", self.t.get_item, "W-0001")

    def test_pull_writes_original_copy(self):
        out = self.t.pull_body(rid="42", key="42")
        md = Path(out["BODY"])
        self.assertEqual(md, self.work / "42" / "pulled" / "item-42.md")
        self.assertEqual(md.read_text(encoding="utf-8"), BODY)

    def test_pull_record(self):
        cid = self.add_remote_comment("hello")
        out = self.t.pull_body(rid=cid, key="42", target="record")
        self.assertTrue(out["BODY"].endswith(f"record-{cid}.md"))

    def test_records_read_all_pages_in_order(self):
        ids = [self.add_remote_comment(f"c{i}") for i in range(5)]
        recs = self.t.list_records(rid="42", key="42")
        self.assertEqual([r["id"] for r in recs], ids)
        self.assertFalse(any(r["own"] for r in recs))
        self.assertNotIn("body", recs[0])
        self.assertIn("body", self.t.list_records(rid="42", full=True)[0])


class PushTest(GithubTrackerTestBase):
    def test_add_block(self):
        self.t.pull_body(rid="42", key="42")
        new = BODY + NEW_BLOCK
        out = self.t.push_body(key="42", role="analyze", rid="42", body=new)
        self.assertEqual(self.remote_body(), new)
        self.assertEqual(out["UPDATED_AT"], self.t.get_item("42")["updated_at"])
        self.assertEqual(self.journal()[-1]["op"], "push_body")
        # 원본 사본이 새 본문으로 바뀌어 다음 push 의 기준이 된다
        self.assertEqual((self.work / "42" / "pulled" / "item-42.md").read_text(encoding="utf-8"), new)

    def test_human_line_change_is_rejected(self):
        self.t.pull_body(rid="42", key="42")
        bad = BODY.replace("사람이 남긴 메모: 문구는 짧게.", "사람이 남긴 메모: 지웠다.")
        e = self.assertTrackerError(4, "body-guard", self.t.push_body, key="42", role="analyze", rid="42", body=bad)
        self.assertTrue(e.extra.get("violations"))
        self.assertEqual(self.remote_body(), BODY)

    def test_remote_body_change_is_conflict(self):
        self.t.pull_body(rid="42", key="42")
        self.set_remote_body(BODY + "\n사람이 더 쓴 줄\n")
        self.assertTrackerError(3, "conflict", self.t.push_body, key="42", role="analyze", rid="42",
                                body=BODY + NEW_BLOCK)

    def test_new_comment_is_not_conflict(self):
        """갱신 표지가 본문 해시라 댓글이 늘어도 충돌이 아니다(updatedAt 을 쓰면 충돌이 된다)."""
        self.t.pull_body(rid="42", key="42")
        self.add_remote_comment("다른 사람 댓글")
        self.t.push_body(key="42", role="analyze", rid="42", body=BODY + NEW_BLOCK)
        self.assertEqual(self.remote_body(), BODY + NEW_BLOCK)

    def test_push_without_pull(self):
        self.assertTrackerError(2, "not-pulled", self.t.push_body, key="42", role="analyze", rid="42",
                                body=BODY + NEW_BLOCK)

    def test_other_key_item_is_rejected(self):
        self.set_state("new-x", item_id="7")
        self.assertTrackerError(4, "not-own-item", self.t.push_body, key="new-x", role="analyze", rid="42",
                                body=BODY, work_dir=str(self.work / "x"))

    def test_item_number_as_key_is_not_enough(self):
        """키가 이슈 번호여도 상태 item_id 가 없으면 이 키의 항목이 아니다(사람 이슈를 지킨다)."""
        st = self.fake()
        st["issues"]["44"] = {**st["issues"]["42"], "number": 44, "html_url": "https://github.com/o/r/issues/44"}
        self.write_fake(st)
        self.t.pull_body(rid="44", key="44", work_dir=str(self.work / "44"))
        self.assertTrackerError(4, "not-own-item", self.t.push_body, key="44", role="analyze", rid="44",
                                body=BODY + NEW_BLOCK, work_dir=str(self.work / "44"))
        self.assertTrackerError(4, "not-own-item", self.t.set_decision, key="44", role="analyze", item="44",
                                qid="D-1", answer="1", source="x")
        self.assertEqual(self.remote_body("44"), BODY)

    def test_push_partial_attachment_is_recorded(self):
        self.t.pull_body(rid="42", key="42")
        new = BODY + "\n<!-- aw:begin:screen-draft -->\n![b](./gone.png)\n<!-- aw:end:screen-draft -->\n"
        self.assertTrackerError(5, "attach-partial", self.t.push_body, key="42", role="analyze", rid="42",
                                body=new, attachments=["./gone.png#b"], base_dir=self.tmp.name)
        self.assertEqual(self.journal()[-1]["op"], "push_body")
        # 원본 사본이 쓴 본문으로 바뀌어 다음 push 가 거짓 충돌이 되지 않는다
        fixed = new.replace("![b](./gone.png)", "그림 없음")
        self.t.push_body(key="42", role="analyze", rid="42", body=fixed)
        self.assertEqual(self.remote_body(), fixed)

    def test_role_not_allowed(self):
        self.t.pull_body(rid="42", key="42")
        self.assertTrackerError(4, "not-allowed", self.t.push_body, key="42", role="implement", rid="42",
                                body=BODY + NEW_BLOCK)

    def test_attachments_partial(self):
        self.t.pull_body(rid="42", key="42")
        cap = Path(self.tmp.name) / "caps"
        cap.mkdir()
        (cap / "sc01.png").write_bytes(b"\x89PNG\r\n")
        new = BODY + ("\n<!-- aw:begin:screen-draft -->\n![a](./sc01.png)\n![b](./sc02.png)\n"
                      "<!-- aw:end:screen-draft -->\n")
        e = self.assertTrackerError(5, "attach-partial", self.t.push_body, key="42", role="analyze", rid="42",
                                    body=new, attachments=["./sc01.png#a", "./sc02.png#b"], base_dir=str(cap))
        self.assertEqual(e.extra["MISSING"], ["./sc02.png"])
        remote = self.remote_body()
        self.assertIn("user-attachments/assets/fake-1", remote)
        self.assertIn("](./sc02.png)", remote)


class RewriteTest(GithubTrackerTestBase):
    def test_decide_fills_empty_cell(self):
        out = self.t.set_decision(key="42", role="analyze", item="42", qid="D-1", answer="2", source="게이트 gate-0007")
        self.assertEqual(out["DECISION"], "2 — 게이트 gate-0007")
        self.assertIn("| 2 — 게이트 gate-0007 |", self.remote_body())
        self.assertIn("사람이 남긴 메모: 문구는 짧게.", self.remote_body())
        self.assertTrackerError(3, "decided", self.t.set_decision, key="42", role="analyze", item="42", qid="D-1",
                                answer="1", source="x")

    def test_decide_missing_row(self):
        self.assertTrackerError(2, "not-found", self.t.set_decision, key="42", role="analyze", item="42",
                                qid="D-9", answer="1", source="x")

    def test_check_ac(self):
        out = self.t.check_ac(key="42", role="verify", item="42", ids=["AC-01"])
        self.assertEqual(out["CHECKED"], ["AC-01"])
        self.assertIn("- [x] AC-01", self.remote_body())
        self.assertTrackerError(3, "already-checked", self.t.check_ac, key="42", role="verify", item="42",
                                ids=["AC-01"])

    def test_check_ac_role(self):
        self.assertTrackerError(4, "not-allowed", self.t.check_ac, key="42", role="analyze", item="42",
                                ids=["AC-01"])


class RecordTest(GithubTrackerTestBase):
    def test_plan_record_and_edit(self):
        out = self.t.comment(key="42", role="analyze", rid="42", body=PLAN)
        rec = out["RECORD"]
        self.assertTrue(out["LOCATION"].endswith(f"#issuecomment-{rec}"))
        self.assertEqual(self.journal()[-1], {**self.journal()[-1], "op": "comment", "id": rec})
        recs = self.t.list_records(rid="42", key="42")
        plan = [r for r in recs if r["first_line"] == "<!-- aw:plan -->"]
        self.assertEqual([(r["id"], r["own"]) for r in plan], [(rec, True)])
        self.t.edit_comment(key="42", role="analyze", record=rec, body=PLAN + "- T-02 테스트\n")
        self.assertTrue(self.fake()["comments"][rec]["body"].endswith("- T-02 테스트\n"))
        patch = [c for c in self.fake()["calls"] if c[:3] == ["api", "-X", "PATCH"]]
        self.assertTrue(patch and patch[-1][3] == "-F" and patch[-1][4].startswith("body=@"))

    def test_edit_other_record_is_rejected(self):
        cid = self.add_remote_comment("남의 댓글")
        self.assertTrackerError(4, "not-own-record", self.t.edit_comment, key="42", role="analyze", record=cid,
                                body="x")
        self.assertEqual(self.fake()["comments"][cid]["body"], "남의 댓글")

    def test_record_in_state_is_own(self):
        cid = self.add_remote_comment("예전 계획", user="me")
        self.set_state("42", item_id="42", record_ids={"plan": [cid]})
        self.t.edit_comment(key="42", role="analyze", record=cid, body="새 계획")
        self.assertEqual(self.fake()["comments"][cid]["body"], "새 계획")

    def test_edit_with_attachment_is_refused(self):
        """--edit-last 는 확인과 고치기 사이에 달린 같은 계정의 댓글을 덮을 수 있어 1단계는 거부한다."""
        rec = self.t.comment(key="42", role="analyze", rid="42", body=PLAN)["RECORD"]
        self.assertTrackerError(4, "attach-edit-unsupported", self.t.edit_comment, key="42", role="analyze",
                                record=rec, body=PLAN, attachments=["./p.png#p"])
        self.assertFalse(any("--edit-last" in c for c in self.fake()["calls"]))

    def test_comment_partial_attachment_keeps_record(self):
        """gh 는 첨부 일부가 실패해도 댓글을 달고 0 이 아닌 코드로 끝난다. 기록 ID 를 잃지 않고 5 를 낸다."""
        cap = Path(self.tmp.name)
        (cap / "ok.png").write_bytes(b"\x89PNG\r\n")
        e = self.assertTrackerError(5, "attach-partial", self.t.comment, key="42", role="analyze", rid="42",
                                    body="![a](./ok.png)\n![b](./gone.png)\n",
                                    attachments=["./ok.png#a", "./gone.png#b"], base_dir=str(cap))
        rec = e.extra["RECORD"]
        self.assertEqual(e.extra["MISSING"], ["./gone.png"])
        self.assertEqual(self.journal()[-1]["id"], rec)
        self.t.edit_comment(key="42", role="analyze", record=rec, body="![a](https://x/a.png)\n")
        self.assertEqual(self.fake()["comments"][rec]["body"], "![a](https://x/a.png)\n")

    def test_comment_on_other_pr_rejected(self):
        self.assertTrackerError(4, "not-own-change", self.t.comment, key="42", role="ship", rid="43", body="x")

    def test_set_status_requires_label(self):
        self.assertEqual(self.t.set_status(key="42", role="supervisor", item="42", status="in_progress"),
                         {"MARK": "missing"})
        self.assertTrackerError(4, "not-allowed", self.t.set_status, key="42", role="analyze", item="42",
                                status="in_progress")


class CliTest(GithubTrackerTestBase):
    def test_pull_push_decide_comment(self):
        edit = Path(self.tmp.name) / "edit.md"
        r = self.aw("pull", "42", "--out", str(edit))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        edit.write_text(edit.read_text(encoding="utf-8") + NEW_BLOCK, encoding="utf-8")
        r = self.aw("push", "42", str(edit), "--role", "analyze")  # 키를 주지 않으면 항목 번호가 키다
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.aw("decide", "42", "D-1", "2", "--source", "게이트")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        plan = Path(self.tmp.name) / "plan.md"
        plan.write_text(PLAN, encoding="utf-8")
        r = self.aw("comment", "42", str(plan), "--role", "analyze")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("RECORD=", r.stdout)
        r = self.aw("show", "42")
        self.assertEqual(json.loads(r.stdout)["id"], "42")

    def test_conflict_exit_code(self):
        edit = Path(self.tmp.name) / "edit.md"
        self.aw("pull", "42", "--out", str(edit))
        self.set_remote_body(BODY + "\n사람 줄\n")
        r = self.aw("push", "42", str(edit), "--role", "analyze")
        self.assertEqual(r.returncode, 3)
        self.assertIn("ERROR=conflict", r.stdout)

    def test_cli_without_key_on_foreign_issue(self):
        st = self.fake()
        st["issues"]["44"] = {**st["issues"]["42"], "number": 44}
        self.write_fake(st)
        r = self.aw("decide", "44", "D-1", "1")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("ERROR=not-own-item", r.stdout)

    def test_pr_status_and_failure(self):
        r = self.aw("change-status", "43")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("CHECKS=pass", r.stdout)
        self.assertIn("MERGEABLE=clean", r.stdout)
        r = self.aw("change-status", "99")
        self.assertEqual(r.returncode, 1)
        self.assertIn("STATE=unknown", r.stdout)


class CreationResponseTest(GithubTrackerTestBase):
    def test_comment_timeout_depends_on_operation(self):
        invoke = self.t.comment
        args = dict(key="42", role="analyze", rid="42", body=PLAN)
        expired = subprocess.TimeoutExpired(["omitted"], 1, output="omitted")
        with mock.patch.object(subprocess, "run", side_effect=expired):
            self.assertTrackerError(1, "source", invoke, **args)
        with mock.patch.object(self.t, "_target", return_value=self.fake()["issues"]["42"]), \
                mock.patch.object(subprocess, "run", side_effect=expired):
            err = self.assertTrackerError(1, "create-unknown", invoke, **args)
        self.assertNotIn("omitted", err.reason)
        self.assertFalse(self.journal())

    def test_comment_requires_one_matching_url(self):
        url = "https://github.com/o/r/issues/42#issuecomment-52"
        args = dict(key="42", role="analyze", rid="42", body=PLAN)
        with mock.patch.object(self.t, "_target", return_value=self.fake()["issues"]["42"]), \
                mock.patch.object(subprocess, "run") as run:
            for text in ("omitted", url.replace("/42", "/44"), url + "\n" + url):
                run.return_value = subprocess.CompletedProcess([], 0, text)
                err = self.assertTrackerError(1, "create-unknown", self.t.comment, **args)
                self.assertNotIn("omitted", err.reason)
            self.assertFalse(self.journal())
            run.return_value = subprocess.CompletedProcess([], 0, url + "\nomitted")
            self.assertEqual(self.t.comment(**args), {"RECORD": "52", "LOCATION": url})
            self.assertEqual(self.journal()[0]["location"], url)

    def test_pr_comment_receipt_survives_command_failure(self):
        self.set_state("42", item_id="42", change_ref="43")
        url = "https://github.com/o/r/pull/43#issuecomment-53"
        invoke = self.t._invoke

        def respond(args, *a, **kw):
            if args[:2] == ["pr", "comment"]:
                return subprocess.CompletedProcess(args, 1, url)
            return invoke(args, *a, **kw)

        with mock.patch.object(self.t, "_invoke", side_effect=respond):
            err = self.assertTrackerError(1, "source", self.t.comment, key="42", role="ship", rid="43", body="검토")
        self.assertEqual(err.extra, {"RECORD": "53", "LOCATION": url})
        self.assertEqual(self.journal()[0]["id"], "53")

    def test_pr_receipt_matches_repo_and_number(self):
        self.set_state("42", branch="topic")
        args = dict(key="42", role="ship", item=None, branch="topic", title="문구", body="설명")
        local = subprocess.CompletedProcess([], 0, "# branch.oid abc\n# branch.head topic\n")
        ref = subprocess.CompletedProcess([], 0, '{"object":{"sha":"abc"}}')
        receipt = {"number": 43, "html_url": "https://github.com/o/r/pull/43", "head": {"sha": "abc"}}
        for response in (subprocess.TimeoutExpired(["omitted"], 1), subprocess.CompletedProcess([], 0, "omitted"),
                         subprocess.CompletedProcess([], 0, json.dumps({**receipt, "number": 44}))):
            with mock.patch.object(subprocess, "run", side_effect=[local, ref, response]):
                err = self.assertTrackerError(1, "create-unknown", self.t.create_change, **args)
                self.assertNotIn("omitted", err.reason)
                self.assertFalse(self.journal())
        with mock.patch.object(subprocess, "run", side_effect=[local, ref, subprocess.CompletedProcess(
                [], 0, json.dumps(receipt))]):
            self.assertEqual(self.t.create_change(**args)["CHANGE"], "43")


class DeliveryTest(GithubTrackerTestBase):
    def test_create_link_and_post_review(self):
        git = ["git", "-C", str(self.repo)]
        subprocess.run([*git, "init", "-q", "-b", "topic"], check=True)
        subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "--allow-empty", "-qm", "fixture"], check=True)
        self.set_state("42", item_id="42", branch="topic", workspace=str(self.repo))
        create = dict(key="42", role="ship", item="42", title="문구", branch="topic", body="설명", relation="refs")
        self.assertTrackerError(3, "branch-mismatch", self.t.create_change, base="other", **create)
        self.assertTrackerError(3, "not-pushed", self.t.create_change, **create)
        self.write_fake({**self.fake(), "sha": subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()})
        out = self.t.create_change(**create)
        self.assertEqual((out["CHANGE"], out["RELATION"]), ("43", "refs"))
        self.assertIn("Refs #42", self.remote_body("43"))
        self.assertTrackerError(4, "change-exists", self.t.create_change, **create)
        self.assertEqual(self.t.link(key="42", role="ship", change="43", item="42", relation="refs")["LINKED"], "yes")
        comment = self.t.comment(key="42", role="ship", rid="43", body="Major 0건")
        self.assertEqual(self.t.list_records(rid="43", key="42")[0]["id"], comment["RECORD"])
        self.assertEqual([j["op"] for j in self.journal()], ["create_change", "comment"])
        self.t.pull_body(key="42", rid="43")
        body = self.remote_body("43") + "\n<!-- aw:begin:review -->\n통과\n<!-- aw:end:review -->\n"
        self.t.push_body(key="42", role="ship", rid="43", body=body)
        self.assertEqual(self.remote_body("43"), body)
        self.assertEqual(self.journal()[-1]["target"], "change")
        self.set_remote_body(body + "추가", n="43")
        self.assertTrackerError(3, "conflict", self.t.push_body, key="42", role="ship", rid="43", body=body)

    def create_pushed_change(self, assignees=None, **fake):
        git = ["git", "-C", str(self.repo)]
        subprocess.run([*git, "init", "-q", "-b", "topic"], check=True)
        subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "--allow-empty", "-qm", "fixture"], check=True)
        self.set_state("42", item_id="42", branch="topic", workspace=str(self.repo))
        sha = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
        self.write_fake({**self.fake(), "sha": sha, **fake})
        if assignees is not None:
            self.prof["tracker"].setdefault("github", {})["assignees"] = assignees
        return self.t.create_change(key="42", role="ship", item="42", title="문구", branch="topic", body="설명")

    def test_change_assignees_follow_profile(self):
        out = self.create_pushed_change(["@me", "missing"])
        self.assertEqual((out["CHANGE"], out["WARN"]), ("43", "assignee-missing(1)"))
        self.assertEqual(self.fake()["issues"]["43"]["assignees"], ["me"])

    def test_change_assignment_failure_is_warning(self):
        out = self.create_pushed_change(["@me"], fail_assign=True)
        self.assertEqual((out["CHANGE"], out["WARN"]), ("43", "assignee-partial"))
        self.assertEqual([j["op"] for j in self.journal()], ["create_change"])

    def test_change_without_assignees_skips_assignment(self):
        out = self.create_pushed_change(fail_assign=True)
        self.assertNotIn("WARN", out)

    def test_refs_cannot_silently_close_an_issue(self):
        for body in ("Fixes #42", "Closes o/r#42", "Resolves: #42"):
            self.assertTrackerError(4, "relation-conflict", self.t.create_change, key="42", role="ship",
                                    item="42", title="문구", branch="topic", body=body, relation="refs")
        self.assertEqual(self.journal(), [])

    def test_status_transitions_use_existing_label(self):
        self.prof["tracker"]["in_progress_label"] = "working"
        for status in ("in_progress", "done", "open", "closed"):
            kw = dict(key="42", role="supervisor", item="42", status=status)
            self.assertEqual(self.t.set_status(**kw)["MARK"], "set")
            self.assertEqual(self.t.set_status(**kw)["MARK"], "already")
        self.assertEqual(len(self.journal()), 4)
        self.assertEqual(len(self.fake()["issues"]["42"]["labels"]), 2)

    def test_ci_is_bound_to_head_and_files_must_be_complete(self):
        pr = {"state": "OPEN", "isDraft": False, "mergeStateStatus": "CLEAN", "headRefOid": "a",
              "headRefName": "topic", "baseRefName": "main", "mergedAt": None, "commits": {"nodes": []}}
        with mock.patch.object(self.t, "_api", return_value={"data": {"repository": {"pullRequest": pr}}}):
            for oid, status, want in [("a", "FAILURE", "fail"), ("a", "PENDING", "pending"),
                                      ("b", "SUCCESS", "unknown"), ("a", None, "none")]:
                pr["commits"]["nodes"] = [{"commit": {"oid": oid, "statusCheckRollup": {"state": status} if status else None}}]
                self.assertEqual(self.t.change_status("43")["CHECKS"], want)
        meta = {"changed_files": 2, "head": {"sha": "a"}, "base": {"sha": "b"}}
        pages = [[{"filename": "one"}], [{"filename": "two"}]]
        with mock.patch.object(self.t, "_api", side_effect=[meta, pages, meta, meta, pages[:1], meta]):
            self.assertEqual(self.t.changed_files("43"), ["one", "two"])
            self.assertTrackerError(1, "source", self.t.changed_files, "43")


if __name__ == "__main__":
    unittest.main()
