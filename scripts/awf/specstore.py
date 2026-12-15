"""명세(spec/v1) 저장소: 번호 붙이기 · specs_dir 로 옮기기 · MOVED 표지 · 색인 · 연결 필드.

계약: contracts/spec/v1/README.md 규칙 5 · 6 · 7 · 10 · 11.
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path

from . import REPO_ROOT, docedit, fsutil
from .contracts import spec as spec_contract
from .contracts._common import AC_ID, keyed_sections, keyed_table

PREFIX = "SPEC"
NEXT_KEY = "next_spec"
INDEX_NAME = "_index.md"
INDEX_TEMPLATE = REPO_ROOT / "templates" / "knowledge" / "specs-index.md"
INDEX_HEADER = ["id", "file"]
DOMAIN_RE = re.compile(r"^[a-z][a-z0-9-]*$")
ITEM_CELL_EMPTY = {"", "-"}


class SpecError(ValueError):
    """code: 1 판정 실패 · 2 사용 오류 · 3 충돌."""

    def __init__(self, message: str, code: int = 2, details: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or []

    def __str__(self) -> str:
        return "\n".join([super().__str__()] + [f"  - {d}" for d in self.details])


class DuplicateSpec(SpecError):
    """같은 번호의 명세 파일이 여럿이다. 종료 코드는 SpecError 와 같고, 호출자가 못 찾은 경우와 구분할 때 쓴다."""


def today() -> str:
    return datetime.date.today().isoformat()


def specs_dir(prof: dict) -> Path:
    return Path(prof["paths"]["specs_dir"])


def index_path(prof: dict) -> Path:
    return specs_dir(prof) / INDEX_NAME


def find_spec(prof: dict, ref: str) -> Path:
    """`SPEC-NNNN` 이면 specs_dir 에서 찾고, 아니면 경로로 본다."""
    if re.fullmatch(r"SPEC-[0-9]{4}", ref):
        root = specs_dir(prof)
        hits = sorted(p for p in root.rglob(f"{ref}*.md") if re.match(rf"^{ref}(-.*)?\.md$", p.name)) if root.exists() else []
        if not hits:
            raise SpecError(f"{ref} 를 {root} 에서 찾지 못했다")
        if len(hits) > 1:
            raise DuplicateSpec(f"{ref} 파일이 여럿이다: {', '.join(map(str, hits))}")
        return hits[0]
    path = Path(ref).expanduser()
    if not path.is_file():
        raise SpecError(f"명세 파일이 없다: {ref}")
    return path


# ---------- 번호 ----------

def next_id(prof: dict) -> dict:
    text = docedit.load_index(index_path(prof), INDEX_TEMPLATE)
    return docedit.allocate_number(text, specs_dir(prof), PREFIX, NEXT_KEY, INDEX_HEADER)


# ---------- intake ----------

def _slug_for(draft: Path, slug: str | None) -> str:
    for candidate in (slug, draft.parent.name, draft.stem):
        if candidate:
            s = docedit.slugify(re.sub(r"^SPEC-[0-9]{4}-?", "", candidate))
            if s:
                return s
    return "spec"


def _moved_path(folder: Path, draft: Path) -> Path:
    path = folder / "MOVED.md"
    return path if not path.exists() else folder / f"MOVED-{draft.stem}.md"


def intake(prof: dict, draft: str | Path, *, domain: str | None = None, slug: str | None = None,
           reason: str | None = None, date: str | None = None) -> dict:
    """승인된 초안에 번호를 붙여 `<specs_dir>/[<domain>/]SPEC-NNNN-<slug>.md` 로 옮긴다.

    순서: 검증 → 색인 잠금 → 번호 → 새 파일(O_EXCL) → 색인 → MOVED → 초안 지우기.
    중간에 끊겨도 다음 번호는 파일 쪽을 따르므로 번호가 겹치지 않는다.
    """
    draft = Path(draft).expanduser().resolve()
    if not draft.is_file():
        raise SpecError(f"초안 파일이 없다: {draft}")
    text = draft.read_text(encoding="utf-8")
    errors = spec_contract.validate(text)
    if errors:
        raise SpecError("spec/v1 검증 실패", 1, errors)
    data, _ = docedit.read_fm(text)
    if data.get("status") != "approved":
        raise SpecError(f"status 가 approved 가 아니다({data.get('status')}). 승인본만 옮긴다", 1)
    dom = domain or data.get("domain")
    if dom is not None and not DOMAIN_RE.match(str(dom)):
        raise SpecError(f"domain {dom!r} 는 소문자 이름이 아니다")
    root = specs_dir(prof)
    date = date or today()
    with fsutil.file_lock(index_path(prof)):
        index_text = docedit.load_index(index_path(prof), INDEX_TEMPLATE)
        alloc = docedit.allocate_number(index_text, root, PREFIX, NEXT_KEY, INDEX_HEADER)
        sid = alloc["id"]
        folder = root / dom if dom else root
        target = folder / f"{sid}-{_slug_for(draft, slug)}.md"
        new_text = docedit.set_key(text, "id", sid)
        if dom and dom != data.get("domain"):
            new_text = docedit.set_key(new_text, "domain", dom)
        if not data.get("work_dir"):
            new_text = docedit.set_key(new_text, "work_dir", str(draft.parent))
        try:
            fsutil.create_exclusive(target, new_text)
        except FileExistsError as exc:
            raise SpecError(f"이미 있는 파일이다: {target}", 3) from exc
        index_text = docedit.upsert_index_row(index_text, INDEX_HEADER, {
            "id": sid,
            "title": str(data.get("title", "")),
            "status": "approved",
            "domain": dom or "-",
            "approved": str(data.get("approved", "")),
            "file": target.relative_to(root).as_posix(),
        })
        index_text = docedit.set_key(index_text, NEXT_KEY, f"{alloc['number'] + 1:04d}")
        fsutil.atomic_write(index_path(prof), index_text)
    moved = _moved_path(draft.parent, draft)
    fsutil.atomic_write(moved, f"MOVED: {target}\nDATE: {date}\nREASON: {reason or '승인본을 specs_dir 로 옮겼다'}\n")
    draft.unlink()
    return {"spec": sid, "path": str(target), "moved": str(moved), "index": str(index_path(prof)),
            "next_spec": f"{alloc['number'] + 1:04d}", "index_fixed": "yes" if alloc["mismatch"] else "no"}


# ---------- 단계 표 · 연결 필드 ----------

def steps(text: str) -> list[dict]:
    """단계 표의 행: {id, outcome, ac(목록), depends(목록), item}."""
    _data, body = docedit.read_fm(text)
    secs, _ = keyed_sections(body, "spec", level=2)
    if "steps" not in secs:
        return []
    found = keyed_table(secs["steps"].text, spec_contract.STEP_COLUMNS)
    if found is None:
        return []
    out = []
    for row in found[1]:
        dep = row.get("depends", "").strip()
        item = row.get("item", "").strip()
        out.append({
            "id": row.get("step", "").strip(),
            "outcome": row.get("outcome", "").strip(),
            "ac": AC_ID.findall(row.get("ac", "")),
            "depends": [] if dep in ITEM_CELL_EMPTY else spec_contract.STEP_IN_CELL_RE.findall(dep),
            "item": "" if item in ITEM_CELL_EMPTY else item,
        })
    return out


def _set_step_item(text: str, step: str, item: str) -> tuple[str, str]:
    """단계 표 그 행의 item 칸을 바꾼다. (새 글, 옛 값)."""
    lines = text.splitlines(keepends=True)
    span = docedit.section_span(lines, "spec", "steps")
    if span is None:
        raise SpecError("단계 절이 없다", 1)
    table = docedit.table_span(lines, span[0], span[1], spec_contract.STEP_COLUMNS)
    if table is None:
        raise SpecError("단계 표가 없다", 1)
    start, end, keys = table
    sc, ic = keys.index("step"), keys.index("item")
    for k in range(start + 2, end):
        cells = docedit.row_cells(lines[k], len(keys))
        if cells[sc].strip() == step:
            old = cells[ic].strip()
            old = "" if old in ITEM_CELL_EMPTY else old
            if old == item:
                return text, old
            cells[ic] = item
            lines[k] = docedit.render_row(cells)
            return "".join(lines), old
    raise SpecError(f"단계 {step} 가 단계 표에 없다")


def link_text(text: str, *, step: str | None = None, item: str | None = None, parent: str | None = None,
              followup: str | None = None) -> tuple[str, list[str]]:
    """연결 필드와 단계 표 item 칸을 고친 글과 바꾼 곳 목록. 파일은 쓰지 않는다."""
    if (step is None) != (item is None):
        raise SpecError("--step 과 --item 은 함께 준다")
    for value in (item, parent, followup):
        if value is not None and not spec_contract.is_item_id(value):
            raise SpecError(f"{value!r} 는 작업 항목 ID 가 아니다(경로 · URL 금지)")
    data, _ = docedit.read_fm(text)
    if data.get("status") != "approved":
        raise SpecError(f"status 가 {data.get('status')} 다. 작업 항목은 승인된 명세에만 연결한다", 1)
    changed: list[str] = []
    if step is not None:
        rows = {r["id"]: r for r in steps(text)}
        if step not in rows:
            raise SpecError(f"단계 {step} 가 단계 표에 없다")
        for r in rows.values():
            if r["id"] != step and r["item"] == item:
                raise SpecError(f"{item} 는 이미 {r['id']} 에 걸려 있다(한 항목은 한 단계)", 3)
        if rows[step]["item"] and rows[step]["item"] != item:
            raise SpecError(f"{step} 에 이미 {rows[step]['item']} 가 있다", 3)
        text, old = _set_step_item(text, step, item)
        if old != item:
            changed.append(f"steps.{step}.item")
        text, added = docedit.add_to_list(text, "items", item)
        if added:
            changed.append("items")
    if parent is not None:
        current = data.get("parent")
        if current not in (None, "") and str(current) != parent:
            raise SpecError(f"parent 가 이미 {current} 다", 3)
        if current != parent:
            text = docedit.set_key(text, "parent", parent)
            changed.append("parent")
    if followup is not None:
        text, added = docedit.add_to_list(text, "followups", followup)
        if added:
            changed.append("followups")
    return text, changed


def link(path: str | Path, **kwargs) -> dict:
    """명세 파일의 연결 필드를 고친다. 파일 잠금 안에서 읽고 → 고치고 → 검증하고 → 쓴다."""
    path = Path(path)
    with fsutil.file_lock(path):
        text = path.read_text(encoding="utf-8")
        new_text, changed = link_text(text, **kwargs)
        if changed:
            errors = spec_contract.validate(new_text)
            if errors:
                raise SpecError("고친 명세가 spec/v1 검증을 통과하지 못한다", 1, errors)
            fsutil.atomic_write(path, new_text)
    return {"spec": str(docedit.read_fm(new_text)[0].get("id", "")), "path": str(path),
            "changed": changed, "linked": "yes" if changed else "already"}


def section_texts(text: str) -> dict[str, str]:
    """절 키 → 절 글(주석 뺌). 분해가 작업 항목 본문을 만들 때 쓴다."""
    _data, body = docedit.read_fm(text)
    secs, _ = keyed_sections(body, "spec", level=2)
    return {k: spec_contract.strip_comments(s.text).strip() for k, s in secs.items()}


def decision_rows(text: str, section: str) -> tuple[list[str], list[dict]]:
    """결정 필요 · 정해진 결정 표의 (열 키, 행). 표가 없으면 ([], [])."""
    body = section_texts(text).get(section, "")
    found = keyed_table(body, ["id"])
    if found is None:
        return [], []
    return found


def title_of(text: str) -> str:
    return str(docedit.read_fm(text)[0].get("title", ""))

