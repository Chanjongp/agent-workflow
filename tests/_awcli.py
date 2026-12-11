"""상태 · 러너 테스트 공용: 임시 폴더의 profile 과 aw CLI 호출.

홈 폴더나 실제 state_dir 에 쓰지 않도록 모든 경로를 TemporaryDirectory 아래에 둔다.
"""

import contextlib
import io
import os
import re
import tempfile
import unittest
from pathlib import Path

import _path  # noqa: F401
import aw
from awf import profile as profile_mod

PROFILE = """version = 1

[project]
name = "sample"

[paths]
work_dir = "{root}/work/{{slug}}"
state_dir = "{root}/state"
knowledge_dir = "{root}/notes"
worktree_root = "{root}/worktrees"

[time]
zone = "UTC"

[[checks]]
name = "unit"
when = "src/**/*.py"
run = "python3 -m unittest"
required = true

[[checks]]
name = "docs-lint"
when = "docs/**"
run = "make docs-lint"
"""

KV_RE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")
ENV_KEYS = ("AW_PROFILE", "AW_PROFILE_LOCAL", "AW_RUN_KEY", "AW_NOW")


class AwCase(unittest.TestCase):
    extra_profile = ""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        folder = self.root / "proj" / ".agent-workflow"
        folder.mkdir(parents=True)
        self.profile_path = folder / "profile.toml"
        self.profile_path.write_text(PROFILE.format(root=self.root) + self.extra_profile, encoding="utf-8")
        self._env = {k: os.environ.get(k) for k in ENV_KEYS}
        os.environ["AW_PROFILE"] = str(self.profile_path)
        os.environ["AW_NOW"] = "2026-12-09T10:00:00+00:00"
        os.environ.pop("AW_RUN_KEY", None)
        os.environ.pop("AW_PROFILE_LOCAL", None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()

    def aw(self, *args) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = aw.main([str(a) for a in args])
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 2
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args) -> str:
        code, out, err = self.aw(*args)
        self.assertEqual(code, 0, f"aw {' '.join(map(str, args))}\n{out}\n{err}")
        return out

    @staticmethod
    def kv(text: str) -> dict:
        return {m.group(1): m.group(2) for m in map(KV_RE.match, text.splitlines()) if m}

    def prof(self, slug: str = "_") -> dict:
        return profile_mod.load(slug=slug)

    def write(self, name: str, text: str) -> Path:
        path = self.root / "in" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def state_file(self, key: str) -> Path:
        return self.root / "state" / "items" / f"{key}.json"

    def work(self, key: str) -> Path:
        return self.root / "work" / key
