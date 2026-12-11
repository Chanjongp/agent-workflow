"""orca 가 대신 내는 runtime/v1 세션 연산: launch_session · session_state · close_session.

orca 위에서는 새 세션을 orca 탭(채팅 또는 터미널)으로 띄운다. 그래서 감독 인계 · 설계 세션은 런타임 어댑터 대신
이 모듈을 쓴다. 고르는 곳은 scripts/awf/session.py 다(profile `orchestrator.kind = "orca"`).

- 이 세션 ID: `ORCA_AGENT_SESSION_ID` → `ORCA_TERMINAL_HANDLE`. 둘 다 없으면 None(호출자가 런타임 세션 ID 를 쓴다).
- 띄우기: `orca agent launch --agent <a> --worktree path:<작업 공간> --surface chat|terminal --prompt <글> --json`.
  응답을 잃으면 오류의 operationId 로 `--retry-launch` 만 쓴다. 새로 띄우지 않는다.
- 상태: `orca agent show <id> --json` 의 `places[0].state`. places 가 빈 목록이면 닫힌 것이다. orca `done` 은 `idle` 이다.
- 닫기: 채팅 탭은 공개 명령이 없다. 앱 런타임 RPC `agentSession.close` 를 chat-close.js 로 부른다(orca 1.4.284 에서 확인,
  판이 바뀌면 깨질 수 있다). 터미널 탭은 `orca terminal wait --for tui-idle` 뒤 `orca terminal close --tab`.
  닫기는 이 세션의 턴이 끝난 뒤에 해야 하므로 분리된 프로세스가 기다렸다 닫는다(이 파일을 `--close-chat` 으로 다시 실행).

이 파일은 분리된 프로세스로도 실행되므로 표준 라이브러리만 쓰고 awf 를 불러오지 않는다.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHAT_CLOSE_JS = HERE / "chat-close.js"
AGENT_FOR_RUNTIME = {"claude-code": "claude", "codex": "codex"}
SURFACE_TO_ORCA = {"interactive": "chat", "background": "terminal"}
DELIVERED = ("journaled", "handed-to-terminal")
# 사람 입력을 기다리는 세션(waiting)은 턴이 끝난 것이 아니다. 넘겨받음 확인이 그 세션을 실패로 보지 않게 working 으로 둔다
STATE_MAP = {"working": "working", "waiting": "working", "done": "idle", "idle": "idle"}
CLOSE_WAIT_SECONDS = 900
NODE_ENV_DROP = ("NODE_OPTIONS", "NODE_REPL_EXTERNAL_MODULE", "ELECTRON_RUN_AS_NODE")
# 닫기 프로세스에 남길 ORCA_* 변수. 런타임을 찾는 데만 쓴다. 닫히는 채팅의 신원 변수를 가진 프로세스가 그 채팅을 닫으면
# orca 가 닫으면서 그 프로세스까지 끝내 결과를 기록하지 못했다(2026-12-01 orca 1.4.284). 그래서 나머지 ORCA_* · CLAUDE* 는 뺀다.
ORCA_ENV_KEEP = ("ORCA_USER_DATA_PATH", "ORCA_CLI_COMMAND", "ORCA_CLI_BIN_DIR", "ORCA_APP_VERSION",
                 "ORCA_ENVIRONMENT", "ORCA_PAIRING_CODE", "ORCA_REMOTE_PAIRING")


def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _cli(env: Mapping[str, str] | None = None) -> list[str]:
    env = os.environ if env is None else env
    return shlex.split(env.get("ORCA_CLI_COMMAND") or "orca")


def orca_json(args: list[str], *, env: Mapping[str, str] | None = None, timeout: int = 60) -> tuple[dict | None, str]:
    """orca 명령을 실행해 JSON 을 돌려준다. JSON 이 아니면 (None, 원문)."""
    try:
        proc = subprocess.run([*_cli(env), *args], capture_output=True, text=True, timeout=timeout,
                              env=None if env is None else dict(env))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"{type(exc).__name__}: {exc}"
    raw = proc.stdout.strip() or proc.stderr.strip()
    for chunk in (raw, raw.splitlines()[0] if raw else ""):
        try:
            data = json.loads(chunk)
            return (data if isinstance(data, dict) else None), raw
        except ValueError:
            continue
    return None, raw


def _find(node, key: str):
    if isinstance(node, dict):
        if node.get(key):
            return node[key]
        node = list(node.values())
    if isinstance(node, list):
        for value in node:
            found = _find(value, key)
            if found:
                return found
    return None


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------- session_id · session_state


def session_id(env: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if env is None else env
    return env.get("ORCA_AGENT_SESSION_ID") or env.get("ORCA_TERMINAL_HANDLE") or None


def places(session: str, env: Mapping[str, str] | None = None) -> list | None:
    """`agent show` 의 places. 닫힌 세션은 빈 목록. 읽지 못하면 None."""
    data, _ = orca_json(["agent", "show", session, "--json"], env=env)
    if not data or not data.get("ok"):
        return None
    result = data.get("result")
    found = result.get("places") if isinstance(result, dict) else None
    return found if isinstance(found, list) else None


def raw_state(found: list | None) -> str:
    first = found[0] if found else None
    return (first.get("state") if isinstance(first, dict) else None) or "unknown"


def session_state(session: str | None = None, env: Mapping[str, str] | None = None) -> dict:
    """세션 상태. 인자 없이 부르면 이 세션. 이 세션 ID 를 모르면 STATE=unknown."""
    session = session or session_id(env) or ""
    if not session:
        return {"SESSION": "", "STATE": "unknown", "REASON": "orca 세션 ID 가 없다"}
    found = places(session, env)
    if found is None:
        return {"SESSION": session, "STATE": "unknown", "REASON": "agent show 를 읽지 못했다"}
    if not found:
        return {"SESSION": session, "STATE": "closed"}
    state = raw_state(found)
    return {"SESSION": session, "STATE": STATE_MAP.get(state, "unknown"), "ORCA_STATE": state,
            "ORCA_KIND": found[0].get("kind", "") if isinstance(found[0], dict) else ""}


# ---------------------------------------------------------------- launch_session


def launch_name(name: str, op_key: str | None) -> str:
    return f"{name}-{op_key[-6:]}" if op_key else name


def build_launch_cmd(prompt_text: str, *, workspace: str, agent: str, surface: str, model: str | None = None,
                     effort: str | None = None, retry_op: str | None = None) -> list[str]:
    cmd = ["agent", "launch", "--agent", agent, "--worktree", f"path:{workspace}", "--surface", surface]
    if model:
        cmd += ["--model", model]
        if effort:  # orca 는 --effort 에 --model 을 요구한다
            cmd += ["--effort", effort]
    cmd += ["--prompt", prompt_text]
    if retry_op:
        cmd += ["--retry-launch", retry_op]
    return cmd + ["--json"]


def _rename(new_session: str, kind: str, outcome: dict, name: str, env: dict | None) -> bool:
    if kind == "structured":
        data, _ = orca_json(["chat", "rename", "--session", new_session, "--name", name, "--json"], env=env)
        return bool(data and data.get("ok"))
    handle = outcome.get("handle") or outcome.get("terminalHandle") or ""
    if not str(handle).startswith("term_"):
        return False
    data, _ = orca_json(["terminal", "rename", "--terminal", handle, "--title", name, "--json"], env=env)
    return bool(data and data.get("ok"))


def launch_session(workspace: str, prompt_file: str, receipt: str, *, surface: str = "interactive",
                   name: str = "session", op_key: str | None = None, model: str | None = None,
                   effort: str | None = None, run: str = "", task: str = "", generation=None,
                   runtime: str = "claude-code", retry_op: str | None = None, dry_run: bool = False,
                   from_session: str | None = None, env: Mapping[str, str] | None = None) -> dict:
    """새 세션을 orca 탭으로 띄운다. interactive → 채팅 탭, background → 터미널 탭, manual → 사람이 띄울 명령."""
    if surface not in ("interactive", "background", "manual"):
        raise ValueError(f"모르는 surface {surface}")
    receipt_path = Path(receipt)
    old = _read_json(receipt_path)
    if retry_op and old.get("operation_id") == retry_op:
        runtime = old.get("runtime") or runtime
        model = old.get("model", model)
        effort = old.get("effort", effort)
    agent = AGENT_FOR_RUNTIME.get(runtime, runtime)
    if op_key and old.get("op_key") == op_key and not retry_op:
        if old.get("new_session"):
            return {"LAUNCHED": "already", "NEW_SESSION": old["new_session"],
                    "NEW_SESSION_NAME": old.get("new_session_name", ""), "SURFACE": old.get("surface", ""),
                    "PROMPT_OUTCOME": old.get("prompt_outcome", "unknown"), "RECEIPT": str(receipt_path)}
        if old.get("launching"):
            out = {"LAUNCHED": "no", "SURFACE": old.get("surface", ""), "PROMPT_OUTCOME": "unknown",
                   "RECEIPT": str(receipt_path), "ERROR": "unconfirmed-launch"}
            if old.get("operation_id"):
                out["RETRY_OP"] = old["operation_id"]
            else:
                out["WARN"] = "orca agent list 에서 새 탭을 찾는다. 새로 띄우지 않는다"
            return out
    session_name = launch_name(name, op_key)
    record = {"run": run, "task": task, "from_session": from_session or session_id(env) or "",
              "new_session": "", "new_session_name": session_name, "surface": surface,
              "workspace": str(workspace), "prompt": str(prompt_file), "prompt_outcome": "unknown",
              "op_key": op_key or "", "generation_at_launch": generation if generation not in (None, "") else "",
              "model": model or "", "effort": effort or "", "launched_at": _now_iso(),
              "orchestrator": "orca", "orca_kind": "", "runtime": runtime,
              "operation_id": old.get("operation_id", "") if retry_op else ""}
    if retry_op and old and old.get("operation_id") in ("", None, retry_op):
        # 다시 보내기는 같은 띄우기다. 띄우기 전 세대 · 시각을 바꾸면 넘겨받음 확인이 기준을 잃는다
        for key in ("generation_at_launch", "launched_at", "from_session"):
            if old.get(key) not in (None, ""):
                record[key] = old[key]
    prompt_text = Path(prompt_file).read_text(encoding="utf-8")
    warns: list[str] = []
    if effort and not model:
        warns.append("effort-needs-model: orca 는 --model 없이 --effort 를 받지 않아 effort 를 넘기지 않았다")
    if surface == "manual":
        cmd = build_launch_cmd("<프롬프트>", workspace=workspace, agent=agent, surface="chat", model=model,
                               effort=effort)
        _write_json(receipt_path, record)
        return {"LAUNCHED": "no", "SURFACE": "manual", "NEW_SESSION_NAME": session_name,
                "PROMPT_OUTCOME": "unknown", "RECEIPT": str(receipt_path), "WARN": warns,
                "MANUAL": shlex.join([*_cli(env), *cmd[:-1]]).replace(shlex.quote("<프롬프트>"),
                                                                     f"\"$(cat {shlex.quote(str(prompt_file))})\"")}
    orca_surface = SURFACE_TO_ORCA[surface]
    cmd = build_launch_cmd(prompt_text, workspace=workspace, agent=agent, surface=orca_surface, model=model,
                           effort=effort, retry_op=retry_op)
    if dry_run:
        shown = [*_cli(env), *cmd]
        shown[shown.index("--prompt") + 1] = "<프롬프트>"
        return {"LAUNCHED": "dry-run", "SURFACE": surface, "NEW_SESSION_NAME": session_name,
                "PROMPT_OUTCOME": "unknown", "RECEIPT": str(receipt_path), "CMD": shlex.join(shown), "WARN": warns}
    _write_json(receipt_path, {**record, "launching": True})
    data, raw = orca_json(cmd, env=env, timeout=180)
    result = (data or {}).get("result") or {}
    outcome = result.get("outcome") or {}
    new_id = outcome.get("sessionId") or outcome.get("orcaSessionId") or outcome.get("handle") or ""
    if not data or not data.get("ok") or not new_id:
        op_id = str(_find(data, "operationId") or "") if data else ""
        error_path = receipt_path.with_name(receipt_path.stem + "-error.json")
        error_path.write_text(raw, encoding="utf-8")
        _write_json(receipt_path, {**record, "launching": True, "operation_id": op_id or record["operation_id"]})
        out = {"LAUNCHED": "no", "SURFACE": surface, "PROMPT_OUTCOME": "unknown", "RECEIPT": str(receipt_path),
               "ERROR": "runtime", "ERROR_FILE": str(error_path), "WARN": warns}
        if op_id:
            out["RETRY_OP"] = op_id
        return out
    kind = outcome.get("kind") or ""
    prompt_outcome = "delivered" if ((result.get("prompt") or {}).get("outcome") in DELIVERED) else "unknown"
    if not _rename(new_id, kind, outcome, session_name, env):
        warns.append("rename-failed: 새 탭 이름을 바꾸지 못했다")
    record.update(new_session=new_id, prompt_outcome=prompt_outcome, orca_kind=kind,
                  operation_id=str(result.get("operationId") or record["operation_id"] or ""))
    _write_json(receipt_path, record)
    if orca_surface == "chat" and kind != "structured":
        warns.append(f"chat-fallback: 채팅 탭으로 열리지 않았다(kind={kind or '없음'})")
    if prompt_outcome != "delivered":
        warns.append("prompt-unconfirmed: 새 탭에 프롬프트를 직접 넣어야 할 수 있다")
    return {"LAUNCHED": "yes", "NEW_SESSION": new_id, "NEW_SESSION_NAME": session_name, "SURFACE": surface,
            "ORCA_KIND": kind, "PROMPT_OUTCOME": prompt_outcome, "RECEIPT": str(receipt_path), "WARN": warns}


# ---------------------------------------------------------------- close_session


def anonymous_env(env: Mapping[str, str] | None = None) -> dict:
    env = os.environ if env is None else env
    return {k: v for k, v in env.items()
            if not (k.startswith("ORCA_") and k not in ORCA_ENV_KEEP) and not k.startswith("CLAUDE")}


def orca_node_runner(env: Mapping[str, str] | None = None) -> tuple[list[str], dict] | None:
    """Orca.app 안의 node 실행 명령과 환경. orca 실행 파일이 Orca.app 안에 없거나 CLI 모듈이 없으면 None."""
    first = _cli(env)[0]
    exe = first if os.path.isabs(first) else (shutil.which(first) or "")
    real = os.path.realpath(exe) if exe else ""
    mark = ".app/Contents/"
    if mark not in real:
        return None
    contents = real[: real.index(mark) + len(mark) - 1]
    cli_dir = os.path.join(contents, "Resources", "app.asar.unpacked", "out", "cli")
    if not os.path.isfile(os.path.join(cli_dir, "runtime", "client.js")):
        return None
    electron = os.path.join(contents, "MacOS", "Orca")
    node_env = {k: v for k, v in anonymous_env(env).items() if k not in NODE_ENV_DROP}
    node_env["ORCA_CLI_JS_DIR"] = cli_dir
    node_env["ORCA_CLI_ELECTRON_EXECUTABLE"] = electron
    helper = os.path.join(contents, "Helpers", "Orca Agents.app", "Contents", "MacOS", "Orca Agents")
    if os.access(helper, os.X_OK):
        return [helper], node_env
    node_env["ELECTRON_RUN_AS_NODE"] = "1"
    return [electron], node_env


def terminal_handle(session: str, found: list | None, env: Mapping[str, str] | None = None) -> str:
    """터미널 세션의 핸들. 세션 값이 핸들이면 그대로, 아니면 paneKey 로 terminal list 에서 찾는다."""
    if session.startswith("term_"):
        return session
    place = found[0] if found else {}
    tab_id, _, leaf_id = str(place.get("paneKey") or "").partition(":")
    listed, _ = orca_json(["terminal", "list", "--json"], env=env)
    for term in (((listed or {}).get("result") or {}).get("terminals") or []):
        if term.get("tabId") == tab_id and term.get("leafId") == leaf_id:
            return term.get("handle") or ""
    return ""


RECEIPT_IDENTITY = ("from_session", "new_session", "op_key", "launched_at")


def receipt_identity(rec: dict) -> dict:
    """영수증을 가르는 값. 닫기 예약 뒤 영수증이 바뀌었는지(새 인계 · 옮김) 이 값으로 본다."""
    return {k: str(rec.get(k) or "") for k in RECEIPT_IDENTITY}


def close_session(session: str, receipt: str, *, takeover_done: bool, wait_idle: bool = True,
                  env: Mapping[str, str] | None = None, spawn=subprocess.Popen) -> dict:
    """넘겨받음이 확인된 옛 세션을 닫는다. 조건: 영수증 from_session 이 이 세션, TAKEOVER=done.

    닫기는 분리된 프로세스(이 파일 `--close`)가 그 세션의 턴이 끝나기를(최대 15분) 기다린 뒤 한다.
    그 프로세스는 닫기 직전에 영수증을 다시 읽어 예약할 때의 영수증과 같을 때만 닫는다.
    한 영수증 · 세션에 한 번만 예약한다(표지 파일 이름에 영수증 값을 넣는다).
    """
    receipt_path = Path(receipt)
    rec = _read_json(receipt_path)
    if not rec:
        return {"CLOSED": "skipped", "REASON": "영수증이 없다"}
    if rec.get("from_session") != session:
        return {"CLOSED": "skipped", "REASON": "영수증의 from_session 이 이 세션이 아니다"}
    if not takeover_done:
        return {"CLOSED": "skipped", "REASON": "넘겨받음이 확인되지 않았다(TAKEOVER 가 done 이 아니다)"}
    ident = receipt_identity(rec)
    tag = hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()[:8]
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in session)[:80]
    marker = receipt_path.with_name(f"close-{safe}-{tag}.json")
    log_path = receipt_path.with_name(f"close-{safe}-{tag}.log")
    if marker.exists():
        return {"CLOSED": "no" if last_close_result(log_path) == "no" else "scheduled", "LOG": str(log_path),
                "REASON": "이미 예약했다"}
    found = places(session, env)
    if found == []:
        return {"CLOSED": "yes", "REASON": "이미 닫혔다"}
    if found is None:
        return {"CLOSED": "manual", "REASON": "agent show 를 읽지 못했다"}
    kind = found[0].get("kind") if isinstance(found[0], dict) else ""
    wait = CLOSE_WAIT_SECONDS if wait_idle else 0
    handle = ""
    if kind == "terminal":
        handle = terminal_handle(session, found, env)
        if not handle:
            return {"CLOSED": "manual", "REASON": "터미널 핸들을 찾지 못했다"}
        child_env = dict(os.environ if env is None else env)
    else:
        if not CHAT_CLOSE_JS.is_file():
            return {"CLOSED": "manual", "REASON": f"{CHAT_CLOSE_JS} 가 없다"}
        if orca_node_runner(env) is None:
            return {"CLOSED": "manual", "REASON": "Orca.app 안의 node 또는 CLI 모듈을 찾지 못했다"}
        child_env = anonymous_env(env)
    command = [sys.executable, str(Path(__file__).resolve()), "--close", session, "--kind", kind or "chat",
               "--handle", handle, "--receipt", str(receipt_path), "--wait", str(wait),
               "--expect", json.dumps(ident, ensure_ascii=False)]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as log:
        spawn(command, env=child_env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
              start_new_session=True)
    _write_json(marker, {"session": session, "kind": kind, "receipt": ident, "scheduled_at": _now_iso()})
    return {"CLOSED": "scheduled", "LOG": str(log_path), "KIND": kind}


def last_close_result(log_path: Path) -> str:
    """닫기 로그의 마지막 `RESULT closed=` 값(yes|no). 없으면 빈 문자열."""
    try:
        lines = [line for line in Path(log_path).read_text(encoding="utf-8").splitlines() if " RESULT closed=" in line]
    except OSError:
        return ""
    return lines[-1].rsplit("closed=", 1)[1].strip() if lines else ""


def _close_now(session: str, kind: str, handle: str, env: Mapping[str, str] | None, log) -> None:
    if kind == "terminal":
        log(f"CLOSE terminal close {handle}")
        data, raw = orca_json(["terminal", "close", "--terminal", handle, "--tab", "--json"], env=env, timeout=120)
        log(f"CLOSE ok={bool(data and data.get('ok'))} {' '.join(raw.split())[:300]}")
        return
    runner = orca_node_runner(env)
    if not runner or not CHAT_CLOSE_JS.is_file():
        log("FAIL Orca 안의 node 또는 chat-close.js 를 찾지 못했다")
        return
    argv, node_env = runner
    log("CLOSE agentSession.close 요청")
    try:
        proc = subprocess.run([*argv, str(CHAT_CLOSE_JS), session], env=node_env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=120, start_new_session=True)
        log(f"CLOSE exit={proc.returncode} {proc.stdout.strip()} {' '.join(proc.stderr.split())[:300]}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"CLOSE error={type(exc).__name__}: {exc}")


def close_when_idle(session: str, receipt: str, timeout: int, *, kind: str = "chat", handle: str = "",
                    expect: dict | None = None, sleep=time.sleep, clock=time.time,
                    env: Mapping[str, str] | None = None) -> int:
    """(분리된 프로세스) 세션의 턴이 끝나기를 기다린 뒤 탭을 닫는다. 로그 마지막 줄은 `RESULT closed=yes|no`.

    턴이 끝났다: `agent show` 상태가 두 번 연달아 done(턴 사이에 잠깐 done 으로 보일 수 있다). timeout 이 지나면 기다리지 않는다.
    닫기 직전에 영수증을 다시 읽어 expect(예약 때 영수증 값)와 다르면 닫지 않는다.
    """
    def log(message: str) -> None:
        print(f"{_now_iso()} {message}", flush=True)

    log(f"START session={session} kind={kind} timeout_s={timeout}")
    closed = False
    try:
        deadline = clock() + timeout
        while True:
            done_polls = 0
            while True:
                found = places(session, env)
                if found == []:
                    log("SKIP 이미 닫혔다")
                    log("RESULT closed=yes")
                    return 0
                done_polls = done_polls + 1 if raw_state(found) == "done" else 0
                if done_polls >= 2:
                    log("IDLE 턴이 끝났다")
                    break
                if clock() >= deadline:
                    log(f"TIMEOUT {timeout}초가 지나 닫기 단계로 넘어간다(Run 은 이미 넘어갔다)")
                    break
                sleep(5)
            sleep(2)
            rec = _read_json(Path(receipt))
            if rec.get("from_session") != session or (expect is not None and receipt_identity(rec) != expect):
                log("REFUSE 영수증이 예약 때와 다르다(옮겨졌거나, 새 인계가 있었거나, 없다)")
                log("RESULT closed=no")
                return 1
            found = places(session, env)
            if found == []:
                log("SKIP 이미 닫혔다")
                log("RESULT closed=yes")
                return 0
            if raw_state(found) == "working" and clock() < deadline:
                log("RESUMED 턴이 다시 시작됐다. 다시 기다린다")
                continue
            break
        _close_now(session, kind, handle, env, log)
        closed = places(session, env) == []
    except Exception as exc:  # noqa: BLE001 — 어떤 실패든 마지막 줄을 RESULT 로 남긴다
        log(f"ERROR {type(exc).__name__}: {exc}")
    log(f"RESULT closed={'yes' if closed else 'no'}")
    return 0 if closed else 1


def _main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "--close":
        opts = dict(zip(argv[2::2], argv[3::2]))
        expect = json.loads(opts["--expect"]) if opts.get("--expect") else None
        return close_when_idle(argv[1], opts.get("--receipt", ""), int(opts.get("--wait", CLOSE_WAIT_SECONDS)),
                               kind=opts.get("--kind", "chat"), handle=opts.get("--handle", ""), expect=expect)
    print("usage: session.py --close <session> --kind chat|terminal --handle <h> --receipt <path> --wait <s> "
          "--expect <json>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
