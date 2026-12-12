"""세션 색인의 노출 범위와 이관 예시의 실제 러너 판정을 확인한다."""

import json
import re
import subprocess
import sys
from pathlib import Path

from _awcli import AwCase
from awf import REPO_ROOT, contracts, frontmatter

SKILL = REPO_ROOT / "skills" / "migrate-workflow"
INDEX = SKILL / "scripts" / "session_index.py"


class MigrationTest(AwCase):
    def test_index_keeps_positions_without_copying_transcripts(self):
        def item(kind, **fields):
            return json.dumps({"type": "response_item", "payload": {"type": kind, **fields}})

        parent = self.write("parent.jsonl", "\n".join([
            item("message", role="user", content="omit"),
            item("function_call", name="spawn_agent", arguments="omit", call_id="omit"),
            item("function_call_output", output="omit", call_id="omit"),
            item("function_call", name="request_user_input_async", call_id="another"),
            item("function_call_output", output="omit", call_id="another"),
            item("message", role="assistant", phase="final_answer"),
        ]))
        child = self.write("child.jsonl", "\n".join([
            '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Agent","id":"omit"}]}}',
            '{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"omit","content":"omit"}]}}',
            '{"type":"user","message":{"content":[{"type":"tool_result","content":"omit"}]}}',
            '{"type":"assistant","message":{"content":[{"type":"text","text":"omit"}]}}',
        ]))
        result = subprocess.run([sys.executable, INDEX, parent, child], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "S1:1 user", "S1:2 delegate", "S1:3 result-of=2", "S1:4 ask", "S1:5 result-of=4", "S1:6 final",
            "S2:1 delegate", "S2:2 result-of=1", "S2:3 unlinked-result", "S2:4 assistant",
        ])
        self.assertEqual(result.stderr, "")

    def test_partial_input_is_visible_without_echoing_paths_or_bad_lines(self):
        log = self.write("omit.jsonl", 'omit\n{"type":"user","message":{"content":"omit"}}')
        result = subprocess.run([sys.executable, INDEX, log, log.with_suffix(".missing")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["S1:1 invalid", "S1:2 user", "S2 unreadable"])
        self.assertEqual(result.stderr, "")

    def test_example_stops_for_decision(self):
        example = (SKILL / "references/mapping.md").read_text(encoding="utf-8")
        blocks = dict(re.findall(r"```([a-z-]+)\n(.*?)```", example, re.S))
        for name in ("role-input", "stage-report"):
            self.assertEqual(contracts.validate_text(name, blocks[name]), [])
        fields = dict(line.split(": ", 1) for line in blocks["role-input"].splitlines())
        key = fields["ITEM"]
        self.ok("state", "init", key, "--route", "standard", "--run-key", "task-0001")
        report = self.write("report.md", blocks["stage-report"])
        result = self.kv(self.ok("report", "apply", key, report, "--stage", fields["ROLE"]))
        self.assertEqual((result["NEXT"], result["KIND"]), ("gate", "decision"))
        state = json.loads(self.state_file(key).read_text(encoding="utf-8"))
        self.assertEqual((state["stage"], state["status"]), ("analyze", "waiting"))

    def test_reconstructed_knowledge_uses_real_contract_and_record_store(self):
        example = (SKILL / "references/reconstruction-example.md").read_text(encoding="utf-8")
        blocks = dict(re.findall(r"```([a-z-]+)\n(.*?)```", example, re.S))
        self.assertEqual(contracts.validate_text("spec", blocks["spec"]), [])
        adr = self.kv(self.ok(
            "record", "adr", "new", "--title", "요청별로 최초 주문 파일을 보관한다",
            "--slug", "keep-first-export", "--why-structural", "요청과 파일 연결을 저장한다",
            "--why-alternatives", "매번 최신 주문을 조회하는 안을 검토했다",
            "--why-costly", "기존 요청과 파일의 연결을 이관해야 한다",
            "--draft", self.write("adr.md", blocks["adr"]),
        ))
        cir = self.kv(self.ok(
            "record", "cir", "new", "--title", "빈 결과도 정산에 쓸 수 있게 한다",
            "--slug", "empty-export", "--why-intent", "빈 결과와 생성 실패를 구분한다",
            "--why-alternatives", "파일을 생략하는 안을 버렸다",
            "--why-costly", "가져오기 작업이 실패한다", "--decided-by", "정산 담당",
            "--draft", self.write("cir.md", blocks["cir"]),
        ))
        for kind, result in (("adr", adr), ("cir", cir)):
            records = json.loads(self.ok("record", kind, "list", "--json"))
            self.assertEqual([(r["id"], r["status"]) for r in records], [(result[kind.upper()], "proposed")])
            self.assertIn(result[kind.upper()], Path(result["INDEX"]).read_text(encoding="utf-8"))
        data, body = frontmatter.split(Path(cir["PATH"]).read_text(encoding="utf-8"))
        self.assertEqual(data["decided_by"], "정산 담당")
        self.assertIn(adr["ADR"], body)
        self.assertEqual(json.loads(self.ok("record", "cir", "list", "--status", "accepted", "--json")), [])
