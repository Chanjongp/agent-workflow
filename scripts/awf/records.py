"""결정 기록(ADR) · 변경 의도 기록(CIR)(L5): 번호 · 상태 · 대체 · 목록.

- 번호는 네 자리다. 색인의 다음 번호와 파일 최대 + 1 을 비교하고 다르면 파일 쪽을 따른다. 번호는 다시 쓰지 않는다.
- 기록은 불변이다. 이 모듈이 고치는 곳은 상태 절 · frontmatter status · superseded_by · supersedes,
  그리고 대체할 때 새 기록 맥락 절 첫 줄뿐이다. 폐기(deprecate)는 상태 절 · status · 색인만 고친다.
- 판정 세 조건(ADR: 구조 변경 · 실제 대안 · 되돌림 비용 / CIR: 드러나지 않는 의도 · 버린 대안 · 잘못 고른 비용)을
  판단하는 것은 스킬 몫이다. 여기서는 세 근거를 받아 판정 절(ADR 근거 · CIR 결정)에 남긴다.
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path

from . import REPO_ROOT, docedit, frontmatter, fsutil
from .contracts._common import pii_errors

TEMPLATES = REPO_ROOT / "templates" / "knowledge"
STATUSES = ["proposed", "accepted", "deprecated", "superseded"]
FULL_TABLE = ["id", "file"]
CURRENT_TABLE = ["id", "intent"]
DOMAIN_RE = re.compile(r"^[a-z][a-z0-9-]*$")

KINDS = {
    "adr": {
        "prefix": "ADR", "dir": "adr_dir", "next": "next_adr", "template": "adr.md", "index": "adr-index.md",
        "reasons": [("structural", "구조 변경"), ("alternatives", "실제 대안"), ("costly", "되돌림 비용")],
        "sections": ["status", "context", "decision", "rationale", "consequences", "alternatives"],
        "judgement_section": "rationale", "lead_section": "context", "current_table": False,
    },
    "cir": {
        "prefix": "CIR", "dir": "cir_dir", "next": "next_cir", "template": "cir.md", "index": "cir-index.md",
        "reasons": [("intent", "드러나지 않는 의도"), ("alternatives", "버린 대안"), ("costly", "잘못 고른 비용")],
        "sections": ["status", "intent", "behavior", "constraints", "decisions"],
        "judgement_section": "decisions", "lead_section": "intent", "current_table": True,
    },
}


class RecordError(ValueError):
    """code: 1 판정 실패 · 2 사용 오류 · 3 충돌."""

    def __init__(self, message: str, code: int = 2, details: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or []

    def __str__(self) -> str:
        return "\n".join([super().__str__()] + [f"  - {d}" for d in self.details])


def today() -> str:
    return datetime.date.today().isoformat()


def _conf(kind: str) -> dict:
    if kind not in KINDS:
        raise RecordError(f"모르는 기록 종류: {kind}(adr · cir)")
    return KINDS[kind]


def root(prof: dict, kind: str) -> Path:
    return Path(prof["paths"][_conf(kind)["dir"]])


def index_path(prof: dict, kind: str) -> Path:
    return root(prof, kind) / "_index.md"


def _id_re(kind: str) -> re.Pattern:
    return re.compile(rf"^{_conf(kind)['prefix']}-[0-9]{{4}}$")


def find(prof: dict, kind: str, rid: str) -> Path:
    if not _id_re(kind).match(rid or ""):
        raise RecordError(f"{rid!r} 는 {_conf(kind)['prefix']}-NNNN 꼴이 아니다")
    base = root(prof, kind)
    hits = sorted(p for p in base.rglob(f"{rid}*.md") if re.match(rf"^{rid}(-.*)?\.md$", p.name)) if base.exists() else []
    if not hits:
        raise RecordError(f"{rid} 를 {base} 에서 찾지 못했다")
    if len(hits) > 1:
        raise RecordError(f"{rid} 파일이 여럿이다: {', '.join(map(str, hits))}", 3)
    return hits[0]


# ---------- 본문 도구 ----------

def _set_section(text: str, kind: str, key: str, content: str) -> str:
    lines = text.splitlines(keepends=True)
    span = docedit.section_span(lines, kind, key)
    if span is None:
        raise RecordError(f"{key} 절이 없다", 1)
    new = ["\n", content.rstrip("\n") + "\n", "\n"]
    return "".join(lines[:span[0]] + new + lines[span[1]:])


def _prepend_section(text: str, kind: str, key: str, content: str) -> str:
    lines = text.splitlines(keepends=True)
    span = docedit.section_span(lines, kind, key)
    if span is None:
        raise RecordError(f"{key} 절이 없다", 1)
    i = span[0]
    while i < span[1] and not lines[i].strip():
        i += 1
    return "".join(lines[:span[0]] + ["\n", content.rstrip("\n") + "\n", "\n"] + lines[i:])


def _section_first_line(text: str, kind: str, key: str) -> str:
    lines = text.splitlines()
    span = docedit.section_span([ln + "\n" for ln in lines], kind, key)
    if span is None:
        return ""
    return next((ln.strip() for ln in lines[span[0]:span[1]] if ln.strip()), "")


def _missing_sections(text: str, kind: str) -> list[str]:
    lines = text.splitlines(keepends=True)
    return [k for k in _conf(kind)["sections"] if docedit.section_span(lines, kind, k) is None]


def _template_body(kind: str) -> str:
    _data, body = frontmatter.split((TEMPLATES / _conf(kind)["template"]).read_text(encoding="utf-8"))
    return body


def _strip_h1(body: str) -> str:
    return "".join(ln for ln in body.splitlines(keepends=True) if not re.match(r"^#\s", ln)).lstrip("\n")


# ---------- 색인 ----------

def _index_text(prof: dict, kind: str) -> str:
    return docedit.load_index(index_path(prof, kind), TEMPLATES / _conf(kind)["index"])


def _index_update(text: str, kind: str, base: Path, path: Path, data: dict) -> str:
    rid = str(data["id"])
    text = docedit.upsert_index_row(text, FULL_TABLE, {
        "id": rid, "title": str(data.get("title", "")), "status": str(data.get("status", "")),
        "domain": str(data.get("domain") or "-"), "date": str(data.get("date", "")),
        "file": path.relative_to(base).as_posix(),
    })
    if _conf(kind)["current_table"]:
        if data.get("status") == "accepted":
            text = docedit.upsert_index_row(text, CURRENT_TABLE, {
                "id": rid, "intent": str(data.get("title", "")), "decided_by": str(data.get("decided_by", "")),
                "date": str(data.get("date", "")),
            })
        else:
            text = docedit.remove_index_row(text, CURRENT_TABLE, rid)
    return text


# ---------- 연산 ----------

def new(prof: dict, kind: str, *, title: str, reasons: dict[str, str], domain: str | None = None,
        slug: str | None = None, body: str | None = None, decided_by: str | None = None,
        tags: list[str] | None = None, date: str | None = None) -> dict:
    conf = _conf(kind)
    if not title.strip():
        raise RecordError("--title 이 비어 있다")
    missing = [label for key, label in conf["reasons"] if not (reasons.get(key) or "").strip()]
    if missing:
        raise RecordError(f"판정 세 조건의 근거가 빠졌다: {', '.join(missing)}. 하나라도 아니면 기록을 만들지 않는다")
    if kind == "cir" and not (decided_by or "").strip():
        raise RecordError("CIR 은 decided_by(방향을 정한 역할)를 비우지 않는다")
    if domain is not None and not DOMAIN_RE.match(domain):
        raise RecordError(f"domain {domain!r} 는 소문자 이름이 아니다")
    slug_value = docedit.slugify(slug or title)
    if not slug_value:
        raise RecordError("제목에서 파일 이름을 만들 수 없다. --slug 로 영문 소문자 이름을 준다")
    date = date or today()
    text_body = _strip_h1(body if body is not None else _template_body(kind))
    if docedit.section_span(text_body.splitlines(keepends=True), kind, "status") is None:
        text_body = "## 상태\n\nproposed\n\n" + text_body  # 상태 절은 이 모듈이 쓴다
    judgement = "### 기록 판정\n\n" + "\n".join(f"- {label}: {reasons[key].strip()}" for key, label in conf["reasons"])
    base = root(prof, kind)
    with fsutil.file_lock(index_path(prof, kind)):
        index_text = _index_text(prof, kind)
        alloc = docedit.allocate_number(index_text, base, conf["prefix"], conf["next"], FULL_TABLE)
        rid = alloc["id"]
        data: dict = {"id": rid, "title": title.strip(), "status": "proposed", "date": date}
        if domain:
            data["domain"] = domain
        if kind == "cir":
            data["decided_by"] = decided_by.strip()
        if tags:
            data["tags"] = list(tags)
        doc = frontmatter.dump(data, f"\n# {rid} {title.strip()}\n\n{text_body}")
        absent = _missing_sections(doc, kind)
        if absent:
            raise RecordError(f"본문에 절이 빠졌다: {', '.join(absent)}", 2)
        doc = _set_section(doc, kind, "status", "proposed")
        doc = _prepend_section(doc, kind, conf["judgement_section"], judgement)
        pii = pii_errors(doc)
        if pii:
            raise RecordError("개인정보로 보이는 값이 있다", 1, pii)
        folder = base / domain if domain else base
        path = folder / f"{rid}-{slug_value}.md"
        try:
            fsutil.create_exclusive(path, doc)
        except FileExistsError as exc:
            raise RecordError(f"이미 있는 파일이다: {path}", 3) from exc
        index_text = _index_update(index_text, kind, base, path, data)
        index_text = docedit.set_key(index_text, conf["next"], f"{alloc['number'] + 1:04d}")
        fsutil.atomic_write(index_path(prof, kind), index_text)
    return {"id": rid, "path": str(path), "index": str(index_path(prof, kind)),
            "next": f"{alloc['number'] + 1:04d}", "index_fixed": "yes" if alloc["mismatch"] else "no"}


def _set_status(text: str, kind: str, status: str, line: str, superseded_by: str | None = None) -> str:
    text = docedit.set_key(text, "status", status)
    if superseded_by:
        text = docedit.set_key(text, "superseded_by", superseded_by)
    return _set_section(text, kind, "status", line)


def accept(prof: dict, kind: str, rid: str) -> dict:
    base = root(prof, kind)
    with fsutil.file_lock(index_path(prof, kind)):
        path = find(prof, kind, rid)
        text = path.read_text(encoding="utf-8")
        data, _ = docedit.read_fm(text)
        status = data.get("status")
        if status == "accepted":
            return {"id": rid, "path": str(path), "status": "accepted", "mark": "already"}
        if status != "proposed":
            raise RecordError(f"{rid} 는 {status} 다. proposed 만 수락한다", 1)
        text = _set_status(text, kind, "accepted", "accepted")
        fsutil.atomic_write(path, text)
        data, _ = docedit.read_fm(text)
        index_text = _index_update(_index_text(prof, kind), kind, base, path, data)
        fsutil.atomic_write(index_path(prof, kind), index_text)
    return {"id": rid, "path": str(path), "status": "accepted", "mark": "set"}


def deprecate(prof: dict, kind: str, rid: str, *, reason: str, date: str | None = None) -> dict:
    """폐기: 상태 절 · frontmatter status · 색인 행을 함께 고친다. CIR 은 현재 유효 의도 표에서 뺀다.

    폐기는 record-drift 의 retire 판정 뒤 사람이 고른 것만 한다(판단은 스킬 몫). 대체된 기록은 폐기하지 않는다.
    """
    if not (reason or "").strip():
        raise RecordError("--reason 이 비어 있다. 폐기 이유를 상태 절에 남긴다")
    reason = " ".join(reason.split())
    pii = pii_errors(reason)
    if pii:
        raise RecordError("개인정보로 보이는 값이 있다", 1, pii)
    base = root(prof, kind)
    date = date or today()
    with fsutil.file_lock(index_path(prof, kind)):
        path = find(prof, kind, rid)
        text = path.read_text(encoding="utf-8")
        data, _ = docedit.read_fm(text)
        status = data.get("status")
        if status == "deprecated":
            return {"id": rid, "path": str(path), "status": "deprecated", "mark": "already", "index": ""}
        if status not in ("proposed", "accepted"):
            raise RecordError(f"{rid} 는 {status} 다. proposed · accepted 만 폐기한다", 1)
        text = _set_status(text, kind, "deprecated", f"deprecated ({date}) — {reason}")
        fsutil.atomic_write(path, text)
        index_text = _index_update(_index_text(prof, kind), kind, base, path, docedit.read_fm(text)[0])
        fsutil.atomic_write(index_path(prof, kind), index_text)
    return {"id": rid, "path": str(path), "status": "deprecated", "mark": "set", "index": str(index_path(prof, kind))}


def supersede(prof: dict, kind: str, old: str, new_id: str, *, reason: str | None = None,
              date: str | None = None) -> dict:
    """새 기록(supersedes · 맥락 절(CIR 은 의도 절) 첫 줄) · 옛 기록(상태 줄 · status · superseded_by) · 색인 두 행을 함께 고친다."""
    if old == new_id:
        raise RecordError("옛 기록과 새 기록이 같다")
    base = root(prof, kind)
    date = date or today()
    with fsutil.file_lock(index_path(prof, kind)):
        old_path, new_path = find(prof, kind, old), find(prof, kind, new_id)
        old_text, new_text = old_path.read_text(encoding="utf-8"), new_path.read_text(encoding="utf-8")
        old_data, _ = docedit.read_fm(old_text)
        new_data, _ = docedit.read_fm(new_text)
        if old_data.get("status") == "superseded":
            if str(old_data.get("superseded_by")) == new_id:
                return {"old": old, "new": new_id, "mark": "already"}
            raise RecordError(f"{old} 는 이미 {old_data.get('superseded_by')} 로 대체됐다", 3)
        if new_data.get("status") == "superseded":
            raise RecordError(f"{new_id} 는 이미 대체된 기록이다", 1)
        new_text, _ = docedit.add_to_list(new_text, "supersedes", old)
        lead = _conf(kind)["lead_section"]
        first = _section_first_line(new_text, kind, lead)
        if old not in first:
            line = f"{old} 를 뒤집는다 — {reason.strip()}" if reason else f"{old} 를 대체한다."
            new_text = _prepend_section(new_text, kind, lead, line)
        old_text = _set_status(old_text, kind, "superseded", f"superseded by {new_id} ({date})", superseded_by=new_id)
        fsutil.atomic_write(new_path, new_text)
        fsutil.atomic_write(old_path, old_text)
        index_text = _index_text(prof, kind)
        index_text = _index_update(index_text, kind, base, old_path, docedit.read_fm(old_text)[0])
        index_text = _index_update(index_text, kind, base, new_path, docedit.read_fm(new_text)[0])
        fsutil.atomic_write(index_path(prof, kind), index_text)
    return {"old": old, "new": new_id, "mark": "set", "index": str(index_path(prof, kind))}


def list_records(prof: dict, kind: str, status: str | None = None) -> list[dict]:
    conf = _conf(kind)
    base = root(prof, kind)
    pattern = re.compile(rf"^{conf['prefix']}-[0-9]{{4}}(-.*)?\.md$")
    out = []
    for f in sorted(base.rglob(f"{conf['prefix']}-*.md")) if base.exists() else []:
        if not pattern.match(f.name):
            continue
        try:
            data, _ = docedit.read_fm(f.read_text(encoding="utf-8"))
        except docedit.DocError:
            continue
        if status and data.get("status") != status:
            continue
        out.append({"id": str(data.get("id", "")), "status": str(data.get("status", "")),
                    "title": str(data.get("title", "")), "date": str(data.get("date", "")), "path": str(f)})
    return sorted(out, key=lambda r: r["id"])
