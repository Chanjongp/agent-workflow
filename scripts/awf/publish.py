"""원격 글을 쓰기 전에 문서 연결, 작성 규칙, 새로 내보낼 글을 확인한다."""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from . import docedit, specstore
from .contracts import spec, work_item
from .contracts._common import pii_errors
from .tracker_base import TrackerError


def rules(prof: dict) -> dict:
    """자유 형식 지침은 역할이 읽는다. 자동 적용할 두 줄은 먼저 정한 값이 우선한다."""
    settings = {}
    for i, path in enumerate(prof["paths"].get("authoring_rules", [])):
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError) as exc:
            raise TrackerError(2, "authoring-rules", "작성 규칙 파일을 읽지 못했다", INDEX=i) from exc
        for line in lines:
            name, sep, value = line.partition(":")
            if sep and name in ("aw-title-prefix", "aw-labels") and value.strip():
                settings.setdefault(name, value.strip())
    return settings


def apply_rules(settings: dict, title: str, labels) -> tuple[str, list[str]]:
    prefix = settings.get("aw-title-prefix")
    if prefix and not title.startswith(prefix):
        title = f"{prefix} {title}"
    extra = [v.strip() for v in settings.get("aw-labels", "").split(",") if v.strip()]
    return title, list(dict.fromkeys([*(labels or []), *extra]))


def _unique(candidates: set[tuple[str, str]]) -> dict:
    refs = {ref for ref, _ in candidates}
    steps = {step for _, step in candidates if step}
    if len(refs) > 1 or len(steps) > 1:
        raise TrackerError(3, "spec-conflict", "명세 연결 후보가 여럿이다")
    if not refs:
        return {}
    return {"spec_ref": refs.pop(), **({"step": steps.pop()} if steps else {})}


# 대체 · 철회된 명세는 연결 후보가 아니다. 새 명세가 같은 상위 항목을 이어 써도 충돌로 보지 않는다.
INACTIVE_SPEC = {"superseded", "withdrawn"}


def local_link(prof: dict, item: str) -> dict:
    """키가 이슈 번호와 다른 상태와 아직 러너가 없는 분해 결과도 찾는다."""
    candidates = set()
    for path in (Path(prof["paths"]["state_dir"]) / "items").glob("*.json"):
        try:
            st = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(st, dict) and str(st.get("item_id")) == item and st.get("spec_ref"):
            candidates.add((str(st["spec_ref"]), str(st.get("step") or "")))
    if candidates:
        return _unique(candidates)
    for path in specstore.specs_dir(prof).rglob("SPEC-*.md"):
        try:
            text = path.read_text(encoding="utf-8")
            data, _ = docedit.read_fm(text)
        except (OSError, ValueError):
            continue
        ref = str(data.get("id", ""))
        if not spec.ID_RE.fullmatch(ref) or data.get("status") in INACTIVE_SPEC:
            continue
        links = [data.get("parent"), *(spec.as_list(data.get("items")) or [])]
        if any(str(link).lstrip("#") == item for link in links):
            candidates.add((ref, ""))
        for row in specstore.steps(text):
            if row["item"].lstrip("#") == item:
                candidates.add((ref, row["id"]))
    return _unique(candidates)


def terms(prof: dict, ref: str) -> dict:
    if not ref:
        return {}
    if not spec.ID_RE.fullmatch(ref):
        raise TrackerError(2, "invalid-item", "명세 ID 형식을 확인한다")
    try:
        path = specstore.find_spec(prof, ref)
    except specstore.DuplicateSpec as exc:
        raise TrackerError(3, "spec-conflict", "같은 번호의 명세가 여럿이다") from exc
    except specstore.SpecError:
        return {}
    try:
        data, _ = docedit.read_fm(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TrackerError(2, "invalid-spec", "명세를 읽지 못했다") from exc
    if data.get("id") != ref or spec.local_term_errors(data):
        raise TrackerError(2, "invalid-spec", "명세 번호와 로컬 표기를 확인한다")
    return data


def aliases(data: dict) -> dict:
    return dict(entry.split("=", 1) for entry in data.get("local_aliases") or [])


def alias_pattern(name: str) -> str:
    # 경로 약칭 끝의 / 다음에는 파일 이름이 바로 올 수 있다.
    return r"(?<![a-zA-Z0-9_])" + re.escape(name) + (r"(?![a-zA-Z0-9_])" if name[-1].isalnum() else "")


def expand(data: dict, value: str) -> str:
    for name, meaning in sorted(aliases(data).items(), key=lambda pair: -len(pair[0])):
        value = re.sub(alias_pattern(name), lambda _: meaning + (" " if name.endswith("/") else ""), value)
    return value


# 홈 · 사용자 폴더는 예외 없이 막는다.
LOCAL_PATH = re.compile(r"(?<![\w/])(?:~/|/(?:Users|home|root)/|[A-Za-z]:[\\/])")
# 시스템 경로는 기본으로 막되 public_allow 가 경로 전체와 맞으면 푼다. 끝의 마침표 · 쌍점은 문장 부호로 본다.
SYSTEM_PATH = re.compile(r"(?<![\w/])/(?:private|tmp|var|opt|Volumes|etc|mnt|srv|usr|workspace)/"
                         r"[^\s'\"`<>()\[\]{}|,;]*(?<![.:])")


class Policy:
    def __init__(self, prof: dict, data: dict, work_dir: str = ""):
        tr, paths = prof["tracker"], prof["paths"]
        self.roots = [str(Path.home()), work_dir, *paths.get("authoring_rules", [])]
        self.roots.extend(paths.get(k) for k in ("knowledge_dir", "work_dir", "state_dir",
                                                "worktree_root", "specs_dir", "adr_dir", "cir_dir"))
        self.patterns = [("system-path", SYSTEM_PATH)]
        self.patterns += [("local-alias", re.compile(alias_pattern(k))) for k in aliases(data)]
        self.patterns += [("local-id", re.compile(v)) for v in data.get("local_id_patterns") or []]
        self.patterns += [("forbidden", re.compile(v)) for v in tr.get("public_forbidden", [])]
        self.allow = [re.compile(v) for v in tr.get("public_allow", [])]

    def rule(self, line: str) -> str:
        if pii_errors(line):
            return "personal-data"
        if work_item.knowledge_path_errors(line) or re.search(r"(?<![A-Za-z0-9_])SPEC-[0-9]{4}(?![0-9])", line):
            return "knowledge"
        if LOCAL_PATH.search(line) or any(root and root in line for root in self.roots):
            return "local-path"
        for name, pattern in self.patterns:
            for match in pattern.finditer(line):
                if not any(p.fullmatch(match.group()) for p in self.allow):
                    return name
        return ""

    def check(self, field: str, value: str, original: str = "") -> None:
        before, after = original.splitlines(), value.splitlines()
        for op, i, j, start, end in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            for n in range(start, end):
                line = after[n]
                if j - i == end - start:
                    prior = before[i + n - start]
                    if prior.rstrip() == line.rstrip() or prior.replace("[ ]", "[x]", 1) == line:
                        continue
                rule = self.rule(line)
                if rule:
                    raise TrackerError(2, "public-leak", "공개할 문장을 고친다", FIELD=field, LINE=n + 1, RULE=rule)

    def check_post(self, *, body: str, original="", title="", labels=None, attachments=None) -> None:
        self.check("title", title)
        self.check("body", body, original)
        for label in labels or []:
            self.check("label", label)
        for attachment in attachments or []:
            name, _, alt = attachment.partition("#")
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise TrackerError(2, "public-leak", "첨부 경로를 확인한다",
                                   FIELD="attachment", LINE=1, RULE="local-path")
            self.check("attachment", name)
            self.check("alt", alt)
