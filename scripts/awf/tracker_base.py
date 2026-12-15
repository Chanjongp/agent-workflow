"""트래커 어댑터(tracker/v1)의 공통 부분: 오류 · 범위 검사 · 쓰기 기록 · 원본 사본 · 본문 줄 바꾸기.

계약: contracts/tracker/v1/README.md. 어댑터(local · github)는 `TrackerBase` 를 이어받아
저장 방식대로 연산을 구현한다. 저장 방식과 무관한 것(역할 허용, 이 키의 대상인지, 쓰기 기록,
원본 사본, AC 체크 · 결정 칸 채우기의 줄 바꾸기)은 이 모듈이 맡는다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import bodyguard, frontmatter, fsutil, guard, style
from .contracts import work_item
from .markdown import normalize_title, split_row

D_ID_RE = re.compile(r"^D-[0-9]+$")
SEP_CELL_RE = re.compile(r"^:?-{3,}:?$")
STATUSES = ("open", "in_progress", "done", "closed")
RELATIONS = ("closes", "refs")
METHODS = ("rebase", "squash", "merge")
IMPLEMENTED = ("local", "github")


class TrackerError(Exception):
    """연산 실패. code 는 tracker/v1 종료 코드, error 는 ERROR= 값."""

    def __init__(self, code: int, error: str, reason: str = "", **extra):
        super().__init__(f"{error}: {reason}")
        self.code, self.error, self.reason, self.extra = code, error, reason, extra


# ---------------------------------------------------------------- 본문 줄 바꾸기(순수 함수)

def _cell(text: str) -> str:
    return " ".join(str(text).replace("|", "｜").split())


def _render_row(cells: list[str]) -> str:
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def _table_end(lines: list[str], header_i: int) -> int:
    j = header_i + 2
    while j < len(lines) and lines[j].strip().startswith("|"):
        j += 1
    return j


def _find_decision_table(lines: list[str], qid: str) -> tuple[int, int, int | None, int] | None:
    """(머리 줄, 행 줄, decision 열 번호 또는 None, 머리 칸 수)."""
    aliases = style.column_aliases()
    i = 0
    while i + 1 < len(lines):
        s, nxt = lines[i].strip(), lines[i + 1].strip()
        if s.startswith("|") and nxt.startswith("|") and all(SEP_CELL_RE.match(c.strip()) for c in split_row(nxt)):
            header = split_row(s)
            keys = [aliases.get(normalize_title(h), normalize_title(h)) for h in header]
            end = _table_end(lines, i)
            if "id" in keys and "question" in keys:
                for r in range(i + 2, end):
                    cells = split_row(lines[r])
                    if cells and cells[0].strip() == qid:
                        dcol = keys.index("decision") if "decision" in keys else None
                        return i, r, dcol, len(header)
            i = end
            continue
        i += 1
    return None


def apply_check(body: str, ids: list[str]) -> str:
    """`- [ ] <ID>` 줄을 `- [x] <ID>` 로 바꾼 본문. 없으면 2 not-found, 이미 체크면 3 already-checked."""
    if not ids:
        raise TrackerError(2, "usage", "체크할 ID 가 없다")
    lines = body.split("\n")
    for cid in ids:
        open_re = re.compile(rf"^(\s*[-*]\s+)\[ \](\s+(?:\*\*)?{re.escape(cid)}\b)")
        done_re = re.compile(rf"^\s*[-*]\s+\[[xX]\]\s+(?:\*\*)?{re.escape(cid)}\b")
        idx = next((i for i, line in enumerate(lines) if open_re.match(line)), None)
        if idx is None:
            if any(done_re.match(line) for line in lines):
                raise TrackerError(3, "already-checked", f"{cid} 는 이미 체크됐다")
            raise TrackerError(2, "not-found", f"{cid} 의 체크 줄이 없다")
        lines[idx] = open_re.sub(r"\1[x]\2", lines[idx], count=1)
    return "\n".join(lines)


def decision_value(answer: str, source: str) -> str:
    return f"{_cell(answer)} — {_cell(source)}"


def apply_decision(body: str, qid: str, value: str, label: str) -> str:
    """결정 표 `qid` 행의 빈 decision 칸을 value 로 채운 본문. 열이 없으면 label 이름으로 더한다."""
    if not D_ID_RE.match(qid):
        raise TrackerError(2, "usage", f"{qid} 는 D-n 이 아니다")
    lines = body.split("\n")
    table = _find_decision_table(lines, qid)
    if table is None:
        raise TrackerError(2, "not-found", f"{qid} 행이 있는 결정 표가 없다")
    header_i, row_i, dcol, width = table
    if dcol is None:
        for i in range(header_i, _table_end(lines, header_i)):
            s = lines[i].rstrip()
            cell = label if i == header_i else ("---" if i == header_i + 1 else "")
            cells = split_row(s)
            if i > header_i + 1 and len(cells) < width:
                cells += [""] * (width - len(cells))
                s = _render_row(cells)
            lines[i] = (s + f" {cell} |") if s.endswith("|") else (s + f" | {cell} |")
        dcol = width
    cells = split_row(lines[row_i])
    if len(cells) <= dcol:
        cells += [""] * (dcol + 1 - len(cells))
    if cells[dcol].strip() not in ("", "-"):
        raise TrackerError(3, "decided", f"{qid} 의 결정 칸에 이미 값이 있다", DECISION=cells[dcol])
    cells[dcol] = value
    lines[row_i] = _render_row(cells)
    return "\n".join(lines)


# ---------------------------------------------------------------- 어댑터 기반 클래스

class TrackerBase:
    """어댑터 공통 로직. 어댑터는 target_of · location 과 연산을 구현한다."""

    kind = ""

    def __init__(self, prof: dict):
        self.prof = prof
        self.state_dir = Path(prof["paths"]["state_dir"])
        self.journal_dir = self.state_dir / "tracker" / "journal"

    # 어댑터가 구현한다
    def target_of(self, rid: str) -> str:  # pragma: no cover - 추상
        raise NotImplementedError

    def location(self, rid: str) -> str:  # pragma: no cover - 추상
        raise NotImplementedError

    def unsupported(self, op: str) -> TrackerError:
        return TrackerError(1, "unsupported", f"tracker.kind {self.kind} 는 {op} 를 아직 구현하지 않았다")

    def decision_label(self) -> str:
        pack = (self.prof.get("style") or {}).get("pack") or style.DEFAULT_PACK
        return style.load(pack).get("columns", {}).get("decision", "decision")

    # ------------------------------------------------------------ 상태 · 쓰기 기록

    def state(self, key: str | None) -> dict:
        if not key:
            return {}
        p = self.state_dir / "items" / f"{key}.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def journal(self, key: str) -> list[dict]:
        p = self.journal_dir / f"{key}.jsonl"
        if not p.exists():
            return []
        out = []
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def _journal_add(self, key: str, role: str, op: str, target: str, rid: str, location: str | None = None,
                     **metadata) -> None:
        line = {"time": fsutil.now_iso(), "key": key, "role": role, "op": op, "target": target, "id": rid,
                "location": location if location is not None else self.location(rid)}
        line.update(metadata)
        fsutil.append_line(self.journal_dir / f"{key}.jsonl", json.dumps(line, ensure_ascii=False))

    def _journal_has(self, key: str, op: str, rid: str | None = None) -> list[str]:
        return [j["id"] for j in self.journal(key) if j.get("op") == op and (rid is None or j.get("id") == rid)]

    def _state_record_ids(self, key: str) -> list[str]:
        return [str(x) for v in (self.state(key).get("record_ids") or {}).values() for x in (v or [])]

    # ------------------------------------------------------------ 범위 검사

    def _need(self, key: str | None, role: str | None) -> None:
        if not key or not role:
            raise TrackerError(2, "usage", "쓰기 연산은 key 와 role 이 필요하다")

    def _role_may(self, op: str, role: str) -> None:
        if role == "human":
            if op != "merge":
                raise TrackerError(4, "not-allowed", "human 은 merge 만 이 래퍼로 부른다")
            return
        try:
            actors = guard.tracker_actors(op, self.prof)
        except guard.PolicyError as exc:
            raise TrackerError(2, "policy", str(exc)) from exc
        if role not in actors:
            raise TrackerError(4, "not-allowed", f"{role} 는 {op} 를 할 수 없다(허용: {', '.join(actors) or '없음'})")
        ok, reason = guard.check(role, "tracker.write", None, self.prof)
        if not ok:
            raise TrackerError(4, "not-allowed", reason)
        if op == "merge" and role == "supervisor" and not (self.prof.get("auto_merge") or {}).get("enabled"):
            raise TrackerError(4, "not-allowed", "감독의 merge 는 auto_merge.enabled 일 때만 된다")

    def preflight(self) -> dict:
        from . import publish
        publish.rules(self.prof)
        return {"BOARD": "disabled"}

    def _check_public(self, key: str, *, ref=None, item=None, **post) -> list[str]:
        from . import publish
        st = self.state(key)
        ref = ref or st.get("spec_ref")
        if not ref:
            item = item or st.get("item_id")
            for row in reversed(self.journal(key)):
                if row.get("op") == "create_item" and (not item or str(item) == row["id"]):
                    ref = row.get("spec_ref")
                    break
        if not ref and item:
            ref = publish.local_link(self.prof, str(item)).get("spec_ref")
        data = publish.terms(self.prof, ref)
        publish.Policy(self.prof, data, st.get("work_dir")).check_post(**post)
        return ["no-local-terms"] if ref and not (data.get("local_aliases") or data.get("local_id_patterns")) else []

    def preview_item(self, *, key, role, kind, title, body, attachments=None, base_dir=None, **fields):
        meta = self._prepare_item(key, role, kind, title, body, **fields)
        return {"meta": meta, "body": body, "warnings": []}

    def _prepare_item(self, key: str, role: str, kind: str, title: str, body: str, **fields) -> dict:
        """두 트래커가 게시 전에 같은 권한과 work-item/v1 형식을 검사한다."""
        self._need(key, role)
        self._role_may("create_item", role)
        if role == "analyze" and guard.tracker_limit("create_item", self.prof) == "once":
            existing = self.state(key).get("item_id") or next(iter(self._journal_has(key, "create_item")), None)
            if existing:
                raise TrackerError(4, "item-exists", f"키 {key} 에 이미 작업 항목이 있다", ITEM=existing)
        meta: dict = {"kind": kind, "title": title, "status": "open"}
        meta.update({k: v for k, v in fields.items() if v not in (None, "", [])})
        errors = work_item.validate(frontmatter.dump({"id": "W-0000", **meta}, body))
        if errors:
            raise TrackerError(2, "invalid-item", "work-item/v1 위반", errors=errors)
        return meta

    def _own_item(self, key: str, rid: str) -> None:
        st = self.state(key)
        if rid in (key, st.get("item_id")) or self._journal_has(key, "create_item", rid):
            return
        raise TrackerError(4, "not-own-item", f"{rid} 는 키 {key} 의 작업 항목이 아니다")

    # ------------------------------------------------------------ 원본 사본

    def _work_dir(self, key: str | None, rid: str, work_dir: str | None) -> Path:
        if work_dir:
            return Path(work_dir).expanduser()
        for k in (key, rid):
            wd = self.state(k).get("work_dir")
            if wd:
                return Path(wd).expanduser()
        raise TrackerError(2, "no-work-dir", "원본 사본을 둘 작업 폴더를 모른다(--work-dir 또는 상태 work_dir)")

    def _pulled(self, wd: Path, rid: str, target: str | None = None) -> tuple[Path, Path]:
        base = wd / "pulled" / f"{target or self.target_of(rid)}-{rid}"
        return base.with_suffix(".md"), base.with_suffix(".json")

    def _save_pulled(self, wd: Path, rid: str, body: str, target: str | None = None) -> tuple[Path, str]:
        md, side = self._pulled(wd, rid, target)
        marker = bodyguard.updated_marker(body)
        fsutil.atomic_write(md, body)
        fsutil.write_json(side, {"version": 1, "id": rid, "updated_at": marker, "pulled_at": fsutil.now_iso(),
                                 "body": body})
        return md, marker

    def _pulled_original(self, wd: Path, rid: str, base_updated: str | None, current: str,
                         target: str | None = None) -> tuple[str, str]:
        """(본문 가드가 비교할 원본, 받은 표지). 원본 사본이 없으면 2 not-pulled."""
        side = self._pulled(wd, rid, target)[1]
        if not side.exists():
            raise TrackerError(2, "not-pulled", "받은 원본이 없다. 먼저 pull 한다")
        pulled = fsutil.read_json(side)
        base = base_updated or pulled.get("updated_at")
        if bodyguard.updated_marker(pulled.get("body", "")) == base:
            return pulled["body"], base
        if bodyguard.updated_marker(current) == base:
            return current, base
        raise TrackerError(2, "not-pulled", f"갱신 표지 {base} 의 원본 사본이 없다. 다시 받는다")

    def _guard_body(self, original: str, body: str, base: str, now: str) -> None:
        """본문 가드 → 갱신 표지 비교. 위반이면 4 body-guard, 받은 뒤 바뀌었으면 3 conflict."""
        if guard.tracker_limit("push_body", self.prof) == "body-rules":
            allowed = guard.allowed_changes(self.prof)
        else:
            allowed = bodyguard.ALL_CHANGES
        code, reasons = bodyguard.judge(original, body, base, now, allowed)
        if code == bodyguard.EXIT_SCOPE:
            raise TrackerError(4, "body-guard", "허용하지 않은 변경이 있다", violations=reasons)
        if code == bodyguard.EXIT_CONFLICT:
            raise TrackerError(3, "conflict", "받은 뒤 원격 본문이 바뀌었다. 다시 받아 바꿀 줄만 얹는다")

    def _check_rules(self, before: str, after: str) -> None:
        violations = bodyguard.check(before, after, guard.allowed_changes(self.prof))
        if violations:
            raise TrackerError(4, "body-guard", "허용하지 않은 변경이 있다", violations=violations)


def open_tracker(prof: dict) -> TrackerBase:
    """profile tracker.kind 로 어댑터를 고른다."""
    kind = (prof.get("tracker") or {}).get("kind", "local")
    if kind == "local":
        from .tracker_local import LocalTracker
        return LocalTracker(prof)
    if kind == "github":
        from . import adapters
        return adapters.load("tracker", "github").GithubTracker(prof)
    raise TrackerError(2, "profile", f"tracker.kind {kind} 는 구현되지 않았다({', '.join(IMPLEMENTED)} 만)")
