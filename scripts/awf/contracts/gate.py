"""gate/v1 검증기. 계약: contracts/gate/v1/README.md

- 파일이 `{` 로 시작하면 게이트 레코드(JSON)로 검사한다: schema.json + 종류별 규칙 + `card` 칸의 카드.
- 그 밖이면 텍스트 카드로 검사한다(`validate_card`).
"""

from __future__ import annotations

import datetime
import json
import re

from .. import REPO_ROOT
from ..schema import validate as schema_validate
from ._common import pii_errors
from .decision import validate_question_line
from .state import STAGES, parse_time

SCHEMA_PATH = REPO_ROOT / "contracts" / "gate" / "v1" / "schema.json"

# kind → 원 질문 ID 의 머리(워커 질문에서 나오는 게이트)
WORKER_KINDS = {
    "decision": "D", "input": "Q", "review": "R", "design": "DESIGN",
    "verify-skip": "Q", "rollback-limit": "Q", "align-conflict": "Q", "handoff-limit": "Q",
}
SUPERVISOR_KINDS = {"environment", "stall", "approval", "continuation", "security", "merge"}
RESERVED_KINDS = {"ui-pick", "ui-capture"}
KINDS = set(WORKER_KINDS) | SUPERVISOR_KINDS
FIXED_OPTIONS = {
    "approval": ["approve", "revise-plan", "hold"],
    "continuation": ["proceed", "defer"],
    "environment": ["fix-myself", "skip", "abort"],
    "verify-skip": ["skip", "run"],
    "stall": ["relaunch", "inspect", "abort"],
    "security": ["ok", "needs-fix", "escalate"],
    "merge": ["merged", "hold", "apply-review", "align"],
    "handoff-limit": ["continue", "split-item", "abort"],
    "rollback-limit": ["once-more", "stop"],
}
FIXED_STAGE = {"approval": "approval", "security": "security", "merge": "merge"}
MAX_OPTIONS = 4
# environment 게이트가 생긴 자리. 건너뛸 단계가 없는 자리(접수 · 머지 전 정렬 충돌)에는 skip 을 주지 않는다
CONTEXTS = {"intake", "stage", "align-conflict"}
CONTEXT_KINDS = {"environment"}
NO_SKIP_CONTEXTS = {"intake", "align-conflict"}


def fixed_options(kind: str, context: str | None = None) -> list[str] | None:
    """kind(· context)의 고정 선택지. 고정 선택지가 없는 kind 면 None."""
    opts = FIXED_OPTIONS.get(kind)
    if opts is not None and kind == "environment" and context in NO_SKIP_CONTEXTS:
        return [o for o in opts if o != "skip"]
    return opts

CARD_KEYS = ["done", "why_ask", "evidence", "rollbacks", "auto_handled", "review"]
CARD_REQUIRED = ["done", "why_ask", "evidence", "rollbacks"]
ROLLBACK_CARD_KEYS = {"checks", "review", "verify", "decision", "plan", "retry"}

STAGE_RE = re.compile(r"^STAGE: ([a-z][a-z-]*) (\S+)(?: (.+))?$")
CARD_RE = re.compile(r"^CARD ([a-z_]+) \|(.*)$")
DECISION_RE = re.compile(r"^(?:- )?((?:D|Q|R|UI)-[0-9]+|DESIGN) \|")
ROLLBACKS_RE = re.compile(r"^(0|[a-z][a-z0-9_]*=[1-9][0-9]*(?:, [a-z][a-z0-9_]*=[1-9][0-9]*)*) · handoff [0-9]+$")
AUTO_ITEM_RE = re.compile(r"^(R-[0-9]+)(?: (applied|ignored|followup))?$")
# R 질문 카드의 리뷰 표지(ADR 0035): 몇 번째 리뷰 회차의 지적이고 어디서 왔나
REVIEW_CARD_RE = re.compile(r"^round=([1-9][0-9]*) · origin=(review|change-comment)$")
REVIEW_FIELDS = ("review_round", "origin")


def validate(text: str) -> list[str]:
    if text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            return [f"JSON 을 읽지 못했다: {exc}"]
        return validate_record(data) + pii_errors(text)
    return validate_card(text)


# ---------------------------------------------------------------- 레코드

def validate_record(data) -> list[str]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = schema_validate(data, schema)
    if not isinstance(data, dict):
        return errors
    kind = data.get("kind", "")
    if kind in RESERVED_KINDS:
        return errors + [f"kind {kind} 는 v2 예약이라 v1 에서 쓰지 않는다"]
    source = data.get("source")
    options = data.get("options") if isinstance(data.get("options"), list) else []
    if kind in WORKER_KINDS and source != "worker":
        errors.append(f"kind {kind} 는 워커 질문에서 나온다(source worker)")
    if kind in SUPERVISOR_KINDS and source != "supervisor":
        errors.append(f"kind {kind} 는 감독이 만든다(source supervisor)")
    if len(options) > MAX_OPTIONS:
        errors.append(f"선택지는 {MAX_OPTIONS}개 이하다({len(options)}개)")
    context = data.get("context")
    if context is not None and kind not in CONTEXT_KINDS:
        errors.append(f"context 는 {' · '.join(sorted(CONTEXT_KINDS))} 게이트에만 쓴다")
    want = fixed_options(kind, context if isinstance(context, str) else None)
    if want is not None and options != want:
        suffix = f"(context {context})" if context in NO_SKIP_CONTEXTS else ""
        errors.append(f"kind {kind} 의 선택지는 고정값 {want} 이어야 한다{suffix}")
    for field in REVIEW_FIELDS:
        if data.get(field) is not None and kind != "review":
            errors.append(f"{field} 는 review 게이트에만 쓴다")
    if kind in FIXED_STAGE and data.get("stage") != FIXED_STAGE[kind]:
        errors.append(f"kind {kind} 게이트의 stage 는 {FIXED_STAGE[kind]} 다")
    if source == "worker":
        errors += _worker_rules(data, kind)
    rec = data.get("recommend")
    if isinstance(rec, int) and options and not 1 <= rec <= len(options):
        errors.append(f"recommend {rec} 가 선택지 범위(1~{len(options)}) 밖이다")
    outcomes = data.get("outcomes")
    if isinstance(outcomes, list) and len(outcomes) != len(options):
        errors.append("outcomes 는 선택지마다 하나씩 쓴다")
    errors += _question_head(data, kind)
    errors += _resolution_rules(data, options)
    due = data.get("due")
    if isinstance(due, str):
        try:
            datetime.date.fromisoformat(due)
        except ValueError:
            errors.append(f"due {due} 는 있는 날짜가 아니다")
    card = data.get("card")
    if kind == "continuation" and not card:
        errors.append("continuation 게이트에는 다음 작업의 범위와 근거를 담은 card 가 있어야 한다")
    if isinstance(card, str):
        errors += [f"card: {e}" for e in validate_card(card)]
        head = _card_stage(card)
        if head:
            word, item = head
            if item != data.get("item"):
                errors.append(f"card 의 STAGE 항목 {item} 가 레코드 item 과 다르다")
            if word not in (data.get("stage"), kind):
                errors.append(f"card 의 STAGE 단어 {word} 는 레코드의 stage 나 kind 여야 한다")
    return errors


def _worker_rules(data: dict, kind: str) -> list[str]:
    errors = []
    for field in ("qid", "question_id", "recommend"):
        if field not in data:
            errors.append(f"워커 게이트는 {field} 가 있어야 한다")
    qid = data.get("question_id", "")
    head = WORKER_KINDS.get(kind)
    if qid and head:
        ok = qid == "DESIGN" if head == "DESIGN" else qid.startswith(head + "-")
        if not ok:
            errors.append(f"kind {kind} 의 question_id 는 {head}{'' if head == 'DESIGN' else '-n'} 꼴이다({qid})")
    return errors


def _question_head(data: dict, kind: str) -> list[str]:
    words = str(data.get("question", "")).split()
    want = [kind, str(data.get("item", ""))]
    if data.get("source") == "worker" and data.get("question_id"):
        want.append(data["question_id"])
    if words[:len(want)] != want:
        return [f"질문문은 `{' '.join(want)} …` 로 시작한다"]
    return []


def _resolution_rules(data: dict, options: list) -> list[str]:
    errors = []
    status = data.get("status")
    resolution, resolved_at = data.get("resolution"), data.get("resolved_at")
    if status == "pending":
        if resolution or resolved_at or data.get("answered_at"):
            errors.append("pending 게이트에는 resolution · resolved_at · answered_at 을 쓰지 않는다")
        return errors
    if status != "resolved":
        return errors
    if not resolution:
        errors.append("resolved 게이트는 resolution 이 있어야 한다")
    if not resolved_at:
        errors.append("resolved 게이트는 resolved_at 이 있어야 한다")
    if isinstance(resolution, str) and resolution.strip().isdigit() and options:
        n = int(resolution.strip())
        if not 1 <= n <= len(options):
            errors.append(f"resolution {n} 이 선택지 범위(1~{len(options)}) 밖이다")
    if data.get("answered_at") and data.get("source") != "worker":
        errors.append("answered_at 은 워커 게이트(묶음 답을 돌려주는 게이트)에만 쓴다")
    created = parse_time(data.get("created_at", ""))
    for field in ("resolved_at", "answered_at"):
        value = data.get(field)
        later = parse_time(value) if isinstance(value, str) else None
        if created and later and later < created:
            errors.append(f"{field} 가 created_at 보다 이르다")
    return errors


# ---------------------------------------------------------------- 카드

def _card_stage(text: str) -> tuple[str, str] | None:
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("<!--"):
            continue
        m = STAGE_RE.match(s)
        return (m.group(1), m.group(2)) if m else None
    return None


def validate_card(text: str) -> list[str]:
    """텍스트 카드: `STAGE:` 줄 하나 → `CARD <칸> | <값>` 줄 → (선택) 그 질문의 decision/v1 줄."""
    errors: list[str] = []
    lines = [line.rstrip() for line in text.splitlines()]
    lines = [line for line in lines if line.strip() and not line.strip().startswith("<!--")]
    if not lines:
        return ["카드가 비어 있다"]
    m = STAGE_RE.match(lines[0])
    if not m:
        errors.append("카드 첫 줄은 `STAGE: <stage 또는 kind> <item>` 이다")
    elif m.group(1) not in set(STAGES) | KINDS:
        errors.append(f"STAGE 단어 {m.group(1)} 는 state/v1 단계나 gate kind 가 아니다")
    cards: dict[str, str] = {}
    order: list[str] = []
    decision_ids: list[str] = []
    for line in lines[1:]:
        cm = CARD_RE.match(line)
        if cm:
            key, value = cm.group(1), cm.group(2).strip()
            if decision_ids:
                errors.append(f"CARD {key} 줄이 결정 줄 뒤에 있다(카드 줄을 먼저 쓴다)")
            if key not in CARD_KEYS:
                errors.append(f"모르는 카드 칸 {key}")
                continue
            if key in cards:
                errors.append(f"카드 칸 {key} 가 두 번 나온다")
                continue
            cards[key] = value
            order.append(key)
            continue
        dm = DECISION_RE.match(line)
        if dm:
            row = line[2:] if line.startswith("- ") else line
            errors += validate_question_line(row)
            decision_ids.append(dm.group(1))
            continue
        errors.append(f"카드에 속하지 않는 줄: {line[:60]}")
    for key in CARD_REQUIRED:
        if key not in cards:
            errors.append(f"카드 칸 {key} 가 없다")
    if order != sorted(order, key=CARD_KEYS.index):
        errors.append(f"카드 칸 순서가 {' · '.join(CARD_KEYS)} 와 다르다")
    for key, value in cards.items():
        if not value:
            errors.append(f"카드 칸 {key} 가 비어 있다(모르면 unverified 를 쓴다)")
    errors += _rollbacks_value(cards.get("rollbacks", ""))
    errors += _auto_handled(cards.get("auto_handled"), decision_ids)
    errors += _review_value(cards.get("review"), decision_ids)
    errors += pii_errors(text)
    return errors


def _review_value(value: str | None, decision_ids: list[str]) -> list[str]:
    if value is None:
        return []
    errors = []
    if value != "unverified" and not REVIEW_CARD_RE.match(value):
        errors.append("CARD review 꼴은 `round=<회차> · origin=review|change-comment` 또는 `unverified` 이다")
    if decision_ids and not any(d.startswith("R-") for d in decision_ids):
        errors.append("CARD review 는 R 질문을 담은 카드에 쓴다")
    return errors


def review_marker(card: str | None) -> dict:
    """카드의 `CARD review` 줄 → {"review_round": n, "origin": o}. 없거나 `unverified` 거나 꼴이 틀리면 빈 사전."""
    for line in (card or "").splitlines():
        m = CARD_RE.match(line.rstrip())
        if m and m.group(1) == "review":
            v = REVIEW_CARD_RE.match(m.group(2).strip())
            if v:
                return {"review_round": int(v.group(1)), "origin": v.group(2)}
    return {}


def _rollbacks_value(value: str) -> list[str]:
    if not value or value == "unverified":
        return []
    m = ROLLBACKS_RE.match(value)
    if not m:
        return ["CARD rollbacks 꼴은 `0 · handoff <n>` 또는 `<키>=<회차>[, …] · handoff <n>` 이다"]
    if m.group(1) == "0":
        return []
    keys = [part.split("=")[0] for part in m.group(1).split(", ")]
    errors = [f"CARD rollbacks 의 키 {k} 는 {sorted(ROLLBACK_CARD_KEYS)} 밖이다" for k in keys if k not in ROLLBACK_CARD_KEYS]
    if len(set(keys)) != len(keys):
        errors.append("CARD rollbacks 에 같은 키가 두 번 나온다")
    return errors


def _auto_handled(value: str | None, decision_ids: list[str]) -> list[str]:
    if value is None or value == "unverified":
        return []
    errors = []
    ids = []
    for part in value.split(", "):
        m = AUTO_ITEM_RE.match(part.strip())
        if not m:
            errors.append(f"CARD auto_handled 항목 꼴은 `R-n [applied|ignored|followup]` 이다: {part.strip()[:30]}")
            continue
        ids.append(m.group(1))
    if decision_ids and not any(d.startswith("R-") for d in decision_ids):
        errors.append("CARD auto_handled 는 R 질문 카드에만 쓴다")
    for rid in ids:
        if rid in decision_ids:
            errors.append(f"{rid} 는 자동 처리했는데 게이트 질문에도 있다")
    return errors
