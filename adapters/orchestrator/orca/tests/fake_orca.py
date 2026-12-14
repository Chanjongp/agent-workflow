"""테스트용 가짜 `orca` CLI. `orca orchestration <명령> … --json` 의 일부를 JSON 파일 상태로 흉내 낸다.

- 상태 파일: 환경 변수 FAKE_ORCA_STATE. 시각: FAKE_ORCA_NOW(UTC `YYYY-MM-DD HH:MM:SS`, 없으면 지금).
- 부르는 쪽: FAKE_ORCA_CALLER(코디네이터 터미널, 기본 term_coord). 워커로 부를 때는 FAKE_ORCA_DISPATCH=<ctx_…>.
- 레코드 키와 바꾸기 명령의 결과 모양은 실제 orca 1.4.288 에서 본 것과 같다(2026-12-11 시험 Run).
  예: task-create → {taskId, status: ready}, gate-create → {gateId, taskId, status}, worker_done 은 Task result 에
  provenance JSON 을 남긴다, 끝난 워커도 터미널이 열려 있으면 liveness `live`, 풀린 게이트 다시 풀기는 answer_conflict,
  워커의 task-update 는 run_required.
- 호출마다 argv 를 상태의 calls 에 남긴다. 테스트가 넘긴 플래그를 확인한다.
- 실제 orca 와 맞춘 동작: 오류여도 종료 0, inbox 는 최신 것부터, worker-read 는 오래된 것부터 쪽(nextCursor),
  `--retry-request` 는 이미 기록된 요청 ID 만 받는다(모르는 ID 는 request_not_found), 워커는 task-update 를 못 한다.
  끝난 워커에게 보내는 메일이 거부되는지는 모른다. 그래서 받아 준다(어댑터가 먼저 막는지 본다).
- 테스트 도우미 명령: `x-escalate --dispatch <ctx>`(워커 종료 알림 메일), `x-exit --dispatch <ctx>`(보고 없이 멈춤),
  `x-liveness --dispatch <ctx> --value <v>`, `x-session-mail --dispatch <ctx> [--thread <msg>]`(채팅 세션 핸들이 워커에게
  보낸 메일), `x-progress --dispatch <ctx>`(워커 터미널 핸들의 진행 안내), `x-heartbeat --dispatch <ctx>`.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
from pathlib import Path

def now() -> str:
    return os.environ.get("FAKE_ORCA_NOW") or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def iso(ts: str) -> str:
    return ts.replace(" ", "T") + "Z"


def load(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"seq": 0, "runs": {}, "bound": {}, "tasks": {}, "workers": {}, "msgs": [], "gates": {}, "receipts": {},
            "calls": []}


def parse(argv: list[str]) -> dict:
    opts, key = {}, None
    for a in argv:
        if a.startswith("--"):
            key = a[2:]
            opts[key] = True
        elif key:
            opts[key] = a
            key = None
    return opts


def new_id(state: dict, prefix: str) -> str:
    state["seq"] += 1
    return f"{prefix}_{state['seq']:012x}"


class Fail(Exception):
    def __init__(self, code: str, message: str, data: dict | None = None):
        super().__init__(message)
        self.code = code
        self.data = data


def body_of(o: dict) -> str:
    if isinstance(o.get("body-file"), str):
        return Path(o["body-file"]).read_text(encoding="utf-8")
    return o.get("body") if isinstance(o.get("body"), str) else ""


def mail(state: dict, run: str, frm: str, to: str, kind: str, subject: str, body: str, thread=None, payload=None):
    m = {"id": new_id(state, "msg"), "run_id": run, "from_handle": frm, "to_handle": to, "subject": subject,
         "body": body, "type": kind, "priority": "normal", "thread_id": thread,
         "payload": json.dumps(payload) if payload else None, "read": 0, "sequence": len(state["msgs"]) + 1,
         "created_at": iso(now()), "delivered_at": iso(now())}
    state["msgs"].append(m)
    return m


def run_of_caller(state: dict) -> str:
    run = state["bound"].get(os.environ.get("FAKE_ORCA_CALLER", "term_coord"))
    if not run:
        raise Fail("no_bound_run", "this terminal is not bound to a Run")
    return run


def need(state: dict, kind: str, key: str) -> dict:
    table = {"run": "runs", "task": "tasks", "gate": "gates", "worker": "workers"}[kind]
    if key not in state[table]:
        raise Fail(f"{kind}_not_found", f"{kind} {key} was not found.")
    return state[table][key]


def handle(state: dict, cmd: str, o: dict):
    caller = os.environ.get("FAKE_ORCA_CALLER", "term_coord")
    if cmd == "run-create":
        rid = new_id(state, "run")
        state["runs"][rid] = {"id": rid, "objective": o["objective"], "generation": 1}
        state["bound"][caller] = rid
        return {"runId": rid, "objective": o["objective"]}
    if cmd == "run-use":
        run = need(state, "run", o["id"])
        run["generation"] += 1
        # 코디네이터는 하나다. 넘겨받으면 옛 세션의 run-current 는 이 Run 이 아니다
        state["bound"] = {h: rid for h, rid in state["bound"].items() if rid != run["id"]}
        state["bound"][caller] = run["id"]
        return {"runId": run["id"], "objective": run["objective"]}
    if cmd == "run-current":
        return {"runId": state["bound"].get(caller)}
    if cmd == "run-list":
        return {"runs": [{"id": r["id"], "objective": r["objective"]} for r in state["runs"].values()]}
    if cmd == "run-show":
        r = need(state, "run", o["id"])
        if o.get("full"):
            coord = next((h for h, rid in state["bound"].items() if rid == r["id"]), None)
            return {"run": {"id": r["id"], "objective": r["objective"], "coordinator_handle": coord,
                            "consumer_generation": r["generation"], "legacy": 0,
                            "created_at": "2026-12-09T00:00:00Z", "updated_at": "2026-12-09T00:00:00Z"},
                    "removedWork": {}}
        return {"runId": r["id"], "objective": r["objective"], "removedWork": {}}
    if cmd == "task-create":
        need(state, "run", o["run"])
        spec = Path(o["spec-file"]).read_text(encoding="utf-8") if "spec-file" in o else o.get("spec", "")
        tid = new_id(state, "task")
        state["tasks"][tid] = {"id": tid, "parent_id": None, "task_title": o["task-title"], "display_name": o["task-title"],
                               "spec": spec, "status": "ready", "deps": "[]", "result": None, "created_at": now(),
                               "completed_at": None, "run_id": o["run"]}
        return {"taskId": tid, "status": "ready"}
    if cmd == "task-list":
        rows = [t for t in state["tasks"].values() if t["run_id"] == o["run"]]
        return {"runId": o["run"], "legacyReadOnly": False, "tasks": rows, "count": len(rows)}
    if cmd == "task-update":
        if os.environ.get("FAKE_ORCA_DISPATCH"):
            raise Fail("run_required", "No Run is bound.")
        t = need(state, "task", o["id"])
        t["status"] = o["status"]
        if isinstance(o.get("result"), str):
            t["result"] = o["result"]
        t["completed_at"] = now() if o["status"] in ("completed", "failed") else None
        return {"task": {"id": t["id"], "status": t["status"]}}
    if cmd == "worker-start":
        t = need(state, "task", o["task"])
        wid = new_id(state, "ctx")
        state["workers"][wid] = {"dispatchId": wid, "taskId": t["id"], "runId": t["run_id"], "state": "running",
                                 "liveness": "live", "terminal": f"structworker_{wid}", "terminalState": "active",
                                 "workspace": o.get("worktree", "current"), "host": "local",
                                 "dispatched_at": now(), "agent": o.get("agent"), "model": o.get("model"),
                                 "last_heartbeat_at": None}
        t["status"] = "dispatched"
        return {"dispatchId": wid, "taskId": t["id"], "runId": t["run_id"], "state": "ready", "agent": o.get("agent"),
                "model": o.get("model"), "mode": "structured", "terminal": f"structworker_{wid}",
                "workspace": f"repo::{o.get('worktree', 'current')}", "next": "Orca wakes you when workers report."}
    if cmd == "worker-list":
        rows = sorted((w for w in state["workers"].values() if w["runId"] == o["run"]),
                      key=lambda w: w["dispatched_at"], reverse=True)
        start = int(o.get("cursor") or 0)
        limit = int(o.get("limit") or 100)
        page = rows[start:start + limit]
        out = [{k: w[k] for k in ("dispatchId", "taskId", "state", "liveness", "terminal", "terminalState",
                                  "workspace", "host")} for w in page]
        nxt = str(start + limit) if start + limit < len(rows) else None
        return {"workers": out, "scope": {"run": o["run"], "source": "flag"}, "nextCursor": nxt, "warnings": []}
    if cmd == "worker-show":
        w = need(state, "worker", o["dispatch"])
        out = {k: w[k] for k in ("dispatchId", "taskId", "runId", "state", "liveness", "terminal", "terminalState",
                                 "workspace")}
        out["waitingOnHuman"] = "unknown"
        return out
    if cmd == "dispatch-show":
        ws = [w for w in state["workers"].values() if w["taskId"] == o["task"]]
        if not ws:
            raise Fail("dispatch_not_found", "no dispatch")
        w = max(ws, key=lambda x: x["dispatched_at"])
        return {"dispatch": {"id": w["dispatchId"], "task_id": w["taskId"], "status": w["state"],
                             "dispatched_at": w["dispatched_at"], "created_at": w["dispatched_at"],
                             "consumer_generation": state["runs"][w["runId"]]["generation"], "run_id": w["runId"],
                             "last_heartbeat_at": w.get("last_heartbeat_at"), "progress_updated_at": None}}
    if cmd == "worker-release":
        w = need(state, "worker", o["dispatch"])
        if w["terminalState"] == "released":
            return {"dispatchId": w["dispatchId"], "state": "already_released", "processAction": "none"}
        w["terminalState"] = "released"
        return {"dispatchId": w["dispatchId"], "state": "released", "processAction": "closed_agent_terminal"}
    if cmd == "worker-read":
        need(state, "worker", o["dispatch"])
        lines = [f"line {n}" for n in range(1, 6)]
        start, limit = int(o.get("cursor") or 0), int(o.get("limit") or 100)
        page = lines[start:start + min(limit, 2)]
        nxt = str(start + 2) if start + 2 < len(lines) else None
        msgs = [{"id": f"m{start + i}", "role": "assistant", "blocks": [{"type": "text", "text": t}]}
                for i, t in enumerate(page)]
        return {"dispatchId": o["dispatch"], "source": "transcript",
                "transcript": {"messages": msgs, "nextCursor": nxt, "limited": nxt is not None},
                "status": {"worker": "done", "liveness": "exited"}}
    if cmd == "ask":
        wid = os.environ.get("FAKE_ORCA_DISPATCH")
        if not wid:
            raise Fail("not_a_worker", "ask needs a worker")
        w = need(state, "worker", wid)
        m = mail(state, w["runId"], f"dispatch:{wid}", f"run:{w['runId']}", "question", "Question", o["question"],
                 payload={"taskId": w["taskId"], "dispatchId": wid, "question": o["question"], "options": []})
        m["thread_id"] = m["id"]
        return {"messageId": m["id"], "pending": True, "next": "End your turn; Orca wakes you with the answer."}
    if cmd == "reply":
        q = next((m for m in state["msgs"] if m["id"] == o["id"]), None)
        if q is None:
            raise Fail("message_not_found", "no message")
        m = mail(state, q["run_id"], f"run:{q['run_id']}", q["from_handle"], "status", "Re: Question", body_of(o),
                 thread=q["id"])
        return {"messageId": m["id"], "next": "Finish the rest of your mail."}
    if cmd == "send":
        if o.get("type") == "worker_done":
            wid = o.get("dispatch-id")
            if not wid:
                raise Fail("missing_dispatch_id", "worker_done requires --dispatch-id")
            w = need(state, "worker", wid)
            w.update(state=o["outcome"], terminalState="reclaimable")
            t = state["tasks"][w["taskId"]]
            m = mail(state, w["runId"], w["terminal"], f"run:{w['runId']}", "worker_done", o.get("subject", ""),
                     body_of(o), payload={"taskId": w["taskId"], "dispatchId": wid, "outcome": o["outcome"]})
            if t["status"] not in ("completed", "failed"):
                t["status"] = "completed" if o["outcome"] == "succeeded" else "failed"
                t["completed_at"] = now()
                t["result"] = json.dumps({"provenance": "worker_report", "outcome": o["outcome"], "messageId": m["id"],
                                          "subject": o.get("subject", ""), "body": body_of(o)}, ensure_ascii=False)
            return {"messageId": m["id"], "lifecycle": "completed", "next": "Recorded. End your turn."}
        if o["to"].startswith("run:"):
            run = need(state, "run", o["to"].removeprefix("run:"))
            m = mail(state, run["id"], caller, o["to"], o.get("type", "status"), o.get("subject", ""), body_of(o))
            return {"messageId": m["id"]}
        wid = o["to"].split(":", 1)[1]
        w = need(state, "worker", wid)
        m = mail(state, w["runId"], f"run:{w['runId']}", o["to"], "status", o.get("subject", ""), body_of(o))
        return {"messageId": m["id"]}
    if cmd == "inbox":
        rows = [m for m in reversed(state["msgs"]) if m["run_id"] == o["run"]]
        return {"messages": rows[: int(o.get("limit") or 50)], "count": len(rows)}
    if cmd == "gate-create":
        t = need(state, "task", o["task"])
        gid = new_id(state, "gate")
        state["gates"][gid] = {"id": gid, "task_id": t["id"], "status": "pending", "question": o["question"],
                               "options": o.get("options") or "[]", "resolution": None, "resolved_at": None,
                               "created_at": now(), "run_id": t["run_id"]}
        t["status"] = "blocked"
        return {"gateId": gid, "taskId": t["id"], "status": "pending"}
    if cmd == "gate-list":
        rows = [g for g in state["gates"].values() if g["run_id"] == o["run"]]
        return {"gates": rows, "runId": o["run"]}
    if cmd == "gate-resolve":
        g = need(state, "gate", o["id"])
        if g["status"] == "resolved":
            raise Fail("answer_conflict", f"Gate {g['id']} is already resolved with resolution: {g['resolution']}")
        g.update(status="resolved", resolution=o["resolution"], resolved_at=now())
        t = state["tasks"][g["task_id"]]
        if t["status"] == "blocked":
            t["status"] = "ready"
        return {"gateId": g["id"], "taskId": g["task_id"], "status": "resolved"}
    if cmd == "x-escalate":
        w = need(state, "worker", o["dispatch"])
        mail(state, w["runId"], f"structworker_{w['dispatchId']}", f"run:{w['runId']}", "escalation",
             "Worker stopped without reporting", "stopped",
             payload={"taskId": w["taskId"], "dispatchId": w["dispatchId"], "handle": "h", "stopReason": "exited"})
        return {}
    if cmd == "x-exit":
        w = need(state, "worker", o["dispatch"])
        w.update(liveness="exited")
        return {}
    if cmd == "x-liveness":
        need(state, "worker", o["dispatch"])["liveness"] = o["value"]
        return {}
    if cmd == "x-heartbeat":
        need(state, "worker", o["dispatch"])["last_heartbeat_at"] = now()
        return {}
    if cmd == "x-session-mail":
        w = need(state, "worker", o["dispatch"])
        thread = o.get("thread") if isinstance(o.get("thread"), str) else None
        mail(state, w["runId"], "orca_session_abc_id", f"dispatch:{w['dispatchId']}", "status",
             "Re: Question" if thread else "note", "D-1: 1" if thread else "note", thread=thread)
        return {}
    if cmd == "x-progress":
        w = need(state, "worker", o["dispatch"])
        mail(state, w["runId"], w["terminal"], f"run:{w['runId']}", "status", "Worker has made no progress", "-",
             payload={"lastSeen": now(), "modelWait": False})
        return {}
    raise Fail("unknown_command", f"unknown command {cmd}")


def handle_agent(state: dict, cmd: str, o: dict):
    """세션 명령(`agent launch` · `agent show` · `chat rename` · `terminal list|rename`).

    상태 `agents`: {세션 ID: {kind: chat|terminal, state, handle, name}}. 시험 도우미 `x-agent-state --id <s> --value <v>`
    (값 closed 면 places 가 빈 목록), `x-launch-fail --value <operationId> [--created yes]`(다음 launch 를 응답 잃음으로
    실패시킨다. `--created yes` 면 세션은 실제로 뜨고 응답만 잃는다).
    """
    agents = state.setdefault("agents", {})
    if cmd == "agent-launch":
        fail = state.pop("launch_fail", None)
        retry = o.get("retry-launch") if isinstance(o.get("retry-launch"), str) else None
        launches = state.setdefault("launches", {})
        if retry and retry in launches:
            return state["launches"][retry]
        if fail and not fail.get("created"):
            raise Fail("launch_reply_lost", f"lost reply; retry with --retry-launch {fail['op']}",
                       {"operationId": fail["op"]})
        sid = f"sess-{state['seq'] + 1:04d}"
        state["seq"] += 1
        kind = "chat" if o.get("surface") == "chat" else "terminal"
        handle = f"term_{sid}" if kind == "terminal" else None
        agents[sid] = {"kind": kind, "state": "working", "handle": handle, "name": ""}
        outcome = {"kind": "structured" if kind == "chat" else "terminal", "sessionId": sid}
        if handle:
            outcome["handle"] = handle
        result = {"operationId": (fail or {}).get("op") or retry or f"op-{sid}", "outcome": outcome,
                  "prompt": {"outcome": "journaled"}}
        state["launches"][result["operationId"]] = result
        if fail:  # 세션은 떴는데 응답만 잃었다
            raise Fail("launch_reply_lost", f"lost reply; retry with --retry-launch {fail['op']}",
                       {"operationId": fail["op"]})
        return result
    if cmd == "agent-show":
        sid = o.get("id") if isinstance(o.get("id"), str) else o.get("_pos")
        a = agents.get(sid)
        if a is None:
            raise Fail("session_not_found", f"session {sid} was not found.")
        if a["state"] == "closed":
            return {"orcaSessionId": sid, "places": []}
        place = {"orcaSessionId": sid, "kind": a["kind"], "state": a["state"],
                 "paneKey": f"tab-{sid}:leaf-{sid}"}
        return {"orcaSessionId": sid, "kind": a["kind"], "places": [place]}
    if cmd == "chat-rename":
        need_agent = agents.get(o.get("session"))
        if need_agent is None:
            raise Fail("session_not_found", "no chat")
        need_agent["name"] = o.get("name")
        return {"ok": True}
    if cmd == "terminal-rename":
        for a in agents.values():
            if a["handle"] == o.get("terminal"):
                a["name"] = o.get("title")
                return {"ok": True}
        raise Fail("terminal_not_found", "no terminal")
    if cmd == "terminal-list":
        return {"terminals": [{"handle": a["handle"], "tabId": f"tab-{sid}", "leafId": f"leaf-{sid}"}
                              for sid, a in agents.items() if a["handle"]]}
    if cmd == "x-agent-state":
        agents[o["id"]]["state"] = o["value"]
        return {}
    if cmd == "x-launch-fail":
        state["launch_fail"] = {"op": o["value"], "created": o.get("created") == "yes"}
        return {}
    raise Fail("unknown_command", f"unknown command {cmd}")


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] in ("agent", "chat", "terminal"):
        return main_agent(argv)
    if len(argv) < 2 or argv[0] != "orchestration":
        print(json.dumps({"ok": False, "error": {"code": "usage", "message": "orchestration <cmd>"}}))
        return 2
    cmd, o = argv[1], parse(argv[2:])
    path = Path(os.environ["FAKE_ORCA_STATE"])
    state = load(path)
    state["calls"].append([cmd, *argv[2:]])
    key = o.get("retry-request") if isinstance(o.get("retry-request"), str) else None
    try:
        if key:
            if key not in state["receipts"]:
                raise Fail("request_not_found", f"no receipt for request {key}")
            result = state["receipts"][key]
        else:
            result = handle(state, cmd, o)
        out = {"ok": True, "result": result}
        code = 0
    except Fail as exc:
        out = {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
        code = 0
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))
    if not out["ok"]:
        print(f"error: {out['error']['code']}: {out['error']['message']}", file=sys.stderr)
    return code


def main_agent(argv: list[str]) -> int:
    cmd = argv[1] if argv[1].startswith("x-") else f"{argv[0]}-{argv[1]}"
    rest = argv[2:]
    positional = [a for i, a in enumerate(rest) if not a.startswith("--") and (i == 0 or not rest[i - 1].startswith("--")
                                                                              or rest[i - 1] in ("--json",))]
    o = parse(rest)
    if positional:
        o["_pos"] = positional[0]
    path = Path(os.environ["FAKE_ORCA_STATE"])
    state = load(path)
    state["calls"].append([cmd, *rest])
    try:
        out = {"ok": True, "result": handle_agent(state, cmd, o)}
    except Fail as exc:
        err = {"code": exc.code, "message": str(exc)}
        if exc.data:
            err["data"] = exc.data
        out = {"ok": False, "error": err}
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
