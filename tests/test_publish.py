"""원격 게시 검사(awf.publish)의 core 동작: 명세 연결 후보, 로컬 표기 명세 찾기, 경로 규칙.

트래커 어댑터 없이 임시 profile 과 명세 파일만 쓴다.
"""

import unittest
from pathlib import Path

from _awcli import AwCase
from awf import publish, specstore
from awf.tracker_base import TrackerError
from test_decompose import SPEC_3


def spec_text(sid: str, *, status: str = "approved", parent: str = "", extra: str = "") -> str:
    head = f"status: {status}\napproved: 2026-12-01\n{extra}"
    text = SPEC_3.replace("SPEC-0000", sid).replace("status: approved\napproved: 2026-12-01\n", head)
    return text.replace("domain: tasks\n", f'domain: tasks\nparent: "{parent}"\n') if parent else text


class PublishCoreTest(AwCase):
    def setUp(self):
        super().setUp()
        self.p = self.prof()
        self.specs = Path(self.p["paths"]["specs_dir"])
        self.specs.mkdir(parents=True)

    def assertTrackerError(self, code, error, fn, *a):
        with self.assertRaises(TrackerError) as cm:
            fn(*a)
        self.assertEqual((cm.exception.code, cm.exception.error), (code, error))

    def test_inactive_spec_is_not_link_candidate(self):
        new = self.specs / "SPEC-0004-todo.md"
        new.write_text(spec_text("SPEC-0004", parent="12"), encoding="utf-8")
        old = self.specs / "SPEC-0001-todo.md"
        old.write_text(spec_text("SPEC-0001", parent="12"), encoding="utf-8")
        self.assertTrackerError(3, "spec-conflict", publish.local_link, self.p, "12")
        for status, extra in (("superseded", "superseded_by: SPEC-0004\n"), ("withdrawn", "")):
            old.write_text(spec_text("SPEC-0001", status=status, parent="12", extra=extra), encoding="utf-8")
            self.assertEqual(publish.local_link(self.p, "12"), {"spec_ref": "SPEC-0004"})

    def test_duplicate_spec_number_stops_terms(self):
        (self.specs / "old").mkdir()
        for path in (self.specs / "SPEC-0002-a.md", self.specs / "old" / "SPEC-0002-a.md"):
            path.write_text(spec_text("SPEC-0002"), encoding="utf-8")
        self.assertTrackerError(3, "spec-conflict", publish.terms, self.p, "SPEC-0002")
        with self.assertRaises(specstore.DuplicateSpec) as cm:
            specstore.find_spec(self.p, "SPEC-0002")
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(publish.terms(self.p, "SPEC-0003"), {})

    def test_system_path_can_be_allowed(self):
        lines = ["nginx 설정 /etc/nginx/nginx.conf 를 바꾼다", "로그는 /var/log/app.log 에서 확인했다.",
                 "#!/usr/bin/env python3"]
        for line in lines:
            self.assertEqual(publish.Policy(self.p, {}).rule(line), "system-path", line)
        self.p["tracker"]["public_allow"] = [r"/etc/nginx/\S+", r"/var/log/app\.log", "/usr/bin/env"]
        for line in lines:
            self.assertEqual(publish.Policy(self.p, {}).rule(line), "", line)
        self.assertEqual(publish.Policy(self.p, {}).rule("/var/cache/app 를 지웠다"), "system-path")

    def test_home_and_profile_paths_have_no_exception(self):
        self.p["tracker"]["public_allow"] = [".*"]
        policy = publish.Policy(self.p, {})
        for line in ("~/notes/a.md", "/Users/someone/a.md", "/home/someone/a.md", "/root/a.md",
                     "C:\\Users\\someone", f"{self.p['paths']['state_dir']}/items"):
            self.assertEqual(policy.rule(line), "local-path", line)


if __name__ == "__main__":
    unittest.main()
