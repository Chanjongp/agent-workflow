"""orca 오케스트레이터 어댑터(backend/v1): Run · Task · 워커 · 메시지 · 게이트를 `orca orchestration` 명령으로 다룬다.

설계 · 연산 대응표: adapters/orchestrator/orca/README.md. 계약: contracts/backend/v1/README.md · contracts/gate/v1/README.md.
저장 방식과 무관한 로직(게이트 묶음 · 인박스 순위 · 판단 슬롯)은 awf.backend_base.BackendBase 가 한다.

orca 에 없는 값은 이렇게 둔다.
- Task 의 구조화 필드(stage · item · exempt · due …)는 Task 제목 꼬리로 직렬화한다.
- gate/v1 필드는 게이트를 담는 Task(stage `gate`)의 spec 끝 `<!-- aw:gate {…} -->` 한 줄에 둔다. orca 게이트에는 질문 요약과 꼬리를 쓴다.
- 메시지 처리함(handled), 답 보낸 시각(answered_at), 멱등 키(op_key → 만든 ID), 워커 시작 시각은 orca 가 갖지 않거나
  읽기 비싸다. `<state_dir>/orca-ledger.json` 에 둔다. `--retry-request` 는 orca 가 기록한 요청을 다시 보내는 플래그라
  호출자의 op_key 를 넘기지 않는다.
- 워커 Task 는 orca 가 상태를 관리한다. 질문 게이트를 만들어도 워커 Task 를 blocked 로 바꾸지 않는다.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

from awf import fsutil
from awf import profile as profile_mod
from awf.backend_base import (DONE_FIRST, FINAL_TASK, GATE_FIELDS, GATE_STAGES, HELD_RESULTS, OPEN_TASK,
                              TASK_STATUSES, WORKER_STAGES, WORKERLESS_KINDS, BackendBase, BackendError, _zone,
                              is_launch_spec, with_task_line)
from awf.contracts import dispatch as dispatch_contract

NAME = "orca"
RUN_PREFIX = "aw:"
AGENT_FOR_RUNTIME = {"claude-code": "claude", "codex": "codex"}
# orca liveness · state 값 → backend/v1
DEAD = {"exited", "lost", "stopped", "dead", "missing", "gone"}
ALIVE = {"live", "alive", "running", "working", "active", "busy", "idle", "waiting", "ready", "starting"}
WAITING_ON_HUMAN = {"yes", "true", "waiting"}
# 워커 프롬프트는 orca 서문 + Task 스펙이다. 서문은 "Task 가 요청하지 않으면 서브에이전트를 쓰지 말라"고 한다.
# 기동 명세 앞에 한 줄 주석으로 러너 지시를 둔다(dispatch/v1 은 ROUTE 앞 한 줄 주석을 건너뛴다).
RUNNER_HEADER = ("<!-- aw: 이 기동 명세(dispatch/v1)로 run-item 스킬을 스킬 도구로 불러 시작한다"
                 "(런타임 인계 훅이 이 호출로 러너 세션을 알아본다). 이 Task 는 run-item 이 정한 단계 역할을 "
                 "서브에이전트로 띄우기를 요청한다. 질문은 aw msg ask, 완료 보고는 aw msg done 으로 한다 "
                 "(orca 서문의 orca 명령 대신). -->")
SETTLED = {"succeeded", "failed", "stopped", "cancelled", "canceled", "abandoned"}
# orca 가 스스로 보내는 진행 안내(워커 터미널 핸들이 보낸 status 메일)의 payload 키
PROGRESS_KEYS = {"lastSeen", "modelWait", "stopReason", "progress"}
RELEASED_TERMINAL = {"released", "already_released"}
# orca 오류 코드 → backend/v1 (종료 코드, ERROR)
ERROR_MAP = [
    (re.compile(r"not_found$"), 2, "not-found"),
    (re.compile(r"already_resolved|gate_resolved|not_pending|answer_conflict"), 3, "already-resolved"),
    (re.compile(r"^run_required$"), 2, "no-run"),
    (re.compile(r"inactive|finished|settled|ended|not_active|no_live"), 3, "inactive"),
    (re.compile(r"invalid|usage|missing_"), 2, "usage"),
]
TAIL_RE = re.compile(r"\s*\[(exempt|due:\d{4}-\d{2}-\d{2}|handoff:\d+|retry:[A-Za-z0-9_-]+|plan:\d+|"
                     r"change:[^\]\s]+|moved:[A-Za-z0-9_-]+)\]")
GATE_MARK_RE = re.compile(r"^<!-- aw:gate (\{.*\}) -->$", re.M)
ID_KEYS = {"run": ("runId", "run_id", "id"), "task": ("taskId", "task_id", "id"),
           "gate": ("gateId", "gate_id", "id"), "worker": ("dispatchId", "dispatch_id", "id"),
           "msg": ("messageId", "message_id", "id")}
ID_PREFIX = {"run": "run_", "task": "task_", "gate": "gate_", "worker": "ctx_", "msg": "msg_"}
ID_NESTED = {"run": ("run",), "task": ("task",), "gate": ("gate",), "worker": ("dispatch", "worker"),
             "msg": ("message", "msg")}
GEN_KEYS = ("consumerGeneration", "consumer_generation", "generation", "runGeneration")


# ---------------------------------------------------------------- 값 바꾸기

def find_id(result, kind: str) -> str | None:
    """명령 결과에서 그 종류의 ID 를 찾는다: 알려진 키 → 같은 접두어의 문자열 값 순서. 중첩 객체도 본다."""
    keys, prefix = ID_KEYS[kind], ID_PREFIX[kind]

    def walk(x, depth=0):
        if depth > 4:
            return None
        if isinstance(x, dict):
            for k in keys:
                v = x.get(k)
                if isinstance(v, str) and v.startswith(prefix):
                    return v
            for k in (*ID_NESTED[kind], "result"):
                if isinstance(x.get(k), dict):
                    found = walk(x[k], depth + 1)
                    if found:
                        return found
            for v in x.values():
                if isinstance(v, str) and v.startswith(prefix) and re.fullmatch(r"[A-Za-z0-9_-]+", v):
                    return v
            for v in x.values():
                if isinstance(v, (dict, list)):
                    found = walk(v, depth + 1)
                    if found:
                        return found
        elif isinstance(x, list):
            for v in x:
                found = walk(v, depth + 1)
                if found:
                    return found
        return None

    return walk(result)


def find_generation(result) -> int | None:
    def walk(x, depth=0):
        if depth > 3 or not isinstance(x, dict):
            return None
        for k in GEN_KEYS:
            if isinstance(x.get(k), int):
                return x[k]
        for v in x.values():
            found = walk(v, depth + 1)
            if found is not None:
                return found
        return None
    return walk(result)


def to_iso(value, tz: datetime.tzinfo) -> str:
    """orca 시각(`YYYY-MM-DD HH:MM:SS` UTC 또는 ISO 8601) → 시간대를 붙인 ISO 8601. 읽지 못하면 빈 글."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = value.strip().replace("Z", "+00:00")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(\.\d+)?", text):
        text = text.replace(" ", "T") + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(text)
    except ValueError:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(tz).replace(microsecond=0).isoformat(timespec="seconds")


def serialize_title(stage: str, item: str, title: str, *, exempt=False, due=None, handoff_n=0, retry_of=None,
                    plan_round=None, change=None, moved_from=None) -> str:
    """Task 제목: `<stage> <item> <사람 제목>[ <꼬리>]…`(어댑터 문서 구조화 필드 직렬화)."""
    human = " ".join(str(title or item).split())
    tails = []
    if exempt:
        tails.append("[exempt]")
    if due:
        tails.append(f"[due:{due}]")
    if handoff_n:
        tails.append(f"[handoff:{int(handoff_n)}]")
    if retry_of:
        tails.append(f"[retry:{retry_of}]")
    if plan_round:
        tails.append(f"[plan:{int(plan_round)}]")
    if change:
        tails.append(f"[change:{change}]")
    if moved_from:
        tails.append(f"[moved:{moved_from}]")
    return " ".join([stage, item, human, *tails])


def parse_title(raw: str) -> dict:
    """Task 제목 → 구조화 필드. 이 꼴이 아니면 stage · item 이 빈 글이다."""
    fields = {"stage": "", "item": "", "title": raw or "", "exempt": False, "due": None, "handoff_n": 0,
              "retry_of": None, "plan_round": None, "change": None, "moved_from": None}
    for m in TAIL_RE.finditer(raw or ""):
        tag = m.group(1)
        key, _, value = tag.partition(":")
        if key == "exempt":
            fields["exempt"] = True
        elif key == "due":
            fields["due"] = value
        elif key == "handoff":
            fields["handoff_n"] = int(value)
        elif key == "retry":
            fields["retry_of"] = value
        elif key == "plan":
            fields["plan_round"] = int(value)
        elif key == "change":
            fields["change"] = value
        elif key == "moved":
            fields["moved_from"] = value
    words = TAIL_RE.sub("", raw or "").split()
    if len(words) >= 2 and words[0] in WORKER_STAGES | GATE_STAGES:
        fields.update(stage=words[0], item=words[1], title=" ".join(words[2:]) or words[1])
    return fields


def serialize_question(g: dict) -> str:
    """orca 게이트 질문: `<kind> <item> <stage> [<question_id> ]<한 줄 요약>[ <꼬리>]…`."""
    summary = " ".join(str(g.get("question", "")).split())
    words = summary.split()
    if words[:2] == [g.get("kind"), g.get("item")]:
        words = words[2:]
    if g.get("question_id") and words[:1] == [g["question_id"]]:
        words = words[1:]
    head = [g["kind"], g["item"], g["stage"]] + ([g["question_id"]] if g.get("question_id") else [])
    text = " ".join(head + words)[:300]
    tails = []
    if g.get("qid"):
        tails.append(f"[ask:{g['qid']}]")
    elif g.get("task"):
        tails.append(f"[task:{g['task']}]")
    if g.get("due"):
        tails.append(f"[due:{g['due']}]")
    if g.get("recommend"):
        tails.append(f"[rec:{g['recommend']}]")
    return " ".join([text, *tails])


# ---------------------------------------------------------------- 백엔드

class OrcaBackend(BackendBase):
    # 워커가 따로 돌므로 liveness 가 alive 면 메일이 없어도 멈춤이 아니다(생존 감시 STALLED)
    liveness_marks_stall = True

    def __init__(self, prof: dict, session: str | None = None, *, cli: str | None = None):
        super().__init__(prof, session or os.environ.get("ORCA_AGENT_SESSION_ID")
                         or os.environ.get("ORCA_TERMINAL_HANDLE") or None)
        self.cli = shlex.split(cli or os.environ.get("ORCA_CLI_COMMAND") or "orca")
        self.tz = _zone(prof)
        self.ledger_path = Path(prof["paths"]["state_dir"]) / "orca-ledger.json"
        self._cache: dict = {}

    # ------------------------------------------------------------ 명령 · 기록

    def call(self, cmd: str, *args: str, local: bool = False) -> dict:
        """`orca orchestration <cmd> … --json` 을 부르고 봉투를 푼다. 바꾸기 명령이면 읽기 캐시를 비운다."""
        argv = [*self.cli, "orchestration", cmd, *args, "--json"]
        if local:
            argv += ["--environment", "local"]
        try:
            proc = subprocess.run(argv, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise BackendError(1, "source", f"orca {cmd}: {exc}") from exc
        data = None
        for chunk in (proc.stdout.strip(), proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""):
            try:
                data = json.loads(chunk)
                break
            except (ValueError, IndexError):
                continue
        if not isinstance(data, dict):
            reason = (proc.stderr or proc.stdout).strip().splitlines()[:1]
            raise BackendError(1, "source", f"orca {cmd}: {reason[0] if reason else 'JSON 이 아니다'}")
        if not data.get("ok"):
            err = data.get("error") or {}
            code = str(err.get("code") or "")
            message = f"orca {cmd}: {code}: {err.get('message', '')}".strip()
            for pattern, exit_code, error in ERROR_MAP:
                if code and pattern.search(code):
                    raise BackendError(exit_code, error, message, ORCA_ERROR=code)
            raise BackendError(1, "source", message, ORCA_ERROR=code or "unknown")
        if cmd not in ("run-list", "run-show", "run-current", "task-list", "gate-list", "worker-list", "worker-show",
                       "worker-read", "dispatch-show", "inbox", "request-show"):
            self._cache.clear()
        return data.get("result") or {}

    def _cached(self, key, fn):
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    def _file(self, text: str) -> str:
        fd, path = tempfile.mkstemp(prefix="aw-orca-", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def _call_with_file(self, cmd: str, flag: str, text: str, *args: str, **kw) -> dict:
        path = self._file(text)
        try:
            return self.call(cmd, *args, flag, path, **kw)
        finally:
            os.unlink(path)

    def _ledger(self) -> dict:
        try:
            data = fsutil.read_json(self.ledger_path)
        except (OSError, ValueError):
            data = {}
        for section in ("handled", "answered", "ops", "started", "dispatches", "coordinators"):
            data.setdefault(section, {})
        return data

    def _ledger_put(self, section: str, ids: list[str], value: str | dict) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with fsutil.file_lock(self.ledger_path):
                data = self._ledger()
                for i in ids:
                    data[section].setdefault(i, value)
                fsutil.write_json(self.ledger_path, data)
        except fsutil.LockTimeout as exc:
            raise BackendError(1, "lock-timeout", str(exc)) from exc

    def _note_coordinator(self, run: str) -> None:
        """이 세션이 Run 의 감독임을 남긴다. 보드가 감독 세션을 찾을 때 읽는다(ADR 0036).

        orca 는 Run 에 감독 세션을 남기지 않는다(coordinator_handle 이 비어 있다). 세션 ID 를 모르면 쓰지 않는다.
        기록 실패로 Run 열기 · 잇기를 멈추지 않는다.
        """
        if not self.session:
            return
        try:
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
            with fsutil.file_lock(self.ledger_path):
                data = self._ledger()
                if not isinstance(data["coordinators"], dict):  # 손상된 칸은 새로 만든다
                    data["coordinators"] = {}
                current = data["coordinators"].get(run)
                if not isinstance(current, dict) or current.get("session") != self.session:
                    data["coordinators"][run] = {"session": self.session, "since": self.now()}
                    fsutil.write_json(self.ledger_path, data)
        except (OSError, ValueError, fsutil.LockTimeout):
            pass

    def _op_done(self, kind: str, op_key: str | None) -> str | None:
        """같은 op_key 로 이미 만든 것의 ID. 없으면 None."""
        return self._ledger()["ops"].get(f"{kind}:{op_key}") if op_key else None

    def _op_put(self, kind: str, op_key: str | None, rid: str) -> None:
        if op_key:
            self._ledger_put("ops", [f"{kind}:{op_key}"], rid)

    def _iso(self, value) -> str:
        return to_iso(value, self.tz)

    # ------------------------------------------------------------ Run

    @property
    def prefix(self) -> str:
        return RUN_PREFIX + ((self.prof.get("project") or {}).get("name", "") or "")

    def owns_objective(self, objective: str) -> bool:
        return str(objective).split()[:1] == [self.prefix]

    PAGE = 100
    PAGE_LIMIT = 50

    def _list_rows(self, command: str, field: str, *args: str):
        """목록이 중간에 끊기면 일부 행만 캐시에 넣지 않는다."""
        seen = set()
        page_args = (*args, "--limit", str(self.PAGE))
        for _ in range(self.PAGE_LIMIT):
            page = self.call(command, *page_args)
            rows = page.get(field) if isinstance(page, dict) else None
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise BackendError(1, "source", f"{command} 목록 형식이 잘못됐다")
            yield from rows
            cursor = page.get("nextCursor")
            if cursor is None or cursor == "":
                return
            if not isinstance(cursor, str) or cursor in seen or re.search(r"^-|[\r\n\x00]", cursor):
                raise BackendError(1, "source", f"{command} 다음 쪽을 식별할 수 없다")
            seen.add(cursor)
            page_args = (*args, "--limit", str(self.PAGE), "--cursor", cursor)
        raise BackendError(1, "source", f"{command} 목록이 {self.PAGE_LIMIT}쪽을 넘었다")

    def _runs(self) -> list[dict]:
        def load():
            rows = self._list_rows("run-list", "runs")
            return [{"id": r["id"], "objective": r.get("objective", "")} for r in rows
                    if r.get("id") and self.owns_objective(r.get("objective", ""))]
        return self._cached("runs", load)

    def run_json(self, run: str) -> dict:
        def load():
            # 세대(consumer_generation)는 --full 결과의 run 에만 있다
            res = self.call("run-show", "--id", run, "--full", local=True)
            r = res.get("run") if isinstance(res.get("run"), dict) else res
            objective = r.get("objective") or res.get("objective") or ""
            if not self.owns_objective(objective):
                raise BackendError(2, "not-found", f"Run {run} 는 이 프로젝트({self.prefix})의 Run 이 아니다")
            gen = r.get("consumer_generation")
            gen = gen if isinstance(gen, int) else find_generation(res)
            return {"id": r.get("id") or res.get("runId") or run, "objective": objective,
                    "created_at": self._iso(r.get("created_at")) if r.get("created_at") else "",
                    "coordinator": {"session": r.get("coordinator_handle") or ""},
                    "generation": gen if gen is not None else ""}
        return self._cached(("run", run), load)

    def run_open(self, objective: str | None = None, *, title: str | None = None, force: bool = False,
                 op_key: str | None = None) -> dict:
        if (self.prof.get("limits") or {}).get("one_orchestrator_per_repo", True) and not force:
            current = self.run_current()["RUN"]
            for row in self.run_list_open():
                if row["run"] != current:
                    raise BackendError(3, "other-run", f"열린 Run {row['run']} 가 있다(run use 로 잇는다)",
                                       RUN=row["run"])
        done = self._op_done("run", op_key)
        if done:
            return {"RUN": done, "GENERATION": "", "EXISTING": "yes"}
        project = (self.prof.get("project") or {}).get("name", "")
        words = (objective or " ".join(x for x in (project, title or "") if x) or project).split()
        if words[:1] == [project]:
            words = words[1:]
        objective = " ".join([self.prefix, *words])
        r = self.call("run-create", "--objective", objective, local=True)
        run = find_id(r, "run")
        if not run:
            raise BackendError(1, "source", "run-create 결과에서 Run ID 를 찾지 못했다")
        self._op_put("run", op_key, run)
        self._note_coordinator(run)
        return {"RUN": run, "GENERATION": find_generation(r) or 1}

    def run_use(self, run: str) -> dict:
        self.run_json(run)
        r = self.call("run-use", "--id", run, local=True)
        previous = next((r[k] for k in ("previous", "previousCoordinator", "previous_coordinator") if r.get(k)), "")
        self._note_coordinator(run)
        return {"RUN": run, "GENERATION": find_generation(r) or "", "PREVIOUS": previous}

    def run_current(self) -> dict:
        r = self.call("run-current", local=True)
        run = r.get("runId") or r.get("run_id") or r.get("id") or ((r.get("run") or {}).get("id"))
        if not run or not any(x["id"] == run for x in self._runs()):
            return {"RUN": "none", "GENERATION": ""}
        return {"RUN": run, "GENERATION": find_generation(r) or ""}

    def run_generation(self, run: str) -> dict:
        self._cache.pop(("run", run), None)  # 넘겨받음 확인은 매번 새로 읽는다
        r = self.run_json(run)
        return {"GENERATION": r.get("generation", ""), "COORDINATOR": r["coordinator"]["session"]}

    def run_open_counts(self, run: str | None = None) -> list[dict]:
        rows = [{"id": run, "objective": self.run_json(run)["objective"]}] if run else self._runs()
        out = []
        for r in rows:
            tasks = self._tasks(r["id"])
            gates = [g for g in self._gates(r["id"]) if g.get("status") == "pending"]
            out.append({
                "run": r["id"], "objective": r["objective"],
                "open_tasks": sum(1 for t in tasks if t.get("status") in OPEN_TASK and t.get("stage") != "gate"),
                "dispatched": sum(1 for t in tasks if t.get("status") == "dispatched"),
                "pending_gates": len(gates),
                "ask_gates": sum(1 for g in gates if g.get("source") == "worker"),
                "latest_task": max((t.get("created_at", "") for t in tasks), default=""),
            })
        return out

    def run_list(self) -> list[dict]:
        current = self.run_current()["RUN"]
        counts = {r["run"]: r for r in self.run_open_counts()}
        out = []
        for r in self._runs():
            full = self.run_json(r["id"])
            out.append({"run": r["id"], "objective": r["objective"], "coordinator": full["coordinator"]["session"],
                        "generation": full.get("generation", ""),
                        "open_tasks": counts.get(r["id"], {}).get("open_tasks", 0),
                        "pending_gates": counts.get(r["id"], {}).get("pending_gates", 0), "mine": r["id"] == current})
        return out

    # ------------------------------------------------------------ Task

    @staticmethod
    def result_code(result):
        """orca 가 worker_done 으로 채운 result(JSON, provenance worker_report)를 backend/v1 result 코드로 읽는다."""
        if not isinstance(result, str) or not result.startswith("{"):
            return result
        try:
            data = json.loads(result)
        except ValueError:
            return result
        if not isinstance(data, dict) or "body" not in data:
            return result
        first_line = (str(data.get("body") or "").strip().splitlines() or [""])[0].strip()
        word = first_line.split()[0] if first_line else ""
        if word not in DONE_FIRST:
            # 완료 보고 꼴(dispatch/v1)이 아닌 보고. 코드로 읽지 않고 첫 줄만 보인다(감독은 완료 메일 본문을 본다)
            return f"report — {first_line[:80]}" if first_line else "report"
        code = DONE_FIRST[word][1]
        return code or f"failed — {first_line}"

    def _task_rec(self, raw: dict, run: str) -> dict:
        fields = parse_title(raw.get("task_title") or raw.get("title") or "")
        spec = raw.get("spec") or ""
        if spec and is_launch_spec(spec):
            spec = with_task_line(spec, raw["id"])
        created = self._iso(raw.get("created_at"))
        return {"id": raw["id"], "run": raw.get("run_id") or run, **fields, "status": raw.get("status", ""),
                "result": self.result_code(raw.get("result")), "spec": spec, "created_at": created,
                "updated_at": self._iso(raw.get("completed_at")) or created}

    def _tasks(self, run: str) -> list[dict]:
        def load():
            rows = self.call("task-list", "--run", run, "--full").get("tasks") or []
            return [self._task_rec(t, run) for t in rows if t.get("id")]
        return self._cached(("tasks", run), load)

    def task_create(self, *, item: str, stage: str, title: str | None = None, spec: str = "",
                    run: str | None = None, status: str | None = None, exempt: bool = False,
                    due: str | None = None, handoff_n: int = 0, retry_of: str | None = None,
                    plan_round: int | None = None, change: str | None = None, op_key: str | None = None,
                    moved_from: str | None = None) -> dict:
        done = self._op_done("task", op_key)
        if done:
            return {"TASK": done, "EXISTING": "yes"}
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
        if spec and is_launch_spec(spec):
            errors = dispatch_contract.validate(with_task_line(spec, "task-0000"))
            if errors:
                raise BackendError(2, "invalid-spec", "dispatch/v1 기동 명세 위반", violations=errors)
            m = re.search(r"^EXEMPT: (yes|no)\s*$", spec, re.M)
            if m and m.group(1) == "no" and exempt:
                raise BackendError(2, "usage", "--exempt 와 기동 명세 EXEMPT: no 가 다르다")
            exempt = exempt or bool(m and m.group(1) == "yes")
        ser = serialize_title(stage, item, title or item, exempt=bool(exempt) and stage in WORKER_STAGES, due=due,
                              handoff_n=handoff_n, retry_of=retry_of, plan_round=plan_round, change=change,
                              moved_from=moved_from)
        body = spec or ser
        if spec and is_launch_spec(spec):
            # 앞쪽의 옛 러너 지시 주석(<!-- aw: …)은 지우고 지금 판을 한 번만 붙인다
            body = RUNNER_HEADER + "\n" + "\n".join(
                line for line in spec.splitlines() if not line.strip().startswith("<!-- aw:")) + "\n"
        r = self._call_with_file("task-create", "--spec-file", body, "--run", run, "--task-title", ser)
        task = find_id(r, "task")
        if not task:
            raise BackendError(1, "source", "task-create 결과에서 Task ID 를 찾지 못했다")
        self._op_put("task", op_key, task)
        made = next((t for t in self._tasks(run) if t["id"] == task), None)
        if made is None or made.get("status") != status:
            self.call("task-update", "--id", task, "--status", status)
        return {"TASK": task}

    def task_get(self, task: str) -> dict:
        for r in self._runs():
            for t in self._tasks(r["id"]):
                if t["id"] == task:
                    return t
        raise BackendError(2, "not-found", f"{task} 가 없다")

    def task_update(self, task: str, *, status: str | None = None, result: str | None = None) -> dict:
        if status is None and result is None:
            raise BackendError(2, "usage", "status 나 result 를 준다")
        if status is not None and status not in TASK_STATUSES:
            raise BackendError(2, "usage", f"status 는 {sorted(TASK_STATUSES)} 중 하나다")
        cur = self.task_get(task)
        if cur.get("status") in FINAL_TASK and status is not None and status != cur.get("status"):
            raise BackendError(3, "final", f"끝난 Task({cur.get('status')})의 status 는 바꾸지 않는다")
        status = status or cur.get("status")
        args = ["--id", task, "--status", status] + (["--result", result] if result is not None else [])
        self.call("task-update", *args)
        return {"TASK": task, "STATUS": status}

    def task_list(self, *, run: str | None = None, status: str | None = None, item: str | None = None,
                  stage: str | None = None, all_runs: bool = False) -> list[dict]:
        run = None if all_runs else self.current_run_id(run)
        if not run and not all_runs and self.session:
            return []
        statuses = set(status.split(",")) if status else None
        out = []
        for r in ([run] if run else [x["id"] for x in self._runs()]):
            for t in self._tasks(r):
                if statuses and t.get("status") not in statuses:
                    continue
                if item and t.get("item") != item:
                    continue
                if stage and t.get("stage") != stage:
                    continue
                out.append(t)
        return sorted(out, key=lambda t: (t.get("created_at", ""), t["id"]))

    # ------------------------------------------------------------ 워커

    def _liveness(self, raw: dict) -> str:
        "backend/v1 liveness. 끝난 워커(state 가 끝난 값)는 터미널이 열려 있어도(orca liveness `live`) exited 다."
        if str(raw.get("state") or "").lower() in SETTLED:
            return "exited"
        observation = raw.get("observation") or {}
        waiting = raw.get("waitingOnHuman")
        if waiting is True or str(waiting).lower() in WAITING_ON_HUMAN or observation.get("agentWait"):
            return "alive"
        value = str(raw.get("liveness") or "").lower()
        if value in DEAD:
            return "exited"
        if value in ALIVE:
            return "alive"
        return "unknown"

    def _dispatch(self, task: str, worker: str) -> dict:
        """그 Task 의 최근 Dispatch 가 이 워커면 dispatch-show 의 dispatch 레코드. 아니면 빈 dict."""
        def load():
            try:
                d = self.call("dispatch-show", "--task", task).get("dispatch") or {}
            except BackendError:
                return {}
            return d if d.get("id") == worker else {}
        return self._cached(("dispatch", task, worker), load)

    def _worker_rec(self, raw: dict, run: str) -> dict:
        """worker-list · worker-show 행 → 워커 레코드. 시작 시각은 기록 파일, 없으면 Task 의 created_at(명령을 부르지 않는다)."""
        wid, task = raw.get("dispatchId") or raw.get("id"), raw.get("taskId") or raw.get("task_id")
        state = str(raw.get("state") or "").lower()
        started = self._ledger()["started"].get(wid) or next(
            (t["created_at"] for t in self._tasks(run) if t["id"] == task), "")
        return {"id": wid, "task": task, "run": raw.get("runId") or run, "started_at": started,
                "state": "done" if state in SETTLED else "running", "outcome": state if state in SETTLED else None,
                "liveness": self._liveness(raw), "released": str(raw.get("terminalState") or "") in RELEASED_TERMINAL,
                "terminal": raw.get("terminal")}

    def _with_activity(self, w: dict) -> dict:
        """마지막 활동: 시작 · 받은 답과 후속 · 보낸 질문, 도는 워커면 orca 의 heartbeat · 진행 시각까지."""
        out = dict(w)
        times = [w.get("started_at")]
        if w.get("state") == "running" and w.get("task"):
            d = self._dispatch(w["task"], w["id"])
            if d:
                out["started_at"] = self._iso(d.get("dispatched_at") or d.get("created_at")) or w.get("started_at")
                times = [out["started_at"], self._iso(d.get("last_heartbeat_at")), self._iso(d.get("progress_updated_at"))]
        for m in self._messages(w["run"]):
            if m.get("auto"):
                continue
            if (m.get("to") == w["id"] and m.get("type") in ("reply", "message")) or \
                    (m.get("from") == w["id"] and m.get("type") == "question"):
                times.append(m.get("created_at"))
        out["last_activity"] = max((t for t in times if t), default=None)
        return out

    def _workers(self, run: str) -> list[dict]:
        def load():
            rows = self._list_rows("worker-list", "workers", "--run", run)
            recs = [self._worker_rec(w, run) for w in rows if w.get("dispatchId") or w.get("id")]
            return sorted(recs, key=lambda w: (str(w.get("started_at")), w["id"]))
        return self._cached(("workers", run), load)

    def worker_start(self, task: str, *, op_key: str | None = None) -> dict:
        done = self._op_done("worker", op_key)
        if done:
            return {"WORKER": done, "TASK": task, "STARTED_AT": self._ledger()["started"].get(done, ""),
                    "EXISTING": "yes"}
        t = self.task_get(task)
        if t.get("stage") not in WORKER_STAGES:
            raise BackendError(4, "no-worker-stage", f"stage {t.get('stage')} Task 에는 워커를 띄우지 않는다")
        if t.get("status") in FINAL_TASK:
            raise BackendError(3, "final", f"끝난 Task({t.get('status')})다")
        ws = [w for w in self._workers(t["run"]) if w["task"] == task]
        if t.get("status") == "dispatched" and ws and ws[-1]["liveness"] != "exited":
            raise BackendError(3, "busy", f"{task} 에 살아 있는 워커 {ws[-1]['id']} 가 있다")
        runtime = profile_mod.runtime_for(self.prof, "runner")
        args = ["--task", task, "--agent", AGENT_FOR_RUNTIME.get(runtime, runtime)]
        spec = t.get("spec") or ""
        m = re.search(r"^WORKSPACE:\s*(\S.*)$", spec, re.M)
        if m:
            args += ["--worktree", f"path:{Path(m.group(1).strip()).expanduser()}"]
        m = re.search(r"^MODELS:.*\brunner=([a-z]+)", spec, re.M)
        model = profile_mod.model_for(self.prof, m.group(1), runtime) if m else None
        model = model or profile_mod.model_for(self.prof, "runner", runtime)
        effort = profile_mod.effort_for(self.prof, "runner", runtime)
        if effort and not model:
            raise BackendError(2, "usage", f"Orca 워커의 efforts.runner.{runtime} 과 함께 모델을 정한다")
        if model:
            args += ["--model", model]
        if effort:
            args += ["--effort", effort]
        r = self.call("worker-start", *args, local=True)
        worker = find_id(r, "worker")
        if not worker:
            raise BackendError(1, "source", "worker-start 결과에서 Dispatch ID 를 찾지 못했다")
        at = self.now()
        self._ledger_put("dispatches", [worker], {"task": task, "run": t["run"]})
        self._ledger_put("started", [worker], at)
        self._op_put("worker", op_key, worker)
        return {"WORKER": worker, "TASK": task, "STARTED_AT": at}

    def worker_show(self, *, worker: str | None = None, task: str | None = None) -> dict:
        if worker:
            raw = self.call("worker-show", "--dispatch", worker)
            run = raw.get("runId") or ""
            if not run:
                raise BackendError(1, "source", f"worker-show {worker} 에 runId 가 없다")
            return self._with_activity(self._worker_rec(raw, run))
        if not task:
            raise BackendError(2, "usage", "worker 나 task 를 준다")
        t = self.task_get(task)
        ws = [w for w in self._workers(t["run"]) if w["task"] == task]
        if not ws:
            return {"task": task, "worker": None, "liveness": "missing"}
        return self._with_activity(ws[-1])

    def worker_list(self, run: str | None = None) -> list[dict]:
        run = self.current_run_id(run)
        runs = [run] if run else [x["id"] for x in self._runs()]
        return [self._with_activity(w) for r in runs for w in self._workers(r)]

    def worker_release(self, worker: str) -> dict:
        try:
            r = self.call("worker-release", "--dispatch", worker)
        except BackendError as exc:
            if exc.code == 1:
                return {"RELEASED": "unknown", "REASON": exc.reason}
            raise
        text = json.dumps(r)
        if "already_released" in text:
            return {"RELEASED": "already"}
        if "release_unknown" in text:
            return {"RELEASED": "unknown"}
        return {"RELEASED": "yes"}

    def worker_read(self, worker: str, lines: int = 80) -> str:
        """워커 출력 끝 lines 줄. orca 는 오래된 것부터 쪽(nextCursor)으로 주므로 끝까지 읽고 자른다(최대 30쪽)."""
        texts: list[str] = []

        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k == "text" and isinstance(v, str):
                        texts.append(v)
                    elif isinstance(v, (dict, list)):
                        walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)

        cursor = None
        for _ in range(30):
            r = self.call("worker-read", "--dispatch", worker, "--limit", "100", *(["--cursor", cursor] if cursor else []))
            transcript = r.get("transcript")
            walk(transcript if transcript is not None else r)
            cursor = (transcript or {}).get("nextCursor") if isinstance(transcript, dict) else r.get("nextCursor")
            if not cursor:
                break
        return "\n".join("\n".join(texts).splitlines()[-lines:])

    # ------------------------------------------------------------ 메시지

    def _msg_rec(self, raw: dict, run: str, handled: dict, items: dict, terminals: dict) -> dict:
        """orca 메일 → backend/v1 메시지. 보낸 쪽 · 받는 쪽은 `coordinator` 또는 워커(Dispatch) ID 로 읽는다.

        - `dispatch:<ctx>` 는 그 워커, `run:<run>` 은 코디네이터, 워커 터미널 핸들은 worker-list 의 terminal 로 워커를 찾는다.
        - 워커에게 간 메일의 보낸 쪽이 세션 핸들(`orca_…`)이면 코디네이터가 채팅에서 보낸 것으로 본다.
        - `escalation` 과, 워커 터미널 핸들이 보낸 진행 안내(payload 에 PROGRESS_KEYS)는 `notice` · `auto: true` 다.
        """
        try:
            payload = json.loads(raw.get("payload") or "null") or {}
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        kind = raw.get("type") or ""
        from_h, to_h = raw.get("from_handle") or "", raw.get("to_handle") or ""

        def who(handle: str) -> str:
            if handle.startswith("dispatch:"):
                return handle.split(":", 1)[1]
            if handle.startswith("run:"):
                return "coordinator"
            return terminals.get(handle) or payload.get("dispatchId") or handle

        frm, to = who(from_h), who(to_h)
        if to_h.startswith("dispatch:") and from_h.startswith("orca_"):
            frm = "coordinator"
        thread, auto, outcome = raw.get("thread_id"), False, None
        if kind == "question":
            mtype, thread = "question", raw["id"]
        elif kind == "worker_done":
            mtype, outcome = "done", payload.get("outcome")
        elif kind == "escalation" or (kind == "status" and PROGRESS_KEYS & set(payload)):
            mtype, auto = "notice", True
        elif frm == "coordinator" and to != "coordinator" and thread:
            mtype = "reply"
        else:
            mtype = "message"
        task = payload.get("taskId")
        return {"id": raw["id"], "run": raw.get("run_id") or run, "type": mtype, "from": frm, "to": to,
                "thread": thread if mtype in ("question", "reply") else None, "subject": raw.get("subject"),
                "created_at": self._iso(raw.get("created_at")), "handled": raw["id"] in handled,
                "handled_at": handled.get(raw["id"]), "auto": auto, "outcome": outcome, "body": raw.get("body", ""),
                "task": task, "item": items.get(task)}

    def _messages(self, run: str) -> list[dict]:
        def load():
            rows = self.call("inbox", "--run", run, "--limit", "5000", "--full").get("messages") or []
            handled = self._ledger()["handled"]
            items = {t["id"]: t.get("item") for t in self._tasks(run)}
            terminals = {w["terminal"]: w["id"] for w in self._workers(run) if w.get("terminal")}
            recs = [self._msg_rec(m, run, handled, items, terminals) for m in rows if m.get("id")]
            return sorted(recs, key=lambda m: (str(m.get("created_at")), m["id"]))
        return self._cached(("msgs", run), load)

    def msg_get(self, msg: str) -> dict:
        for r in self._runs():
            for m in self._messages(r["id"]):
                if m["id"] == msg:
                    return m
        raise BackendError(2, "not-found", f"{msg} 가 없다")

    def msg_ask(self, body: str, *, task: str | None = None, frm: str | None = None) -> dict:
        r = self.call("ask", "--question", body)
        qid = find_id(r, "msg")
        if not qid:
            raise BackendError(1, "source", "ask 결과에서 질문 ID 를 찾지 못했다")
        return {"ASK": qid, "QID": qid}

    def _unanswered(self, worker: str, run: str) -> list[str]:
        answered = self._ledger()["answered"]
        msgs = self._messages(run)
        replied = {m.get("thread") for m in msgs if m.get("type") == "reply"}
        return [m["id"] for m in msgs if m.get("type") == "question" and m.get("from") == worker
                and m["id"] not in replied and m["id"] not in answered]

    def msg_reply(self, thread: str, body: str) -> dict:
        ask = self.msg_get(thread)
        if ask.get("type") != "question":
            raise BackendError(2, "usage", f"{thread} 는 질문이 아니다")
        self._need_running(ask.get("from") or "", ask["run"])
        r = self._call_with_file("reply", "--body-file", body, "--id", thread)
        self._ledger_put("answered", [thread], self.now())
        task = ask.get("task") or ""
        status = ""
        if task:
            status = self._unblock(task)
        return {"MSG": find_id(r, "msg") or "", "TASK": task, "TASK_STATUS": status}

    def _need_running(self, worker: str, run: str) -> None:
        """워커가 끝났으면(state 가 끝난 값) `3 inactive`. 질문 뒤 턴을 끝낸 워커는 state 가 그대로라 막지 않는다."""
        w = next((x for x in self._workers(run) if x["id"] == worker), None)
        if w is not None and w.get("state") == "done":
            raise BackendError(3, "inactive", f"워커 {worker} 가 끝났다({w.get('outcome')})")

    def _unblock(self, task: str) -> str:
        """게이트로 막힌 워커 Task 의 pending 게이트가 모두 풀렸으면 dispatched 로 되돌린다(감독이 막았을 때만)."""
        try:
            t = self.task_get(task)
        except BackendError:
            return ""
        held = (t.get("result") or "").split(" — ", 1)[0].strip() in HELD_RESULTS
        if t.get("status") != "blocked" or held or t.get("stage") not in WORKER_STAGES:
            return t.get("status", "")
        if any(g.get("task") == task for g in self.gate_list(run=t["run"], status="pending")):
            return "blocked"
        self.call("task-update", "--id", task, "--status", "dispatched")
        return "dispatched"

    def msg_send(self, body: str, *, task: str | None = None, to: str | None = None,
                 subject: str | None = None) -> dict:
        if to:
            w = self.worker_show(worker=to)
        elif task:
            w = self.worker_show(task=task)
            if not w.get("id"):
                raise BackendError(3, "inactive", f"{task} 에 워커가 없다")
        else:
            raise BackendError(2, "usage", "task 나 to 를 준다")
        if w.get("state") == "done":
            raise BackendError(3, "inactive", f"워커 {w['id']} 가 끝났다({w.get('outcome')})")
        waiting = self._unanswered(w["id"], w["run"])
        if waiting:
            raise BackendError(3, "waiting-reply", f"워커가 답을 기다린다({', '.join(waiting)})")
        first = (body.strip().splitlines() or [""])[0].split()
        subject = subject or (first[0] if first else "message")
        r = self._call_with_file("send", "--body-file", body, "--to", f"dispatch:{w['id']}", "--subject", subject)
        return {"MSG": find_id(r, "msg") or "", "TO": w["id"]}

    def msg_inbox(self, *, run: str | None = None, to: str = "coordinator", include_handled: bool = True,
                  mark_handled: bool = False, since: str | None = None, limit: int | None = None,
                  all_runs: bool = False) -> list[dict]:
        run = None if all_runs else self.current_run_id(run)
        if not run and not all_runs and self.session:
            return []
        msgs = [m for r in ([run] if run else [x["id"] for x in self._runs()]) for m in self._messages(r)]
        out = [dict(m) for m in msgs if m.get("to") == to and (include_handled or not m.get("handled"))
               and (not since or str(m.get("created_at")) >= since)]
        out.sort(key=lambda m: (str(m.get("created_at")), m["id"]))
        if limit:
            out = out[:limit]
        if mark_handled:
            if to == "coordinator":
                self._fill_done_results([m for m in out if m.get("type") == "done" and not m.get("handled")])
            at = self.now()
            fresh = [m["id"] for m in out if not m.get("handled")]
            if fresh:
                self._ledger_put("handled", fresh, at)
                self._cache.clear()
            for m in out:
                if not m.get("handled"):
                    m["handled"], m["handled_at"] = True, at
        return out

    def _fill_done_results(self, dones: list[dict]) -> None:
        """완료 보고를 처리할 때, 워커가 채우지 못한 Task result 를 본문 첫 줄로 채운다(코디네이터 쪽)."""
        for m in dones:
            first_line = (str(m.get("body", "")).strip().splitlines() or [""])[0].strip()
            word = first_line.split()[0] if first_line else ""
            if not m.get("task") or word not in DONE_FIRST:
                continue
            try:
                t = self.task_get(m["task"])
            except BackendError:
                continue
            if t.get("result"):
                continue
            status, code = DONE_FIRST[word]
            self.call("task-update", "--id", t["id"], "--status",
                      t["status"] if t.get("status") in FINAL_TASK else status, "--result", code or f"failed — {first_line}")

    def msg_worker_done(self, body: str, *, task: str | None = None, frm: str | None = None,
                        outcome: str | None = None) -> dict:
        first_line = (body.strip().splitlines() or [""])[0].strip()
        word = first_line.split()[0] if first_line else ""
        if word not in DONE_FIRST:
            raise BackendError(2, "usage", "완료 보고 첫 줄은 DONE · HANDOFF · DESIGN · BLOCKED · FAILED 로 시작한다")
        outcome = outcome or ("failed" if word in ("BLOCKED", "FAILED") else "succeeded")
        if outcome not in ("succeeded", "failed"):
            raise BackendError(2, "usage", "outcome 은 succeeded · failed 다")
        links = self._ledger()["dispatches"]
        known = [wid for wid, link in links.items() if link["task"] == task]
        if not frm:
            if len(known) != 1:
                raise BackendError(3, "ambiguous-dispatch", "기동 때 받은 워커 ID 를 --from 으로 지정한다")
            frm = known[0]
        link = links.get(frm)
        if link is None:  # 기동 기록이 없는 이전 버전의 워커
            raw = self.call("worker-show", "--dispatch", frm)
            link = {"task": raw.get("taskId"), "run": raw.get("runId")}
        if not link["run"] or not link["task"] or (task and link["task"] != task):
            raise BackendError(3, "dispatch-mismatch", "완료 보고의 Task 와 워커가 다르다")
        task = link["task"]
        digest = hashlib.sha256(body.encode()).hexdigest()
        name = hashlib.sha256(frm.encode()).hexdigest()
        path = self.ledger_path.parent / "orca-done" / f"{name}.json"
        with fsutil.file_lock(path):
            receipt = {"task": task, "outcome": outcome, "digest": digest}
            if path.exists():
                old = fsutil.read_json(path)
                if any(old.get(k) != v for k, v in receipt.items()):
                    raise BackendError(3, "done-conflict", "같은 워커의 기존 완료 보고와 다르다")
                msg = old.get("msg")
                if not msg:
                    # 응답을 잃었으면 같은 실행의 받은 편지함만 대조한다. 새 전송을 추측하지 않는다.
                    self._cache.clear()
                    msg = next((m["id"] for m in self._messages(link["run"])
                                if m["type"] == "done" and m["from"] == frm and m["task"] == task
                                and m["outcome"] == outcome and m["body"] == body), None)
                    if not msg:
                        raise BackendError(3, "done-unknown", "전송 결과가 불명확하다. 기존 Run 의 수신 기록을 확인한다")
                out = {"EXISTING": "yes"}
            else:
                fsutil.write_json(path, receipt)
                try:
                    result = self._call_with_file("send", "--body-file", body, "--type", "worker_done",
                                                  "--outcome", outcome, "--subject", "done",
                                                  "--task-id", task, "--dispatch-id", frm)
                except BackendError as exc:
                    if exc.extra.get("ORCA_ERROR") in ("missing_dispatch_id", "missing_task_id",
                                                       "dispatch_not_found", "invalid_outcome"):
                        path.unlink()  # 서버가 전송을 거부했다.
                    raise
                msg = find_id(result, "msg")
                if not msg:
                    raise BackendError(3, "done-unknown", "완료 메시지 ID 가 없다. 같은 보고로 수신 기록을 확인한다")
                out = {}
            fsutil.write_json(path, {**receipt, "msg": msg})
            return {**out, "MSG": msg, "TASK": task, "OUTCOME": outcome}

    # ------------------------------------------------------------ 게이트

    def _gate_rec(self, raw: dict, run: str, holders: dict, answered: dict) -> dict | None:
        holder = holders.get(raw.get("task_id") or raw.get("taskId"))
        m = GATE_MARK_RE.search((holder or {}).get("spec") or "")
        if not m:
            return None
        try:
            meta = json.loads(m.group(1))
        except ValueError:
            return None
        rec = {k: meta.get(k) for k in GATE_FIELDS if k in meta}
        resolved_at = self._iso(raw.get("resolved_at"))
        resolution = raw.get("resolution")
        if isinstance(resolution, str) and not resolution.startswith("moved -> "):
            # orca 화면에서 판정하면 선택지 글이 그대로 온다. 워커 게이트는 번호, 감독 게이트는 선택지 글로 맞춘다
            resolution = self._normalize_resolution(rec, resolution)
        rec.update({"id": raw["id"], "run": raw.get("run_id") or run, "status": raw.get("status", ""),
                    "resolution": resolution, "resolved_at": resolved_at or None,
                    "created_at": meta.get("created_at") or self._iso(raw.get("created_at")), "holder": holder["id"]})
        for k in ("moved_from", "op_key"):
            if meta.get(k):
                rec[k] = meta[k]
        at = answered.get(rec.get("qid") or "")
        rec["answered_at"] = at if at and rec["status"] == "resolved" and str(at) >= str(resolved_at) else None
        return rec

    def _gates(self, run: str) -> list[dict]:
        def load():
            rows = self.call("gate-list", "--run", run, "--full").get("gates") or []
            holders = {t["id"]: t for t in self._tasks(run)}
            answered = self._ledger()["answered"]
            recs = [self._gate_rec(g, run, holders, answered) for g in rows if g.get("id")]
            return sorted((g for g in recs if g), key=lambda g: (str(g.get("created_at")), g["id"]))
        return self._cached(("gates", run), load)

    def gate_list(self, *, run: str | None = None, status: str = "pending", item: str | None = None,
                  qid: str | None = None, kind: str | None = None, all_runs: bool = False) -> list[dict]:
        run = None if all_runs else self.current_run_id(run)
        if not run and not all_runs and self.session:
            return []
        out = []
        for r in ([run] if run else [x["id"] for x in self._runs()]):
            for g in self._gates(r):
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

    def _gate(self, gate: str) -> dict:
        for g in self.gate_list(status="all", all_runs=True):
            if g["id"] == gate:
                return g
        raise BackendError(2, "not-found", f"{gate} 가 없다")

    def _duplicate(self, rec: dict) -> dict | None:
        for g in self.gate_list(status="pending", all_runs=True):
            if g["id"] == rec.get("moved_from"):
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
            run = self.task_get(task)["run"]
        if not run and fields.get("qid"):
            run = self.msg_get(fields["qid"])["run"]
        run = self.current_run_id(run)
        if not run:
            raise BackendError(2, "no-run", "게이트를 둘 Run 이 없다(--run 또는 run open)")
        done = self._op_done("gate", op_key)
        if done:
            return {"GATE": done, "EXISTING": "yes"}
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
        meta = {k: v for k, v in rec.items() if k not in ("id", "status")}
        for k in ("moved_from",):
            if fields.get(k):
                meta[k] = fields[k]
        if op_key:
            meta["op_key"] = op_key
        spec = "\n\n".join(x for x in (str(rec.get("question", "")), rec.get("card") or "") if x)
        spec += "\n\n<!-- aw:gate " + json.dumps(meta, ensure_ascii=False) + " -->\n"
        head = rec.get("question_id") or rec["kind"]
        holder = self.task_create(item=rec["item"], stage="gate", title=f"{rec['kind']} {head}", spec=spec, run=run,
                                  status="blocked", due=rec.get("due"), moved_from=fields.get("moved_from"),
                                  op_key=f"{op_key}:holder" if op_key else None)["TASK"]
        r = self.call("gate-create", "--task", holder, "--question", serialize_question(rec),
                      "--options", json.dumps(rec.get("options") or [], ensure_ascii=False))
        gate = find_id(r, "gate")
        if not gate:
            raise BackendError(1, "source", "gate-create 결과에서 게이트 ID 를 찾지 못했다")
        self._op_put("gate", op_key, gate)
        if task:
            t = self.task_get(task)
            if t.get("stage") in GATE_STAGES and t.get("status") not in FINAL_TASK and t.get("status") != "blocked":
                self.call("task-update", "--id", task, "--status", "blocked")
        return {"GATE": gate, "EXISTING": "no"}

    def _close_holder(self, g: dict, result: str) -> None:
        holder = g.get("holder")
        if not holder:
            return
        try:
            self.task_update(holder, status="completed", result=result)
        except BackendError as exc:
            if exc.error not in ("final", "not-found"):
                raise

    def gate_resolve(self, gate: str, resolution: str) -> dict:
        g = self._gate(gate)
        if g.get("status") == "resolved":
            raise BackendError(3, "already-resolved", "이미 풀렸다", RESOLUTION=g.get("resolution", ""))
        if not resolution.strip():
            raise BackendError(2, "usage", "답이 비었다")
        g = dict(g)
        g.update({"status": "resolved", "resolution": self._normalize_resolution(g, resolution),
                  "resolved_at": self.now()})
        errors = self.gate_errors({k: v for k, v in g.items() if k in GATE_FIELDS})
        if errors:
            raise BackendError(2, "invalid-gate", "gate/v1 위반", violations=errors)
        try:
            self.call("gate-resolve", "--id", gate, "--resolution", g["resolution"])
        except BackendError as exc:
            if exc.error == "already-resolved":
                fresh = self._gate(gate)
                raise BackendError(3, "already-resolved", "이미 풀렸다", RESOLUTION=fresh.get("resolution", "")) from exc
            raise
        self._close_holder(g, "resolved")
        out = {"GATE": gate, "RESOLVED_AT": g["resolved_at"], "RESOLUTION": g["resolution"]}
        out.update(self.bundle_answer(g))
        return out

    def gate_move(self, gate: str, to_run: str) -> dict:
        """워커 없는 게이트를 다른 Run 으로 옮긴다: 새 Task · 새 게이트 → 옛 Task 닫기 → 옛 게이트 풀기 → 옛 담는 Task 닫기.

        orca 에는 이 명령이 없다. 중간에 끊긴 뒤 다시 부르면 남은 단계부터 한다. 옛 게이트가 이미
        `moved -> <새 게이트>` 로 풀렸으면 닫기만 마저 하고 같은 결과를 돌려준다.
        """
        old = self._gate(gate)
        self.run_json(to_run)
        if old.get("source") == "worker" or old.get("kind") not in WORKERLESS_KINDS:
            raise BackendError(4, "worker-gate", "워커 질문 게이트는 옮기지 않는다")
        if old["run"] == to_run:
            raise BackendError(2, "usage", "같은 Run 으로는 옮기지 않는다")
        new_gate = next((g for g in self.gate_list(run=to_run, status="all") if g.get("moved_from") == gate), None)
        if old.get("status") != "pending" and not (new_gate and old.get("resolution") == f"moved -> {new_gate['id']}"):
            raise BackendError(3, "already-resolved", "이미 풀린 게이트다", RESOLUTION=old.get("resolution", ""))
        new_task = None
        if old.get("task"):
            new_task = next((t for t in self.task_list(run=to_run) if t.get("moved_from") == old["task"]), None)
        if new_gate is None:
            if old.get("task") and new_task is None:
                ot = self.task_get(old["task"])
                created = self.task_create(item=ot["item"], stage=ot["stage"], title=ot.get("title"),
                                           spec=ot.get("spec", ""), run=to_run, status="blocked", due=ot.get("due"),
                                           moved_from=old["task"])
                new_task = self.task_get(created["TASK"])
            fields = {k: old.get(k) for k in GATE_FIELDS if k not in ("id", "status", "resolution", "resolved_at",
                                                                      "answered_at")}
            fields["task"] = new_task["id"] if new_task else None
            fields["moved_from"] = gate
            made = self.gate_create({k: v for k, v in fields.items() if v is not None}, run=to_run)
            new_gate = self._gate(made["GATE"])
        if old.get("task"):
            try:
                self.task_update(old["task"], status="completed", result="moved")
            except BackendError as exc:
                if exc.error != "final":
                    raise
        if old.get("status") == "pending":
            self.call("gate-resolve", "--id", gate, "--resolution", f"moved -> {new_gate['id']}")
        self._close_holder(old, "moved")
        return {"GATE": new_gate["id"], "TASK": new_task["id"] if new_task else "", "FROM": gate}
