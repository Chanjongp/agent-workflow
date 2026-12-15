"""명세 분해(L2): 승인된 명세의 단계 표 → 단계마다 작업 항목(work-item/v1).

- `build_items` 는 순수 함수다. 파일 · 트래커를 건드리지 않고 (meta, body) 목록을 낸다.
- `save_items` 는 만들기 함수(트래커)와 연결 함수(명세)를 받아 항목마다 만들고 바로 명세에 잇는다.
  중간에 끊겨도 명세 단계 표에 남은 번호로 다시 부르면 이어 간다.

옮기는 규칙(work-item/v1 규칙 3): 그 단계 몫만 옮긴다. 목표 → 문제와 기대 결과, 경계 → 범위의 제외,
수용 기준 → AC. 명세가 정한 결정은 사실로(근거 절) 쓰고, 결정이 빈 결정 필요 행은 상위 항목 표로 옮긴다.
상위 항목이 없으면(계층이 한 층) 단계 항목마다 옮긴다. 본문에는 명세 ID · 경로를 쓰지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from . import frontmatter, fsutil, publish, specstore, style
from .contracts import spec as spec_contract
from .contracts import work_item
from .contracts._common import keyed_table
from .tracker_base import TrackerError, open_tracker

DONE = {"done", "closed"}
COLUMNS = style.load(style.DEFAULT_PACK)["columns"]
NONE_WORDS = {"없음", "none"}


class DecomposeError(ValueError):
    def __init__(self, message: str, code: int = 2, details: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or []

    def __str__(self) -> str:
        return "\n".join([super().__str__()] + [f"  - {d}" for d in self.details])


def check_spec(text: str) -> list[str]:
    """분해 전 확인(spec/v1 규칙 12): 검증 통과 · status approved · 승인일 · 단계 절 · 결정 필요 절."""
    errors = spec_contract.validate(text)
    data, _ = frontmatter.split(spec_contract.strip_lead_comments(text))
    if data.get("status") != "approved":
        errors.append(f"status 가 approved 가 아니다({data.get('status')})")
    return errors


def ordered_steps(steps: list[dict]) -> list[dict]:
    """선행이 먼저 오게 정렬한다. 같은 깊이에서는 표 순서를 지킨다."""
    done: list[str] = []
    rest = list(steps)
    while rest:
        for s in rest:
            if all(d in done or d not in {x["id"] for x in steps} for d in s["depends"]):
                done.append(s["id"])
                rest.remove(s)
                break
        else:  # 순환은 검증기가 막는다. 여기 오면 남은 순서대로 둔다.
            done += [s["id"] for s in rest]
            break
    by_id = {s["id"]: s for s in steps}
    return [by_id[i] for i in done]


def _cell(text: str) -> str:
    return re.sub(r"\s+", " ", str(text).replace("|", "/")).strip()


def _table(columns: list[str], rows: list[list[str]]) -> str:
    head = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    return "\n".join([head, sep] + ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows])


def _ac_lines(acceptance: str) -> dict[str, str]:
    """수용 기준 절 → {AC ID: 결과}."""
    out: dict[str, str] = {}
    for line in acceptance.splitlines():
        m = spec_contract.AC_LINE_RE.match(line.strip())
        if m and not line.startswith((" ", "\t")):
            out[m.group(1)] = m.group(2).strip()
    return out


def _boundaries(text: str) -> list[str]:
    """경계 절(표 또는 목록) → 범위 제외 줄."""
    if not text or text.strip().lower() in NONE_WORDS:
        return []
    found = keyed_table(text, [])
    lines: list[str] = []
    if found and found[1]:
        keys, rows = found
        for r in rows:
            vals = [r.get(k, "").strip() for k in keys]
            what = vals[0] if vals else ""
            owner = vals[1] if len(vals) > 1 else ""
            if what:
                lines.append(f"{what}(맡는 곳: {owner})" if owner else what)
        return lines
    for line in text.splitlines():
        m = re.match(r"^[-*]\s+(.*)$", line.strip())
        if m and not line.startswith((" ", "\t")):
            lines.append(m.group(1).strip())
    return lines or [re.sub(r"\s+", " ", text).strip()]


def _decision_block(spec_text: str) -> str:
    """결정 필요 표(결정이 빈 행) → 작업 항목 표(decision 열을 더한 꼴) 또는 `없음`."""
    keys, rows = specstore.decision_rows(spec_text, "decisions")
    if not rows:
        return "없음"
    cols = ["id", "question", "options", "recommend", "rationale", "outcomes"]
    has_owner = "owner" in keys and any(r.get("owner") for r in rows)
    cols += (["owner"] if has_owner else []) + ["decision"]
    return _table([COLUMNS[c] for c in cols], [[r.get(c, "") for c in cols[:-1]] + [""] for r in rows])


def _evidence(spec_text: str, data: dict) -> list[str]:
    lines = []
    _keys, rows = specstore.decision_rows(spec_text, "decided")
    for r in rows:
        date = r.get("date", "").strip()
        tail = f" ({date})" if date and date != "-" else ""
        lines.append(f"정해진 결정 {r.get('id', '').strip()}: {r.get('decision', '').strip()}{tail}")
    for key, label in (("adr", "관련 결정 기록"), ("cir", "관련 변경 의도 기록")):
        values = data.get(key) or []
        values = values if isinstance(values, list) else [values]
        if values:
            lines.append(f"{label}: {', '.join(map(str, values))}")
    return lines


def _body(*, problem: str, scope: list[str], solution: list[str], acs: list[tuple[str, str]],
          verification: str, decisions: str, evidence: list[str], extra_solution: str = "") -> str:
    parts = ["## 문제와 기대 결과", "", problem.strip(), "", "## 범위", ""]
    parts += [f"- {s}" for s in scope]
    parts += ["", "## 예상 해결책", ""] + [f"- {s}" for s in solution]
    if extra_solution:
        parts += ["", extra_solution]
    parts += ["", "## 수용 기준", ""] + [f"- [ ] {ac} {text}" for ac, text in acs]
    parts += ["", "## 검증 방법", ""] + [f"- {ac} → review: {verification}" for ac, _ in acs]
    parts += ["", "## 결정 필요", "", "<!-- aw:begin:decisions -->", decisions, "<!-- aw:end:decisions -->"]
    if evidence:
        parts += ["", "## 근거", ""] + [f"- {e}" for e in evidence]
    return "\n".join(parts).rstrip() + "\n"


def build_items(spec_text: str, hierarchy: list[str], *, only_steps: list[str] | None = None
                ) -> list[tuple[dict, str]]:
    """승인된 명세 → [(meta, body)]. 상위 항목(만들 때)이 먼저, 단계 항목은 선행 순서로 온다.

    meta 의 `_role`(`parent` · `step`) · `_step` · `_depends_steps` 는 저장 함수가 쓰고 트래커에는 넘기지 않는다.
    단계 표 item 칸이 이미 찬 단계는 만들지 않는다. only_steps 를 주면 그 단계만 만든다.
    """
    data, _ = frontmatter.split(spec_contract.strip_lead_comments(spec_text))
    secs = specstore.section_texts(spec_text)
    steps = ordered_steps(specstore.steps(spec_text))
    ac_text = _ac_lines(secs.get("acceptance", ""))
    sid = str(data.get("id", ""))
    leaf = hierarchy[-1]
    parent_kind = hierarchy[-2] if len(hierarchy) >= 2 else None
    problem = secs.get("problem", "")
    goals = secs.get("goals", "")
    excluded = _boundaries(secs.get("boundaries", ""))
    evidence = _evidence(spec_text, data)
    decisions = _decision_block(spec_text)
    make_parent = parent_kind is not None and not data.get("parent")
    targets = [s for s in steps if not s["item"] and (only_steps is None or s["id"] in only_steps)]
    items: list[tuple[dict, str]] = []

    if make_parent and targets:
        order = _table([COLUMNS["step"], COLUMNS["outcome"], COLUMNS["depends"]],
                       [[s["id"], s["outcome"], ", ".join(s["depends"]) or "-"] for s in steps])
        body = _body(
            problem=f"{problem}\n\n이 묶음이 끝나면 사용자가 얻는 결과:\n\n{goals}".strip(),
            scope=[f"포함: 단계 {s['id']} — {s['outcome']}" for s in steps] + [f"제외: {e}" for e in excluded],
            solution=["하위 작업: 아래 표의 단계마다 작업 항목 하나다. 선행이 있는 단계는 선행 작업 항목이 닫힌 뒤 착수한다.",
                      "고칠 위치: 하위 작업 항목의 분석 단계가 정한다."],
            extra_solution=order,
            acs=list(ac_text.items()),
            verification="하위 작업 항목의 검증 결과로 확인한다",
            decisions=decisions, evidence=evidence)
        items.append(({"_role": "parent", "kind": parent_kind, "title": str(data.get("title", "")),
                       "spec_ref": sid}, body))

    child_decisions = "없음" if (parent_kind is not None) else decisions
    for s in targets:
        others = [f"제외: 다른 단계 {o['id']} — {o['outcome']}" for o in steps if o["id"] != s["id"]]
        ev = ([f"선행 단계: {', '.join(s['depends'])}. 선행 작업 항목이 닫힌 뒤 착수한다"] if s["depends"] else []) + evidence
        body = _body(
            problem=f"{problem}\n\n이 작업이 끝나면 사용자는 다음 결과를 확인한다: {s['outcome']}".strip(),
            scope=[f"포함: {s['outcome']}"] + others + [f"제외: {e}" for e in excluded],
            solution=["고칠 위치: 분석 단계가 코드를 읽고 정한다.",
                      "새로 만들 것 · 재사용할 것: 분석 단계가 계획에 쓴다."],
            acs=[(ac, ac_text.get(ac, "")) for ac in s["ac"]],
            verification="분석 단계가 검증 시나리오(SC)로 바꾼다",
            decisions=child_decisions, evidence=ev)
        meta = {"_role": "step", "_step": s["id"], "_depends_steps": list(s["depends"]),
                "kind": leaf, "title": s["outcome"], "spec_ref": sid, "step": s["id"]}
        if data.get("parent"):
            meta["parent"] = str(data["parent"])
        items.append((meta, body))
    return items


def public_meta(meta: dict) -> dict:
    return {k: v for k, v in meta.items() if not k.startswith("_")}


def validate_items(items: list[tuple[dict, str]]) -> list[str]:
    """만들 항목마다 work-item/v1 검증(번호 · 상태는 자리 값)."""
    errors = []
    for meta, body in items:
        doc = frontmatter.dump({"id": "W-0000", "status": "open", **public_meta(meta)}, body)
        errors += [f"{meta.get('_step') or meta['_role']}: {e}" for e in work_item.validate(doc)]
    return errors


def save_items(items: list[tuple[dict, str]], *, create: Callable[[dict, str], str],
               link: Callable[..., object], step_items: dict[str, str]) -> dict:
    """항목을 만들고 바로 명세에 잇는다. create(meta, body) → 항목 ID. link(step=, item=) · link(parent=)."""
    parent_id = None
    created: list[tuple[str, str]] = []
    for meta, body in items:
        pub = public_meta(meta)
        if meta["_role"] == "parent":
            parent_id = create(pub, body)
            link(parent=parent_id)
            created.append(("parent", parent_id))
            continue
        if parent_id and not pub.get("parent"):
            pub["parent"] = parent_id
        deps = [step_items[d] for d in meta.get("_depends_steps", []) if d in step_items]
        if deps:
            pub["depends_on"] = deps
        rid = create(pub, body)
        link(step=meta["_step"], item=rid)
        step_items[meta["_step"]] = rid
        created.append((meta["_step"], rid))
    return {"parent": parent_id, "created": created}


def _tracker_create(prof: dict, key: str, warnings: list[str]) -> Callable[[dict, str], str]:
    tracker = open_tracker(prof)

    def create(meta: dict, body: str) -> str:
        out = tracker.create_item(key=key, role="planner", body=body, **meta)
        if out.get("WARN"):
            warnings.append(f"{out['ITEM']} {out['WARN']}")
        return out["ITEM"]

    return create


def _item_status(prof: dict) -> Callable[[str], str | None]:
    tracker = open_tracker(prof)

    def status(rid: str) -> str | None:
        try:
            return str(tracker.get_item(rid).get("status"))
        except TrackerError as exc:
            if exc.error == "not-found" and tracker.kind == "local":
                return None
            raise

    return status


def decompose(prof: dict, spec_ref: str, *, dry_run: bool = False, ready_only: bool = False,
              create: Callable[[dict, str], str] | None = None,
              status_of: Callable[[str], str | None] | None = None) -> dict:
    path = specstore.find_spec(prof, spec_ref)
    text = path.read_text(encoding="utf-8")
    errors = check_spec(text)
    if errors:
        raise DecomposeError("분해할 수 없는 명세다. L1 에 돌려준다", 1, errors)
    data, _ = frontmatter.split(spec_contract.strip_lead_comments(text))
    sid = str(data.get("id"))
    steps = specstore.steps(text)
    base = {"spec": sid, "path": str(path), "parent": str(data.get("parent") or "")}
    if len(steps) < 2:
        return {**base, "decompose": "skip", "reason": "single-step",
                "next": "단계가 하나다. 분해하지 않고 감독에 명세를 넘긴다"}
    step_items = {s["id"]: s["item"] for s in steps if s["item"]}
    only = None
    waiting: list[str] = []
    if ready_only:
        status_of = status_of or _item_status(prof)
        only = []
        for s in steps:
            if s["item"]:
                continue
            open_deps = [d for d in s["depends"] if not (step_items.get(d) and status_of(step_items[d]) in DONE)]
            (waiting if open_deps else only).append(s["id"])
    items = build_items(text, list(prof["tracker"]["hierarchy"]), only_steps=only)
    if items and prof["tracker"]["kind"] != "local":
        settings = publish.rules(prof)
        policy = publish.Policy(prof, data)
        for index, (meta, body) in enumerate(items):
            title, labels = publish.apply_rules(settings, publish.expand(data, meta["title"]), meta.get("labels"))
            body = publish.expand(data, body)
            policy.check_post(title=title, body=body, labels=labels)
            meta["title"] = title
            if labels:
                meta["labels"] = labels
            items[index] = meta, body
    item_errors = validate_items(items)
    if item_errors:
        raise DecomposeError("만들 작업 항목이 work-item/v1 검증을 통과하지 못한다", 1, item_errors)
    result = {**base, "existing": [f"{k}:{v}" for k, v in step_items.items()], "waiting": waiting, "items": items}
    if not items:
        reason = "waiting" if waiting else "all-linked"
        return {**result, "decompose": "skip", "reason": reason,
                "next": "선행 작업 항목이 닫힌 뒤 다시 부른다" if waiting else "모든 단계에 작업 항목이 있다"}
    if dry_run:
        return {**result, "decompose": "dry-run"}
    lock = Path(prof["paths"]["state_dir"]) / "locks" / f"decompose-{sid}"
    with fsutil.file_lock(lock):
        # 선행 상태와 게시할 내용을 확인한 명세만 쓴다. 다른 실행이 먼저 연결하면 다시 계산해야 한다.
        if path.read_text(encoding="utf-8") != text:
            raise DecomposeError("분해를 기다리는 동안 명세가 바뀌었다. 다시 분해한다", 3)
        warnings: list[str] = []
        saved = save_items(items, create=create or _tracker_create(prof, sid, warnings),
                           link=lambda **kw: specstore.link(path, **kw), step_items=dict(step_items))
    return {**result, "items": items, "warnings": warnings, "decompose": "done", "parent": saved["parent"] or base["parent"],
            "created": [f"{k}:{v}" for k, v in saved["created"] if k != "parent"],
            "next": "만든 작업 항목마다 감독에 넘긴다(선행이 닫힌 것부터)"}
