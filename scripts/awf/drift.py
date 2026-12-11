"""L5 drift 칸 기록과 열린 판정 목록. 계약: contracts/ledger/v1/README.md(drift 칸 · 판정 6종)

- record: 명세 · ADR · CIR frontmatter 의 drift 칸(code_*)만 고친다. 고친 뒤 drift 칸 밖 줄(다른 frontmatter 줄 · 본문)이
  한 바이트도 바뀌지 않았는지 확인하고, 바뀌었으면 쓰지 않는다.
- 완전히 대체 · 폐기 · 철회된 문서의 drift 칸은 그 시점 판정으로 얼린다(code_live: true 인 부분 대체만 받는다).
- list: 세 저장소의 code_sync 를 모은다. 판정 순위(나쁜 것부터) → 미점검 순서로 보인다.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import docedit, fsutil, records, specstore
from . import state as state_mod
from .contracts import ledger as ledger_contract
from .contracts._common import pii_errors

DRIFT_KEYS = ["code_sync", "code_checked", "code_ref", "code_note", "code_anchors", "code_live"]
VERDICTS = ledger_contract.VERDICTS
OPEN = ("code-drift", "ledger-behind", "retire")
FROZEN = {"superseded", "deprecated", "withdrawn"}
DOC_ID_RE = re.compile(r"^(SPEC|ADR|CIR)-[0-9]{4}$")
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
KEY_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_\-]*):")
STORES = (("spec", "specs_dir", "SPEC"), ("adr", "adr_dir", "ADR"), ("cir", "cir_dir", "CIR"))


class DriftError(ValueError):
    """code: 1 판정 실패 · 2 사용 오류 · 3 충돌."""

    def __init__(self, message: str, code: int = 2, details: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or []

    def __str__(self) -> str:
        return "\n".join([super().__str__()] + [f"  - {d}" for d in self.details])


def resolve(prof: dict, ref: str) -> Path:
    """`SPEC-NNNN` · `ADR-NNNN` · `CIR-NNNN` 이면 저장소에서 찾고, 아니면 경로로 본다."""
    m = DOC_ID_RE.match(ref)
    try:
        if m and m.group(1) == "SPEC":
            return specstore.find_spec(prof, ref)
        if m:
            return records.find(prof, m.group(1).lower(), ref)
    except (specstore.SpecError, records.RecordError) as exc:
        raise DriftError(str(exc)) from exc
    path = Path(ref).expanduser()
    if not path.is_file():
        raise DriftError(f"문서가 없다: {ref}")
    return path


def _lock_path(prof: dict, path: Path) -> Path:
    """기록 연산(records)과 같은 잠금을 쓴다: 그 저장소의 색인. 저장소 밖 문서는 문서 자신."""
    m = re.match(r"^(SPEC|ADR|CIR)-[0-9]{4}", path.name)
    if not m:
        return path
    return specstore.index_path(prof) if m.group(1) == "SPEC" else records.index_path(prof, m.group(1).lower())


def outside_drift(text: str) -> str:
    """drift 칸 줄(이어지는 목록 줄 포함)을 뺀 글. 기록 전후로 같아야 한다."""
    lines = text.splitlines(keepends=True)
    start, end = docedit.fm_bounds(lines)
    keep = lines[:start + 1]
    i = start + 1
    while i < end:
        m = KEY_LINE_RE.match(lines[i])
        if m and m.group(1) in DRIFT_KEYS:
            i += 1
            while i < end and lines[i].startswith((" ", "\t")):
                i += 1
            continue
        keep.append(lines[i])
        i += 1
    return "".join(keep + lines[end:])


def _sha_value(sha: str) -> str:
    # 숫자만 있는 SHA 는 따옴표로 감싸 정수로 읽히지 않게 한다
    return f'"{sha}"' if sha.isdigit() else sha


def record(prof: dict, ref: str, verdict: str, *, code_ref: str | None = None, note: str | None = None,
           anchors: list[str] | None = None, live: bool | None = None, date: str | None = None) -> dict:
    """문서 하나의 drift 칸을 쓴다. 돌려주는 키: doc · path · verdict · record(auto|choose) · changed · mark."""
    if verdict not in VERDICTS:
        raise DriftError(f"판정 {verdict!r} 는 6종({' · '.join(VERDICTS)}) 밖이다")
    path = resolve(prof, ref)
    date = date or state_mod.now(prof).date().isoformat()
    with fsutil.file_lock(_lock_path(prof, path)):
        text = path.read_text(encoding="utf-8")
        try:
            data, _ = docedit.read_fm(text)
        except docedit.DocError as exc:
            raise DriftError(f"{path}: {exc}") from exc
        doc = str(data.get("id") or path.stem)
        status = str(data.get("status") or "")
        if status in FROZEN and data.get("code_live") is not True and live is not True:
            raise DriftError(f"{doc} 는 {status} 다. 완전히 대체 · 폐기된 문서의 drift 칸은 그 시점 판정으로 얼린다", 1)
        sha = code_ref or (str(data["code_ref"]) if data.get("code_ref") not in (None, "") else "")
        if not sha:
            raise DriftError("기준 커밋이 없다: --ref <SHA> 로 판정에 쓴 커밋을 준다")
        if not SHA_RE.match(sha):
            raise DriftError(f"--ref 는 커밋 SHA(16진수 7~40자)다: {sha}")
        if note is not None and not note.strip():
            note = None
        if note is None and verdict != "synced":
            raise DriftError(f"{verdict} 는 --note 에 반영되지 않은 결정과 근거를 쓴다(결정 <n> <판정> <근거 ID>)")
        values: dict = {"code_sync": verdict, "code_checked": date, "code_ref": _sha_value(sha),
                        "code_note": " ".join(note.split()) if note else None}
        if anchors is not None:
            values["code_anchors"] = anchors
        if live is not None:
            values["code_live"] = live
        new = text
        for key, value in values.items():
            new = docedit.set_key(new, key, value)
        if outside_drift(new) != outside_drift(text):
            raise DriftError(f"{doc}: drift 칸 밖 줄이 바뀐다. 쓰지 않았다", 1)
        new_data, _ = docedit.read_fm(new)
        errors = ledger_contract.validate_drift_fields(new_data) + pii_errors(note or "")
        if errors:
            raise DriftError(f"{doc}: drift 칸 검증 실패(쓰지 않았다)", 2, errors)
        changed = [k for k in DRIFT_KEYS if data.get(k) != new_data.get(k)]
        if new != text:
            fsutil.atomic_write(path, new)
    return {"doc": doc, "path": str(path), "verdict": verdict,
            "record": "auto" if verdict in ledger_contract.IMMEDIATE else "choose",
            "changed": changed, "mark": "set" if new != text else "already"}


def list_docs(prof: dict, open_only: bool = False) -> list[dict]:
    """명세 · ADR · CIR 의 drift 칸. 열린 판정(code-drift · ledger-behind · retire)이 앞, 미점검이 끝이다."""
    rows = []
    for kind, dir_key, prefix in STORES:
        root = Path(prof["paths"][dir_key])
        pattern = re.compile(rf"^{prefix}-[0-9]{{4}}(-.*)?\.md$")
        for f in sorted(root.rglob(f"{prefix}-*.md")) if root.exists() else []:
            if not pattern.match(f.name):
                continue
            try:
                data, _ = docedit.read_fm(f.read_text(encoding="utf-8"))
            except docedit.DocError:
                continue
            sync = str(data.get("code_sync") or "")
            if open_only and sync not in OPEN:
                continue
            rows.append({
                "doc": str(data.get("id") or f.name[:len(prefix) + 5]), "kind": kind,
                "status": str(data.get("status") or ""), "code_sync": sync,
                "code_checked": str(data.get("code_checked") or ""), "code_ref": str(data.get("code_ref") or ""),
                "code_note": str(data.get("code_note") or ""), "frozen": str(data.get("status")) in FROZEN,
                "path": str(f),
            })
    rank = {v: i for i, v in enumerate(VERDICTS)}
    return sorted(rows, key=lambda r: (rank.get(r["code_sync"], len(VERDICTS)), r["doc"]))
