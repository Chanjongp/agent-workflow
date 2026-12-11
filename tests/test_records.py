"""ADR · CIR: 번호(색인 대 파일 교차 확인) · 판정 근거 · 수락 · 대체 · 목록, 그리고 drift 판정 순위 CLI."""

import contextlib
import io
import os
import re
import unittest
from pathlib import Path

import _path  # noqa: F401
from awf import drift, frontmatter, records
from test_specstore import KnowledgeCase

import aw

ADR_REASONS = {"structural": "새 저장 구조를 만든다", "alternatives": "목록 ID 를 링크에 쓰는 안을 검토했다",
               "costly": "저장소를 없애려면 링크를 모두 다시 만든다"}
CIR_REASONS = {"intent": "만료 링크를 연 사람에게 안내를 보이는 이유가 코드에 드러나지 않는다",
               "alternatives": "빈 화면 안을 버렸다", "costly": "빈 화면으로 되돌리면 운영 문의가 다시 늘어난다"}


class RecordTest(KnowledgeCase):
    def new_adr(self, title="Share links use a token store", **kw):
        return records.new(self.prof, "adr", title=title, reasons=ADR_REASONS, date="2026-12-10", **kw)

    def index(self, kind="adr") -> str:
        return (Path(self.prof["paths"][f"{kind}_dir"]) / "_index.md").read_text(encoding="utf-8")

    def test_new_numbers_and_index(self):
        first = self.new_adr(domain="lists")
        second = self.new_adr(title="Share tokens expire after 30 days")
        self.assertEqual((first["id"], second["id"]), ("ADR-0001", "ADR-0002"))
        path = Path(first["path"])
        self.assertEqual(path.name, "ADR-0001-share-links-use-a-token-store.md")
        self.assertEqual(path.parent.name, "lists")
        data, body = frontmatter.split(path.read_text(encoding="utf-8"))
        self.assertEqual((data["status"], data["date"], data["domain"]), ("proposed", "2026-12-10", "lists"))
        self.assertIn("## 상태\n\nproposed\n", body)
        self.assertIn("### 기록 판정\n\n- 구조 변경: 새 저장 구조를 만든다\n- 실제 대안: ", body)
        self.assertIn("- 되돌림 비용: 저장소를 없애려면 링크를 모두 다시 만든다", body)
        index = self.index()
        self.assertEqual(frontmatter.split(index)[0]["next_adr"], 3)
        self.assertIn("| ADR-0001 | Share links use a token store | proposed | lists | 2026-12-10 | lists/ADR-0001-share-links-use-a-token-store.md |", index)

    def test_files_win_and_numbers_are_not_reused(self):
        self.new_adr()
        base = Path(self.prof["paths"]["adr_dir"])
        (base / "ADR-0005-imported.md").write_text("---\nid: ADR-0005\ntitle: x\nstatus: accepted\ndate: 2026-01-01\n---\n", encoding="utf-8")
        out = self.new_adr(title="Another decision")
        self.assertEqual((out["id"], out["index_fixed"]), ("ADR-0006", "yes"))
        # 파일을 지워도 색인 행에 남은 번호는 다시 쓰지 않는다
        Path(out["path"]).unlink()
        self.assertEqual(self.new_adr(title="Third decision")["id"], "ADR-0007")

    def test_three_reasons_are_required(self):
        with self.assertRaises(records.RecordError) as ctx:
            records.new(self.prof, "adr", title="No reason", reasons={**ADR_REASONS, "costly": " "})
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("되돌림 비용", str(ctx.exception))
        with self.assertRaises(records.RecordError):
            records.new(self.prof, "cir", title="No owner", reasons=CIR_REASONS)
        with self.assertRaises(records.RecordError):
            records.new(self.prof, "adr", title="한글 제목만 있다", reasons=ADR_REASONS)
        self.assertFalse(Path(self.prof["paths"]["adr_dir"]).joinpath("_index.md").exists())

    def test_body_file_sections(self):
        body = "## 맥락\n\n링크를 공유할 곳이 없다.\n\n## 결정\n\n토큰 저장소를 둔다.\n\n## 근거\n\n추측을 막는다.\n\n## 결과\n\n저장소가 하나 는다.\n\n## 검토한 대안\n\n- 목록 ID: 추측할 수 있다.\n"
        out = self.new_adr(body=body)
        text = Path(out["path"]).read_text(encoding="utf-8")
        self.assertIn("## 상태\n\nproposed", text)
        self.assertIn("### 기록 판정", text)
        self.assertIn("추측을 막는다.", text)
        with self.assertRaises(records.RecordError):
            self.new_adr(title="Missing sections", body="## 맥락\n\n없다.\n")

    def test_accept_and_supersede(self):
        old = self.new_adr(domain="lists")["id"]
        records.accept(self.prof, "adr", old)
        self.assertEqual(records.accept(self.prof, "adr", old)["mark"], "already")
        new = self.new_adr(title="Share tokens expire after 30 days")["id"]
        out = records.supersede(self.prof, "adr", old, new, reason="만료 규칙을 더했다", date="2026-12-11")
        self.assertEqual(out["mark"], "set")
        old_text = records.find(self.prof, "adr", old).read_text(encoding="utf-8")
        old_data, old_body = frontmatter.split(old_text)
        self.assertEqual((old_data["status"], old_data["superseded_by"]), ("superseded", new))
        self.assertIn("## 상태\n\nsuperseded by ADR-0002 (2026-12-11)\n", old_body)
        new_data, new_body = frontmatter.split(records.find(self.prof, "adr", new).read_text(encoding="utf-8"))
        self.assertEqual(new_data["supersedes"], [old])
        self.assertIn("## 맥락\n\nADR-0001 를 뒤집는다 — 만료 규칙을 더했다\n", new_body)
        index = self.index()
        self.assertIn("| ADR-0001 | Share links use a token store | superseded |", index)
        self.assertIn("| ADR-0002 | Share tokens expire after 30 days | proposed |", index)
        self.assertEqual(records.supersede(self.prof, "adr", old, new)["mark"], "already")
        third = self.new_adr(title="Third")["id"]
        with self.assertRaises(records.RecordError) as ctx:
            records.supersede(self.prof, "adr", old, third)
        self.assertEqual(ctx.exception.code, 3)
        with self.assertRaises(records.RecordError) as ctx:
            records.accept(self.prof, "adr", old)
        self.assertEqual(ctx.exception.code, 1)
        self.assertEqual([r["status"] for r in records.list_records(self.prof, "adr")], ["superseded", "proposed", "proposed"])

    def test_cir_current_intent_table(self):
        first = records.new(self.prof, "cir", title="Expired links show a notice", reasons=CIR_REASONS, decided_by="운영 담당")["id"]
        records.accept(self.prof, "cir", first)
        self.assertIn("| CIR-0001 | Expired links show a notice | 운영 담당 |", self.index("cir"))
        second = records.new(self.prof, "cir", title="Expired links redirect home", reasons=CIR_REASONS, decided_by="운영 담당")["id"]
        records.accept(self.prof, "cir", second)
        records.supersede(self.prof, "cir", first, second)
        current = self.index("cir").split("## 전체")[0]
        self.assertNotIn("CIR-0001", current)
        self.assertIn("| CIR-0002 | Expired links redirect home | 운영 담당 |", current)

    def test_cir_sections_hold_judgement_and_supersede_line(self):
        first = records.new(self.prof, "cir", title="Expired links show a notice", reasons=CIR_REASONS,
                            decided_by="운영 담당", date="2026-12-10")["id"]
        data, body = frontmatter.split(records.find(self.prof, "cir", first).read_text(encoding="utf-8"))
        self.assertEqual(data["decided_by"], "운영 담당")
        for title in ("## 의도", "## 행동", "## 제약", "## 결정"):
            self.assertIn(title, body)
        decisions = body.split("## 결정")[1]
        self.assertIn("### 기록 판정", decisions)
        self.assertIn("- 버린 대안: 빈 화면 안을 버렸다", decisions)
        second = records.new(self.prof, "cir", title="Expired links redirect home", reasons=CIR_REASONS,
                             decided_by="운영 담당")["id"]
        records.supersede(self.prof, "cir", first, second, reason="안내 화면 대신 첫 화면으로 보낸다")
        _data, body2 = frontmatter.split(records.find(self.prof, "cir", second).read_text(encoding="utf-8"))
        intent = body2.split("## 의도")[1].split("## 행동")[0]
        self.assertIn(f"{first} 를 뒤집는다 — 안내 화면 대신 첫 화면으로 보낸다", intent)

    def test_cir_cli_new(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = aw.main(["record", "cir", "new", "--title", "Expired links show a notice",
                            "--why-intent", "a", "--why-alternatives", "b", "--why-costly", "c",
                            "--decided-by", "운영 담당"])
        self.assertEqual(code, 0)
        self.assertIn("CIR=CIR-0001", out.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            aw.main(["record", "cir", "new", "--title", "X", "--why-intent", "a", "--why-alternatives", "b",
                     "--why-costly", "c"])

    def test_deprecate(self):
        rid = self.new_adr(domain="lists")["id"]
        records.accept(self.prof, "adr", rid)
        out = records.deprecate(self.prof, "adr", rid, reason="기능이 사라졌다(retire)", date="2026-12-12")
        self.assertEqual((out["status"], out["mark"]), ("deprecated", "set"))
        data, body = frontmatter.split(records.find(self.prof, "adr", rid).read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "deprecated")
        self.assertIn("## 상태\n\ndeprecated (2026-12-12) — 기능이 사라졌다(retire)\n", body)
        self.assertIn("| ADR-0001 | Share links use a token store | deprecated |", self.index())
        self.assertEqual(records.deprecate(self.prof, "adr", rid, reason="다시")["mark"], "already")
        with self.assertRaises(records.RecordError):
            records.deprecate(self.prof, "adr", rid, reason=" ")
        # 대체된 기록은 폐기하지 않는다
        old, new = self.new_adr(title="Old rule")["id"], self.new_adr(title="New rule")["id"]
        records.supersede(self.prof, "adr", old, new)
        with self.assertRaises(records.RecordError) as ctx:
            records.deprecate(self.prof, "adr", old, reason="x")
        self.assertEqual(ctx.exception.code, 1)

    def test_deprecate_cir_leaves_current_table(self):
        rid = records.new(self.prof, "cir", title="Expired links show a notice", reasons=CIR_REASONS,
                          decided_by="운영 담당")["id"]
        records.accept(self.prof, "cir", rid)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = aw.main(["record", "cir", "deprecate", rid, "--reason", "만료 링크 기능을 없앴다"])
        self.assertEqual(code, 0)
        self.assertIn("STATUS=deprecated", out.getvalue())
        self.assertIn("MARK=set", out.getvalue())
        current, full = self.index("cir").split("## 전체")
        self.assertNotIn(rid, current)
        self.assertIn(f"| {rid} | Expired links show a notice | deprecated |", full)

    def test_cli_new_requires_reason_flags(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            aw.main(["record", "adr", "new", "--title", "X", "--why-structural", "a"])
        self.assertEqual(ctx.exception.code, 2)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = aw.main(["record", "adr", "new", "--title", "Token store", "--why-structural", "a",
                            "--why-alternatives", "b", "--why-costly", "c"])
        self.assertEqual(code, 0)
        self.assertIn("ADR=ADR-0001", out.getvalue())
        self.assertIn("NEXT=0002", out.getvalue())


class DriftRecordTest(KnowledgeCase):
    """aw drift record · list: drift 칸만 고치고 본문 · 다른 줄은 그대로 둔다."""

    new_adr = RecordTest.new_adr

    def cli(self, *argv) -> tuple[int, dict, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = aw.main(["drift", *map(str, argv)])
        kv = dict(line.split("=", 1) for line in out.getvalue().splitlines() if re.match(r"^[A-Z_]+=", line))
        return code, kv, out.getvalue() + err.getvalue()

    def setUp(self):
        super().setUp()
        os.environ["AW_NOW"] = "2026-12-10T09:00:00+09:00"
        self.rid = self.new_adr()["id"]
        self.path = records.find(self.prof, "adr", self.rid)
        # 사람이 둔 주석 줄 · 키 순서를 기록이 건드리지 않는지 본다
        text = self.path.read_text(encoding="utf-8").replace("status: proposed\n", "status: proposed\n# 사람 메모\n", 1)
        self.path.write_text(text, encoding="utf-8")
        self.before = text

    def tearDown(self):
        os.environ.pop("AW_NOW", None)
        super().tearDown()

    def test_record_only_drift_fields(self):
        code, out, text = self.cli("record", self.rid, "--verdict", "ledger-behind", "--ref", "9c1d2e3f4a5",
                                   "--note", "결정 2 ledger-behind W-0021 D-2")
        self.assertEqual(code, 0, text)
        self.assertEqual((out["DOC"], out["RECORD"], out["MARK"]), (self.rid, "choose", "set"))
        after = self.path.read_text(encoding="utf-8")
        data, body = frontmatter.split(after)
        self.assertEqual((data["code_sync"], data["code_checked"], data["code_ref"]),
                         ("ledger-behind", "2026-12-10", "9c1d2e3f4a5"))
        self.assertEqual(drift.outside_drift(after), drift.outside_drift(self.before))
        self.assertIn("# 사람 메모\n", after)
        self.assertEqual(frontmatter.split(self.before)[1], body)
        # synced 로 다시 쓰면 --ref 는 앞 값을 쓰고, 옛 근거 줄은 지운다
        code, out, text = self.cli("record", self.path, "--verdict", "synced", "--anchors", "TokenStore,share_link")
        self.assertEqual(code, 0, text)
        data, _ = frontmatter.split(self.path.read_text(encoding="utf-8"))
        self.assertEqual((data["code_sync"], data.get("code_note"), data["code_anchors"]),
                         ("synced", None, ["TokenStore", "share_link"]))
        self.assertEqual(self.cli("record", self.rid, "--verdict", "synced", "--anchors", "TokenStore,share_link")[1]["MARK"],
                         "already")

    def test_record_refuses_bad_input(self):
        self.assertEqual(self.cli("record", self.rid, "--verdict", "pending", "--ref", "9c1d2e3")[0], 2)  # note 없음
        self.assertEqual(self.cli("record", self.rid, "--verdict", "synced")[0], 2)  # 기준 커밋 없음
        self.assertEqual(self.cli("record", self.rid, "--verdict", "synced", "--ref", "xyz")[0], 2)
        self.assertEqual(self.cli("record", "ADR-0099", "--verdict", "synced", "--ref", "9c1d2e3")[0], 2)
        self.assertEqual(self.path.read_text(encoding="utf-8"), self.before)
        records.deprecate(self.prof, "adr", self.rid, reason="기능이 사라졌다")
        self.assertEqual(self.cli("record", self.rid, "--verdict", "retire", "--ref", "9c1d2e3", "--note", "x")[0], 1)

    def test_list_orders_open_first(self):
        second = self.new_adr(title="Second decision")["id"]
        third = self.new_adr(title="Third decision")["id"]
        self.cli("record", second, "--verdict", "synced", "--ref", "9c1d2e3")
        self.cli("record", third, "--verdict", "code-drift", "--ref", "9c1d2e3", "--note", "결정 1 code-drift none")
        code, out, text = self.cli("list")
        self.assertEqual((code, out["COUNT"], out["OPEN"]), (0, "3", "1"))
        rows = [ln for ln in text.splitlines() if ln.startswith("| ADR-")]
        self.assertEqual([r.split(" | ")[0][2:] for r in rows], [third, second, self.rid])
        code, out, text = self.cli("list", "--open")
        self.assertEqual(out["COUNT"], "1")
        self.assertIn(third, text)


class DriftVerdictTest(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = aw.main(["drift", "verdict", *argv])
        return code, out.getvalue()

    def test_worst_verdict_wins(self):
        code, out = self.run_cli("synced", "pending", "ledger-behind", "unverifiable")
        self.assertEqual(code, 0)
        self.assertIn("VERDICT=ledger-behind", out)
        self.assertIn("RECORD=choose", out)
        code, out = self.run_cli("synced,unverifiable")
        self.assertIn("VERDICT=unverifiable", out)
        self.assertIn("RECORD=auto", out)
        self.assertEqual(self.run_cli("synced", "nope")[0], 2)


if __name__ == "__main__":
    unittest.main()
