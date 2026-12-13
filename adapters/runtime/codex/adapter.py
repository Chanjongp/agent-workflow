"""Codex CLI 런타임 어댑터(runtime/v1)."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid
from pathlib import Path

from awf import REPO_ROOT, fsutil, guard, usage
from awf import profile as profile_mod
from awf.backend_base import BackendError
from awf.roles import read_roles

NAME = "codex"
CLI = "codex"
AGENT_PREFIX = "aw-"
GENERATED_MARK = "# aw:generated"
GUARD_MARK = "# aw:guard-role="
GUARD_LABEL = "agent-workflow guard"
ROLE_ENV = "AW_CODEX_ROLE"
SESSION_ENV = "CODEX_THREAD_ID"
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]*")
_PATCH_PATH = re.compile(r"\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)")


def codex_home(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()


def _uuid(value) -> str | None:
    if isinstance(value, str):
        try:
            canonical = str(uuid.UUID(value))
        except ValueError:
            return None
        if canonical == value.lower():
            return canonical
    return None


def session_id(env=None) -> str | None:
    env = os.environ if env is None else env
    return _uuid(env.get(SESSION_ENV))


def session_state(session: str | None = None) -> dict:
    own = session_id()
    target = session or own
    return {"SESSION": target or "", "STATE": "working" if own and target == own else "unknown"}


def model_for(prof: dict | None, tier: str, override: str | None = None) -> dict:
    if tier not in profile_mod.DEFAULTS["models"]:
        raise ValueError(f"모르는 등급: {tier}")
    model = override or profile_mod.model_for(prof or {}, tier, NAME)
    source = "argument" if override else "profile" if model else "default"
    if model and not _MODEL.fullmatch(model):
        return {"MODEL": "", "EFFORT": "", "MODEL_SOURCE": "default", "WARN": "model-form"}
    return {"MODEL": model or "", "EFFORT": "", "MODEL_SOURCE": source}


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _agent_text(role: dict, prof: dict | None) -> str:
    skill = REPO_ROOT / "skills" / role["skill"] / "SKILL.md"
    instructions = f"먼저 {skill} 을 읽고 해당 절차를 따른다.\n\n{role['body'].lstrip()}"
    aw = shlex.join([sys.executable, str(REPO_ROOT / "scripts" / "aw.py")])
    if "spawn" in role["capabilities"]:
        instructions += (
            f"\n하위 역할은 {aw} runtime spawn_role --runtime codex 로 띄운다. "
            "호출 인자와 보고 처리는 단계 스킬의 절차를 따른다.\n"
        )
    instructions += f"\n컨텍스트를 잴 때는 {aw} context-usage --runtime codex 를 쓴다.\n"
    lines = [
        GENERATED_MARK,
        f"{GUARD_MARK}{role.get('guard_role') or role['name']}",
        f"name = {_quote(AGENT_PREFIX + role['name'])}",
        f"description = {_quote(role['description'])}",
        f"developer_instructions = {_quote(instructions)}",
    ]
    model = model_for(prof, role["tier"])["MODEL"]
    effort = profile_mod.effort_for(prof or {}, role["name"], NAME)
    if model:
        lines.append(f"model = {_quote(model)}")
    if effort:
        lines.append(f"model_reasoning_effort = {_quote(effort)}")
    return "\n".join(lines) + "\n"


def _register_guard(path: Path) -> bool:
    """기존 훅의 순서를 지키고 이 어댑터가 만든 핸들러만 갱신한다."""
    if path.is_symlink():
        raise ValueError(f"훅 파일이 심볼릭 링크다: {path}")
    try:
        config = fsutil.read_json(path) if path.exists() else {}
        groups = config.setdefault("hooks", {}).setdefault("PreToolUse", [])
        if not isinstance(groups, list) or any(not isinstance(group, dict) or
                                               not isinstance(group.get("hooks"), list) for group in groups):
            raise ValueError("PreToolUse 는 훅 그룹 목록이어야 한다")
    except (OSError, AttributeError, ValueError) as exc:
        raise ValueError(f"훅 파일을 읽지 못했다: {path}: {exc}") from exc
    hook = {"type": "command", "statusMessage": GUARD_LABEL,
            "command": shlex.join([sys.executable, str(REPO_ROOT / "scripts" / "aw.py"),
                                   "hook", "guard", "--runtime", NAME])}
    for group in groups:
        for index, old in enumerate(group["hooks"]):
            if isinstance(old, dict) and old.get("statusMessage") == GUARD_LABEL:
                if old == hook:
                    return False
                group["hooks"][index] = hook
                fsutil.write_json(path, config)
                return True
    groups.append({"matcher": "Bash|apply_patch", "hooks": [hook]})
    fsutil.write_json(path, config)
    return True


def gen_agents(roles_dir: Path, target: Path | None, prof: dict | None, *, scope: str = "project") -> dict:
    if scope == "user":
        config_dir = codex_home()
    else:
        if target is None or not target.is_dir():
            raise ValueError(f"대상 폴더가 없다: {target}")
        config_dir = target / ".codex"
    roles, bad = read_roles(roles_dir)
    if not roles and not bad:
        raise ValueError(f"역할 정의가 없다: {roles_dir}")
    agents_dir = config_dir / "agents"
    made, skipped, warns = [], [], list(bad)
    changed = hook_changed = False
    if roles:
        with fsutil.file_lock(config_dir / "hooks.json"):
            if hook_changed := _register_guard(config_dir / "hooks.json"):
                warns.append("codex-hook-review-required")
            for role in roles:
                path = agents_dir / f"{AGENT_PREFIX}{role['name']}.toml"
                old = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
                if path.is_symlink() or (path.exists() and not old.startswith(GENERATED_MARK + "\n")):
                    skipped.append(path.name)
                    continue
                text = _agent_text(role, prof)
                if text != old:
                    fsutil.atomic_write(path, text)
                    changed = True
                made.append(path.name)
    return {"ROLE_FILES": f"{len(made)}/{len(roles) + len(bad)}",
            "GUARD": "attached" if roles else "unsupported",
            "RESTART": "yes" if changed or hook_changed else "no",
            "AGENTS_DIR": str(agents_dir), "SKIPPED": skipped, "WARN": warns, "_bad": len(bad)}


def _object(value) -> dict:
    return value if isinstance(value, dict) else {}


def hook_guard(raw: str, *, role: str | None = None, prof: dict | None = None,
               profile_error: str | None = None) -> tuple[str, int]:
    def deny(reason: str) -> tuple[str, int]:
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                          "permissionDecision": "deny", "permissionDecisionReason": "[aw-guard] " + reason}},
                          ensure_ascii=False), 0

    try:
        event = _object(json.loads(raw))
    except ValueError:
        event = {}
    agent = event.get("agent_type")
    if not role and isinstance(agent, str) and agent.startswith(AGENT_PREFIX):
        role = agent[len(AGENT_PREFIX):]
    role = role or os.environ.get(ROLE_ENV)
    if not role:
        return "", 0
    if not event:
        return deny("훅 입력 JSON 을 읽지 못했다")
    tool = event.get("tool_name")
    if event.get("hook_event_name") != "PreToolUse" or tool not in ("Bash", "apply_patch"):
        return "", 0
    if profile_error:
        return deny("profile 을 쓸 수 없다")
    command = _object(event.get("tool_input")).get("command")
    if not isinstance(command, str) or not command.strip():
        return deny("도구 입력에 command 가 없다")
    cwd = event.get("cwd")
    if not isinstance(cwd, str) or not Path(cwd).is_absolute() or event.get("tool_target_is_remote"):
        return deny("로컬 작업 공간을 확인할 수 없다")
    gprof = {**(prof or {}), "_cwd": cwd}
    try:
        if tool == "Bash":
            ok, reason = guard.check_bash(role, command, prof=gprof)
            return ("", 0) if ok else deny(reason)
        paths = [match[1] for line in command.split("\n") if (match := _PATCH_PATH.fullmatch(line))]
        if not paths:
            return deny("패치에서 쓸 경로를 확인할 수 없다")
        for path in paths:
            ok, reason = guard.check(role, "fs.write", path=path, prof=gprof)
            if not ok:
                return deny(reason)
    except (OSError, ValueError):
        return deny("가드 판정에 실패했다")
    return "", 0


def _model_args(model: str | None, effort: str | None) -> list[str]:
    args = [f"--model={model}"] if model else []
    if effort:
        args.extend(["-c", f"model_reasoning_effort={_quote(effort)}"])
    return args


def headless_run(prompt_file: str, workspace: str, out_dir: str, *, name: str = "headless",
                 model: str | None = None, effort: str | None = None, max_turns: int | None = None,
                 resume: str | None = None, schema: str | None = None) -> dict:
    if max_turns is not None:
        raise ValueError("codex 는 --max-turns 를 지원하지 않는다")
    prompt = Path(prompt_file).read_text(encoding="utf-8")
    return _run_exec(prompt, workspace, Path(out_dir), name=name, model=model, effort=effort,
                     resume=resume, schema=schema)


def _run_exec(prompt: str, workspace: str, out_dir: Path, *, name: str, model: str | None = None,
              effort: str | None = None, resume: str | None = None, schema: str | None = None,
              instructions: str | None = None, prof: dict | None = None, role: str | None = None,
              state_path: str | None = None) -> dict:
    if not _NAME.fullmatch(name):
        raise ValueError(f"name 꼴이 아니다: {name}")
    if resume and not _uuid(resume):
        raise ValueError("Codex 재개에는 세션 UUID 가 필요하다")
    workspace = str(Path(workspace).expanduser().resolve(strict=True))
    out_dir.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=out_dir.resolve())) / "last.md"
    env = os.environ.copy()
    env.update(CODEX_HOME=str(codex_home(env)))
    for key in (SESSION_ENV, "AW_SESSION", ROLE_ENV):
        env.pop(key, None)
    if prof and prof.get("_path"):
        env["AW_PROFILE"] = str(Path(prof["_path"]).resolve())
    if role:
        env[ROLE_ENV] = role
        if state_path:
            env["AW_STATE"] = state_path
    cmd = [CLI, "exec", "--json", "--skip-git-repo-check", "--output-last-message", str(output),
           *_model_args(model, effort)]
    if schema:
        cmd.extend(["--output-schema", str(Path(schema).expanduser().resolve())])
    if instructions:
        cmd.extend(["-c", f"developer_instructions={_quote(instructions)}"])
    if resume:
        cmd.extend(["resume", resume])
    cmd.append("-")
    try:
        proc = subprocess.run(cmd, cwd=workspace, input=prompt, encoding="utf-8", errors="replace",
                              capture_output=True, env=env)
    except FileNotFoundError:
        return {"SESSION": "", "EXIT": 127, "ERROR": "runtime", "REASON": "codex-not-found"}
    out = {"SESSION": "", "EXIT": proc.returncode}
    for line in proc.stdout.splitlines():
        try:
            event = _object(json.loads(line))
        except ValueError:
            continue
        if event.get("type") == "thread.started":
            out["SESSION"] = _uuid(event.get("thread_id")) or ""
        elif event.get("type") == "turn.completed":
            counts = _object(event.get("usage"))
            for name, key in (("input_tokens", "TOKENS"), ("cached_input_tokens", "CACHED_TOKENS"),
                              ("output_tokens", "OUTPUT_TOKENS")):
                if type(counts.get(name)) is int:
                    out[key] = out.get(key, 0) + counts[name]
    if output.is_file() and output.stat().st_size:
        out["OUTPUT"] = str(output)
    if proc.returncode:
        reason = "codex-exit"
        if resume and not out["SESSION"] and f"no rollout found for thread id {resume}" in proc.stderr:
            reason = "codex-session-missing"
        out.update(ERROR="runtime", REASON=reason)
    elif not out["SESSION"] or not out.get("OUTPUT") or (resume and out["SESSION"] != _uuid(resume)):
        out.update(ERROR="runtime", REASON="codex-result-incomplete")
    return out


def _instance_path(prof: dict, instance: str) -> Path:
    if not _NAME.fullmatch(instance):
        raise ValueError(f"instance 이름 꼴이 아니다: {instance}")
    return Path(prof["paths"]["state_dir"]) / "runtime" / NAME / "instances" / f"{instance}.json"


def _role_definition(prof: dict, role: str, workspace: Path) -> tuple[dict, str, Path]:
    if not _NAME.fullmatch(role):
        raise ValueError(f"role 이름 꼴이 아니다: {role}")
    project = Path(prof["_project_root"])
    main = Path(prof.get("_main_checkout") or project)
    roots = [workspace / ".codex"]
    checkout = profile_mod._main_checkout(workspace)
    if checkout:
        roots.append(checkout / ".codex")
    roots.extend([project / ".codex", main / ".codex", codex_home()])
    for root in dict.fromkeys(roots):
        path = root / "agents" / f"{AGENT_PREFIX}{role}.toml"
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            definition = tomllib.loads(text)
            instructions = definition.get("developer_instructions")
            if definition.get("name") != AGENT_PREFIX + role or not isinstance(instructions, str) or not instructions:
                raise ValueError(f"역할 정의가 올바르지 않다: {path}")
            guard_role = next((line[len(GUARD_MARK):] for line in text.splitlines()[:2]
                               if line.startswith(GUARD_MARK)), role)
            if not _NAME.fullmatch(guard_role):
                raise ValueError(f"가드 역할 이름이 올바르지 않다: {path}")
            return definition, guard_role, path
    raise BackendError(2, "no-role", f"aw agents gen --runtime {NAME} 으로 {role} 역할을 설치한다")


def check_role(prof: dict, *, role: str, workspace: str | None = None) -> dict:
    folder = Path(workspace or Path.cwd()).expanduser().resolve(strict=True)
    _, guard_role, path = _role_definition(prof, role, folder)
    return {"ROLE": role, "GUARD_ROLE": guard_role, "DEFINITION": str(path)}


def _prepare_worktree_hooks(prof: dict, workspace: Path) -> None:
    folder = workspace / ".codex"
    if folder.is_dir() or not (workspace / ".git").is_file():
        return
    main = profile_mod._main_checkout(workspace)
    project_main = Path(prof.get("_main_checkout") or prof["_project_root"]).resolve()
    if main and main.resolve() == project_main:
        if (main / ".codex" / "hooks.json").is_file():
            # Codex 는 작업 공간에 .codex 층이 있을 때 메인 체크아웃의 훅을 찾는다.
            folder.mkdir(exist_ok=True)


def spawn_role(prof: dict, *, role: str, instance: str, input_text: str, workspace: str | None = None,
               tier: str | None = None, model: str | None = None, effort: str | None = None) -> dict:
    record_path = _instance_path(prof, instance)
    workspace_path = Path(workspace or Path.cwd()).expanduser().resolve(strict=True)
    workspace = str(workspace_path)
    with fsutil.file_lock(record_path):
        if record_path.is_file():
            record = fsutil.read_json(record_path)
            if record["role"] != role or record["workspace"] != workspace or not record.get("result"):
                raise BackendError(3, "instance-conflict", "같은 이름의 역할이 있거나 시작 결과가 확인되지 않았다")
            return {"INSTANCE": instance, "EXISTING": "yes", **record["result"]}
        definition, guard_role, _ = _role_definition(prof, role, workspace_path)
        _prepare_worktree_hooks(prof, workspace_path)
        selected = model_for(prof, tier, model) if tier else {"MODEL": model or definition.get("model")}
        options = {"name": instance, "model": selected["MODEL"],
                   "effort": effort or definition.get("model_reasoning_effort"),
                   "instructions": definition["developer_instructions"], "role": guard_role}
        state = re.search(r"^STATE: (.+)$", input_text, re.MULTILINE)
        if state:
            state_path = Path(state[1]).resolve()
            if state_path.parent == (Path(prof["paths"]["state_dir"]) / "items").resolve():
                options["state_path"] = str(state_path)
        record = {"role": role, "workspace": workspace, "options": options,
                  "rework": bool(re.search(r"^(ROLLBACK_INPUT|RERUN_SCOPE|PLAN_REVISION):", input_text, re.M))}
        fsutil.write_json(record_path, record)
        start = time.monotonic_ns()
        result = _run_exec(input_text, workspace, record_path.parent.parent / "results", prof=prof, **options)
        if options.get("state_path"):
            usage.measured(prof, Path(options["state_path"]).stem, "L3a", result, start, rework=record["rework"])
        if result["SESSION"]:
            fsutil.write_json(record_path, {**record, "result": result})
        else:
            record_path.unlink()
        return {"INSTANCE": instance, **result, "WARN": selected.get("WARN")}


def resume_role(prof: dict, *, instance: str, message: str) -> dict:
    record_path = _instance_path(prof, instance)
    with fsutil.file_lock(record_path):
        if not record_path.is_file():
            return {"RESUMED": "no"}
        record = fsutil.read_json(record_path)
        session = _uuid(record.get("result", {}).get("SESSION"))
        if not session:
            raise BackendError(3, "instance-conflict", "역할 시작 결과를 확인하지 못했다")
        workspace = Path(record["workspace"])
        _prepare_worktree_hooks(prof, workspace)
        start = time.monotonic_ns()
        result = _run_exec(message, str(workspace), record_path.parent.parent / "results",
                           prof=prof, resume=session, **record["options"])
        if result.get("REASON") == "codex-session-missing":
            return {"RESUMED": "no", "REASON": result["REASON"]}
        if result["SESSION"] == session:
            result["RESUMED"] = "yes"
            if path := record["options"].get("state_path"):
                usage.measured(prof, Path(path).stem, "L3a", result, start, rework=record.get("rework", False))
        return result


def tool_available(prof: dict | None, tool: str) -> dict:
    return {"AVAILABLE": "unknown"}


def launch_session(workspace: str, prompt_file: str, receipt: str, *, surface: str = "interactive",
                   name: str = "session", op_key: str | None = None, model: str | None = None,
                   effort: str | None = None, run: str = "", task: str = "", generation: int | None = None,
                   dry_run: bool = False, from_session: str = "") -> dict:
    workspace = str(Path(workspace).resolve())
    prompt = str(Path(prompt_file).resolve())
    cmd = shlex.join([CLI, "-C", workspace, *_model_args(model, effort), "--"])
    manual = f'{cmd} "$(cat {shlex.quote(prompt)})"'
    if not dry_run:
        fsutil.write_json(receipt, {"run": run, "task": task, "from_session": from_session, "new_session": "",
                          "new_session_name": name, "surface": "manual", "runtime": NAME, "workspace": workspace,
                          "prompt": prompt, "prompt_outcome": "unknown", "op_key": op_key or "",
                          "generation_at_launch": generation if generation is not None else "",
                          "model": model or "", "effort": effort or "", "launched_at": fsutil.now_iso()})
    return {"LAUNCHED": "dry-run" if dry_run else "no", "SURFACE": "manual", "NEW_SESSION": "",
            "NEW_SESSION_NAME": name, "PROMPT_OUTCOME": "unknown", "RECEIPT": receipt, "MANUAL": manual}


def context_usage(prof: dict | None, *, transcript: str | None = None, target: str = "self",
                  window: int | None = None, threshold_pct: int | None = None,
                  subagent_tokens: int | None = None, unknown_window_tokens: int | None = None) -> dict:
    unknown = {"CONTEXT_PCT": "unknown", "HANDOFF": "unknown"}
    is_role = target.startswith("instance:") or (target == "self" and bool(os.environ.get(ROLE_ENV)))
    if transcript:
        path = Path(transcript).expanduser()
    else:
        session = session_id() if target == "self" else _uuid(target.removeprefix("session:"))
        if target.startswith("instance:") and prof:
            try:
                record = fsutil.read_json(_instance_path(prof, target.removeprefix("instance:")))
                session = _uuid(_object(_object(record).get("result")).get("SESSION"))
            except (OSError, ValueError):
                return {**unknown, "REASON": "instance-not-found"}
        if not session:
            return {**unknown, "REASON": "session-not-found"}
        folder = codex_home()
        path = next((path for directory in ("sessions", "archived_sessions")
                     for path in (folder / directory).rglob(f"rollout-*-{session}.jsonl")), None)
        if path is None:
            return {**unknown, "REASON": "transcript-not-found"}
    tokens, recorded_window = None, None
    model = current_model = ""
    try:
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if '"token_count"' not in line and '"turn_context"' not in line:
                    continue
                try:
                    entry = _object(json.loads(line))
                except ValueError:
                    continue
                payload = _object(entry.get("payload"))
                if entry.get("type") == "turn_context":
                    current_model = payload.get("model") or current_model
                elif entry.get("type") == "event_msg" and payload.get("type") == "token_count":
                    detail = _object(payload.get("info"))
                    last = _object(detail.get("last_token_usage")).get("input_tokens")
                    if type(last) is int and last >= 0:
                        tokens, recorded_window = last, detail.get("model_context_window")
                        model = current_model
    except OSError:
        return {**unknown, "REASON": "transcript-unreadable"}
    if tokens is None:
        return {**unknown, "REASON": "no-usage"}
    result = {**unknown, "CONTEXT_TOKENS": tokens, "MODEL": model}
    size = window if window is not None else recorded_window
    limits = (prof or profile_mod.DEFAULTS)["limits"]
    if type(size) is not int or size <= 0:
        result["REASON"] = "context-window-unknown"
        if not unknown_window_tokens or unknown_window_tokens <= 0:
            return result
        handoff_at = unknown_window_tokens
    else:
        percent = threshold_pct if threshold_pct is not None else limits["handoff_context_pct"]
        handoff_at = size * percent // 100
        result.update(CONTEXT_WINDOW=size, WINDOW_SOURCE="known", CONTEXT_PCT=tokens * 100 // size)
    if is_role:
        handoff_at = min(handoff_at, subagent_tokens or limits["subagent_handoff_tokens"])
    return {**result, "HANDOFF_AT": handoff_at, "HANDOFF": "yes" if tokens >= handoff_at else "no"}


def session_usage(transcript: str | None = None, *, since=None, until=None) -> dict:
    """한 작업 전용 세션의 마지막 누적 토큰과 실행한 턴의 시간을 읽는다."""
    from datetime import datetime

    if transcript:
        path = Path(transcript).expanduser()
    else:
        sid = session_id()
        if not sid:
            raise ValueError("세션을 확인할 수 없다")
        path = next((p for p in (codex_home() / "sessions").rglob(f"rollout-*-{sid}.jsonl")), None)
        if not path:
            raise ValueError("세션 파일이 없다")
    def seconds(value):
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError("시각에 시간대가 필요하다")
        return dt.timestamp()

    lower = seconds(since) if since else 0
    upper = seconds(until) if until else None
    if upper is not None and upper <= lower:
        raise ValueError("측정 구간을 확인한다")
    session = start = None
    baseline, totals = {}, {}
    elapsed = 0
    last = None
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            try:
                entry = _object(json.loads(line))
            except ValueError:
                continue
            payload = _object(entry.get("payload"))
            if entry.get("type") == "session_meta":
                session = _uuid(payload.get("id"))
            if entry.get("type") != "event_msg":
                continue
            t = seconds(entry.get("timestamp", ""))
            if upper is not None and t > upper:
                break
            last = t
            event = payload.get("type")
            if event == "token_count":
                usage = _object(_object(payload.get("info")).get("total_token_usage"))
                if usage and t < lower:
                    baseline = usage
                elif usage:
                    totals = usage
            elif event == "task_started":
                if start is not None:
                    elapsed += max(0, t - start)
                start = max(t, lower)
            elif event in ("task_complete", "turn_aborted") and start is not None:
                elapsed += max(0, t - start)
                start = None
    if not session or not totals:
        raise ValueError("세션 누적치가 없다")
    if start is not None:
        elapsed += max(0, (upper or last) - start)

    def delta(key):
        end, before = totals.get(key), baseline.get(key, 0)
        return end - before if type(end) is int and type(before) is int and end >= before else None

    return {"SESSION": session, "TOKENS": delta("input_tokens"),
            "CACHED_TOKENS": delta("cached_input_tokens"), "OUTPUT_TOKENS": delta("output_tokens"),
            "DURATION_MS": round(elapsed * 1000) if elapsed else None}
