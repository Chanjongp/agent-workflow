"""inline 오케스트레이터 어댑터(backend/v1): Run · Task · 워커 · 메시지 · 게이트를 state_dir 의 JSON 파일로 둔다.

설계: adapters/orchestrator/inline/README.md. 계약: contracts/backend/v1/README.md · contracts/gate/v1/README.md.
저장 방식과 무관한 로직(게이트 묶음 · 인박스 순위 · 판단 슬롯)과 상수 · 도우미는 awf.backend_base 에 있다.
"""

from __future__ import annotations

import contextlib
import datetime
import json
import re
from pathlib import Path

from . import fsutil
from .backend_base import (DONE_FIRST, FINAL_TASK, GATE_FIELDS, GATE_STAGES, HELD_RESULTS, KINDS, OPEN_TASK,
                           TASK_STATUSES, WORKER_STAGES, WORKERLESS_KINDS, BackendBase, BackendError,
                           is_launch_spec, now, with_task_line)
from .contracts import dispatch as dispatch_contract


class InlineBackend(BackendBase):
    def __init__(self, prof: dict, session: str | None = None):
        super().__init__(prof, session)
        self.runs_dir = Path(prof["paths"]["state_dir"]) / "runs"

    # ------------------------------------------------------------ 공통

    def _run_dirs(self) -> list[Path]:
        if not self.runs_dir.is_dir():
            return []
        return sorted(p for p in self.runs_dir.iterdir() if p.is_dir() and (p / "run.json").exists())

    def _find(self, rid: str) -> Path:
        prefix = rid.split("-", 1)[0]
        folder = KINDS.get(prefix)
        if folder is None:
            raise BackendError(2, "bad-id", f"모르는 ID 꼴: {rid}")
        for run in self._run_dirs():
            p = run / folder / f"{rid}.json"
            if p.exists():
                return p
        raise BackendError(2, "not-found", f"{rid} 가 없다")

    def _load(self, rid: str) -> dict:
        try:
            return fsutil.read_json(self._find(rid))
        except (OSError, json.JSONDecodeError) as exc:
            raise BackendError(1, "source", f"{rid} 를 읽지 못했다: {exc}") from exc

    def _records(self, run: str | None, folder: str, prefix: str) -> list[dict]:
        runs = [self.runs_dir / run] if run else self._run_dirs()
        out = []
        for r in runs:
            for f in sorted((r / folder).glob(f"{prefix}-*.json")):
                try:
                    out.append(fsutil.read_json(f))
                except (OSError, json.JSONDecodeError):
                    continue
        return out

    def _new_id(self, kind: str) -> str:
        folder = KINDS[kind]

        def scan() -> int:
            nums = [int(m.group(1)) for p in self.runs_dir.glob(f"*/{folder}/{kind}-*.json")
                    if (m := re.match(rf"{kind}-([0-9]+)\.json$", p.name))]
            return max(nums, default=0)

        return f"{kind}-{fsutil.next_number(self.runs_dir / '.seq', kind, scan):04d}"

    def _create(self, kind: str, run: str, data: dict, finalize=None) -> dict:
        for _ in range(5):
            rid = self._new_id(kind)
            rec = {"version": 1, "id": rid, **data}
            if finalize:
                rec = finalize(rec)
            try:
                fsutil.create_exclusive(self.runs_dir / run / KINDS[kind] / f"{rid}.json",
                                        json.dumps(rec, ensure_ascii=False, indent=2) + "\n")
                return rec
            except FileExistsError:
                continue
        raise BackendError(1, "source", f"{kind} ID 를 받지 못했다")

    @contextlib.contextmanager
    def _lock(self, rid_or_path):
        path = rid_or_path if isinstance(rid_or_path, Path) else self._find(rid_or_path)
        try:
            with fsutil.file_lock(path):
                yield
        except fsutil.LockTimeout as exc:
            raise BackendError(1, "lock-timeout", str(exc)) from exc

    # ------------------------------------------------------------ Run

    def run_json(self, run: str) -> dict:
        p = self.runs_dir / run / "run.json"
        if not p.exists():
            raise BackendError(2, "not-found", f"Run {run} 가 없다")
        return fsutil.read_json(p)

    def run_open(self, objective: str | None = None, *, title: str | None = None, force: bool = False,
                 op_key: str | None = None) -> dict:
        session = self.need_session()
        if op_key:
            for r in self._run_dirs():
                data = fsutil.read_json(r / "run.json")
                if data.get("op_key") == op_key:
                    return {"RUN": data["id"], "GENERATION": data.get("generation", 1), "EXISTING": "yes"}
        if (self.prof.get("limits") or {}).get("one_orchestrator_per_repo", True) and not force:
            for row in self.run_list_open():
                coord = (self.run_json(row["run"]).get("coordinator") or {}).get("session")
                if coord != session:
                    raise BackendError(3, "other-run", f"다른 세션이 맡은 열린 Run {row['run']} 가 있다", RUN=row["run"])
        project = (self.prof.get("project") or {}).get("name", "")
        objective = objective or " ".join(x for x in (project, title or "") if x).strip() or project
        if project and (not objective.split() or objective.split()[0] != project):
            objective = f"{project} {objective}"
        stamp = now(self.prof).strftime("%Y%m%d-%H%M")
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        n = 1
        while True:
            rid = f"run-{stamp}" + ("" if n == 1 else f"-{n}")
            try:
                (self.runs_dir / rid).mkdir()
                break
            except FileExistsError:
                n += 1
        at = self.now()
        data = {"version": 1, "id": rid, "objective": objective, "created_at": at,
                "coordinator": {"session": session, "since": at}, "generation": 1, "op_key": op_key}
        fsutil.write_json(self.runs_dir / rid / "run.json", data)
        return {"RUN": rid, "GENERATION": 1}

    def run_use(self, run: str) -> dict:
        session = self.need_session()
        path = self.runs_dir / run / "run.json"
        if not path.exists():
            raise BackendError(2, "not-found", f"Run {run} 가 없다")
        with self._lock(path):
            data = fsutil.read_json(path)
            previous = (data.get("coordinator") or {}).get("session") or ""
            data["coordinator"] = {"session": session, "since": self.now()}
            data["generation"] = int(data.get("generation") or 0) + 1
            fsutil.write_json(path, data)
        return {"RUN": run, "GENERATION": data["generation"], "PREVIOUS": previous}

    def run_current(self) -> dict:
        session = self.need_session()
        best = None
        for r in self._run_dirs():
            try:
                data = fsutil.read_json(r / "run.json")
            except (OSError, json.JSONDecodeError) as exc:
                raise BackendError(1, "source", f"Run 을 읽지 못했다: {exc}") from exc
            coord = data.get("coordinator") or {}
            if coord.get("session") == session and (best is None or str(coord.get("since")) > str(best[0])):
                best = (coord.get("since"), data)
        if best is None:
            return {"RUN": "none", "GENERATION": ""}
        return {"RUN": best[1]["id"], "GENERATION": best[1].get("generation", "")}

    def run_generation(self, run: str) -> dict:
        data = self.run_json(run)
        return {"GENERATION": data.get("generation", ""),
                "COORDINATOR": (data.get("coordinator") or {}).get("session", "")}

    def run_open_counts(self, run: str | None = None) -> list[dict]:
        out = []
        for r in ([self.runs_dir / run] if run else self._run_dirs()):
            data = fsutil.read_json(r / "run.json")
            tasks = self._records(r.name, "tasks", "task")
            gates = [g for g in self._records(r.name, "gates", "gate") if g.get("status") == "pending"]
            open_tasks = [t for t in tasks if t.get("status") in OPEN_TASK]
            out.append({
                "run": r.name, "objective": data.get("objective", ""),
                "open_tasks": len(open_tasks),
                "dispatched": sum(1 for t in tasks if t.get("status") == "dispatched"),
                "pending_gates": len(gates),
                "ask_gates": sum(1 for g in gates if g.get("source") == "worker"),
                "latest_task": max((t.get("created_at", "") for t in tasks), default=""),
            })
        return out

    def run_list(self) -> list[dict]:
        counts = {r["run"]: r for r in self.run_open_counts()}
        out = []
        for r in self._run_dirs():
            data = fsutil.read_json(r / "run.json")
            c = counts.get(r.name, {})
            out.append({"run": r.name, "objective": data.get("objective", ""),
                        "coordinator": (data.get("coordinator") or {}).get("session", ""),
                        "generation": data.get("generation", ""), "open_tasks": c.get("open_tasks", 0),
                        "pending_gates": c.get("pending_gates", 0), "mine": (data.get("coordinator") or {})
                        .get("session") == self.session and bool(self.session)})
        return out

    # ------------------------------------------------------------ Task

    def task_create(self, *, item: str, stage: str, title: str | None = None, spec: str = "",
                    run: str | None = None, status: str | None = None, exempt: bool = False,
                    due: str | None = None, handoff_n: int = 0, retry_of: str | None = None,
                    plan_round: int | None = None, change: str | None = None, op_key: str | None = None,
                    moved_from: str | None = None) -> dict:
        run = self.current_run_id(run)
        if not run:
            raise BackendError(2, "no-run", "지금 Run 이 없다(run open 또는 --run)")
        if stage not in WORKER_STAGES | GATE_STAGES:
            raise BackendError(2, "usage", f"stage 는 {sorted(WORKER_STAGES | GATE_STAGES)} 중 하나다")
        status = status or ("ready" if stage in WORKER_STAGES else "blocked")
        if status not in ("ready", "pending", "blocked"):
            raise BackendError(2, "usage", "만들 때 status 는 ready · pending · blocked 중 하나다")
        if due:
            try:
                datetime.date.fromisoformat(due)
            except ValueError as exc:
                raise BackendError(2, "usage", f"due {due} 는 YYYY-MM-DD 가 아니다") from exc
        if op_key:
            for t in self._records(None, "tasks", "task"):
                if t.get("op_key") == op_key:
                    return {"TASK": t["id"], "EXISTING": "yes"}
        launch = bool(spec) and is_launch_spec(spec)
        finalize = None
        if launch:
            errors = dispatch_contract.validate(with_task_line(spec, "task-0000"))
            if errors:
                raise BackendError(2, "invalid-spec", "dispatch/v1 기동 명세 위반", violations=errors)
            m = re.search(r"^EXEMPT: (yes|no)\s*$", spec, re.M)
            if m and m.group(1) == "no" and exempt:
                raise BackendError(2, "usage", "--exempt 와 기동 명세 EXEMPT: no 가 다르다")
            exempt = exempt or bool(m and m.group(1) == "yes")

            def finalize(rec: dict) -> dict:
                rec["spec"] = with_task_line(spec, rec["id"])
                return rec
        at = self.now()
        data = {"run": run, "title": title or item, "item": item, "stage": stage, "status": status,
                "exempt": bool(exempt) and stage in WORKER_STAGES, "due": due, "handoff_n": int(handoff_n or 0),
                "retry_of": retry_of, "plan_round": plan_round, "change": change, "spec": spec,
                "created_at": at, "updated_at": at, "op_key": op_key}
        if moved_from:
            data["moved_from"] = moved_from
        rec = self._create("task", run, data, finalize)
        return {"TASK": rec["id"]}

    def task_get(self, task: str) -> dict:
        return self._load(task)

    def task_update(self, task: str, *, status: str | None = None, result: str | None = None) -> dict:
        if status is None and result is None:
            raise BackendError(2, "usage", "status 나 result 를 준다")
        if status is not None and status not in TASK_STATUSES:
            raise BackendError(2, "usage", f"status 는 {sorted(TASK_STATUSES)} 중 하나다")
        path = self._find(task)
        with self._lock(path):
            data = fsutil.read_json(path)
            if data.get("status") in FINAL_TASK and status is not None and status != data.get("status"):
                raise BackendError(3, "final", f"끝난 Task({data.get('status')})의 status 는 바꾸지 않는다")
            if status is not None:
                data["status"] = status
            if result is not None:
                data["result"] = result
            data["updated_at"] = self.now()
            fsutil.write_json(path, data)
        return {"TASK": task, "STATUS": data["status"]}

    def task_list(self, *, run: str | None = None, status: str | None = None, item: str | None = None,
                  stage: str | None = None, all_runs: bool = False) -> list[dict]:
        run = None if all_runs else self.current_run_id(run)
        if not run and not all_runs and self.session:
            return []
        statuses = set(status.split(",")) if status else None
        out = []
        for t in self._records(run, "tasks", "task"):
            if statuses and t.get("status") not in statuses:
                continue
            if item and t.get("item") != item:
                continue
            if stage and t.get("stage") != stage:
                continue
            out.append(t)
        return sorted(out, key=lambda t: t["id"])

    # ------------------------------------------------------------ 워커

    def liveness(self, worker: dict) -> str:
        try:
            if worker.get("state") == "done":
                return "exited"
            run = self.run_json(worker["run"])
        except (BackendError, OSError, json.JSONDecodeError, KeyError):
            return "unknown"
        coord = (run.get("coordinator") or {}).get("session")
        if coord == worker.get("session") and run.get("generation") == worker.get("generation_at_start"):
            return "alive"
        return "exited"

    def _workers(self, *, task: str | None = None, run: str | None = None) -> list[dict]:
        ws = [w for w in self._records(run, "workers", "wrk") if task is None or w.get("task") == task]
        return sorted(ws, key=lambda w: (str(w.get("started_at")), w["id"]))

    def _with_liveness(self, w: dict) -> dict:
        out = dict(w)
        out["liveness"] = self.liveness(w)
        times = [w.get("started_at")]
        for m in self._records(w.get("run"), "messages", "msg") + self._records(w.get("run"), "messages", "ask"):
            if m.get("auto"):
                continue
            if (m.get("to") == w["id"] and m.get("type") in ("reply", "message")) or \
                    (m.get("from") == w["id"] and m.get("type") == "question"):
                times.append(m.get("created_at"))
        out["last_activity"] = max((t for t in times if t), default=None)
        return out

    def worker_start(self, task: str, *, op_key: str | None = None) -> dict:
        session = self.need_session()
        path = self._find(task)
        with self._lock(path):
            t = fsutil.read_json(path)
            if t.get("stage") not in WORKER_STAGES:
                raise BackendError(4, "no-worker-stage", f"stage {t.get('stage')} Task 에는 워커를 띄우지 않는다")
            if t.get("status") in FINAL_TASK:
                raise BackendError(3, "final", f"끝난 Task({t.get('status')})다")
            workers = self._workers(task=task)
            if op_key:
                same = [w for w in workers if w.get("op_key") == op_key]
                if same:
                    w = same[-1]
                    return {"WORKER": w["id"], "TASK": task, "STARTED_AT": w["started_at"], "RUN_HERE": "yes",
                            "EXISTING": "yes"}
            if t.get("status") == "dispatched" and workers and self.liveness(workers[-1]) == "alive":
                raise BackendError(3, "busy", f"{task} 에 살아 있는 워커 {workers[-1]['id']} 가 있다")
            run = self.run_json(t["run"])
            at = self.now()
            w = self._create("wrk", t["run"], {
                "task": task, "run": t["run"], "session": session,
                "generation_at_start": run.get("generation"), "started_at": at, "state": "running",
                "ended_at": None, "outcome": None, "released": False, "op_key": op_key})
            t["status"], t["updated_at"] = "dispatched", at
            fsutil.write_json(path, t)
        return {"WORKER": w["id"], "TASK": task, "STARTED_AT": at, "RUN_HERE": "yes"}

    def worker_show(self, *, worker: str | None = None, task: str | None = None) -> dict:
        if worker:
            return self._with_liveness(self._load(worker))
        if not task:
            raise BackendError(2, "usage", "worker 나 task 를 준다")
        self._find(task)
        ws = self._workers(task=task)
        if not ws:
            return {"task": task, "worker": None, "liveness": "missing"}
        return self._with_liveness(ws[-1])

    def worker_list(self, run: str | None = None) -> list[dict]:
        run = self.current_run_id(run)
        return [self._with_liveness(w) for w in self._workers(run=run)]

    def worker_release(self, worker: str) -> dict:
        path = self._find(worker)
        with self._lock(path):
            w = fsutil.read_json(path)
            if w.get("released"):
                return {"RELEASED": "already"}
            w["released"] = True
            fsutil.write_json(path, w)
        return {"RELEASED": "yes"}

    def worker_read(self, worker: str, lines: int = 80) -> str:
        w = self._load(worker)
        spec = self._load(w["task"]).get("spec") or ""
        m = re.search(r"^WORK_DIR:\s*(\S.*)$", spec, re.M)
        if not m:
            return ""
        ledger = Path(m.group(1).strip()).expanduser() / "ledger.md"
        if not ledger.exists():
            return ""
        return "\n".join(ledger.read_text(encoding="utf-8").splitlines()[-lines:])

    def _running_worker(self, task: str) -> dict | None:
        ws = [w for w in self._workers(task=task) if w.get("state") == "running"]
        return ws[-1] if ws else None

    # ------------------------------------------------------------ 메시지

    def msg_get(self, msg: str) -> dict:
        return self._load(msg)

    def _write_msg(self, run: str, kind: str, data: dict) -> dict:
        base = {"run": run, "type": "", "from": "", "to": "", "thread": None, "subject": None, "created_at": self.now(),
                "handled": False, "handled_at": None, "auto": False, "outcome": None, "body": ""}
        base.update(data)
        return self._create(kind, run, base)

    def msg_ask(self, body: str, *, task: str | None = None, frm: str | None = None) -> dict:
        if frm:
            w = self._load(frm)
        elif task:
            w = self._running_worker(task)
            if w is None:
                raise BackendError(2, "no-worker", f"{task} 에 도는 워커가 없다(먼저 task start)")
        else:
            raise BackendError(2, "usage", "task 나 from 을 준다")
        t = self._load(w["task"])
        rec = self._write_msg(w["run"], "ask", {"type": "question", "from": w["id"], "to": "coordinator",
                                                 "task": w["task"], "item": t.get("item"), "body": body})
        path = self._find(rec["id"])
        rec["thread"] = rec["id"]
        fsutil.write_json(path, rec)
        return {"ASK": rec["id"], "QID": rec["id"]}

    def msg_reply(self, thread: str, body: str) -> dict:
        ask = self._load(thread)
        if ask.get("type") != "question":
            raise BackendError(2, "usage", f"{thread} 는 질문이 아니다")
        w = self._load(ask["from"])
        if self.liveness(w) != "alive":
            raise BackendError(3, "inactive", f"질문한 워커 {w['id']} 가 끝났다")
        rec = self._write_msg(ask["run"], "msg", {"type": "reply", "from": "coordinator", "to": w["id"],
                                                   "thread": thread, "task": w["task"], "body": body})
        at = self.now()
        for g in self._records(None, "gates", "gate"):
            if g.get("qid") != thread or g.get("status") != "resolved":
                continue
            path = self._find(g["id"])
            with self._lock(path):
                data = fsutil.read_json(path)
                if data.get("status") == "resolved":
                    data["answered_at"] = at
                    fsutil.write_json(path, data)
        return {"MSG": rec["id"], "TASK": w["task"], "TASK_STATUS": self._unblock(w["task"])}

    def _unblock(self, task: str) -> str:
        """게이트로 막힌 워커 Task 의 pending 게이트가 모두 풀렸으면 dispatched 로 되돌린다."""
        path = self._find(task)
        with self._lock(path):
            t = fsutil.read_json(path)
            held = (t.get("result") or "").split(" — ", 1)[0].strip() in HELD_RESULTS
            if t.get("status") != "blocked" or held or t.get("stage") not in WORKER_STAGES:
                return t.get("status", "")
            if any(g.get("status") == "pending" and g.get("task") == task
                   for g in self._records(t.get("run"), "gates", "gate")):
                return "blocked"
            t["status"], t["updated_at"] = "dispatched", self.now()
            fsutil.write_json(path, t)
        return "dispatched"

    def _latest_worker(self, task: str) -> dict:
        ws = self._workers(task=task)
        if not ws:
            raise BackendError(3, "inactive", f"{task} 에 워커가 없다")
        return ws[-1]

    def _unanswered(self, worker: str) -> list[str]:
        asks = [m for m in self._records(None, "messages", "ask")
                if m.get("from") == worker and m.get("type") == "question"]
        replied = {m.get("thread") for m in self._records(None, "messages", "msg") if m.get("type") == "reply"}
        return [a["id"] for a in asks if a["id"] not in replied]

    def msg_send(self, body: str, *, task: str | None = None, to: str | None = None,
                 subject: str | None = None) -> dict:
        w = self._load(to) if to else self._latest_worker(task) if task else None
        if w is None:
            raise BackendError(2, "usage", "task 나 to 를 준다")
        if self.liveness(w) != "alive":
            raise BackendError(3, "inactive", f"워커 {w['id']} 가 끝났다")
        waiting = self._unanswered(w["id"])
        if waiting:
            raise BackendError(3, "waiting-reply", f"워커가 답을 기다린다({', '.join(waiting)})")
        first = (body.strip().splitlines() or [""])[0].split()
        subject = subject or (first[0] if first else "message")
        rec = self._write_msg(w["run"], "msg", {"type": "message", "from": "coordinator", "to": w["id"],
                                                 "subject": subject, "task": w["task"], "body": body})
        return {"MSG": rec["id"], "TO": w["id"]}

    def msg_inbox(self, *, run: str | None = None, to: str = "coordinator", include_handled: bool = True,
                  mark_handled: bool = False, since: str | None = None, limit: int | None = None,
                  all_runs: bool = False) -> list[dict]:
        run = None if all_runs else self.current_run_id(run)
        if not run and not all_runs and self.session:
            return []
        msgs = self._records(run, "messages", "ask") + self._records(run, "messages", "msg")
        out = [m for m in msgs if m.get("to") == to and (include_handled or not m.get("handled"))
               and (not since or str(m.get("created_at")) >= since)]
        out.sort(key=lambda m: (str(m.get("created_at")), m["id"]))
        if limit:
            out = out[:limit]
        if mark_handled:
            at = self.now()
            for m in out:
                if m.get("handled"):
                    continue
                path = self._find(m["id"])
                with self._lock(path):
                    data = fsutil.read_json(path)
                    data["handled"], data["handled_at"] = True, at
                    fsutil.write_json(path, data)
                m["handled"], m["handled_at"] = True, at
        return out

    def msg_worker_done(self, body: str, *, task: str | None = None, frm: str | None = None,
                        outcome: str | None = None) -> dict:
        first_line = (body.strip().splitlines() or [""])[0].strip()
        word = first_line.split()[0] if first_line else ""
        if word not in DONE_FIRST:
            raise BackendError(2, "usage", "완료 보고 첫 줄은 DONE · HANDOFF · DESIGN · BLOCKED · FAILED 로 시작한다")
        derived = "failed" if word in ("BLOCKED", "FAILED") else "succeeded"
        outcome = outcome or derived
        if outcome not in ("succeeded", "failed"):
            raise BackendError(2, "usage", "outcome 은 succeeded · failed 다")
        if frm:
            w = self._load(frm)
        elif task:
            w = self._running_worker(task)
            if w is None:
                raise BackendError(2, "no-worker", f"{task} 에 도는 워커가 없다")
        else:
            raise BackendError(2, "usage", "task 나 from 을 준다")
        at = self.now()
        wpath = self._find(w["id"])
        with self._lock(wpath):
            data = fsutil.read_json(wpath)
            data.update({"state": "done", "ended_at": at, "outcome": outcome})
            fsutil.write_json(wpath, data)
        rec = self._write_msg(w["run"], "msg", {"type": "done", "from": w["id"], "to": "coordinator",
                                                 "task": w["task"], "outcome": outcome, "body": body})
        status, code = DONE_FIRST[word]
        result = code or f"failed — {first_line}"
        tpath = self._find(w["task"])
        with self._lock(tpath):
            t = fsutil.read_json(tpath)
            if t.get("status") not in FINAL_TASK:
                t.update({"status": status, "result": result, "updated_at": at})
                fsutil.write_json(tpath, t)
        return {"MSG": rec["id"], "TASK": w["task"], "OUTCOME": outcome}

    # ------------------------------------------------------------ 게이트

    def _duplicate(self, rec: dict) -> dict | None:
        for g in self._records(None, "gates", "gate"):
            if g.get("status") != "pending" or g["id"] == rec.get("moved_from"):
                continue
            if rec.get("qid"):
                if g.get("qid") == rec["qid"] and g.get("question_id") == rec.get("question_id"):
                    return g
            elif g.get("kind") == rec.get("kind") and g.get("item") == rec.get("item") and \
                    g.get("round") == rec.get("round") and not g.get("qid"):
                return g
        return None

    def gate_create(self, fields: dict, *, run: str | None = None, op_key: str | None = None) -> dict:
        task = fields.get("task")
        if not run and task:
            run = self._load(task)["run"]
        if not run and fields.get("qid"):
            run = self._load(fields["qid"])["run"]
        run = self.current_run_id(run)
        if not run:
            raise BackendError(2, "no-run", "게이트를 둘 Run 이 없다(--run 또는 run open)")
        with self._lock(self.runs_dir / run / "run.json"):
            if op_key:
                for g in self._records(None, "gates", "gate"):
                    if g.get("op_key") == op_key:
                        return {"GATE": g["id"], "EXISTING": "yes"}
            dup = self._duplicate(fields)
            if dup:
                return {"GATE": dup["id"], "EXISTING": "yes"}
            rec = {k: fields.get(k) for k in GATE_FIELDS if k not in ("id", "created_at", "status", "resolution",
                                                                      "resolved_at", "answered_at")}
            rec = {k: v for k, v in rec.items() if v is not None}
            rec.update({"id": "gate-0000", "created_at": fields.get("created_at") or self.now(), "status": "pending"})
            errors = self.gate_errors(rec)
            if errors:
                raise BackendError(2, "invalid-gate", "gate/v1 위반", violations=errors)
            rec.pop("id")
            data = {"run": run, **rec, "op_key": op_key}
            if fields.get("moved_from"):
                data["moved_from"] = fields["moved_from"]
            gate = self._create("gate", run, data)
        if task:
            tpath = self._find(task)
            with self._lock(tpath):
                t = fsutil.read_json(tpath)
                if t.get("status") not in FINAL_TASK and t.get("status") != "blocked":
                    t["status"], t["updated_at"] = "blocked", self.now()
                    fsutil.write_json(tpath, t)
        return {"GATE": gate["id"], "EXISTING": "no"}

    def gate_list(self, *, run: str | None = None, status: str = "pending", item: str | None = None,
                  qid: str | None = None, kind: str | None = None, all_runs: bool = False) -> list[dict]:
        run = None if all_runs else self.current_run_id(run)
        if not run and not all_runs and self.session:
            return []
        out = []
        for g in self._records(run, "gates", "gate"):
            if status != "all" and g.get("status") != status:
                continue
            if item and g.get("item") != item:
                continue
            if qid and g.get("qid") != qid:
                continue
            if kind and g.get("kind") != kind:
                continue
            out.append(g)
        return sorted(out, key=lambda g: (str(g.get("created_at")), g["id"]))

    def gate_resolve(self, gate: str, resolution: str) -> dict:
        path = self._find(gate)
        with self._lock(path):
            g = fsutil.read_json(path)
            if g.get("status") == "resolved":
                raise BackendError(3, "already-resolved", "이미 풀렸다", RESOLUTION=g.get("resolution", ""))
            if not resolution.strip():
                raise BackendError(2, "usage", "답이 비었다")
            g.update({"status": "resolved", "resolution": self._normalize_resolution(g, resolution),
                      "resolved_at": self.now()})
            errors = self.gate_errors(g)
            if errors:
                raise BackendError(2, "invalid-gate", "gate/v1 위반", violations=errors)
            fsutil.write_json(path, g)
        out = {"GATE": gate, "RESOLVED_AT": g["resolved_at"], "RESOLUTION": g["resolution"]}
        out.update(self.bundle_answer(g))
        return out

    def gate_move(self, gate: str, to_run: str) -> dict:
        old_path = self._find(gate)
        old = fsutil.read_json(old_path)
        from_run = old["run"]
        self.run_json(to_run)
        if old.get("source") == "worker" or old.get("kind") not in WORKERLESS_KINDS:
            raise BackendError(4, "worker-gate", "워커 질문 게이트는 옮기지 않는다")
        if from_run == to_run:
            raise BackendError(2, "usage", "같은 Run 으로는 옮기지 않는다")
        first, second = sorted([from_run, to_run])
        with self._lock(self.runs_dir / first / "run.json"), self._lock(self.runs_dir / second / "run.json"):
            old = fsutil.read_json(old_path)
            if old.get("status") != "pending":
                raise BackendError(3, "already-resolved", "이미 풀린 게이트다", RESOLUTION=old.get("resolution", ""))
            new_gate = next((g for g in self._records(to_run, "gates", "gate")
                             if g.get("moved_from") == gate and g.get("status") == "pending"), None)
            new_task = None
            if old.get("task"):
                new_task = next((t for t in self._records(to_run, "tasks", "task")
                                 if t.get("moved_from") == old["task"]), None)
            if new_gate is None:
                if old.get("task") and new_task is None:
                    ot = self._load(old["task"])
                    created = self.task_create(item=ot["item"], stage=ot["stage"], title=ot.get("title"),
                                               spec=ot.get("spec", ""), run=to_run, status="blocked",
                                               due=ot.get("due"), moved_from=old["task"])
                    new_task = self._load(created["TASK"])
                fields = {k: old.get(k) for k in GATE_FIELDS if k not in ("id", "status", "resolution", "resolved_at",
                                                                          "answered_at")}
                fields["task"] = new_task["id"] if new_task else None
                fields["moved_from"] = gate
                rec = {k: v for k, v in fields.items() if v is not None}
                rec.update({"id": "gate-0000", "status": "pending"})
                errors = self.gate_errors({k: v for k, v in rec.items() if k != "moved_from"})
                if errors:
                    raise BackendError(2, "invalid-gate", "gate/v1 위반", violations=errors)
                rec.pop("id")
                new_gate = self._create("gate", to_run, {"run": to_run, **rec, "op_key": None})
            old.update({"status": "resolved", "resolution": f"moved -> {new_gate['id']}", "resolved_at": self.now()})
            fsutil.write_json(old_path, old)
        if old.get("task"):
            try:
                self.task_update(old["task"], status="completed", result="moved")
            except BackendError as exc:
                if exc.error != "final":
                    raise
        return {"GATE": new_gate["id"], "TASK": new_task["id"] if new_task else "", "FROM": gate}
