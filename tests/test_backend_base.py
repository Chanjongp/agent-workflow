"""백엔드 공통 부분(backend_base) 테스트: 어댑터 고르기, 이 프로젝트의 Run 판정, 공개 연산만 쓰는 공통 로직.

공통 로직(묶음 답 · 판단 슬롯 · 게이트 만들기)과 생존 감시는 어느 백엔드에서도 같아야 한다.
그래서 비공개 메서드(`_` 로 시작)를 막은 대리 객체로 inline 백엔드를 감싸 같은 결과가 나오는지 본다.
"""

import os
import subprocess
import unittest
from unittest import mock

from test_backend_inline import AW, CARD, D1, D2, BackendTestBase

from awf import health
from awf.backend_base import BackendBase, BackendError, backend_class, open_backend
from awf.backend_inline import InlineBackend


class PublicOnly:
    """비공개 속성에 닿으면 실패하는 대리 객체. 공개 연산은 감싼 백엔드로 넘긴다."""

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AssertionError(f"비공개 속성 {name} 을 불렀다")
        return getattr(self._inner, name)


class SelectTest(BackendTestBase):
    def test_backend_class_and_open(self):
        self.assertIs(backend_class("inline"), InlineBackend)
        self.assertIsNone(backend_class("nope"))
        self.assertIsInstance(open_backend(self.prof, "s-1"), InlineBackend)
        prof = {**self.prof, "orchestrator": {"kind": "nope"}}
        with self.assertRaises(BackendError) as ctx:
            open_backend(prof)
        self.assertEqual((ctx.exception.code, ctx.exception.error), (2, "no-adapter"))

    def test_cli_refuses_unimplemented_kind(self):
        self.profile_path.write_text(self.profile_path.read_text(encoding="utf-8") + '[orchestrator]\nkind = "nope"\n',
                                     encoding="utf-8")
        env = {**os.environ, "AW_PROFILE": str(self.profile_path), "AW_SESSION": "s-1"}
        r = subprocess.run([*AW, "slots"], capture_output=True, text=True, cwd=self.tmp.name, env=env)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("ERROR=profile", r.stdout)

    def test_owns_objective(self):
        self.assertTrue(self.b.owns_objective("todo 둘째 주"))
        self.assertFalse(self.b.owns_objective("other 둘째 주"))
        self.assertFalse(self.b.owns_objective(""))
        self.assertTrue(BackendBase({"project": {}}).owns_objective("아무 Run"))

    def test_operations_left_to_adapters(self):
        base = BackendBase(self.prof, "s-1")
        for name in ("run_json", "task_list", "gate_list", "msg_get", "worker_list", "msg_inbox"):
            with self.subTest(name=name), self.assertRaises(NotImplementedError):
                getattr(base, name)(*(["x"] if name in ("run_json", "msg_get") else []))


class PublicOperationsTest(BackendTestBase):
    """공통 로직과 생존 감시가 공개 연산만 부르는지 본다."""

    def test_common_logic_through_public_operations(self):
        task, _ = self.started_task()
        p = PublicOnly(self.b)
        qid = self.b.msg_ask("\n".join([CARD, D1, D2]), task=task)["QID"]
        rows = BackendBase.build_gates(p, item="W-0001", kind="decision", text="\n".join([CARD, D1, D2]), qid=qid)
        self.assertEqual([r["task"] for r in rows], [task, task])
        g1, g2 = (self.b.gate_create(r)["GATE"] for r in rows)
        self.assertEqual(BackendBase.slots(p)["ITEMS"], ["W-0001"])
        self.b.gate_resolve(g1, "1")
        self.assertEqual(BackendBase.bundle_answer(p, self.b.gate_list(qid=qid, status="all")[0])["BUNDLE_DONE"], "no")
        self.b.gate_resolve(g2, "2")
        self.assertEqual(BackendBase.bundle_answer(p, self.b.gate_list(qid=qid, status="all")[1])["ANSWER"],
                         "D-1: 1 / D-2: 2")

    def test_health_through_public_operations(self):
        task, worker = self.started_task()
        waiting, _ = self.started_task(item="W-0002")
        self.b.msg_ask("\n".join([CARD, D1]), task=waiting)
        with mock.patch.dict(os.environ, {"AW_NOW": "2026-12-09T10:30:00+09:00"}):
            direct = health.check(self.prof, self.b)
            proxied = health.check(self.prof, PublicOnly(self.b))
        self.assertEqual(proxied, direct)
        self.assertEqual([(f["kind"], f["id"]) for f in proxied["findings"]],
                         [("STALLED", task), ("UNGATED_ASK", "ask-0001")])
        self.assertEqual(proxied["findings"][0]["worker"], worker)

    def test_health_reads_reply_message_and_done_mail(self):
        answered, w1 = self.started_task()
        qid = self.b.msg_ask("\n".join([CARD, D1]), task=answered)["QID"]
        self.b.msg_reply(qid, "D-1: 1")
        self.b.msg_send("comments PR 7", task=answered)
        done, _ = self.started_task(item="W-0002")
        self.b.msg_worker_done("DONE plan\n", task=done)
        with mock.patch.dict(os.environ, {"AW_NOW": "2026-12-09T10:15:00+09:00"}):
            direct = health.check(self.prof, self.b)
            proxied = health.check(self.prof, PublicOnly(self.b))
        self.assertEqual(proxied, direct)
        self.assertEqual(proxied["findings"], [], "답한 질문은 UNGATED_ASK 가 아니다")

    def test_health_keeps_reply_when_worker_record_is_unreadable(self):
        task, worker = self.started_task()
        qid = self.b.msg_ask("\n".join([CARD, D1]), task=task)["QID"]
        self.b.msg_reply(qid, "D-1: 1")
        self.b._find(worker).write_text("{broken", encoding="utf-8")
        with mock.patch.dict(os.environ, {"AW_NOW": "2026-12-09T10:15:00+09:00"}):
            out = health.check(self.prof, self.b)
        self.assertNotIn(("UNGATED_ASK", qid), [(f["kind"], f["id"]) for f in out["findings"]])

    def test_health_skips_other_project_runs(self):
        other = InlineBackend({**self.prof, "project": {"name": "other"}}, "s-9")
        other.run_open(title="남의 Run", force=True)
        task = other.task_create(item="W-0100", stage="analyze", spec="")["TASK"]
        other.worker_start(task)
        with mock.patch.dict(os.environ, {"AW_NOW": "2026-12-09T12:00:00+09:00"}):
            out = health.check(self.prof, self.b)
        self.assertEqual(out["findings"], [])


if __name__ == "__main__":
    unittest.main()
