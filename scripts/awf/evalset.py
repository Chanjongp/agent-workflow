"""게이트 eval 세트와 검증기 후보 풀(ADR 0034). LLM 을 쓰지 않는다.

- `features`: 판정된 게이트 레코드 하나 → 스냅숏 행(참조와 파생 특징만, 원문 없음)
- `agree`: 묶음별 권장 따름 비율과 95% Wilson 하한
- `replay`: 자동 판정 정책(`runner.TriagePolicy`)을 스냅숏의 R 행에 다시 돌린다
- `pool`: 사람이 반영으로 끝낸 R 지적과 자동 반영 기록을 분류별로 묶는다(검증기 후보 풀)
- `add_candidates`: LLM 단계가 낸 검증기 후보를 검사하고 ID 를 붙여 기록한다
"""

from __future__ import annotations

import datetime
import json
import math
import re
import tomllib
from collections import Counter, defaultdict
from pathlib import Path

from . import fsutil
from . import runner
from . import state as state_mod
from .contracts import decision as decision_c
from .contracts._common import pii_errors

PARSER = 3
SNAPSHOT = "gates.jsonl"
CANDIDATES = "candidates.jsonl"
HEAD_RE = re.compile(r"(?:^|\s)\[([a-z]+)/(Major|Minor|Nit)\]")
UNCLASSIFIED_RE = re.compile(r"(?:^|\s)\[unclassified\]")
QID_RE = re.compile(r"^(R|D|Q|UI)-[0-9]+$")
AUTO_BASIS_RE = re.compile(r"·\s*([a-z]+)/(Major|Minor|Nit)\s*·")
# "그대로 두기" 꼴 선택지. 판정 함수의 무시 낱말(정확히 일치)보다 넓다. 후보 풀에서 반영이 아닌 답을 거르는 데만 쓴다.
KEEP_RE = re.compile(r"무시|그대로|유지|두기|둔다|두다|안\s?함|하지\s?않|ignore|skip|keep", re.IGNORECASE)
SEVERITIES = ("Major", "Minor", "Nit")
VERIFIER_KINDS = ("lint", "test", "check", "guard", "authoring-rule", "none")
COSTS = ("S", "M", "L")
POLICY_KEYS = {"strict_classes", "low_severity", "followup_round", "multi_plan_auto"}
Z = 1.96
REF_RE = re.compile(r"^[a-z0-9-]+(:[A-Za-z0-9_.-]+){2,3}$")


class EvalError(ValueError):
    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


def eval_dir(prof: dict) -> Path:
    return Path(prof["paths"]["state_dir"]).expanduser() / "eval"


# ---------------------------------------------------------------- 특징

def qtype(question_id) -> str:
    qid = str(question_id or "")
    if qid == "DESIGN":
        return "DESIGN"
    m = QID_RE.match(qid)
    return m.group(1) if m else "other"


def _head(question: str, qid: str) -> tuple[str | None, str | None, bool]:
    """질문 글에서 질문 ID 뒤의 `[분류/심각도]` 머리를 찾는다. (분류, 심각도, unclassified)."""
    at = question.find(qid) if qid else -1
    rest = question[at + len(qid):] if at >= 0 else question
    m = HEAD_RE.search(rest)
    if m and m.group(1) in decision_c.CLASSES:
        return m.group(1), m.group(2), False
    return None, None, bool(UNCLASSIFIED_RE.search(rest))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def _starts_with_option(answer: str, option: str) -> bool:
    """답이 선택지 글로 시작하고 바로 뒤가 낱말 경계(끝 · 공백 · 문장 부호)인지. `무시하지 말고` 는 `무시` 가 아니다."""
    if not option or not answer.startswith(option):
        return False
    rest = answer[len(option):]
    return not rest or not (rest[0].isalnum() or "가" <= rest[0] <= "힣")


def parse_choice(resolution, options: list[str], *, legacy: bool = False) -> tuple[int | None, str]:
    """사람의 답 → (고른 번호, 얻은 방법). 방법: index · option_text · option_prefix · free · empty.

    백엔드는 선택지 글과 같은 답을 이미 번호로 바꾼다. 그래서 앞부분 일치는 옛 기록(`legacy`)에만 쓴다.
    """
    raw = str(resolution or "").strip()
    if not raw:
        return None, "empty"
    if re.fullmatch(r"[1-9]", raw):
        n = int(raw)
        return (n, "index") if not options or n <= len(options) else (None, "free")
    norm = _norm(raw)
    exact = [i for i, o in enumerate(options, 1) if _norm(o) == norm]
    if len(exact) == 1:
        return exact[0], "option_text"
    if legacy:
        prefix = [i for i, o in enumerate(options, 1) if _starts_with_option(norm, _norm(o))]
        if len(prefix) == 1:
            return prefix[0], "option_prefix"
    m = re.match(r"^([1-9])(?:[^0-9]|$)", raw)
    if m and (not options or int(m.group(1)) <= len(options)):
        return int(m.group(1)), "free"
    return None, "free"


def utc(value) -> datetime.datetime | None:
    """ISO 시각 → UTC datetime. 시간대가 없거나 읽지 못하면 None."""
    try:
        dt = datetime.datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(datetime.timezone.utc) if dt.tzinfo else None


def _seconds(start, end) -> int | None:
    try:
        a = datetime.datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        b = datetime.datetime.fromisoformat(str(end).replace("Z", "+00:00"))
    except ValueError:
        return None
    if (a.tzinfo is None) != (b.tzinfo is None):
        return None
    return int((b - a).total_seconds())


def features(gate: dict, *, ref_prefix: str, readable: bool, comment_followups: dict | None = None,
             legacy: bool = False) -> dict | None:
    """판정된 게이트 하나 → 스냅숏 행. 판정되지 않았거나 다른 Run 으로 옮긴 게이트는 None.

    - `comment_followups`: 작업 항목 → 사람 코멘트 후속 횟수. 0 이면 그 항목의 R 은 리뷰 자동 판정에서 왔다.
    - `legacy`: 옛 기록(표준 입력). 결과 칸이 없으면 미정이 아니라 모름(None)으로 둔다.
      백엔드 게이트는 `outcome: unstated` 를 None 으로 저장하므로(backend_base._outcome_list) None 이 곧 미정이다.
    """
    if gate.get("status") != "resolved":
        return None
    resolution = str(gate.get("resolution") or "")
    if resolution.startswith("moved"):
        return None
    qid = str(gate.get("question_id") or "")
    qt = qtype(qid)
    question = str(gate.get("question") or "")
    options = [str(o) for o in gate.get("options") or []]
    ignore = [i for i, o in enumerate(options, 1) if o.strip().lower() in runner.IGNORE_WORDS]
    keep = [i for i, o in enumerate(options, 1) if i in ignore or KEEP_RE.search(o)]
    cls = severity = None
    unclassified = False
    if qt == "R":
        cls, severity, unclassified = _head(question, qid)
    outcomes = gate.get("outcomes")
    if outcomes is None:
        unstated = None if legacy else True
    else:
        text = " / ".join(str(o) for o in outcomes) if isinstance(outcomes, list) else str(outcomes)
        unstated = "unstated" in text or "미정" in text
    recommend = gate.get("recommend") if isinstance(gate.get("recommend"), int) else None
    choice, kind = parse_choice(resolution, options, legacy=legacy)
    origin = None
    if qt == "R":
        origin = gate.get("origin")
        if origin is None:
            count = (comment_followups or {}).get(str(gate.get("item")))
            origin = "review" if count == 0 else "unknown"
    # R 행은 리뷰 회차(review_round, ADR 0035), 다른 행은 approval · security 를 다시 만든 회차(round)
    rnd = gate.get("review_round") if qt == "R" else gate.get("round")
    rnd = rnd if isinstance(rnd, int) else None
    if qt == "R":  # 재생에 쓰는 칸. 자유 글 답(choice 없음)도 재생에서 free 로 센다
        full = recommend is not None and cls is not None and bool(options) and unstated is not None
    else:
        full = qt in ("D", "Q", "UI") and recommend is not None and choice is not None
    return {
        "ref": f"{ref_prefix}:{gate.get('id')}",
        "readable": readable,
        "item": gate.get("item"),
        "run": gate.get("run"),
        "stage": gate.get("stage"),
        "kind": gate.get("kind"),
        "qtype": qt,
        "qid": qid or None,
        "cls": cls,
        "severity": severity,
        "unclassified": unclassified,
        "round": rnd,
        "origin": origin,
        "n_options": len(options),
        "n_plans": len(options) - len(ignore),
        "ignore_options": ignore,
        "keep_options": keep,
        "recommend": recommend,
        "outcomes_unstated": unstated,
        "choice": choice,
        "choice_kind": kind,
        # 번호 없는 자유 글 답은 권장을 그대로 따르지 않은 답으로 센다
        "follow_rec": None if recommend is None or kind == "empty" else choice == recommend,
        "created_at": gate.get("created_at"),
        "resolved_at": gate.get("resolved_at"),
        "latency_s": _seconds(gate.get("created_at"), gate.get("resolved_at")),
        "parse": "full" if full else "partial",
        "parser": PARSER,
    }


# ---------------------------------------------------------------- 스냅숏

def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fsutil.atomic_write(path, "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows))


def merge_snapshot(path: Path, rows: list[dict]) -> tuple[list[dict], int, int]:
    """같은 ref 는 새 행으로 덮어쓴다. (합친 행, 새로 더한 수, 바꾼 수)."""
    with fsutil.file_lock(path):
        old = {r["ref"]: r for r in read_jsonl(path)}
        added = sum(1 for r in rows if r["ref"] not in old)
        changed = sum(1 for r in rows if r["ref"] in old and old[r["ref"]] != r)
        for r in rows:
            old[r["ref"]] = r
        merged = sorted(old.values(), key=lambda r: (str(r.get("created_at") or ""), r["ref"]))
        write_jsonl(path, merged)
    return merged, added, changed


# ---------------------------------------------------------------- 집계

def wilson_lower(k: int, n: int, z: float = Z) -> float:
    if n == 0:
        return 0.0
    p = k / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - margin) / (1 + z * z / n)


def agree(rows: list[dict], by: list[str]) -> list[dict]:
    groups: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        if r.get("follow_rec") is None:
            continue
        g = groups[tuple(r.get(f) for f in by)]
        g[0] += 1
        g[1] += 1 if r["follow_rec"] else 0
    out = [{"group": dict(zip(by, key)), "n": n, "follow": k, "rate": round(k / n, 4),
            "lower": round(wilson_lower(k, n), 4)} for key, (n, k) in groups.items()]
    return sorted(out, key=lambda g: (-g["n"], json.dumps(g["group"], ensure_ascii=False, default=str)))


# ---------------------------------------------------------------- 재생

def load_policy(path: str | None) -> tuple[runner.TriagePolicy, int | None]:
    """정책 TOML → (정책, followup_round 덮어쓰기). 경로가 없으면 기본 정책."""
    if not path:
        return runner.DEFAULT_POLICY, None
    try:
        data = tomllib.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise EvalError(f"정책 파일을 읽지 못했다: {exc}") from exc
    unknown = set(data) - POLICY_KEYS
    if unknown:
        raise EvalError(f"정책 파일의 모르는 키: {sorted(unknown)}(쓸 수 있는 것 {sorted(POLICY_KEYS)})")
    base = runner.DEFAULT_POLICY
    strict = data.get("strict_classes", sorted(base.strict_classes))
    low = data.get("low_severity", sorted(base.low_severity))
    multi = data.get("multi_plan_auto", [])
    for name, values in (("strict_classes", strict), ("low_severity", low), ("multi_plan_auto", multi)):
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise EvalError(f"정책 {name} 는 글 목록이다")
    if set(strict) - decision_c.CLASSES:
        raise EvalError(f"정책 strict_classes 에 모르는 분류: {sorted(set(strict) - decision_c.CLASSES)}")
    if set(low) - set(SEVERITIES):
        raise EvalError(f"정책 low_severity 는 {SEVERITIES} 중에서 고른다")
    for item in multi:
        cls, _, sev = item.partition("/")
        if cls not in decision_c.CLASSES or (sev != "*" and sev not in SEVERITIES):
            raise EvalError(f"정책 multi_plan_auto 항목은 `분류/심각도` 또는 `분류/*` 다: {item}")
    followup = data.get("followup_round")
    if followup is not None and (not isinstance(followup, int) or followup < 1):
        raise EvalError("정책 followup_round 는 1 이상의 정수다")
    policy = runner.TriagePolicy(strict_classes=frozenset(strict), low_severity=frozenset(low),
                                 ignore_words=base.ignore_words, multi_plan_auto=frozenset(multi))
    return policy, followup


def _question(row: dict) -> dict:
    """스냅숏 행 → `_judge` 가 받는 질문 칸. 원문 대신 자리표시 선택지를 쓴다."""
    ignore = set(row["ignore_options"])
    options = ["ignore" if i in ignore else f"plan-{i}" for i in range(1, row["n_options"] + 1)]
    return {"cls": row["cls"], "severity": row["severity"], "options": options,
            "recommend": row["recommend"], "unclassified": row["unclassified"],
            "outcomes": "unstated" if row["outcomes_unstated"] else "stated"}


def replay(rows: list[dict], policy: runner.TriagePolicy, followup_round: int) -> dict:
    out = {"considered": 0, "verdicts": Counter(), "auto": 0, "correct": 0, "wrong": 0, "free": 0,
           "followup_deferred": 0, "round_sensitive": 0, "skipped": Counter(), "wrong_refs": [], "auto_refs": []}
    for r in rows:
        if r["qtype"] != "R":
            continue
        if r["parse"] != "full":
            out["skipped"]["partial"] += 1
            continue
        if r.get("origin") == "change-comment":
            out["skipped"]["change-comment"] += 1
            continue
        q = _question(r)
        verdict, _rule = runner._judge(r["qid"], q, r["round"] or 1, followup_round, False, policy)
        if r["round"] is None:
            late, _ = runner._judge(r["qid"], q, max(followup_round, 1), followup_round, False, policy)
            if late != verdict:
                out["round_sensitive"] += 1
        out["considered"] += 1
        out["verdicts"][verdict] += 1
        if verdict in ("gate", "reask"):
            continue
        out["auto"] += 1
        out["auto_refs"].append(r["ref"])
        ignore = set(r["ignore_options"])
        if r["choice_kind"] == "free" or r["choice"] is None:
            out["free"] += 1
            continue
        if verdict == "auto_apply":
            ok = r["choice"] == r["recommend"] and r["recommend"] not in ignore
        elif verdict == "auto_ignore":
            ok = r["choice"] in ignore
        else:  # followup: 늦췄을 뿐 손해는 아니다
            ok = r["choice"] in ignore
            if not ok:
                out["followup_deferred"] += 1
                continue
        if ok:
            out["correct"] += 1
        else:
            out["wrong"] += 1
            out["wrong_refs"].append(r["ref"])
    out["verdicts"] = dict(out["verdicts"])
    out["skipped"] = dict(out["skipped"])
    return out


# ---------------------------------------------------------------- 검증기 후보 풀

def auto_rows(prof: dict, since: str | None = None) -> list[dict]:
    """`decisions/<키>.json` 의 자동 판정 행. 원문은 원래 없다(해시만 있다)."""
    folder = Path(prof["paths"]["state_dir"]).expanduser() / "decisions"
    out = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        data = fsutil.read_json(path)
        for row in (data.values() if isinstance(data, dict) else data):
            if row.get("source") != "auto" or (since and str(row.get("at") or "") < since):
                continue
            m = AUTO_BASIS_RE.search(str(row.get("basis") or ""))
            out.append({"key": path.stem, "resolution": row.get("resolution"),
                        "cls": m.group(1) if m else None, "severity": m.group(2) if m else None})
    return out


def pool(rows: list[dict], autos: list[dict], *, min_count: int, min_items: int) -> list[dict]:
    groups: dict[str, dict] = defaultdict(lambda: {"refs": [], "unreadable": 0, "auto": 0, "items": set()})
    for r in rows:
        kept = set(r["ignore_options"]) | set(r.get("keep_options") or [])
        if r["qtype"] != "R" or not r.get("cls") or r.get("choice") is None or r["choice"] in kept:
            continue
        g = groups[r["cls"]]
        if r.get("readable"):
            g["refs"].append(r["ref"])
        else:
            g["unreadable"] += 1
        g["items"].add(str(r.get("item")))
    for a in autos:
        if a.get("resolution") != "auto_apply" or not a.get("cls"):
            continue
        g = groups[a["cls"]]
        g["auto"] += 1
        g["items"].add(str(a["key"]))
    out = []
    for cls, g in groups.items():
        total = len(g["refs"]) + g["unreadable"] + g["auto"]
        if total < min_count or len(g["items"]) < min_items:
            continue
        out.append({"cls": cls, "total": total, "readable": len(g["refs"]), "unreadable": g["unreadable"],
                    "auto": g["auto"], "items": len(g["items"]), "refs": g["refs"]})
    return sorted(out, key=lambda g: (-g["total"], g["cls"]))


# ---------------------------------------------------------------- 검증기 후보

def _theme_key(theme: str) -> str:
    return _norm(theme)


def candidate_errors(c, where: str) -> list[str]:
    if not isinstance(c, dict):
        return [f"{where}: 후보는 객체다"]
    errors = []
    allowed = {"theme", "verifier", "where", "refs", "items", "gate_reduction", "cost", "note"}
    if set(c) - allowed:
        errors.append(f"{where}: 모르는 칸 {sorted(set(c) - allowed)}")
    for key in ("theme", "where"):
        if not isinstance(c.get(key), str) or not c[key].strip():
            errors.append(f"{where}.{key}: 빈 글이 아니어야 한다")
    if isinstance(c.get("theme"), str) and len(c["theme"]) > 120:
        errors.append(f"{where}.theme: 120자 이내")
    if c.get("verifier") not in VERIFIER_KINDS:
        errors.append(f"{where}.verifier: {VERIFIER_KINDS} 중 하나")
    if c.get("cost") not in COSTS:
        errors.append(f"{where}.cost: {COSTS} 중 하나")
    refs = c.get("refs")
    if not isinstance(refs, list) or not refs or not all(isinstance(r, str) and len(r) <= 200 and REF_RE.match(r) for r in refs):
        errors.append(f"{where}.refs: `<출처>:<Run>:<게이트 ID>` 꼴 참조 목록(하나 이상, 200자 이내)")
    if isinstance(c.get("where"), str) and len(c["where"]) > 200:
        errors.append(f"{where}.where: 200자 이내")
    for key in ("items", "gate_reduction"):
        if not isinstance(c.get(key), int) or c[key] < 0:
            errors.append(f"{where}.{key}: 0 이상의 정수")
    if "note" in c and (not isinstance(c["note"], str) or len(c["note"]) > 500):
        errors.append(f"{where}.note: 500자 이내 글")
    for key in ("theme", "where", "note"):
        if isinstance(c.get(key), str):
            errors += [f"{where}.{key}: {e}" for e in pii_errors(c[key])]
    return errors


def add_candidates(prof: dict, data) -> dict:
    items = data.get("candidates") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        raise EvalError("후보 파일은 후보 목록(또는 {\"candidates\": [...]})이다")
    errors = [e for i, c in enumerate(items) for e in candidate_errors(c, f"$[{i}]")]
    if errors:
        raise EvalError("후보 형식 오류:\n" + "\n".join(f"  - {e}" for e in errors))
    path = eval_dir(prof) / CANDIDATES
    today = state_mod.now(prof).date()
    stamp = today.strftime("%y%m%d")
    added, merged = [], []
    with fsutil.file_lock(path):
        rows = read_jsonl(path)
        by_theme = {_theme_key(r["theme"]): r for r in rows if r.get("status") == "open"}
        seq = sum(1 for r in rows if str(r.get("id", "")).startswith(f"VC-{stamp}-"))
        for c in items:
            old = by_theme.get(_theme_key(c["theme"]))
            if old:
                old["refs"] = sorted(set(old["refs"]) | set(c["refs"]))
                old["items"] = max(old["items"], c["items"])
                old["gate_reduction"] = max(old["gate_reduction"], c["gate_reduction"])
                old["updated"] = today.isoformat()
                merged.append(old["id"])
                continue
            seq += 1
            row = {**c, "id": f"VC-{stamp}-{seq}", "status": "open", "created": today.isoformat(),
                   "updated": today.isoformat()}
            row["refs"] = sorted(set(c["refs"]))
            rows.append(row)
            by_theme[_theme_key(c["theme"])] = row
            added.append(row["id"])
        write_jsonl(path, rows)
    return {"added": added, "merged": merged, "path": str(path)}


# ---------------------------------------------------------------- 보고서

def render_report(result: dict) -> str:
    """`aw eval gates` 결과 → 사람이 읽는 마크다운. 원문은 없다."""
    lines = [f"# 게이트 eval ({result['date']})", "",
             f"- 스냅숏 행 {result['snapshot_rows']}개(full {result['full']} · partial {result['partial']})",
             f"- 이번에 읽은 게이트 {result['read']}개, 제외 {result['excluded']}개(판정 전 · 옮김), 새 행 {result['added']}개",
             "", "## 권장 따름 비율", "",
             "권장 따름은 정답률이 아니다. 사람이 권장을 그대로 따른 비율이다.", "",
             "| 묶음 | n | 따름 | 비율 | 95% 하한 |", "| --- | --- | --- | --- | --- |"]
    for g in result["agree"]:
        label = " · ".join(f"{k}={v}" for k, v in g["group"].items())
        lines.append(f"| {label} | {g['n']} | {g['follow']} | {g['rate']:.2f} | {g['lower']:.2f} |")
    for name, rep in result["replay"].items():
        lines += ["", f"## 재생: {name}", "",
                  f"- 대상 R 행 {rep['considered']}개, 판정 {rep['verdicts']}",
                  f"- 자동 처리될 행 {rep['auto']}개: 맞음 {rep['correct']} · 틀림 {rep['wrong']}"
                  f" · 자유 글 답 {rep['free']} · 늦춤 {rep['followup_deferred']}",
                  f"- 회차를 몰라 판정이 바뀔 수 있는 행 {rep['round_sensitive']}개, 건너뜀 {rep['skipped']}"]
        if rep["wrong_refs"]:
            lines.append(f"- 틀린 참조: {', '.join(rep['wrong_refs'][:20])}")
    lines += ["", "## 한계", "",
              "- 이미 자동 처리된 분류에는 사람 판정이 없다(선택 편향). 자동 처리를 넓히는 판단에만 쓴다.",
              "- 회차가 없는 R 행은 1회차로 재생한다. 회차에 기대는 규칙(2 · 7)은 위 수만큼 달라질 수 있다.",
              "- 출처(origin)를 모르는 R 행이 섞이면 사람 코멘트에서 온 지적일 수 있다."]
    return "\n".join(lines) + "\n"
