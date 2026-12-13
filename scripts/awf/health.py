"""생존 감시(aw health): 백엔드 · 작업 항목 실행 상태 · 전달물 상태를 읽고 발견 줄을 만든다.

규칙의 원본은 skills/supervise/references/health.md 와 backend/v1 규칙 10 이다.
부르는 연산: `run.open_counts` · `task.list` · `gate.list` · `worker.list` · `msg.inbox`(코디네이터 메일함과 워커 메일함).
만들기 · 바꾸기 연산은 부르지 않는다. 그래서 어느 백엔드(inline · orca)에서도 같은 규칙으로 판정한다.

| 발견 | 조건 |
| --- | --- |
| STALLED <task> | 러너 Task 가 dispatched 이고, 답을 기다리는 질문이 없고, 마지막 활동이 limits.stall_grace_min 보다 오래됐다. 백엔드가 liveness 로 멈춤을 가르면(liveness_marks_stall) alive 워커는 뺀다 |
| UNGATED_ASK <qid> | 질문에 게이트도 답도 없고, 질문한 지 limits.ask_grace_min 이 지났다 |
| ANSWER_UNSENT <gate> | 질문 묶음의 게이트가 모두 풀렸는데 답을 보내지 않았다(줄의 ID 는 묶음의 첫 게이트) |
| MERGED_OPEN <task> | Task 가 다루는 전달물이 머지됐는데 Task 가 열려 있다 |
| CLOSED_OPEN <task> | Task 가 다루는 전달물이 머지 없이 닫혔는데 Task 가 열려 있다 |
| FOLLOWUP_MISSING <task> | 작업 항목은 끝나지 않았고 마지막 러너는 종료됐는데 다음 Task 나 pending 게이트가 없다 |

감시(watch): interval 마다 check 를 돌리고, 처음 보는 발견이 나오면 그 줄과 `HEALTH_WATCH=found` 를 내고 끝난다.
감독은 감시를 백그라운드로 띄우고 턴을 끝낸다. 감시가 끝나면 감독 세션이 깨어난다.
- 이미 알린 발견은 `<state_dir>/health/seen.json` 에 적고 다시 알리지 않는다(키 `<발견> <ID>`).
- 감시는 프로젝트마다 하나다(`<state_dir>/health/watch.pid`). 새 감시가 옛 감시에 SIGTERM 을 보내고, 옛 감시는 `replaced` 로 끝난다.
- 끝 줄: found · timeout(max_minutes) · replaced · terminated(다른 신호) · not-coordinator(시작 때 코디네이터였던 Run 이
  바뀜, 인계로 새 세션이 넘겨받았다) · error(읽기 실패 3번 연속 또는 예상 못 한 오류).
"""

from __future__ import annotations

import datetime
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import backend_base as bb
from . import board_decisions, fsutil, state
from .tracker_base import open_tracker, TrackerError

FINDING_KINDS = ("BOARD_DECISION", "STALLED", "UNGATED_ASK", "ANSWER_UNSENT", "MERGED_OPEN", "CLOSED_OPEN",
                 "CHANGE_UNCHECKED", "FOLLOWUP_MISSING")
CHANGE_GATE_KINDS = {"security", "merge"}
DEFAULT_GRACE = {"stall_grace_min": 20, "ask_grace_min": 10}


def _minutes(prof: dict, key: str) -> int:
    return int((prof.get("limits") or {}).get(key, DEFAULT_GRACE[key]))


def _older(now: datetime.datetime, stamp, minutes: int) -> bool:
    at = bb._parse(stamp)
    return at is not None and now - at > datetime.timedelta(minutes=minutes)


def _change_of(task: dict, gates: list[dict]) -> tuple[str | None, str | None]:
    """Task 가 다루는 전달물: Task 의 change 필드, 없으면 그 Task 의 security · merge 게이트 질문 머리."""
    if task.get("change"):
        return task["change"], None
    for g in gates:
        if g.get("task") != task["id"] or g.get("kind") not in CHANGE_GATE_KINDS:
            continue
        words = str(g.get("question", "")).split()
        if len(words) >= 3 and words[2] != "—":
            return words[2], g["id"]
    return None, None


def _missing_followups(prof: dict, tasks: list[dict], pending: list[dict], task_by_id: dict) -> list[dict]:
    latest = {}
    covered = {g.get("item") for g in pending}
    for task in sorted(tasks, key=lambda t: (str(t.get("created_at", "")), t["id"])):
        item = task.get("item")
        if task.get("stage") in bb.WORKER_STAGES:
            latest[item] = task
            if task.get("status") in bb.OPEN_TASK:
                covered.add(item)
        elif task.get("status") == "blocked":
            result = str(task.get("result") or "").split(" — ", 1)[0]
            if result in bb.HELD_RESULTS:
                covered.add(item)

    findings = []
    for item in state.list_states(prof) if latest else []:
        if not isinstance(item, dict) or item.get("status") not in ("active", "waiting", "blocked", "failed"):
            continue
        key = item.get("key")
        if not isinstance(key, str) or key in covered or item.get("stage") == "done":
            continue
        task = latest.get(key)
        if task is None or task.get("status") not in bb.FINAL_TASK:
            continue
        owner = item.get("owner")
        if owner is not None:
            run_key = owner.get("run_key") if isinstance(owner, dict) else None
            claimed = task_by_id.get(run_key) if isinstance(run_key, str) else None
            if not claimed or claimed.get("item") != key or claimed.get("status") not in bb.FINAL_TASK:
                continue
        findings.append({"kind": "FOLLOWUP_MISSING", "id": task["id"], "item": key, "run": task["run"],
                         "stage": item.get("stage"), "status": item["status"]})
    return findings


class _Changes:
    """한 번의 점검에서 전달물마다 한 번만 조회한다."""

    def __init__(self, prof: dict):
        self.prof = prof
        self.unchecked: list[str] = []
        self.cache: dict[str, dict | None] = {}

    def state(self, change: str) -> dict | None:
        if change not in self.cache:
            try:
                status = open_tracker(self.prof).change_status(change)
            except (TrackerError, OSError):
                status = {}
            if status.get("STATE") not in ("open", "closed", "merged"):
                self.unchecked.append(change)
            self.cache[change] = status or None
        return self.cache[change]


def check(prof: dict, backend: bb.BackendBase | None = None) -> dict:
    """발견 목록과 끝 줄 값. {"findings": [...], "health": "ok"|"findings", "count": n, "unchecked": [...]}."""
    b = backend or bb.open_backend(prof, None)
    now = bb.now(prof)
    runs = [r["run"] for r in b.run_open_counts() if b.owns_objective(r.get("objective", ""))]

    tasks, gates, asks, msgs, workers = [], [], [], [], []
    for run in runs:
        tasks += b.task_list(run=run)
        gates += b.gate_list(run=run, status="all")
        run_workers = b.worker_list(run=run)
        workers += run_workers
        run_asks = []
        for m in b.msg_inbox(run=run, to="coordinator"):
            (run_asks if m.get("type") == "question" else msgs).append(m)
        asks += run_asks
        # 답은 질문한 워커에게 간다. 워커 기록을 읽지 못해도 답을 놓치지 않게 질문의 from 도 메일함으로 본다
        for to in sorted({w["id"] for w in run_workers} | {a["from"] for a in run_asks if a.get("from")}):
            msgs += b.msg_inbox(run=run, to=to)
    # 게이트를 ID 순으로 둔다. _change_of 가 조건에 맞는 첫 게이트를 고르므로 순서가 결과를 정한다
    gates.sort(key=lambda g: g["id"])
    task_by_id = {t["id"]: t for t in tasks}
    replied = {m.get("thread") for m in msgs if m.get("type") == "reply"}
    gated = {g.get("qid") for g in gates if g.get("qid")}
    findings: list[dict] = []

    # STALLED
    stall_min = _minutes(prof, "stall_grace_min")
    for t in sorted(tasks, key=lambda x: x["id"]):
        if t.get("status") != "dispatched" or t.get("stage") not in bb.WORKER_STAGES:
            continue
        ws = sorted((w for w in workers if w.get("task") == t["id"]), key=lambda w: (str(w.get("started_at")), w["id"]))
        worker = ws[-1] if ws else None
        if worker and any(a.get("from") == worker["id"] and a["id"] not in replied for a in asks):
            continue
        if worker:
            last, liveness = worker.get("last_activity"), worker.get("liveness")
            if liveness == "alive" and getattr(b, "liveness_marks_stall", False):
                continue
        else:
            last, liveness = t.get("created_at"), "missing"
        if _older(now, last, stall_min):
            findings.append({"kind": "STALLED", "id": t["id"], "item": t.get("item"), "run": t.get("run"),
                             "worker": worker["id"] if worker else "-", "liveness": liveness, "last": last,
                             "retry_of": t.get("retry_of") or "-"})

    # UNGATED_ASK
    ask_min = _minutes(prof, "ask_grace_min")
    for a in sorted(asks, key=lambda x: x["id"]):
        task = task_by_id.get(a.get("task") or "", {})
        if a["id"] in replied or a["id"] in gated or task.get("status") in bb.FINAL_TASK:
            continue
        if _older(now, a.get("created_at"), ask_min):
            findings.append({"kind": "UNGATED_ASK", "id": a["id"], "item": a.get("item"), "run": a.get("run"),
                             "task": a.get("task") or "-", "since": a.get("created_at")})

    # ANSWER_UNSENT
    bundles: dict[str, list[dict]] = {}
    for g in gates:
        if g.get("source") == "worker" and g.get("qid"):
            bundles.setdefault(g["qid"], []).append(g)
    for qid in sorted(bundles):
        members = sorted(bundles[qid], key=lambda g: (str(g.get("created_at")), g["id"]))
        if any(g.get("status") != "resolved" for g in members) or any(g.get("answered_at") for g in members):
            continue
        task = task_by_id.get(members[0].get("task") or "", {})
        if qid in replied or task.get("status") in bb.FINAL_TASK:
            continue
        findings.append({"kind": "ANSWER_UNSENT", "id": members[0]["id"], "qid": qid, "item": members[0].get("item"),
                         "run": members[0].get("run"), "task": members[0].get("task") or "-",
                         "gates": ",".join(g["id"] for g in members),
                         "resolved_at": max(str(g.get("resolved_at")) for g in members)})

    # MERGED_OPEN · CLOSED_OPEN
    changes = _Changes(prof)
    pending = [g for g in gates if g.get("status") == "pending"]
    for t in sorted(tasks, key=lambda x: x["id"]):
        if t.get("status") not in bb.OPEN_TASK:
            continue
        change, gate = _change_of(t, pending)
        if not change:
            continue
        st = changes.state(change)
        if not st or st.get("STATE") not in ("merged", "closed"):
            continue
        kind = "MERGED_OPEN" if st["STATE"] == "merged" else "CLOSED_OPEN"
        findings.append({"kind": kind, "id": t["id"], "item": t.get("item"), "run": t.get("run"),
                         "change": change, "gate": gate or "-", "merged_at": st.get("MERGED_AT") or "-"})

    findings.extend({"kind": "CHANGE_UNCHECKED", "id": change} for change in changes.unchecked)
    findings.extend(_missing_followups(prof, tasks, pending, task_by_id))
    for run in runs:
        for request in board_decisions.pending(prof, run):
            findings.append({"kind": "BOARD_DECISION", "id": request["id"], "run": run, "gate": request["gate"]})
    findings.sort(key=lambda f: FINDING_KINDS.index(f["kind"]))
    return {"findings": findings, "health": "findings" if findings else "ok", "count": len(findings),
            "unchecked": changes.unchecked}


def line(f: dict) -> str:
    """발견 줄: `<발견> <ID> key=value …`."""
    rest = " ".join(f"{k}={v if v not in (None, '') else '-'}" for k, v in f.items() if k not in ("kind", "id"))
    return f"{f['kind']} {f['id']} {rest}".rstrip()


# ---------------------------------------------------------------- 감시

WATCH_END = ("found", "timeout", "replaced", "terminated", "not-coordinator", "error")
DEFAULT_INTERVAL_S = 300  # profile limits.watch_interval_s 기본값과 같다
DEFAULT_MAX_MINUTES = 115  # limits.watch_max_min. 런타임의 백그라운드 명령 상한(2시간) 안


def watch_dir(prof: dict) -> Path:
    return Path(prof["paths"]["state_dir"]) / "health"


def finding_key(f: dict) -> str:
    return f"{f['kind']} {f['id']}"


def load_seen(prof: dict) -> dict:
    try:
        data = fsutil.read_json(watch_dir(prof) / "seen.json")
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_seen(prof: dict, seen: dict) -> None:
    fsutil.write_json(watch_dir(prof) / "seen.json", seen)


def read_pid(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def looks_like_watch(command: str) -> bool:
    """ps 명령줄이 python 으로 aw health --watch 를 실행한 것인가. macOS 의 python 은 `…/Python.app/…/Python` 으로 보인다."""
    toks = command.split()
    return bool(toks) and os.path.basename(toks[0]).lower().startswith("python") and "health" in toks \
        and "--watch" in toks and any(os.path.basename(t) in ("aw", "aw.py") for t in toks)


def is_watch_process(pid: int) -> bool:
    """그 pid 가 aw health --watch 프로세스인가. 그 글자를 품은 셸 · 다른 프로세스는 건드리지 않는다."""
    try:
        cmd = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return looks_like_watch(cmd)


def take_lock(prof: dict, is_watch=is_watch_process) -> Path:
    path = watch_dir(prof) / "watch.pid"
    path.parent.mkdir(parents=True, exist_ok=True)
    old = read_pid(path)
    path.write_text(str(os.getpid()), encoding="utf-8")  # 먼저 내 pid 를 쓴다. 옛 감시는 이 파일을 보고 replaced 로 끝난다
    if old and old != os.getpid() and is_watch(old):
        try:
            os.kill(old, signal.SIGTERM)
        except OSError:
            pass
    return path


def release_lock(path: Path) -> None:
    if read_pid(path) == os.getpid():
        try:
            path.unlink()
        except OSError:
            pass


def watch(prof: dict, make_backend, *, interval: int = DEFAULT_INTERVAL_S, max_minutes: int = DEFAULT_MAX_MINUTES,
          coordinator_check: bool = True, out=print, sleep=time.sleep, clock=time.monotonic,
          is_watch=is_watch_process) -> str:
    """감시. 끝 줄 `HEALTH_WATCH=<값>` 을 내고 그 값을 돌려준다. make_backend 는 점검마다 새 백엔드를 만든다(읽기 캐시를 비우려고)."""
    lock = take_lock(prof, is_watch)

    def end(value: str) -> str:
        out(f"HEALTH_WATCH={value}")
        sys.stdout.flush()
        return value

    def on_signal(*_):
        holder = read_pid(lock)
        end("replaced" if holder and holder != os.getpid() else "terminated")
        release_lock(lock)
        sys.exit(0)

    old_handlers = {}
    for sig in (signal.SIGTERM, signal.SIGHUP):
        try:
            old_handlers[sig] = signal.signal(sig, on_signal)
        except ValueError:  # 주 스레드가 아니면(시험) 신호를 걸지 않는다
            pass
    try:
        start_run = None
        if coordinator_check:
            try:
                start_run = make_backend().run_current().get("RUN")
            except bb.BackendError:
                start_run = None
            if start_run in (None, "", "none"):
                start_run = None
        deadline = clock() + max_minutes * 60
        errors = 0
        while True:
            try:
                b = make_backend()
                if start_run and b.run_current().get("RUN") != start_run:
                    return end("not-coordinator")
                result = check(prof, b)
                errors = 0
            except bb.BackendError as exc:
                errors += 1
                print(f"health: {exc}", file=sys.stderr, flush=True)
                if errors >= 3:
                    return end(f"error {str(exc)[:200]}")
                result = {"findings": []}
            seen = load_seen(prof)
            new = [f for f in result["findings"] if finding_key(f) not in seen]
            if new:
                stamp = bb.now(prof).isoformat(timespec="seconds")
                for f in new:
                    out(line(f))
                    seen[finding_key(f)] = stamp
                save_seen(prof, seen)
                return end("found")
            if clock() + interval > deadline:
                return end("timeout")
            sleep(interval)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — 어떤 오류든 끝 줄을 남긴다(감독이 다시 띄운다)
        return end(f"error {type(exc).__name__}: {str(exc)[:200]}")
    finally:
        release_lock(lock)
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
