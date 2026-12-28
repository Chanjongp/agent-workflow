"""L3 실행 러너의 결정적 도구: role-input · report apply · checks gate · triage · card.

판단 규칙의 원본:
- role-input/v1 README(역할별 키), stage-report/v1 README(STATUS → 러너 행동 표),
- docs/overview.md 4절(흐름) · 9절(리뷰 지적 자동 판정 표), decision/v1 README(러너 표준 Q 줄),
- gate/v1 README(카드), state/v1 README(되돌림 표), handoff/v1 README(연쇄 인계 가드).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import handoff as handoff_mod
from . import ledger as ledger_mod
from . import state as state_mod
from .contracts import dispatch as dispatch_c
from .contracts import decision as decision_c
from .contracts import gate as gate_c
from .contracts import role_input as role_input_c
from .contracts import stage_report as report_c
from .contracts._common import kv_lines

StateError = state_mod.StateError

SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
CHECK_PARTS = re.compile(r"^(.+?) — (pass|fail|n/a)(?: — (.+))?$")
KIND_BY_HEAD = {"D": "decision", "Q": "input", "R": "review", "DESIGN": "design"}
CHECKS_GATE_FILE = "checks-gate.txt"


# ---------------------------------------------------------------- glob

def glob_regex(pattern: str) -> re.Pattern:
    """`**/` 는 0개 이상의 폴더, `**` 는 아무 글자, `*` · `?` 는 `/` 를 넘지 않는다."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        elif pattern[i] == "[" and pattern.find("]", i + 1) > i + 1:
            j = pattern.find("]", i + 1)
            body = pattern[i + 1:j]
            body = "^" + body[1:] if body.startswith("!") else body
            out.append("[" + body.replace("\\", "\\\\") + "]")
            i = j + 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def match_glob(pattern: str, path: str) -> bool:
    path = path.strip()
    path = path[2:] if path.startswith("./") else path
    return bool(glob_regex(pattern.strip()).match(path))


# ---------------------------------------------------------------- 보고 읽기

@dataclass
class Report:
    status: str = ""
    stage: str = ""
    artifacts: dict = field(default_factory=dict)
    checks: list = field(default_factory=list)  # (이름, 결과, 이유)
    writes: list = field(default_factory=list)
    not_done: str = ""
    decisions: list = field(default_factory=list)  # decision/v1 질문 줄 원문
    next_input: str = ""
    handoff: str | None = None
    context_pct: str | None = None


def _item(line: str) -> str:
    s = line.strip()
    return s[2:].strip() if s.startswith("- ") else s


def parse_report(text: str) -> Report:
    """stage-report/v1 블록(또는 인계 두 줄)을 읽는다. 꼴 검사는 하지 않는다."""
    block = report_c.extract_block(text)
    lines = [line for line in block.splitlines() if line.strip()]
    rep = Report()
    if lines and report_c.HANDOFF_RE.match(lines[0]):
        rep.handoff = report_c.HANDOFF_RE.match(lines[0]).group(1)
        m = report_c.PCT_RE.match(lines[1]) if len(lines) > 1 else None
        rep.context_pct = m.group(1) if m else None
        return rep
    items, _ = kv_lines(block)
    values: dict[str, list[str]] = {}
    for key, first, cont in items:
        if key == "DECISIONS":
            rep.decisions = report_c.decision_rows(first, cont)
            continue
        vals = ([first] if first else []) + [_item(c) for c in cont]
        values[key] = [v for v in vals if v and v != "none"]
    rep.status = " ".join(values.get("STATUS", []))
    rep.stage = " ".join(values.get("STAGE", []))
    for line in values.get("ARTIFACTS", []):
        for part in line.split(" · "):
            if "=" in part:
                k, v = part.split("=", 1)
                rep.artifacts[k.strip()] = v.strip()
    for line in values.get("CHECKS", []):
        m = CHECK_PARTS.match(line)
        if m:
            rep.checks.append((m.group(1).strip(), m.group(2), (m.group(3) or "").strip()))
    rep.writes = values.get("WRITES", [])
    rep.not_done = " ".join(values.get("NOT_DONE", []))
    rep.next_input = " ".join(values.get("NEXT_INPUT", []))
    return rep


def question_id(line: str) -> str:
    m = decision_c.QUESTION_HEAD_RE.match(line.strip())
    return m.group(1) if m else line.split("|", 1)[0].strip()


def kind_of(qid: str) -> str:
    return KIND_BY_HEAD.get("DESIGN" if qid == "DESIGN" else qid.split("-", 1)[0], "input")


def _q(text: str) -> str:
    """결정 줄 칸 안에 넣을 글: 줄바꿈 → 공백, `|` → `\\|`, 비면 unverified."""
    return " ".join(str(text).split()).replace("|", "\\|") or "unverified"


def stage_after(prof: dict, stage: str) -> str | None:
    stages = prof["stages"]["list"]
    if stage in stages and stages.index(stage) + 1 < len(stages):
        return stages[stages.index(stage) + 1]
    return None


def _unique(values):
    return list(dict.fromkeys(values))


# ---------------------------------------------------------------- role-input

ORDER = ["ROLE", "ITEM", "STATE", "WORK_DIR", "REPORT", "INPUT", "TITLE", "MODE", "PRE_REBASE_SHA", "ANALYSIS",
         "WORKSPACE", "BRANCH", "CHECKS_GATE", "CHANGE", "EXPECTED_HEAD", "RUN", "APPROVED_PLAN",
         "ITEM_RULES", "DESIGN_DOC", "DESIGN_JUDGMENT", "COPY_RULES", "REVIEW_ROUND", "REVIEW_MODELS", "PLAN_RECORD",
         "RERUN_SCOPE", "PREVIOUS_RUN", "PLAN_REVISION", "ROLLBACK_INPUT", "DECISIONS_ANSWERED",
         "DECISION_ADD", "RESUME_FROM", "CONTEXT_HANDOFF"]
DEFAULT_REVIEW_MODELS = "first deep / delta standard"


def value_from_file(path: str | Path) -> tuple[str, list[str]]:
    """파일 첫 줄 = 값, 나머지 줄 = 이어지는 줄(`- ` 를 붙인다)."""
    lines = [line.rstrip() for line in Path(path).expanduser().read_text(encoding="utf-8").splitlines()
             if line.strip()]
    if not lines:
        return "", []
    return lines[0].strip(), [ln if ln.startswith(("- ", "  ")) else "- " + ln.strip() for ln in lines[1:]]


def build_role_input(prof: dict, key: str, role: str, extras: list[tuple[str, str]],
                     followup: str | None = None) -> tuple[str, list[str]]:
    """상태 · profile 로 채운 role-input/v1 블록과 검증 오류.

    extras(KEY=VALUE): 값이 `@<파일>` 이면 파일에서 읽고(첫 줄 값, 나머지 이어지는 줄), 빈 값이면 자동으로 채운 키를 뺀다.
    followup(comment · security · regenerate · rebase): 되돌림으로 세지 않는 재실행. implement 는 인계 파일 회차,
    ship 은 REVIEW_ROUND 에 <k><접미사><j> 를 쓴다(handoff/v1 후속 회차).
    """
    if role not in role_input_c.ROLES:
        raise StateError(f"역할 {role!r} 는 {' · '.join(role_input_c.ROLES)} 밖이다")
    if followup and role not in ("implement", "ship"):
        raise StateError(f"--followup 은 implement · ship 에만 쓴다: {role}")
    data = state_mod.read(prof, key)
    work_dir = state_mod.work_dir_of(prof, data)
    rb = data.get("rollbacks") or {}
    allowed = set(role_input_c.COMMON_REQUIRED + role_input_c.COMMON_OPTIONAL
                  + role_input_c.ROLE_REQUIRED[role] + role_input_c.ROLE_OPTIONAL[role])
    fields: dict[str, tuple[str, list[str]]] = {}

    def put(k, v, cont=None):
        if k in allowed and (v not in (None, "") or cont):
            fields[k] = (str(v if v is not None else ""), list(cont or []))

    direct = data.get("route") == "direct"
    put("ROLE", role)
    put("ITEM", key)
    put("STATE", state_mod.path_for(prof, key))
    put("WORK_DIR", work_dir)
    put("REPORT", "stage-report/v1")
    put("TITLE", data.get("item_title"))
    if direct:
        put("ANALYSIS", work_dir / "analysis.md")
    put("WORKSPACE", data.get("workspace"))
    put("BRANCH", data.get("branch"))
    if role == "analyze":
        put("INPUT", data.get("item_id") or data.get("request_file"))
        if prof["paths"].get("authoring_rules"):
            put("ITEM_RULES", json.dumps(prof["paths"]["authoring_rules"], ensure_ascii=False))
        if direct:
            put("MODE", "direct")
    elif role == "implement":
        if not direct and (work_dir / "plan.md").exists():
            put("APPROVED_PLAN", work_dir / "plan.md")
        style = prof.get("style") or {}
        if style.get("product_copy"):
            put("COPY_RULES", style.get("product_ux_doc") or style.get("pack"))
    elif role == "ship":
        if data.get("stage") == "align" and data.get("pre_rebase_sha"):
            put("MODE", "align")
            put("PRE_REBASE_SHA", data["pre_rebase_sha"])
        gate_file = work_dir / CHECKS_GATE_FILE
        if gate_file.exists():
            put("CHECKS_GATE", *value_from_file(gate_file))
        put("REVIEW_ROUND", handoff_mod.followup_round(data, "ship", followup) if followup
            else rb.get("review", 0) + 1)
        put("REVIEW_MODELS", DEFAULT_REVIEW_MODELS)
    elif role == "verify":
        put("CHANGE", data.get("change_ref"))
        put("EXPECTED_HEAD", data.get("verify_last_sha"))
        put("RUN", data.get("verify_run") or 1)
        put("PLAN_RECORD", data.get("plan_ref"))
    nxt = handoff_mod.next_path(prof, key, f"role:{role}",
                                followup=followup if followup and role == "implement" else None)
    limits = prof["limits"]
    put("CONTEXT_HANDOFF", f"pct={limits['handoff_context_pct']} tokens={limits['subagent_handoff_tokens']} "
                           f"file={nxt['path']}")
    for k, v in extras:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", k):
            raise StateError(f"키는 대문자 ASCII 다: {k!r}")
        if v == "":
            fields.pop(k, None)
        elif v.startswith("@"):
            fields[k] = value_from_file(v[1:])
        else:
            fields[k] = (v, [])
    lines = []
    for k in sorted(fields, key=lambda name: ORDER.index(name) if name in ORDER else len(ORDER)):
        first, cont = fields[k]
        lines.append(f"{k}: {first}".rstrip())
        lines += cont
    text = "\n".join(lines) + "\n"
    return text, role_input_c.validate(text)


# ---------------------------------------------------------------- report apply

def _missing_artifacts(data: dict, rep: Report) -> list[str]:
    """done 보고에서 러너가 다음 단계에 쓰는 ARTIFACTS 키가 빠졌는지(stage-report/v1 역할별로 실어야 할 것)."""
    a = rep.artifacts
    if rep.stage == "analyze":
        need = ["analysis"] if data.get("route") == "direct" else ["item", "plan"]
        if data.get("route") == "direct" and "item" in a:
            need = []
    else:
        need = {"implement": ["branch", "changed"], "ship": ["change", "head"],
                "verify": ["change", "head", "run"]}.get(rep.stage, [])
    return [k for k in need if not a.get(k)]


def _apply_artifacts(d: dict, rep: Report, align: bool = False) -> None:
    a = rep.artifacts
    if rep.stage == "implement" and not align and a.get("ui_change") in ("yes", "no"):
        # 한 전달물에서 화면이 한 번이라도 바뀌었으면 yes 를 유지한다(정렬 뒤 verify 판단에 쓴다)
        d["ui_change"] = bool(d.get("ui_change")) or a["ui_change"] == "yes"
    if rep.stage == "analyze":
        if a.get("item") and d["key"].startswith("new-") and state_mod.KEY_RE.match(a["item"]):
            d["item_id"] = a["item"]
        if a.get("title") and not d.get("item_title"):
            d["item_title"] = a["title"]
        name = Path(a.get("design_doc", "")).name
        match = re.match(r"^(SPEC-[0-9]{4})(?:-|\.md$)", name)
        ref = a.get("spec_ref") or (match[1] if match else "")
        if re.fullmatch(r"SPEC-[0-9]{4}", ref):
            d["spec_ref"] = ref
            if re.fullmatch(r"S[1-9][0-9]*", a.get("step", "")):
                d["step"] = a["step"]
        if a.get("plan_record"):
            d["plan_ref"] = a["plan_record"]
    for k in ("workspace", "branch"):
        if a.get(k) and not d.get(k):
            d[k] = a[k]
    if rep.stage == "ship":
        if a.get("change"):
            d["change_ref"] = a["change"]
        link = {"close": "closes", "closes": "closes", "ref": "refs", "refs": "refs"}.get(a.get("link", ""))
        if link:
            d["link_relation"] = link
    if rep.stage == "verify":
        if a.get("run", "").isdigit():
            d["verify_run"] = int(a["run"])
        if rep.status == "done" and SHA_RE.match(a.get("verified", "")):
            d["verified_sha"] = a["verified"]


def _summary(rep: Report, ids: list[str]) -> str:
    if rep.status == "needs_decision":
        return " · ".join(ids) + " 질문"
    if rep.status in ("blocked", "failed"):
        return rep.not_done or rep.next_input
    text = " · ".join(f"{k}={v}" for k, v in rep.artifacts.items() if k != "workspace")
    if rep.checks:
        counts = {r: sum(1 for c in rep.checks if c[1] == r) for r in ("pass", "fail", "n/a")}
        text += (" · " if text else "") + "checks " + " ".join(f"{r} {n}" for r, n in counts.items() if n)
    return text[:200] or "done"


def _write_rollback_input(work_dir: Path, rk: str, value: int, rep: Report) -> Path:
    lines = [f"{rk} — {' '.join((rep.not_done or rep.next_input or 'unverified').split())[:200]}"]
    if rep.next_input:
        lines.append(f"- {rep.next_input}")
    lines += [f"- {n} — {r}" + (f" — {why}" if why else "") for n, r, why in rep.checks if r == "fail"]
    path = work_dir / "rollbacks" / f"{rk}-{value}.txt"
    state_mod.atomic_write(path, "\n".join(lines) + "\n")
    return path


def _tolerate_r_heads(text: str) -> str:
    """검증용 사본: 머리가 없거나 모르는 분류인 R 줄에 [unclassified] 를 붙인다.

    그런 지적은 보고를 다시 받을 일이 아니라 triage 가 다룬다(다시 한 번 받고, 그래도 없으면 게이트).
    """
    out = []
    for line in text.splitlines():
        row = _item(line.removeprefix("DECISIONS:"))
        q = decision_c.parse_question_line(row) if decision_c.is_question_line(row) else None
        if q and q["id"].startswith("R-") and not q["unclassified"] and q["cls"] not in decision_c.CLASSES:
            head, _, rest = line.partition("|")
            line = head + "| [unclassified] " + rest.lstrip()
        out.append(line)
    return "\n".join(out)


def unclassified_line(q: dict) -> str:
    """질문 칸 앞에 [unclassified] 를 붙인 R 줄(decision/v1: 러너가 머리 없는 지적을 넘기는 꼴)."""
    if q["unclassified"]:
        return q["line"]
    options = " / ".join(f"{i}) {o}" for i, o in enumerate(q["options"], start=1))
    cells = [q["id"], "[unclassified] " + q["question"], options, str(q["recommend"] or ""),
             q["rationale"], q["outcomes"]]
    return " | ".join(c.replace("|", "\\|") for c in cells)


def apply_report(prof: dict, key: str, text: str, *, stage: str | None = None, summary: str | None = None,
                 run_key: str | None = None, mode: str | None = None, human_merged: bool = False) -> dict:
    """역할 보고를 검증하고, 상태 · ledger 를 고치고, 다음 행동을 돌려준다.

    돌려주는 사전: status · next · rollback_key · over · decisions · kind · value · limit · question ·
    dispatch · resume_from · missing · range_diff · ledger · errors · exit.
    next: 단계 이름(workspace · implement · checks · verify · analyze …) · approval · security(감독 게이트를 기다림)
    · gate(러너가 카드와 함께 질문을 올림) · triage(R 지적 자동 판정 먼저) · stop(감독에 BLOCKED · FAILED) · reask.
    mode=align(머지 전 정렬): stage 를 align 으로 두고, next 에 align(정렬 다음 걸음) · ship · review(delta 재리뷰)
    · verify · done(정렬 끝, DONE rebase) 이 더 나온다. human_merged 는 사람이 코드 충돌을 합친 정렬이다.
    """
    if mode not in (None, "", "align"):
        raise StateError(f"--mode {mode!r} 는 align 만 받는다")
    align = mode == "align"
    data = state_mod.read(prof, key)
    state_mod.check_owner(data, run_key)
    out = {"status": "", "next": "", "rollback_key": "", "over": "", "decisions": 0, "kind": "",
           "value": "", "limit": "", "question": "", "dispatch": "", "resume_from": "", "missing": "",
           "range_diff": "", "ledger": "", "errors": [], "exit": 0}
    rep = parse_report(text)
    if rep.handoff:
        return _apply_handoff(prof, key, data, rep, stage, out, run_key, align)

    errors = report_c.validate(_tolerate_r_heads(text), max_lines=int(prof["limits"]["report_max_lines"]))
    if not errors and stage and rep.stage != stage:
        errors.append(f"보고 STAGE {rep.stage} 가 --stage {stage} 와 다르다")
    if not errors and rep.status == "done":
        missing = _missing_artifacts(data, rep)
        if missing:
            out["missing"] = missing
            errors.append(f"done 보고의 ARTIFACTS 에 {', '.join(missing)} 가 없다")
    if not errors and align and rep.stage == "analyze":
        errors.append("정렬(--mode align)은 implement · ship · verify 보고만 받는다")
    if not errors and align and rep.artifacts.get("range_diff", "same") not in ("same", "changed"):
        errors.append("ARTIFACTS range_diff 는 same · changed 다")
    if errors:
        out.update(status=rep.status or "invalid", next="reask", errors=errors, exit=1)
        count_reask(prof, key, stage or rep.stage, run_key)
        return out

    st, sg = rep.status, rep.stage
    ids = [question_id(line) for line in rep.decisions]
    out.update(status=st, decisions=len(ids))
    nxt, kind, dispatch, question, rk = "", "", "", "", None
    new_stage, new_status = sg, "active"
    if st == "done":
        if sg == "analyze":
            if data.get("route") == "direct":
                nxt = "implement" if data.get("workspace") else "workspace"
            else:
                # 첫 analyze 완료는 DONE, 계획 수정(앞에 analyze done 줄이 있다) 뒤 완료만 DONE plan
                nxt, new_status = "approval", "waiting"
                dispatch = "DONE plan" if _analyze_done_before(data) else "DONE"
        elif sg == "implement":
            nxt = "checks"
        elif sg == "ship" and rep.next_input.startswith("verify n/a"):
            reason = rep.next_input.split("—", 1)[1] if "—" in rep.next_input else ""
            nxt, kind, new_status = "gate", "verify-skip", "waiting"
            question = (f"Q-1 | verify 생략 | 1) 생략 / 2) 실행 | 1 | {_q(reason)} | "
                        "1 → ledger 에 verify n/a, 머지는 사람이 한다 / 2 → verify 를 띄운다")
            new_stage = "verify"
        else:
            nxt = stage_after(prof, sg) or "security"
            if nxt == "security":
                dispatch, new_status = "DONE", "waiting"
        if nxt != "gate":
            new_stage = nxt
    elif st == "needs_decision":
        kind = ",".join(_unique(kind_of(i) for i in ids))
        if any(i.startswith("R-") for i in ids):
            nxt = "triage"
        else:
            nxt, new_status = "gate", "waiting"
        if sg in ("implement", "verify") and any(i.startswith("D-") for i in ids):
            rk = "decision"
    elif st == "blocked":
        if sg == "ship" and rep.next_input.startswith("code conflict:"):
            files = rep.next_input.split(":", 1)[1]
            nxt, kind, new_status = "gate", "align-conflict", "waiting"
            question = (f"Q-1 | 머지 전 정렬 코드 충돌 — {_q(files)} | 1) 사람이 직접 푼다 / 2) 머지 보류 | 1 | "
                        "두 변경의 의도를 함께 읽어야 한다 | 1 → BLOCKED align-conflict, 사람이 풀고 push 하면 "
                        "env-resolved / 2 → BLOCKED, 머지 보류")
        else:
            nxt, new_status = "stop", "blocked"
            dispatch = f"BLOCKED environment — {rep.not_done or rep.next_input}"
    elif st == "failed":
        if sg == "analyze":
            nxt, new_status = "stop", "failed"
            dispatch = f"FAILED {rep.not_done or rep.next_input}"
        else:
            rk = "verify" if sg == "verify" else "checks"
            nxt, new_stage = "implement", "implement"

    if align:
        if st == "done":
            nxt, kind, dispatch, question, out["range_diff"] = _align_done(prof, data, rep, human_merged)
            rk, new_stage, new_status = None, "align", "active"
        elif st == "failed" and sg == "implement":
            rk, nxt, new_stage = None, "implement", "align"  # 파생 재생성 실패: 같은 인스턴스에 다시 시킨다
        elif st in ("needs_decision", "blocked"):
            new_stage = "align"

    limit = int(prof["limits"]["rollback_max"])
    res: dict = {}

    def change(d):
        if rk:
            d["rollbacks"][rk] = d["rollbacks"].get(rk, 0) + 1
            res["value"] = d["rollbacks"][rk]
        res["over"] = bool(rk) and res["value"] > limit
        _apply_artifacts(d, rep, align)
        before = d.get("status")
        if res["over"]:
            d["stage"], d["status"] = sg, "failed"
        else:
            d["stage"], d["status"] = new_stage, new_status
        if d["status"] != before:
            state_mod.settle_status(prof, d, run_key)
        d.setdefault("ledger", str(ledger_mod.path_of(d)))

    new = state_mod.update(prof, key, change, run_key=run_key)
    if rk:
        out.update(rollback_key=rk, value=res["value"], limit=limit, over="yes" if res["over"] else "no")
    if res.get("over"):
        nxt, kind, dispatch = "gate", "rollback-limit", ""
        question = (f"Q-1 | {rk} 되돌림 {res['value']}회째 | 1) 한 번 더 / 2) 중단 | 2 | "
                    f"{_q(rep.not_done or rep.next_input or ' · '.join(ids))} | "
                    "1 → 같은 되돌림 1회 더 / 2 → FAILED 로 멈춤")
    elif rk in ("checks", "verify"):
        out["rollback_input_file"] = str(_write_rollback_input(state_mod.work_dir_of(prof, new), rk,
                                                               res["value"], rep))
    out.update(next=nxt, kind=kind, dispatch=dispatch, question=question)
    if sg == "ship" and st == "done":
        out["change_review"] = dispatch_c.review_value(rep.artifacts, rep.checks)
    if question:
        out["errors"] = decision_c.validate_question_line(question)

    if nxt == "gate":
        ledger_next = f"{kind} 게이트"
    elif nxt in ("approval", "security"):
        ledger_next = f"{nxt} 게이트"
    elif nxt == "triage":
        ledger_next = "리뷰 자동 판정"
    elif nxt == "stop":
        ledger_next = f"멈춤 — {dispatch.split(' ', 1)[0]}"
    elif nxt == "done":
        ledger_next = f"정렬 끝 — {dispatch} RANGE_DIFF={out['range_diff']}"
    elif nxt == "review":
        ledger_next = "delta 재리뷰"
    elif nxt == "align":
        ledger_next = "정렬 다음 걸음(파생 경로 → 커밋 · push)"
    elif rk:
        ledger_next = f"{nxt}(rollbacks.{rk} {res['value']})"
    else:
        ledger_next = nxt
    path = ledger_mod.append_row(prof, new, stage=sg, status=st, summary=summary or _summary(rep, ids),
                                 writes=rep.writes or "none", next_step=ledger_next)
    out["ledger"] = str(path)
    return out


def _analyze_done_before(data: dict) -> bool:
    """ledger 에 analyze done 줄이 이미 있으면 이번 완료는 계획 수정이다."""
    return any(r["stage"] == "analyze" and r["status"] == "done" for r in ledger_mod.rows(ledger_mod.path_of(data)))


DELTA_ROUND_RE = re.compile(r"\bround [1-9][0-9]*r[1-9][0-9]*\b")


def _delta_reviewed(rep: Report) -> bool:
    """보고 CHECKS 에 정렬 뒤 delta 리뷰 줄(`review — pass — round <k>r<j>: …`)이 있는가."""
    return any(name == "review" and result == "pass" and DELTA_ROUND_RE.search(why)
               for name, result, why in rep.checks)


def _align_done(prof: dict, data: dict, rep: Report, human_merged: bool) -> tuple[str, str, str, str, str]:
    """정렬 중 done 보고의 다음 걸음. (next, kind, dispatch, question, range_diff).

    - implement(파생 경로 다시 만들기) → ship 이 커밋 · push 한다.
    - ship 보고에 range_diff 가 없으면 rebase 만 끝났다 → align(파생 경로 → 커밋 · push 를 잇는다).
    - 사람이 충돌을 합쳤으면 값과 관계없이 changed 다. delta 리뷰 줄이 없으면 review.
    - same → done. changed → 화면 변경이 있고 verify.kind 가 none 이 아니면 verify, 아니면 done.
    - verify 가 끝났으면 done(changed).
    """
    if rep.stage == "implement":
        return "ship", "", "", "", ""
    if rep.stage == "verify":
        return "done", "", "DONE rebase", "", "changed"
    diff = rep.artifacts.get("range_diff", "")
    if human_merged:
        diff = "changed"
        if not _delta_reviewed(rep):
            return "review", "", "", "", diff
    elif not diff:
        return "align", "", "", "", ""
    if diff == "changed" and (prof.get("verify") or {}).get("kind", "cli") != "none" \
            and data.get("ui_change") is not False:
        return "verify", "", "", "", diff
    return "done", "", "DONE rebase", "", diff


REASK_KEYS = ("analyze", "implement", "ship", "verify", "triage")


def count_reask(prof: dict, key: str, stage: str | None, run_key: str | None = None) -> None:
    """다시 받기(reask) 횟수를 상태 reasks.<단계> 에 센다. 단계 · 되돌림 · ledger 는 고치지 않는다.

    어느 역할의 보고인지 모르면(단계 값이 역할 단계가 아니면) 세지 않는다.
    """
    if stage in REASK_KEYS:
        state_mod.incr(prof, key, f"reasks.{stage}", run_key=run_key)


def _apply_handoff(prof, key, data, rep, stage, out, run_key, align=False) -> dict:
    """역할이 인계로 끝났다: 파일 확인 → 연쇄 인계 가드 → 같은 단계를 RESUME_FROM 으로 다시 띄운다."""
    path = Path(rep.handoff).expanduser()
    parsed = handoff_mod.parse_role_file(path)
    sg = stage or (parsed[0] if parsed else data.get("stage"))
    out.update(status="handoff")
    if not path.exists():
        out.update(next="reask", errors=[f"인계 파일이 없다: {path}"], exit=1)
        count_reask(prof, key, sg, run_key)
        return out
    errors = handoff_mod.check(path)
    if errors:
        out.update(next="reask", errors=["인계 파일이 handoff/v1 에 맞지 않는다"] + errors, exit=1)
        count_reask(prof, key, sg, run_key)
        return out
    same = handoff_mod.files_with_prefix(path.parent, f"{parsed[0]}-{parsed[1]}-h") if parsed else [path]
    limit = int(prof["limits"]["handoff_max_per_stage_round"])
    over = len(same) >= limit

    def change(d):
        handoffs = d.setdefault("handoffs", [])
        if str(path) not in handoffs:
            handoffs.append(str(path))
        before = d.get("status")
        if align:
            d["stage"] = "align"
        elif sg in state_mod.state_contract.STAGES:
            d["stage"] = sg
        d["status"] = "waiting" if over else "active"
        if d["status"] != before:
            state_mod.settle_status(prof, d, run_key)

    state_mod.update(prof, key, change, run_key=run_key)
    out["chain"] = len(same)
    if over:
        rnd = parsed[1] if parsed else "?"
        question = (f"Q-1 | 컨텍스트 인계 상한 — {sg} {rnd} 인계 {len(same)}개 | 1) 계속 / 2) 작업 항목을 나눈다 / "
                    f"3) 중단 | 2 | {_q(' · '.join(str(p) for p in same))} | 1 → 같은 단계 역할을 새로 띄운다 / "
                    "2 → 감독이 나눌 범위를 묻는다 / 3 → FAILED 로 멈춤")
        out.update(next="gate", kind="handoff-limit", question=question,
                   errors=decision_c.validate_question_line(question))
    else:
        out.update(next=sg, resume_from=str(path))
    return out


# ---------------------------------------------------------------- checks gate

def _norm(text: str) -> str:
    return " ".join(str(text).split())


def same_check(label: str, check: dict) -> bool:
    """보고의 검사 줄 이름이 profile [[checks]] 하나를 가리키는지: name · run 과 같거나, 두 낱말 이상의 앞부분이 같다."""
    lab, run = _norm(label), _norm(check.get("run", ""))
    if lab and lab in (_norm(check.get("name", "")), run):
        return True
    return len(lab.split()) >= 2 and (run.startswith(lab + " ") or lab.startswith(run + " "))


def _is_environment(reason: str) -> bool:
    r = reason.strip().lower()
    return r.startswith(("환경", "environment", "env "))


def checks_gate(prof: dict, key: str, text: str, changed: list[str] | None = None) -> dict:
    """implement 보고의 CHECKS 를 profile [[checks]] 와 바뀐 파일로 대조한다.

    - 바뀐 파일에 when 글롭이 맞는 검사가 대상이다. 바뀐 파일을 모르면 모든 검사가 대상이다.
    - 대상 중 required 검사: 줄이 없거나 이유 없는 n/a 면 MISSING, `n/a — 환경…` 이면 BLOCKED.
    - 어느 줄이든 fail 이면 FAILED. 판정 순서: fail(MISSING · FAILED) > blocked > pass.
    """
    data = state_mod.read(prof, key)
    rep = parse_report(text)
    if changed is None and rep.artifacts.get("changed"):
        changed = [c.strip() for c in rep.artifacts["changed"].split(",") if c.strip()]
    cfg = prof.get("checks") or []
    applicable = [c for c in cfg if changed is None or any(match_glob(c["when"], f) for f in changed)]
    missing, blocked = [], []
    for c in applicable:
        if not c.get("required"):
            continue
        name = c.get("name") or c["run"]
        hits = [h for h in rep.checks if same_check(h[0], c)]
        results = {h[1] for h in hits}
        if not hits:
            missing.append(name)
        elif results & {"fail", "pass"}:
            continue
        elif any(_is_environment(h[2]) for h in hits):
            blocked.append(name)
        elif not any(h[2] for h in hits):
            missing.append(f"{name}(n/a 이유 없음)")
    failed = _unique(h[0] for h in rep.checks if h[1] == "fail")
    gate = "fail" if missing or failed else "blocked" if blocked else "pass"
    work_dir = state_mod.work_dir_of(prof, data)
    gate_file = work_dir / CHECKS_GATE_FILE
    out = {"gate": gate, "missing": missing, "failed": failed, "blocked": blocked,
           "applicable": [c.get("name") or c["run"] for c in applicable],
           "changed": "unknown" if changed is None else len(changed), "rollback_input": "", "gate_file": ""}
    if gate == "pass":
        lines = ["pass"] + [f"- {n} — {r}" + (f" — {why}" if why else "") for n, r, why in rep.checks]
        state_mod.atomic_write(gate_file, "\n".join(lines) + "\n")
        out["gate_file"] = str(gate_file)
    else:
        gate_file.unlink(missing_ok=True)
    if gate == "fail":
        parts = ([f"필수 검사 줄 없음: {', '.join(missing)}"] if missing else []) + \
                ([f"실패: {', '.join(failed)}"] if failed else [])
        out["rollback_input"] = "checks — " + " · ".join(parts)
    return out


# ---------------------------------------------------------------- triage

IGNORE_WORDS = {"무시", "ignore"}
STRICT_CLASSES = {"security", "policy", "scope"}
LOW_SEVERITY = {"Minor", "Nit"}


@dataclass(frozen=True)
class TriagePolicy:
    """리뷰 지적 자동 판정 정책. 기본값은 overview 9절 표 그대로다.

    `multi_plan_auto` 는 규칙 4 를 나눈다. 여기 있는 `분류/심각도`(심각도 자리에 `*` 가능)는
    고칠 안이 2개 이상이어도 권장이 있고 결과가 정해져 있으면 게이트로 보내지 않고 규칙 5~8 로 넘긴다.
    지금 러너는 기본값만 쓴다. 다른 값은 게이트 eval 재생(ADR 0034)에서 쓴다.
    """
    strict_classes: frozenset = frozenset(STRICT_CLASSES)
    low_severity: frozenset = frozenset(LOW_SEVERITY)
    ignore_words: frozenset = frozenset(IGNORE_WORDS)
    multi_plan_auto: frozenset = frozenset()

    def allows_multi_plan(self, cls: str, severity: str) -> bool:
        return f"{cls}/{severity}" in self.multi_plan_auto or f"{cls}/*" in self.multi_plan_auto


DEFAULT_POLICY = TriagePolicy()


def _judge(qid: str, q: dict | None, round_k: int, followup_round: int, reasked: bool,
           policy: TriagePolicy = DEFAULT_POLICY) -> tuple[str, str]:
    """overview 9절 표를 위에서부터 처음 맞는 행으로 판정한다. (판정, 행 번호)."""
    if not qid.startswith("R-"):
        return "gate", "D · Q · DESIGN 은 언제나 게이트"
    if q and q["unclassified"]:
        return "gate", "1 [unclassified]"
    if q is None or q["cls"] not in decision_c.CLASSES:
        return ("gate", "1 다시 받아도 머리 없음") if reasked else ("reask", "1 머리 없음 · 모르는 분류")
    sev, low = q["severity"], q["severity"] in policy.low_severity
    if round_k >= followup_round and low:
        return "followup", "2"
    if q["cls"] in policy.strict_classes:
        return "gate", "3"
    options = q["options"]
    ignore_nums = [i + 1 for i, o in enumerate(options) if o.strip().lower() in policy.ignore_words]
    plans = [o for o in options if o.strip().lower() not in policy.ignore_words]
    outcomes = q["outcomes"].strip()
    undecided = outcomes == "outcome: unstated" or "unstated" in outcomes or "미정" in outcomes
    if q["recommend"] is None or undecided:
        return "gate", "4"
    if len(plans) >= 2 and not policy.allows_multi_plan(q["cls"], sev):
        return "gate", "4"
    rec_ignore = q["recommend"] in ignore_nums
    if rec_ignore and low:
        return "auto_ignore", "5"
    if rec_ignore and sev == "Major":
        return "gate", "6"
    if round_k >= followup_round and sev == "Major":
        return "gate", "7"
    return "auto_apply", "8"


def _triage_rows(text: str, max_lines: int) -> list[str]:
    """보고 앞의 예시를 판정하지 않는다. 다시 받은 질문만 있는 파일도 읽는다."""
    if any(line.startswith("STATUS:") for line in text.splitlines()):
        if report_c.validate(_tolerate_r_heads(text), max_lines=max_lines):
            raise StateError("판정 전에 보고 형식을 확인한다")
        rows = parse_report(text).decisions
    else:
        rows = []
        for line in text.splitlines():
            row = _item(line.removeprefix("DECISIONS:"))
            if decision_c.is_question_line(row):
                if decision_c.validate_question_line(_tolerate_r_heads(row)):
                    raise StateError("판정할 질문의 여섯 칸을 확인한다")
                rows.append(row)
            elif re.match(r"^\|?\s*(?:[DQR]-[0-9]+|DESIGN)\s*\|", row):
                raise StateError("판정할 질문을 표가 아닌 질문 줄로 쓴다")
    if not rows:
        raise StateError("판정할 질문 줄이 없다")
    if len({question_id(row) for row in rows}) != len(rows):
        raise StateError("판정할 질문 ID 가 겹친다")
    return rows


def triage(prof: dict, key: str, text: str, *, reasked: bool = False, round_k: int | None = None) -> dict:
    """리뷰 지적 자동 판정. 보고 파일 또는 질문 줄을 읽는다."""
    data = state_mod.read(prof, key)
    limits = prof["limits"]
    k = round_k or (data.get("rollbacks") or {}).get("review", 0) + 1
    auto = bool(limits["review_auto_triage"])
    buckets = {b: [] for b in ("gate", "auto_apply", "auto_ignore", "followup", "reask")}
    rules, gate_lines, verdicts = [], [], []
    history = []
    for raw in _triage_rows(text, int(limits["report_max_lines"])):
        qid = question_id(raw)
        q = decision_c.parse_question_line(raw)
        verdict, rule = ("gate", "review_auto_triage=false") if not auto else \
            _judge(qid, q, k, int(limits["review_followup_round"]), reasked)
        buckets[verdict].append(qid)
        verdicts.append((qid, verdict))
        if verdict in ("auto_apply", "auto_ignore", "followup"):
            history.append({"source": "auto", "question_id": qid, "round": k, "line": q["line"],
                            "basis": f"review-triage {rule} · {q['cls']}/{q['severity']} · 권장 {q['recommend']}",
                            "resolution": verdict})
        rules.append(f"{qid} → {verdict} ({rule})")
        if verdict == "gate":
            line = q["line"] if q else _item(raw)
            if q and qid.startswith("R-") and reasked and rule.startswith("1"):
                line = unclassified_line(q)
            gate_lines.append(line)
    labels = {"auto_apply": "applied", "auto_ignore": "ignored", "followup": "followup"}
    handled = [f"{qid} {labels[v]}" for qid, v in verdicts if v in labels]
    if buckets["reask"]:
        nxt = "reask"
    elif buckets["gate"]:
        nxt = "gate"
    elif buckets["auto_apply"]:
        nxt = "implement"
    else:
        nxt = stage_after(prof, "ship") or "security"
    return {"round": k, **buckets, "next": nxt, "rules": rules, "gate_lines": gate_lines,
            "history": history, "auto_handled": ", ".join(handled)}



# ---------------------------------------------------------------- card

def build_card(prof: dict, key: str, *, stage: str, done: str = "", why: str = "", evidence: list[str] | None = None,
               auto: str | None = None, extra_rollbacks: list[str] | None = None,
               review_round: int | None = None, origin: str | None = None) -> tuple[str, list[str]]:
    """gate/v1 카드 텍스트와 검증 오류. rollbacks · handoff 칸은 상태에서 채운다."""
    data = state_mod.read(prof, key)
    head = f"STAGE: {stage} {key}" + (f" {_norm(data['item_title'])}" if data.get("item_title") else "")
    rb = data.get("rollbacks") or {}
    parts = [f"{k}={rb[k]}" for k in state_mod.ROLLBACK_KEYS if rb.get(k)]
    for item in extra_rollbacks or []:
        m = re.fullmatch(r"([a-z][a-z0-9_]*)=([0-9]+)", item.strip())
        if not m:
            raise StateError(f"--rollback 꼴은 <키>=<회차> 다: {item!r}")
        if int(m.group(2)):
            parts.append(f"{m.group(1)}={int(m.group(2))}")
    rollbacks = (", ".join(parts) or "0") + f" · handoff {len(data.get('handoffs') or [])}"
    ev = [_norm(e) for e in (evidence or []) if _norm(e)]
    lines = [head,
             f"CARD done | {_norm(done) or 'unverified'}",
             f"CARD why_ask | {_norm(why) or 'unverified'}",
             f"CARD evidence | {' · '.join(ev) or 'unverified'}",
             f"CARD rollbacks | {rollbacks}"]
    if auto:
        value = re.sub(r"^CARD auto_handled \|\s*", "", _norm(auto))
        if value:
            lines.append(f"CARD auto_handled | {value}")
    if review_round is not None or origin is not None:
        # R 질문 카드의 리뷰 표지(ADR 0035). 게이트를 만들 때 review_round · origin 칸으로 옮겨진다
        if origin is None:
            raise StateError("--review-round 에는 --origin 을 함께 준다")
        if review_round is None:  # triage 의 ROUND · 후속 REVIEW_ROUND 의 k 와 같은 식
            review_round = int(rb.get("review", 0)) + 1
        lines.append(f"CARD review | round={review_round} · origin={origin}")
    text = "\n".join(lines) + "\n"
    return text, gate_c.validate_card(text)
