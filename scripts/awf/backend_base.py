"""오케스트레이터 백엔드(backend/v1)의 공통 부분: 상수 · 시각 · 세션 · 질문 파일 읽기, 어댑터 기반 클래스.

계약: contracts/backend/v1/README.md · contracts/gate/v1/README.md.
어댑터(inline · orca)는 `BackendBase` 를 이어받아 Run · Task · 워커 · 메시지 · 게이트 연산을 저장 방식대로 구현한다.
게이트 묶음 · 인박스 순위 · 판단 슬롯처럼 저장 방식과 무관한 로직은 이 클래스가 공개 연산만 불러 계산한다.

게이트 인박스 순위 · 묶음 규칙의 원본은 contracts/gate/v1/README.md 의 게이트 인박스 절이다.
- 순위: 0 due_soon(기한 ≤ 오늘 + gates.due_soon_days) → 1 worker_waiting(source worker, environment · stall)
  → 2 human_check(approval · security · merge). 같은 순위는 기한 → 만든 시각.
- 묶음 키: qid → task → id. 묶음 정렬 키: (가장 높은 순위, 가장 이른 기한, 가장 이른 만든 시각).
  묶음 안은 만든 시각 순이고, 다른 묶음 사이에 끼워 넣지 않는다.
"""

from __future__ import annotations

import datetime
import importlib
import os
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import adapters
from .contracts import decision as decision_contract
from .contracts import dispatch as dispatch_contract
from .contracts import gate as gate_contract
from .contracts.state import STAGES

KINDS = {"task": "tasks", "gate": "gates", "ask": "messages", "msg": "messages", "wrk": "workers"}
WORKER_STAGES = {"analyze", "run", "direct"}
GATE_STAGES = {"approval", "security", "merge", "stall", "environment", "gate"}
TASK_STATUSES = {"pending", "ready", "dispatched", "blocked", "completed", "failed"}
OPEN_TASK = {"pending", "ready", "dispatched", "blocked"}
FINAL_TASK = {"completed", "failed"}
WORKERLESS_KINDS = {"approval", "continuation", "security", "merge", "stall", "environment"}
HUMAN_CHECK = {"approval", "security", "merge"}
NO_SLOT_KINDS = {"verify-skip", "approval", "continuation", "security", "merge"}
# 예외(exempt) 항목이라도 pending 이면 슬롯을 쓰는 판단 게이트(gate/v1 게이트 종류 표)
JUDGMENT_KINDS = {"decision", "input", "review", "design"}
# 사람이 일부러 막아 둔 Task 의 result 코드. 답을 보내도 dispatched 로 되돌리지 않는다
HELD_RESULTS = {"hold", "inspect", "align-wait"}
GATE_FIELDS = ["id", "kind", "source", "item", "stage", "qid", "question_id", "task", "question", "options",
               "recommend", "outcomes", "card", "due", "round", "review_round", "origin", "context", "created_at",
               "status", "resolution", "resolved_at", "answered_at"]
DONE_FIRST = {"DONE": ("completed", "done"), "HANDOFF": ("completed", "handoff"),
              "DESIGN": ("completed", "design-stop"), "BLOCKED": ("failed", None), "FAILED": ("failed", None)}
RUN_ID_RE = re.compile(r"^run-[0-9]{8}-[0-9]{4}(-[0-9]+)?$")
STAGE_LINE_RE = re.compile(r"^STAGE: ([a-z][a-z-]*) (\S+)")
CARD_LINE_RE = re.compile(r"^(STAGE: |CARD [a-z_]+ \|)")


class BackendError(Exception):
    """연산 실패. code 는 backend/v1 종료 코드, error 는 ERROR= 값."""

    def __init__(self, code: int, error: str, reason: str = "", **extra):
        super().__init__(f"{error}: {reason}")
        self.code, self.error, self.reason, self.extra = code, error, reason, extra


# ---------------------------------------------------------------- 시각 · 세션

def _zone(prof: dict) -> datetime.tzinfo:
    name = (prof.get("time") or {}).get("zone", "local")
    if name == "local":
        return datetime.datetime.now().astimezone().tzinfo
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.datetime.now().astimezone().tzinfo


def now(prof: dict) -> datetime.datetime:
    tz = _zone(prof)
    fixed = os.environ.get("AW_NOW")
    if fixed:
        dt = datetime.datetime.fromisoformat(fixed)
        return (dt if dt.tzinfo else dt.replace(tzinfo=tz)).astimezone(tz)
    return datetime.datetime.now(tz).replace(microsecond=0)


def _iso(dt: datetime.datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _parse(value) -> datetime.datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def find_session(explicit: str | None, prof: dict) -> str | None:
    """이 세션 ID: 입력 → AW_SESSION → 세션 연산을 내는 오케스트레이터의 session_id() → 런타임 어댑터의 session_id()."""
    if explicit:
        return explicit
    if os.environ.get("AW_SESSION"):
        return os.environ["AW_SESSION"]
    kind = (prof.get("orchestrator") or {}).get("kind", "inline")
    if kind != "inline":
        from .session import orchestrator_session_module
        mod = orchestrator_session_module(kind)
        value = mod.session_id() if mod is not None and callable(getattr(mod, "session_id", None)) else None
        if value:
            return str(value)
    for name in (prof.get("runtime") or {}).get("targets") or []:
        try:
            mod = adapters.load_runtime(name)
        except Exception:  # noqa: BLE001 — 어댑터가 없으면 다음 후보
            continue
        fn = getattr(mod, "session_id", None) or getattr(mod, "current_session", None)
        if callable(fn):
            try:
                value = fn()
            except Exception:  # noqa: BLE001
                value = None
            if value:
                return str(value)
    return None


# ---------------------------------------------------------------- 결정 줄 → 게이트 필드

def _outcome_list(cell: str, count: int) -> list[str] | None:
    cell = cell.strip()
    if not cell or cell == "outcome: unstated":
        return None
    parts = re.split(r"\s/\s(?=[1-9]\s*→)", cell)
    found: dict[int, str] = {}
    for part in parts:
        m = re.match(r"^([1-9])\s*→\s*(.*)$", part.strip())
        if m:
            found[int(m.group(1))] = m.group(2).strip()
    if sorted(found) != list(range(1, count + 1)) or not all(found.values()):
        return None
    return [found[n] for n in range(1, count + 1)]


def is_launch_spec(spec: str) -> bool:
    """dispatch/v1 기동 명세(첫 줄 `ROUTE:`)인가."""
    lines = dispatch_contract._lead_trimmed(spec.splitlines())
    return bool(lines) and dispatch_contract.form_of(lines[0]) == "launch"


def with_task_line(spec: str, task: str) -> str:
    """기동 명세에 `TASK: <task>` 줄을 넣는다. 있으면 값을 바꾸고, 없으면 `KEY:` 줄 뒤(없으면 끝)에 넣는다."""
    lines = spec.splitlines()
    line = f"TASK: {task}"
    at = next((i for i, x in enumerate(lines) if re.match(r"^TASK:", x)), None)
    if at is not None:
        lines[at] = line
    else:
        key_at = next((i for i, x in enumerate(lines) if re.match(r"^KEY:", x)), None)
        if key_at is None:
            while lines and not lines[-1].strip():
                lines.pop()
            lines.append(line)
        else:
            lines.insert(key_at + 1, line)
    return "\n".join(lines) + "\n"


def split_question_file(text: str) -> tuple[str | None, list[str], str]:
    """질문 파일 → (카드 글 또는 None, 결정 줄 목록, 그 밖의 글)."""
    card_lines, decisions, other = [], [], []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("<!--"):
            continue
        if CARD_LINE_RE.match(s):
            card_lines.append(s)
        elif decision_contract.is_question_line(s):
            decisions.append(s[2:] if s.startswith("- ") else s)
        else:
            other.append(s)
    card = "\n".join(card_lines + decisions) if card_lines else None
    return card, decisions, " ".join(other)


# ---------------------------------------------------------------- 어댑터 고르기

# profile orchestrator.kind → (어디, 이름, 클래스). 구현이 있는 어댑터만 적는다.
# inline 은 도구가 없어 awf 패키지 안에, 도구를 부르는 어댑터는 adapters/orchestrator/<이름>/adapter.py 에 둔다
IMPLEMENTED = {"inline": ("package", "backend_inline", "InlineBackend"),
               "orca": ("adapter", "orca", "OrcaBackend")}


def backend_class(kind: str):
    """orchestrator.kind 의 백엔드 클래스. 구현이 없으면 None."""
    entry = IMPLEMENTED.get(kind)
    if entry is None:
        return None
    where, name, cls = entry
    if where == "package":
        module = importlib.import_module(f"{__package__}.{name}")
    else:
        try:
            module = adapters.load("orchestrator", name)
        except adapters.AdapterError:
            return None
    return getattr(module, cls)


def open_backend(prof: dict, session: str | None = None) -> "BackendBase":
    """profile 의 orchestrator.kind 로 백엔드를 연다. 구현이 없으면 `2 no-adapter`."""
    kind = (prof.get("orchestrator") or {}).get("kind", "inline")
    cls = backend_class(kind)
    if cls is None:
        raise BackendError(2, "no-adapter", f"orchestrator.kind {kind} 는 구현되지 않았다(구현된 것: {', '.join(sorted(IMPLEMENTED))})")
    return cls(prof, session)


# ---------------------------------------------------------------- 기반 클래스

class BackendBase:
    # liveness 가 alive 인 워커를 멈춤으로 보지 않는가. inline 은 같은 세션이 러너라 늘 alive 여서 거짓이다
    liveness_marks_stall = False

    def __init__(self, prof: dict, session: str | None = None):
        self.prof = prof
        self.session = session

    def owns_objective(self, objective: str) -> bool:
        """이 프로젝트의 Run 인가: objective 첫 낱말이 profile project.name 이다(backend/v1 Run 레코드)."""
        project = (self.prof.get("project") or {}).get("name", "")
        return not project or str(objective).split()[:1] == [project]

    # ------------------------------------------------------------ 공통

    def need_session(self) -> str:
        if not self.session:
            raise BackendError(2, "no-session", "이 세션 ID 를 모른다(--session 또는 AW_SESSION)")
        return self.session

    def now(self) -> str:
        return _iso(now(self.prof))

    def current_run_id(self, run: str | None = None) -> str | None:
        if run:
            self.run_json(run)
            return run
        if not self.session:
            return None
        cur = self.run_current()["RUN"]
        return None if cur == "none" else cur

    def run_list_open(self) -> list[dict]:
        rows = [r for r in self.run_open_counts() if r["open_tasks"] + r["pending_gates"] > 0]
        rows.sort(key=lambda r: r["latest_task"], reverse=True)
        rows.sort(key=lambda r: 0 if r["dispatched"] + r["ask_gates"] > 0 else 1)
        return rows

    # ------------------------------------------------------------ 게이트

    @staticmethod
    def gate_errors(rec: dict) -> list[str]:
        view = {k: v for k, v in rec.items() if k in GATE_FIELDS and not (v is None and k in (
            "qid", "question_id", "task", "recommend", "outcomes", "round", "review_round", "origin", "context",
            "answered_at"))}
        return gate_contract.validate_record(view)

    def build_gates(self, *, item: str, kind: str, text: str, qid: str | None = None, card: str | None = None,
                    due: str | None = None, stage: str | None = None, task: str | None = None,
                    round_: int | None = None, options: list[str] | None = None,
                    question_id: str | None = None, context: str | None = None) -> list[dict]:
        """질문 파일 글 → 게이트 필드 목록. 워커 kind 는 결정 줄마다 하나, 감독 kind 는 하나."""
        if kind not in gate_contract.KINDS:
            raise BackendError(2, "usage", f"kind 는 {sorted(gate_contract.KINDS)} 중 하나다")
        if context is not None and context not in gate_contract.CONTEXTS:
            raise BackendError(2, "usage", f"context 는 {sorted(gate_contract.CONTEXTS)} 중 하나다")
        if context is not None and kind not in gate_contract.CONTEXT_KINDS:
            raise BackendError(2, "usage", f"context 는 {' · '.join(sorted(gate_contract.CONTEXT_KINDS))} 게이트에만 준다")
        file_card, decisions, other = split_question_file(text)
        card = card or file_card
        if qid and not task:
            try:
                task = self.msg_get(qid).get("task")
            except BackendError:
                pass
        if task and not due:
            due = self.task_get(task).get("due")
        if not stage:
            m = STAGE_LINE_RE.match(card or "")
            if kind in gate_contract.FIXED_STAGE:
                stage = gate_contract.FIXED_STAGE[kind]
            elif m and m.group(1) in STAGES:
                stage = m.group(1)
            elif task and self.task_get(task).get("stage") in STAGES:
                stage = self.task_get(task)["stage"]
        if stage not in STAGES:
            raise BackendError(2, "usage", "게이트 stage 를 정하지 못했다(--stage)")
        source = "worker" if kind in gate_contract.WORKER_KINDS else "supervisor"
        base = {"kind": kind, "source": source, "item": item, "stage": stage, "card": card, "due": due,
                "task": task, "round": round_}
        if source == "supervisor":
            question = other or " ".join(decisions)
            if not question:
                raise BackendError(2, "usage", "질문 글이 없다")
            if question.split()[:2] != [kind, item]:
                question = f"{kind} {item} {question}"
            opts = options or gate_contract.fixed_options(kind, context)
            return [{**base, "question": question, "options": opts, "context": context}]
        rows = []
        marker = gate_contract.review_marker(card) if kind == "review" else {}
        for line in decisions:
            parsed = decision_contract.parse_question_line(line)
            if parsed is None:
                raise BackendError(2, "usage", f"결정 줄을 읽지 못했다: {line[:60]}")
            if question_id and parsed["id"] != question_id:
                continue
            errors = decision_contract.validate_question_line(line)
            q = parsed["question"]
            if parsed["id"].startswith("R-") and not parsed["cls"] and not parsed["unclassified"]:
                q = f"[unclassified] {q}"
                errors = [e for e in errors if "[class/severity]" not in e]
            if errors:
                raise BackendError(2, "invalid-question", "decision/v1 위반", violations=errors)
            opts = options or parsed["options"]
            row = {**base, "qid": qid, "question_id": parsed["id"],
                   "question": f"{kind} {item} {parsed['id']} {q} — 권장 {parsed['recommend']} — {parsed['rationale']}",
                   "options": opts, "recommend": parsed["recommend"],
                   "outcomes": _outcome_list(parsed["outcomes"], len(opts)), **marker}
            rows.append(row)
        if not rows:
            raise BackendError(2, "usage", "워커 게이트에는 decision/v1 질문 줄이 필요하다")
        return rows

    def _normalize_resolution(self, g: dict, answer: str) -> str:
        answer = answer.strip()
        opts = g.get("options") or []
        if g.get("source") == "supervisor" and answer.isdigit() and 1 <= int(answer) <= len(opts):
            return opts[int(answer) - 1]
        if g.get("source") == "worker" and answer in opts:
            return str(opts.index(answer) + 1)
        return answer

    def bundle_answer(self, g: dict) -> dict:
        """같은 묶음이 모두 풀렸으면 답 한 줄을 만든다."""
        if g.get("source") != "worker" or not g.get("qid"):
            return {"BUNDLE_DONE": "yes", "ANSWER": g.get("resolution", "")}
        members = self.gate_list(status="all", qid=g["qid"], all_runs=True)
        members.sort(key=lambda m: (str(m.get("created_at")), m["id"]))
        if any(m.get("status") != "resolved" for m in members):
            left = [m["id"] for m in members if m.get("status") != "resolved"]
            return {"BUNDLE_DONE": "no", "ANSWER": "", "PENDING": left, "QID": g["qid"]}
        answer = " / ".join(f"{m['question_id']}: {m['resolution']}" for m in members)
        return {"BUNDLE_DONE": "yes", "ANSWER": answer, "QID": g["qid"]}

    def gates_move_from(self, from_run: str) -> dict:
        to_run = self.current_run_id(None)
        if not to_run:
            raise BackendError(2, "no-run", "지금 Run 이 없다")
        self.run_json(from_run)
        moved, skipped = [], []
        for g in self.gate_list(run=from_run, status="pending"):
            if g.get("source") == "worker" or g.get("kind") not in WORKERLESS_KINDS:
                skipped.append(g["id"])
                continue
            moved.append(self.gate_move(g["id"], to_run)["GATE"])
        return {"MOVED": len(moved), "GATES": moved, "SKIPPED": skipped, "TO": to_run}

    # ------------------------------------------------------------ 인박스

    def _today(self) -> datetime.date:
        return now(self.prof).date()

    def rank(self, g: dict) -> int:
        due = g.get("due")
        days = int((self.prof.get("gates") or {}).get("due_soon_days", 1))
        if due:
            try:
                if datetime.date.fromisoformat(due) <= self._today() + datetime.timedelta(days=days):
                    return 0
            except ValueError:
                pass
        if g.get("source") == "worker" or g.get("kind") in ("environment", "stall"):
            return 1
        return 2

    def inbox(self, gates: list[dict]) -> list[list[dict]]:
        """pending 게이트 → 순위를 매긴 묶음 목록(묶음 안은 만든 시각 순)."""
        groups: dict[str, list[dict]] = {}
        for g in gates:
            key = g.get("qid") or g.get("task") or g["id"]
            groups.setdefault(key, []).append(g)
        far = "9999-12-31"

        def gkey(members: list[dict]):
            return (min(self.rank(m) for m in members), min((m.get("due") or far) for m in members),
                    min(str(m.get("created_at")) for m in members))

        ordered = sorted(groups.values(), key=gkey)
        return [sorted(m, key=lambda g: (str(g.get("created_at")), g["id"])) for m in ordered]

    def waiting(self, g: dict) -> str:
        created = _parse(g.get("created_at"))
        if not created:
            return "?"
        delta = now(self.prof) - created
        hours = int(delta.total_seconds() // 3600)
        text = f"{hours}h" if hours < 24 else f"{hours // 24}d"
        stale_days = int((self.prof.get("limits") or {}).get("gate_stale_days", 2))
        if delta >= datetime.timedelta(days=stale_days):
            text += " stale"
        return text

    # ------------------------------------------------------------ 판단 슬롯

    def slots(self, run: str | None = None) -> dict:
        """판단 슬롯 사용 수. 규칙의 원본은 gate/v1 게이트 종류 표(판단 슬롯 열)와 supervise routes.md 다.

        항목마다 가장 최근 러너 Task(analyze · run · direct) 하나만 본다. 인계 · 재시도로 대체된 옛 Task 는 세지 않는다.
        - 그 Task 가 예외가 아니고 ready · dispatched 거나, blocked 인데 슬롯을 쓰는 게이트를 기다리면(또는 게이트가 없으면) 쓴다.
        - 슬롯을 쓰는 kind 의 pending 게이트가 있으면 쓴다. 예외 항목은 판단 게이트(decision · input · review · design)만 센다.
        - WAITING 은 가장 최근 Task 가 pending 인 항목 수다.
        """
        run = self.current_run_id(run)
        tasks = self.task_list(run=run, all_runs=run is None)
        gates = self.gate_list(run=run, status="pending", all_runs=run is None)
        def order(t: dict) -> tuple:
            num = t["id"].rsplit("-", 1)[-1]
            return str(t.get("created_at")), int(num) if num.isdigit() else 0

        latest: dict[str, dict] = {}
        for t in tasks:
            if t.get("stage") not in WORKER_STAGES:
                continue
            cur = latest.get(t["item"])
            if cur is None or order(t) > order(cur):
                latest[t["item"]] = t
        exempt_items = {item for item, t in latest.items() if t.get("exempt")}
        gates_by_task: dict[str, list[dict]] = {}
        for g in gates:
            if g.get("task"):
                gates_by_task.setdefault(g["task"], []).append(g)
        used: set[str] = set()
        for item, t in latest.items():
            if t.get("exempt"):
                continue
            if t.get("status") in ("ready", "dispatched"):
                used.add(item)
            elif t.get("status") == "blocked":
                own = gates_by_task.get(t["id"], [])
                if not own or any(g.get("kind") not in NO_SLOT_KINDS for g in own):
                    used.add(item)
        for g in gates:
            kind = g.get("kind")
            if kind in NO_SLOT_KINDS:
                continue
            if g.get("item") in exempt_items and kind not in JUDGMENT_KINDS:
                continue
            used.add(g["item"])
        limit = int((self.prof.get("limits") or {}).get("judgment_slots", 5))
        waiting = sum(1 for t in latest.values() if t.get("status") == "pending")
        return {"USED": len(used), "LIMIT": limit, "FREE": max(0, limit - len(used)), "WAITING": waiting,
                "ITEMS": sorted(used), "RUN": run or "all"}

    # ------------------------------------------------------------ 어댑터가 구현하는 연산(backend/v1)

    # Run

    def run_json(self, run):
        """Run 레코드 하나. 없으면 `2 not-found`."""
        raise NotImplementedError

    def run_open(self, objective=None, *, title=None, force=False, op_key=None):
        """backend/v1 `run.open`."""
        raise NotImplementedError

    def run_use(self, run):
        """backend/v1 `run.use`."""
        raise NotImplementedError

    def run_current(self):
        """backend/v1 `run.current`."""
        raise NotImplementedError

    def run_generation(self, run):
        """backend/v1 `run.generation`."""
        raise NotImplementedError

    def run_open_counts(self, run=None):
        """backend/v1 `run.open_counts`. run 이 없으면 모든 Run. 이 프로젝트의 Run 만 보려면 호출자가 `owns_objective` 로 거른다."""
        raise NotImplementedError

    def run_list(self):
        """Run 목록(`aw run list`)."""
        raise NotImplementedError

    # Task

    def task_create(self, **fields):
        """backend/v1 `task.create`."""
        raise NotImplementedError

    def task_get(self, task):
        """Task 레코드 하나. 없으면 `2 not-found`."""
        raise NotImplementedError

    def task_update(self, task, *, status=None, result=None):
        """backend/v1 `task.update`."""
        raise NotImplementedError

    def task_list(self, *, run=None, status=None, item=None, stage=None, all_runs=False):
        """backend/v1 `task.list`. all_runs 면 Run 을 가리지 않는다."""
        raise NotImplementedError

    # 워커

    def worker_start(self, task, *, op_key=None):
        """backend/v1 `worker.start`."""
        raise NotImplementedError

    def worker_show(self, *, worker=None, task=None):
        """backend/v1 `worker.show`. `liveness` · `last_activity` 를 붙인다."""
        raise NotImplementedError

    def worker_list(self, run=None):
        """backend/v1 `worker.list`. `liveness` · `last_activity` 를 붙인다."""
        raise NotImplementedError

    def worker_release(self, worker):
        """backend/v1 `worker.release`."""
        raise NotImplementedError

    def worker_read(self, worker, lines=80):
        """backend/v1 `worker.read`."""
        raise NotImplementedError

    # 메시지

    def msg_get(self, msg):
        """메시지 레코드 하나(질문 · 답 · 후속 · 완료). 없으면 `2 not-found`."""
        raise NotImplementedError

    def msg_ask(self, body, *, task=None, frm=None):
        """backend/v1 `msg.ask`."""
        raise NotImplementedError

    def msg_reply(self, thread, body):
        """backend/v1 `msg.reply`."""
        raise NotImplementedError

    def msg_send(self, body, *, task=None, to=None, subject=None):
        """backend/v1 `msg.send`."""
        raise NotImplementedError

    def msg_inbox(self, *, run=None, to="coordinator", include_handled=True, mark_handled=False, since=None,
                  limit=None, all_runs=False):
        """backend/v1 `msg.inbox`."""
        raise NotImplementedError

    def msg_worker_done(self, body, *, task=None, frm=None, outcome=None):
        """backend/v1 `msg.worker_done`."""
        raise NotImplementedError

    # 게이트

    def gate_create(self, fields, *, run=None, op_key=None):
        """backend/v1 `gate.create`."""
        raise NotImplementedError

    def gate_list(self, *, run=None, status="pending", item=None, qid=None, kind=None, all_runs=False):
        """backend/v1 `gate.list`. all_runs 면 Run 을 가리지 않는다."""
        raise NotImplementedError

    def gate_resolve(self, gate, resolution):
        """backend/v1 `gate.resolve`. 출력에 `bundle_answer` 를 더한다."""
        raise NotImplementedError

    def gate_move(self, gate, to_run):
        """backend/v1 `gate.move`."""
        raise NotImplementedError
