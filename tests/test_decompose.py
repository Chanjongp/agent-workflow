"""명세 분해: 단계 3개 명세 → 단계 항목 3개(+ 상위 항목), AC · 결정 옮김, 명세 연결 갱신."""

import contextlib
import io
import unittest
from pathlib import Path

import _path  # noqa: F401
from awf import decompose, frontmatter, specstore
from awf.contracts import spec, work_item
from awf.tracker_local import LocalTracker
from test_specstore import KnowledgeCase

import aw

SPEC_3 = """---
id: SPEC-0000
title: 할 일 앱 마감 알림
status: approved
approved: 2026-12-01
revisions:
  - 2026-12-01 처음 승인 — 설계 리뷰를 통과했다
domain: tasks
cir:
  - CIR-0002
---

# 할 일 앱 마감 알림

## 문제

사용자는 마감을 놓친 뒤에야 할 일을 본다.

## 목표

- 사용자는 마감 전에 알림을 받는다.

## 목표 아님

- 반복 알림은 만들지 않는다.

## 단계

| 단계 | 확인할 결과 | AC | 선행 | 작업 항목 |
| --- | --- | --- | --- | --- |
| S1 | 사용자가 할 일에 마감 시각을 넣는다 | AC-01 | - | |
| S2 | 사용자가 마감 하루 전에 알림을 받는다 | AC-02, AC-03 | S1 | |
| S3 | 사용자가 알림을 끈다 | AC-04 | S2 | |

## 검토한 대안

- 실시간 알림: 저장 구조를 크게 바꿔야 해서 고르지 않았다.

## 수용 기준

- AC-01: 할 일 편집 화면에서 마감 시각을 저장하면 목록에 마감 시각이 보인다.
- AC-02: 마감이 다음 날인 할 일마다 알림 한 건이 생긴다.
- AC-03: 마감이 지난 할 일에는 알림이 생기지 않는다.
- AC-04: 설정에서 알림을 끄면 다음 날 알림이 생기지 않는다.

## 경계

| 다루지 않는 것 | 맡는 곳 |
| --- | --- |
| 메일 알림 | 다음 분기 알림 명세 |

## 정해진 결정

| ID | 결정 | 정한 날 |
| --- | --- | --- |
| D-1 | 알림 시각은 사용자 시간대의 오전 9시다 | 2026-11-30 |

## 결정 필요

| ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과 | 정할 사람 |
| --- | --- | --- | --- | --- | --- | --- |
| D-2 | 알림을 끈 사용자에게 다시 켜기 안내를 보일까 | 1) 보인다 / 2) 보이지 않는다 | 2 | 끈 사용자는 알림을 원하지 않는다 | 1 → 안내 문구 추가 / 2 → 변경 없음 | 운영 담당 |
"""


class DecomposeCase(KnowledgeCase):
    def intake(self, text: str = SPEC_3, slug: str = "due-alerts") -> Path:
        draft = self.draft(slug, text)
        return Path(specstore.intake(self.prof, draft)["path"])


class BuildItemsTest(DecomposeCase):
    def test_build_items_is_pure_and_valid(self):
        self.assertEqual(spec.validate(SPEC_3.replace("SPEC-0000", "SPEC-0003")), [])
        items = decompose.build_items(SPEC_3.replace("SPEC-0000", "SPEC-0003"), ["feature", "task"])
        roles = [(m["_role"], m.get("_step")) for m, _ in items]
        self.assertEqual(roles, [("parent", None), ("step", "S1"), ("step", "S2"), ("step", "S3")])
        self.assertEqual(decompose.validate_items(items), [])
        parent_meta, parent_body = items[0]
        self.assertEqual((parent_meta["kind"], parent_meta["spec_ref"]), ("feature", "SPEC-0003"))
        self.assertIn("| D-2 |", parent_body)  # 결정이 빈 행은 상위 항목으로 간다
        s2_meta, s2_body = items[2]
        self.assertEqual(s2_meta["_depends_steps"], ["S1"])
        self.assertEqual(work_item.acceptance_ids(s2_body), ["AC-02", "AC-03"])
        self.assertIn("정해진 결정 D-1: 알림 시각은 사용자 시간대의 오전 9시다 (2026-11-30)", s2_body)
        self.assertIn("관련 변경 의도 기록: CIR-0002", s2_body)
        self.assertIn("제외: 메일 알림(맡는 곳: 다음 분기 알림 명세)", s2_body)
        self.assertNotIn("SPEC-0003", s2_body)

    def test_single_level_hierarchy_puts_decisions_in_each_item(self):
        items = decompose.build_items(SPEC_3, ["task"])
        self.assertEqual([m["_role"] for m, _ in items], ["step"] * 3)
        self.assertTrue(all("| D-2 |" in body for _, body in items))
        self.assertEqual(decompose.validate_items(items), [])


class DecomposeTest(DecomposeCase):
    def test_three_steps_make_three_items_and_link_spec(self):
        path = self.intake()
        out = decompose.decompose(self.prof, "SPEC-0001")
        self.assertEqual(out["decompose"], "done")
        self.assertEqual(out["parent"], "W-0001")
        self.assertEqual(out["created"], ["S1:W-0002", "S2:W-0003", "S3:W-0004"])
        tracker = LocalTracker(self.prof)
        items = {i["id"]: i for i in tracker.list_items()}
        self.assertEqual(sorted(items), ["W-0001", "W-0002", "W-0003", "W-0004"])
        for rid in items:
            self.assertEqual(work_item.validate(tracker.path(rid).read_text(encoding="utf-8")), [], rid)
        s2 = tracker.get_item("W-0003")
        self.assertEqual((s2["kind"], s2["parent"], s2["spec_ref"], s2["step"]), ("task", "W-0001", "SPEC-0001", "S2"))
        self.assertEqual(s2["depends_on"], ["W-0002"])
        self.assertEqual(work_item.acceptance_ids(s2["body"]), ["AC-02", "AC-03"])
        text = path.read_text(encoding="utf-8")
        self.assertEqual(spec.validate(text), [])
        data, _ = frontmatter.split(text)
        self.assertEqual(data["parent"], "W-0001")
        self.assertEqual(data["items"], ["W-0002", "W-0003", "W-0004"])
        self.assertEqual({s["id"]: s["item"] for s in specstore.steps(text)}, {"S1": "W-0002", "S2": "W-0003", "S3": "W-0004"})
        again = decompose.decompose(self.prof, "SPEC-0001")
        self.assertEqual((again["decompose"], again["reason"]), ("skip", "all-linked"))
        self.assertEqual(len(tracker.list_items()), 4)

    def test_resume_after_partial_run(self):
        self.intake()
        calls = []

        def flaky(meta, body):
            if len(calls) == 2:
                raise RuntimeError("끊김")
            calls.append(meta)
            return f"W-00{len(calls) + 10}"

        with self.assertRaises(RuntimeError):
            decompose.decompose(self.prof, "SPEC-0001", create=flaky)
        out = decompose.decompose(self.prof, "SPEC-0001", create=lambda m, b: "W-0020" if m["step"] == "S2" else "W-0021")
        self.assertEqual(out["created"], ["S2:W-0020", "S3:W-0021"])
        steps = specstore.steps(specstore.find_spec(self.prof, "SPEC-0001").read_text(encoding="utf-8"))
        self.assertEqual([s["item"] for s in steps], ["W-0012", "W-0020", "W-0021"])

    def test_ready_only_creates_steps_whose_dependencies_are_done(self):
        self.intake()
        status = {}
        out = decompose.decompose(self.prof, "SPEC-0001", ready_only=True, status_of=status.get)
        self.assertEqual(out["created"], ["S1:W-0002"])
        self.assertEqual(out["waiting"], ["S2", "S3"])
        out = decompose.decompose(self.prof, "SPEC-0001", ready_only=True, status_of=status.get)
        self.assertEqual((out["decompose"], out["reason"]), ("skip", "waiting"))
        status["W-0002"] = "done"
        out = decompose.decompose(self.prof, "SPEC-0001", ready_only=True, status_of=status.get)
        self.assertEqual(out["created"], ["S2:W-0003"])
        self.assertEqual(out["waiting"], ["S3"])

    def test_single_step_is_not_decomposed(self):
        one = SPEC_3.replace("| S2 | 사용자가 마감 하루 전에 알림을 받는다 | AC-02, AC-03 | S1 | |\n", "") \
                    .replace("| S3 | 사용자가 알림을 끈다 | AC-04 | S2 | |\n", "") \
                    .replace("| AC-01 | - |", "| AC-01, AC-02, AC-03, AC-04 | - |")
        self.intake(one)
        out = decompose.decompose(self.prof, "SPEC-0001")
        self.assertEqual((out["decompose"], out["reason"]), ("skip", "single-step"))
        self.assertEqual(LocalTracker(self.prof).list_items(), [])

    def test_draft_spec_is_refused(self):
        path = self.intake()
        text = path.read_text(encoding="utf-8").replace("status: approved\napproved: 2026-12-01\n", "status: draft\n")
        path.write_text(text, encoding="utf-8")
        with self.assertRaises(decompose.DecomposeError) as ctx:
            decompose.decompose(self.prof, "SPEC-0001")
        self.assertEqual(ctx.exception.code, 1)

    def test_cli_dry_run_and_run(self):
        self.intake()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(aw.main(["decompose", "SPEC-0001", "--dry-run"]), 0)
        self.assertIn("PLAN S3 kind=task", buf.getvalue())
        self.assertEqual(LocalTracker(self.prof).list_items(), [])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(aw.main(["decompose", "SPEC-0001"]), 0)
        self.assertIn("CREATED=S1:W-0002,S2:W-0003,S3:W-0004", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
