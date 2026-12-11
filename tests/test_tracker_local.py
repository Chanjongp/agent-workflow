"""local 트래커(tracker/v1) 테스트: 범위 검사 · 본문 가드 · 결정 칸 · git 머지 상태 · 머지 · 종단 시나리오.

모든 파일은 임시 폴더 안에 쓴다. git 저장소도 임시 폴더에 새로 만든다.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _path  # noqa: F401
from awf import REPO_ROOT, profile
from awf.contracts import work_item
from awf.tracker_local import LocalTracker, TrackerError

AW = [sys.executable, str(REPO_ROOT / "scripts" / "aw.py")]

BODY = """## 문제와 기대 결과

완료 버튼 문구가 할 일을 끝낸다는 뜻을 말하지 않는다. 끝나면 사용자는 문구만 보고 버튼의 뜻을 안다.

## 예상 해결책

- 고칠 위치: `src/todo/buttons.py:10`

## 수용 기준

- [ ] AC-01 완료 버튼 문구가 할 일 끝내기다.
- [ ] AC-02 끝낸 할 일의 버튼 문구는 되돌리기다.

## 검증 방법

- AC-01 → test: tests/test_buttons.py::test_label
- AC-02 → SC-01

<!-- aw:begin:verify -->
### SC-01 / AC-02 — 끝낸 할 일의 버튼을 본다

- 사전 조건: 끝낸 할 일이 하나 있다.
- 절차: 할 일 목록을 연다.
- 기대 결과: 버튼 문구가 되돌리기다.
- 확인 수단: ui
- 판정: not_run
<!-- aw:end:verify -->

## 결정 필요

<!-- aw:begin:decisions -->
| ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과 | 결정 |
| --- | --- | --- | --- | --- | --- | --- |
| D-1 | 아이콘도 바꿀까 | 1) 바꾼다 / 2) 둔다 | 2 | 범위가 커진다 | 1 → 아이콘 2개 / 2 → 그대로 | |
<!-- aw:end:decisions -->

사람이 남긴 메모: 문구는 짧게.
"""


def git(cwd, *args, check=True):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check)


class TrackerTestBase(unittest.TestCase):
    method = "rebase"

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
            f'work_dir = "{self.work}/{{slug}}"\n[merge]\nmethod = "{self.method}"\n', encoding="utf-8")
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.name", "tester")
        git(self.repo, "config", "user.email", "tester@example.com")
        git(self.repo, "config", "commit.gpgsign", "false")
        (self.repo / "app.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
        git(self.repo, "add", "app.txt", ".agent-workflow/profile.toml")
        git(self.repo, "commit", "-q", "-m", "init")
        self.env = mock.patch.dict(os.environ, {"AW_PROFILE": str(self.profile_path), "AW_KEY": ""})
        self.env.start()
        self.prof = profile.load(self.profile_path)
        self.t = LocalTracker(self.prof)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def set_state(self, key, **fields):
        data = {"version": 1, "key": key, "status": "active", "work_dir": str(self.work / key.lower()), **fields}
        (self.state_dir / "items" / f"{key}.json").write_text(json.dumps(data), encoding="utf-8")
        return data

    def make_item(self, key="new-done-copy", role="analyze", body=BODY):
        return self.t.create_item(key=key, role=role, kind="task", title="완료 버튼 문구", body=body)["ITEM"]

    def branch_commit(self, branch, path, text, base="main"):
        git(self.repo, "branch", branch, base)
        wt = Path(self.tmp.name) / f"wt-{branch.replace('/', '-')}"
        git(self.repo, "worktree", "add", "-q", str(wt), branch)
        (wt / path).write_text(text, encoding="utf-8")
        git(wt, "add", path)
        git(wt, "commit", "-q", "-m", f"change {path}")
        return wt

    def main_commit(self, path, text):
        (self.repo / path).write_text(text, encoding="utf-8")
        git(self.repo, "add", path)
        git(self.repo, "commit", "-q", "-m", f"main {path}")

    def assertCode(self, code, error, fn, *a, **kw):
        with self.assertRaises(TrackerError) as ctx:
            fn(*a, **kw)
        self.assertEqual((ctx.exception.code, ctx.exception.error), (code, error), ctx.exception.reason)
        return ctx.exception


class ItemTest(TrackerTestBase):
    def test_created_item_passes_work_item_validator(self):
        rid = self.make_item()
        self.assertEqual(rid, "W-0001")
        text = self.t.path(rid).read_text(encoding="utf-8")
        self.assertEqual(work_item.validate(text), [])
        journal = self.t.journal("new-done-copy")
        self.assertEqual([j["op"] for j in journal], ["create_item"])

    def test_create_item_once_per_key_for_analyze(self):
        self.make_item()
        self.assertCode(4, "item-exists", self.make_item)
        self.assertEqual(self.make_item(key="SPEC-0001", role="planner"), "W-0002")
        self.assertEqual(self.make_item(key="SPEC-0001", role="planner"), "W-0003")

    def test_create_item_role_and_body_checks(self):
        self.assertCode(4, "not-allowed", self.make_item, role="ship")
        err = self.assertCode(2, "invalid-item", self.make_item, body="## 문제와 기대 결과\n\n글\n")
        self.assertTrue(err.extra["errors"])

    def test_get_item_record(self):
        rid = self.make_item()
        rec = self.t.get_item(rid)
        self.assertEqual(rec["status"], "open")
        self.assertTrue(rec["updated_at"].startswith("sha256:"))
        self.assertIn("## 수용 기준", rec["body"])

    def test_set_status_marks(self):
        rid = self.make_item()
        before = self.t.get_item(rid)["updated_at"]
        self.assertEqual(self.t.set_status(key=None, role="supervisor", item=rid, status="in_progress")["MARK"], "set")
        self.assertEqual(self.t.set_status(key=None, role="supervisor", item=rid, status="in_progress")["MARK"], "already")
        self.assertCode(4, "not-allowed", self.t.set_status, key=None, role="analyze", item=rid, status="done")
        self.assertEqual(self.t.get_item(rid)["updated_at"], before, "상태만 바꾸면 갱신 표지는 그대로다")


class BodyTest(TrackerTestBase):
    def setUp(self):
        super().setUp()
        self.rid = self.make_item()
        self.set_state(self.rid, item_id=self.rid)

    def test_push_requires_pull(self):
        self.assertCode(2, "not-pulled", self.t.push_body, key=self.rid, role="analyze", rid=self.rid, body=BODY)

    def test_status_change_does_not_conflict(self):
        pulled = self.t.pull_body(rid=self.rid, key=self.rid)
        self.t.set_status(key=None, role="supervisor", item=self.rid, status="in_progress")
        new = BODY.replace("- 판정: not_run", "- 판정: pass")
        out = self.t.push_body(key=self.rid, role="verify", rid=self.rid, body=new, base_updated=pulled["UPDATED_AT"])
        self.assertNotEqual(out["UPDATED_AT"], pulled["UPDATED_AT"])
        self.assertEqual(self.t.get_item(self.rid)["status"], "in_progress")

    def test_outside_block_edit_is_rejected(self):
        self.t.pull_body(rid=self.rid, key=self.rid)
        new = BODY.replace("사람이 남긴 메모: 문구는 짧게.", "")
        err = self.assertCode(4, "body-guard", self.t.push_body, key=self.rid, role="analyze", rid=self.rid, body=new)
        self.assertTrue(err.extra["violations"])

    def test_other_key_cannot_push(self):
        self.t.pull_body(rid=self.rid, key=self.rid)
        self.assertCode(4, "not-own-item", self.t.push_body, key="W-0009", role="analyze", rid=self.rid,
                        body=BODY, work_dir=str(self.work / self.rid.lower()))

    def test_check_ac_and_errors(self):
        out = self.t.check_ac(key=self.rid, role="verify", item=self.rid, ids=["AC-01"])
        self.assertEqual(out["CHECKED"], ["AC-01"])
        self.assertIn("- [x] AC-01", self.t.get_item(self.rid)["body"])
        self.assertCode(3, "already-checked", self.t.check_ac, key=self.rid, role="verify", item=self.rid, ids=["AC-01"])
        self.assertCode(2, "not-found", self.t.check_ac, key=self.rid, role="verify", item=self.rid, ids=["AC-09"])
        self.assertCode(4, "not-allowed", self.t.check_ac, key=self.rid, role="ship", item=self.rid, ids=["AC-02"])

    def test_set_decision(self):
        out = self.t.set_decision(key=self.rid, role="analyze", item=self.rid, qid="D-1", answer="2",
                                  source="게이트 gate-0003")
        self.assertEqual(out["DECISION"], "2 — 게이트 gate-0003")
        body = self.t.get_item(self.rid)["body"]
        self.assertIn("| 1 → 아이콘 2개 / 2 → 그대로 | 2 — 게이트 gate-0003 |", body)
        self.assertEqual(work_item.validate(self.t.path(self.rid).read_text(encoding="utf-8")), [])
        self.assertCode(3, "decided", self.t.set_decision, key=self.rid, role="analyze", item=self.rid, qid="D-1",
                        answer="1", source="사람")
        self.assertCode(2, "not-found", self.t.set_decision, key=self.rid, role="analyze", item=self.rid, qid="D-7",
                        answer="1", source="사람")

    def test_set_decision_adds_column_keeping_cells(self):
        body = BODY.replace(" | 결정 |\n| --- | --- | --- | --- | --- | --- | --- |", " |\n| --- | --- | --- | --- | --- | --- |")
        body = body.replace("| 2 → 그대로 | |", "| 2 → 그대로 |")
        meta, _ = self.t._read(self.rid)
        self.t._write(self.rid, meta, body)
        out = self.t.set_decision(key=self.rid, role="analyze", item=self.rid, qid="D-1", answer="a|b\nc",
                                  source="사람")
        self.assertEqual(out["DECISION"], "a｜b c — 사람")
        new = self.t.get_item(self.rid)["body"]
        self.assertIn("| 선택지별 결과 | 결정 |", new)
        self.assertIn("| D-1 | 아이콘도 바꿀까 | 1) 바꾼다 / 2) 둔다 | 2 | 범위가 커진다 | 1 → 아이콘 2개 / 2 → 그대로 | a｜b c — 사람 |", new)

    def test_records_and_edit_comment(self):
        rec = self.t.comment(key=self.rid, role="analyze", rid=self.rid, body="<!-- aw:plan -->\n## 계획\n")["RECORD"]
        self.assertEqual(rec, "REC-0001")
        other = self.t.comment(key="W-0009", role="verify", rid=self.rid, body="검증 기록\n")["RECORD"]
        rows = self.t.list_records(rid=self.rid, key=self.rid)
        self.assertEqual([(r["id"], r["own"], r["first_line"]) for r in rows],
                         [(rec, True, "<!-- aw:plan -->"), (other, False, "검증 기록")])
        self.t.edit_comment(key=self.rid, role="analyze", record=rec, body="<!-- aw:plan -->\n## 계획 2\n")
        self.assertCode(4, "not-own-record", self.t.edit_comment, key=self.rid, role="analyze", record=other,
                        body="바꿈\n")
        self.assertCode(4, "not-allowed", self.t.comment, key=self.rid, role="implement", rid=self.rid, body="x\n")


class ChangeGitTest(TrackerTestBase):
    def setUp(self):
        super().setUp()
        self.rid = self.make_item(key="W-0001")
        self.set_state("W-0001", item_id="W-0001")

    def make_change(self, branch="task/w-0001", path="feature.txt", text="new\n", key="W-0001"):
        wt = self.branch_commit(branch, path, text)
        self.set_state(key, item_id=self.rid, workspace=str(wt), branch=branch)
        out = self.t.create_change(key=key, role="ship", item=self.rid, title="완료 버튼 문구", body="본문\n",
                                   branch=branch)
        return out["CHANGE"], wt

    def test_create_change_checks(self):
        wt = self.branch_commit("task/w-0001", "feature.txt", "new\n")
        self.assertCode(3, "branch-mismatch", self.t.create_change, key="W-0001", role="ship", item=self.rid,
                        title="t", body="b\n", branch="other", workspace=str(wt))
        self.assertCode(4, "not-allowed", self.t.create_change, key="W-0001", role="implement", item=self.rid,
                        title="t", body="b\n", branch="task/w-0001", workspace=str(wt))
        cid = self.t.create_change(key="W-0001", role="ship", item=self.rid, title="t", body="b\n",
                                   branch="task/w-0001", workspace=str(wt))["CHANGE"]
        self.assertEqual(cid, "C-0001")
        self.assertCode(4, "change-exists", self.t.create_change, key="W-0001", role="ship", item=self.rid,
                        title="t", body="b\n", branch="task/w-0001", workspace=str(wt))

    def test_create_change_without_item_for_direct(self):
        wt = self.branch_commit("fix/new-empty-hint", "hint.txt", "x\n")
        self.set_state("new-empty-hint", workspace=str(wt), branch="fix/new-empty-hint")
        self.assertCode(2, "usage", self.t.create_change, key="new-empty-hint", role="ship", item=None, title="t",
                        body="b\n", branch="fix/new-empty-hint", relation="closes")
        out = self.t.create_change(key="new-empty-hint", role="ship", item=None, title="빈 목록 안내",
                                   body="원인 · 고칠 위치 · 결정 · 검증 시나리오\n", branch="fix/new-empty-hint")
        self.assertEqual(out["RELATION"], "none")
        meta, _ = self.t._read(out["CHANGE"])
        self.assertEqual((meta["key"], meta.get("item"), meta.get("relation")), ("new-empty-hint", None, None))
        self.assertCode(4, "change-exists", self.t.create_change, key="new-empty-hint", role="ship", item=None,
                        title="t", body="b\n", branch="fix/new-empty-hint")
        self.assertEqual(self.t.change_status(out["CHANGE"])["MERGEABLE"], "clean")
        linked = self.t.link(key="new-empty-hint", role="ship", change=out["CHANGE"], item=self.rid, relation="refs")
        self.assertEqual(linked, {"LINKED": "yes", "RELATION": "refs"})

    def test_change_writes_need_change_ref_or_journal(self):
        cid, _ = self.make_change()
        self.t.pull_body(rid=cid, key="W-0001")
        out = self.t.push_body(key="W-0001", role="ship", rid=cid,
                               body="본문\n\n<!-- aw:begin:review -->\nR-1 applied\n<!-- aw:end:review -->\n")
        self.assertTrue(out["UPDATED_AT"])
        meta, body = self.t._read(cid)
        meta["key"] = "W-0002"
        self.t._write(cid, meta, body)
        self.set_state("W-0002")
        self.t.pull_body(rid=cid, key="W-0002")
        self.assertCode(4, "no-change-ref", self.t.push_body, key="W-0002", role="ship", rid=cid, body=body)

    def test_change_status_clean_behind_conflict(self):
        cid, _ = self.make_change(path="app.txt", text="one\nTWO\nthree\n")
        st = self.t.change_status(cid)
        self.assertEqual((st["STATE"], st["MERGEABLE"], st["CHECKS"]), ("open", "clean", "none"))
        self.assertEqual(st["HEAD"], git(self.repo, "rev-parse", "task/w-0001").stdout.strip())
        self.main_commit("other.txt", "x\n")
        self.assertEqual(self.t.change_status(cid)["MERGEABLE"], "behind")
        self.main_commit("app.txt", "one\nzwei\nthree\n")
        self.assertEqual(self.t.change_status(cid)["MERGEABLE"], "conflict")

    def test_changed_files(self):
        cid, _ = self.make_change(path="feature.txt")
        self.assertEqual(self.t.changed_files(cid), ["feature.txt"])

    def test_merge_rebase_with_base_worktree(self):
        cid, _ = self.make_change()
        head = self.t.change_status(cid)["HEAD"]
        self.assertCode(4, "not-allowed", self.t.merge, key=None, role="ship", change=cid)
        self.assertCode(4, "not-allowed", self.t.merge, key=None, role="supervisor", change=cid)
        self.assertCode(3, "head-moved", self.t.merge, key=None, role="human", change=cid, expected_head="0" * 40)
        out = self.t.merge(key=None, role="human", change=cid, expected_head=head)
        self.assertEqual(out["MERGED"], "yes")
        self.assertEqual(git(self.repo, "rev-parse", "main").stdout.strip(), head)
        self.assertTrue((self.repo / "feature.txt").exists())
        st = self.t.change_status(cid)
        self.assertEqual((st["STATE"], st["HEAD"]), ("merged", head))
        self.assertEqual(self.t.get_item(self.rid)["status"], "done")
        self.assertEqual(self.t.changed_files(cid), ["feature.txt"])
        self.assertCode(3, "not-open", self.t.merge, key=None, role="human", change=cid)

    def test_merge_refuses_dirty_base_and_not_mergeable(self):
        cid, _ = self.make_change(path="app.txt", text="one\nTWO\nthree\n")
        (self.repo / "app.txt").write_text("dirty\n", encoding="utf-8")
        self.assertCode(3, "dirty-base", self.t.merge, key=None, role="human", change=cid)
        git(self.repo, "checkout", "--", "app.txt")
        self.main_commit("app.txt", "one\nzwei\nthree\n")
        self.assertCode(3, "not-mergeable", self.t.merge, key=None, role="human", change=cid)

    def test_merge_without_base_worktree_moves_ref(self):
        cid, _ = self.make_change()
        git(self.repo, "checkout", "-q", "-b", "side")
        head = self.t.change_status(cid)["HEAD"]
        self.t.merge(key=None, role="human", change=cid, expected_head=head)
        self.assertEqual(git(self.repo, "rev-parse", "main").stdout.strip(), head)

    def test_supervisor_merges_only_with_auto_merge(self):
        cid, _ = self.make_change()
        self.prof["auto_merge"] = {"enabled": True}
        self.assertEqual(LocalTracker(self.prof).merge(key=None, role="supervisor", change=cid)["MERGED"], "yes")


class SquashMergeTest(TrackerTestBase):
    method = "squash"

    def test_squash_and_merge_methods(self):
        rid = self.make_item(key="W-0001")
        wt = self.branch_commit("task/w-0001", "feature.txt", "new\n")
        self.set_state("W-0001", item_id=rid, workspace=str(wt), branch="task/w-0001")
        self.main_commit("other.txt", "x\n")
        cid = self.t.create_change(key="W-0001", role="ship", item=rid, title="문구", body="b\n",
                                   branch="task/w-0001")["CHANGE"]
        self.assertEqual(self.t.change_status(cid)["MERGEABLE"], "clean")
        sha = self.t.merge(key=None, role="human", change=cid)["MERGE_SHA"]
        parents = git(self.repo, "rev-list", "--parents", "-n", "1", sha).stdout.split()
        self.assertEqual(len(parents), 2)
        self.assertIn("(C-0001)", git(self.repo, "log", "-1", "--format=%s", "main").stdout)

        rid2 = self.make_item(key="W-0002")
        wt2 = self.branch_commit("task/w-0002", "second.txt", "2\n")
        self.set_state("W-0002", item_id=rid2, workspace=str(wt2), branch="task/w-0002")
        cid2 = self.t.create_change(key="W-0002", role="ship", item=rid2, title="둘째", body="b\n",
                                    branch="task/w-0002")["CHANGE"]
        git(self.repo, "checkout", "-q", "-b", "side")
        sha2 = self.t.merge(key=None, role="human", change=cid2, method="merge")["MERGE_SHA"]
        parents2 = git(self.repo, "rev-list", "--parents", "-n", "1", sha2).stdout.split()
        self.assertEqual(len(parents2), 3)
        self.assertEqual(git(self.repo, "rev-parse", "main").stdout.strip(), sha2)


class ScenarioTest(TrackerTestBase):
    """항목 생성 → 본문 받기 → 블록 밖 수정 거부(4) → 블록 안 수정 허용 → 충돌(3) → 전달물 → 머지. CLI 로 돈다."""

    def aw(self, *args, key=None):
        env = {**os.environ, "AW_PROFILE": str(self.profile_path)}
        if key:
            env["AW_KEY"] = key
        return subprocess.run([*AW, *args], capture_output=True, text=True, cwd=self.tmp.name, env=env)

    def kv(self, result):
        return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line and line[:1].isupper())

    def test_end_to_end(self):
        tmp = Path(self.tmp.name)
        (tmp / "body.md").write_text(BODY, encoding="utf-8")
        r = self.aw("tracker", "create", "--kind", "task", "--title", "완료 버튼 문구", "--body", "body.md",
                    key="new-done-copy")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rid = self.kv(r)["ITEM"]
        self.set_state(rid, item_id=rid)

        r = self.aw("tracker", "pull", rid, "--out", "edit.md")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        base = self.kv(r)["UPDATED_AT"]
        edit = tmp / "edit.md"

        edit.write_text(BODY.replace("문구는 짧게.", "문구는 길게."), encoding="utf-8")
        r = self.aw("tracker", "push", rid, "edit.md", "--base-updated", base, "--role", "analyze")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("ERROR=body-guard", r.stdout)

        inside = BODY.replace("- 판정: not_run", "- 판정: pass — run-1")
        edit.write_text(inside, encoding="utf-8")
        r = self.aw("tracker", "push", rid, "edit.md", "--base-updated", base, "--role", "verify")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        base2 = self.kv(r)["UPDATED_AT"]

        other_dir = tmp / "other-work"
        r = self.aw("tracker", "pull", rid, "--work-dir", str(other_dir), "--out", "other.md")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (tmp / "other.md").write_text(inside.replace("- 확인 수단: ui", "- 확인 수단: both"), encoding="utf-8")
        r = self.aw("tracker", "push", rid, "other.md", "--work-dir", str(other_dir), "--role", "verify")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        edit.write_text(inside.replace("| D-1 | 아이콘도 바꿀까", "| D-1 | 아이콘 모양도 바꿀까"), encoding="utf-8")
        r = self.aw("tracker", "push", rid, "edit.md", "--base-updated", base2, "--role", "analyze")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("ERROR=conflict", r.stdout)

        wt = self.branch_commit("task/w-0001", "feature.txt", "new\n")
        self.set_state(rid, item_id=rid, workspace=str(wt), branch="task/w-0001")
        (tmp / "change.md").write_text("완료 버튼 문구를 바꾼다.\n", encoding="utf-8")
        r = self.aw("tracker", "change-create", rid, "--branch", "task/w-0001", "--title", "완료 버튼 문구",
                    "--body", "change.md")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cid = self.kv(r)["CHANGE"]

        r = self.aw("tracker", "change-status", cid)
        st = self.kv(r)
        self.assertEqual((st["STATE"], st["MERGEABLE"]), ("open", "clean"))
        r = self.aw("tracker", "merge", cid, "--expected-head", st["HEAD"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.kv(r)["MERGED"], "yes")
        r = self.aw("tracker", "show", rid)
        self.assertEqual(json.loads(r.stdout)["status"], "done")
        r = self.aw("tracker", "changed-files", cid)
        self.assertEqual(json.loads(r.stdout), ["feature.txt"])

    def test_cli_change_create_without_item(self):
        tmp = Path(self.tmp.name)
        wt = self.branch_commit("fix/new-empty-hint", "hint.txt", "x\n")
        self.set_state("new-empty-hint", workspace=str(wt), branch="fix/new-empty-hint")
        (tmp / "change.md").write_text("분석 문서 요약\n", encoding="utf-8")
        r = self.aw("tracker", "change-create", "--branch", "fix/new-empty-hint", "--title", "빈 목록 안내",
                    "--body", "change.md")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = self.aw("tracker", "change-create", "--branch", "fix/new-empty-hint", "--title", "빈 목록 안내",
                    "--body", "change.md", "--key", "new-empty-hint")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.kv(r)["RELATION"], "none")
        r = self.aw("tracker", "merge", self.kv(r)["CHANGE"])
        self.assertEqual(self.kv(r)["MERGED"], "yes", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
