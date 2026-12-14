"""claude-code 런타임 어댑터(runtime/v1). 설계 · 근거: 같은 폴더 README.md.

core 는 `awf.adapters.load_runtime("claude-code")` 로 이 모듈을 불러 쓴다.
런타임 전용 명령 · 플래그 · 경로 · 입력 필드 이름은 이 파일에만 둔다.

실제 런타임 프로세스를 띄우는 연산은 명령 줄을 만드는 순수 함수(`build_*`)와
실행 함수(`headless_run` · `launch_session`)로 나눈다. 테스트는 순수 함수만 본다.
"""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from awf import REPO_ROOT, fsutil
from awf import profile as profile_mod
from awf.backend_base import BackendError
from awf.roles import instance_path, read_roles

NAME = "claude-code"
CLI = "claude"
AGENT_PREFIX = "aw-"
GENERATED_MARK = "# aw:generated"

SMALL_WINDOW = 200_000
LARGE_WINDOW = 1_000_000
OBSERVE_RATIO = 0.95

# 세션 모델 별칭(model-config 문서). [1m] 접미를 붙일 수 있다.
MODEL_ALIASES = {"default", "best", "fable", "sonnet", "opus", "haiku", "opusplan"}
# 서브에이전트 frontmatter effort · CLI --effort 가 받는 값(model-config 문서).
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
# Agent 도구의 model 인자가 받는 값.
AGENT_TOOL_MODELS = {"sonnet", "opus", "haiku", "fable"}
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]*(\[1m\])?$")
_SESSION_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_FILE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# 능력 어휘(roles/README.md) → 도구 이름(sub-agents 문서의 도구 목록).
CAPABILITY_TOOLS = {
    "read": ["Read", "Grep", "Glob"],
    "edit": ["Edit", "Write", "NotebookEdit"],
    "shell": ["Bash"],
    "tracker": ["Bash"],
    "web": ["WebFetch", "WebSearch"],
    "spawn": ["Agent"],
    "browser": [],
}
BASE_TOOLS = ["Skill", "ToolSearch"]
MAPPED_TOOLS = ["Read", "Grep", "Glob", "Edit", "Write", "NotebookEdit", "Bash", "WebFetch", "WebSearch", "Agent"]

# 쓰기 가드가 보는 도구와 경로 필드(hooks 문서의 PreToolUse 입력).
WRITE_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
GUARD_MATCHER = "Bash|Write|Edit|NotebookEdit"
GUARD_REASON_PREFIX = "[aw-guard]"

# 인계 훅(aw hook context). 역할 밖 세션은 이 스킬을 부른 뒤에만 감독 · 러너로 본다.
CONTEXT_HOOK_EVENTS = ("PostToolUse", "UserPromptSubmit")
CONTEXT_REASON_PREFIX = "[aw-handoff]"
SCOPE_SKILLS = {"supervise": "supervise", "run-item": "runner"}
HOOK_SCOPES = ("supervise", "runner")
TAIL_BYTES = 1 << 20
RECENT_TOOL_USES = 16
HOOK_STATE_TTL_DAYS = 30

USAGE_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


class RoleNotInstalled(LookupError):
    """spawn_role 실패 `no-role`."""


# ---------------------------------------------------------------- 공통 도구


def _read_json(path: Path) -> dict:
    try:
        data = fsutil.read_json(path)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _update_cache(path: Path, change) -> None:
    """여러 세션이 고치는 캐시 파일을 잠금 안에서 읽고 고친다. 잠금을 못 잡으면 이번 갱신은 건너뛴다(참고값이다)."""
    try:
        with fsutil.file_lock(path):
            data = _read_json(path)
            before = json.dumps(data, sort_keys=True)
            change(data)
            if json.dumps(data, sort_keys=True) != before:
                fsutil.write_json(path, data)
    except fsutil.LockTimeout:
        return


def _profile(prof: dict | None) -> dict:
    return prof if prof else profile_mod.DEFAULTS


def cache_dir(prof: dict | None) -> Path | None:
    """`<state_dir>/runtime/claude-code`. profile 파일 없이 기본값만 쓰면 None(캐시를 쓰지 않는다)."""
    if not prof or not prof.get("_path"):
        return None
    return Path(prof["paths"]["state_dir"]) / "runtime" / NAME


# ---------------------------------------------------------------- session_id · session_state


def session_id(env: dict | None = None) -> str | None:
    """이 세션의 ID. 훅 안에서는 훅 입력의 session_id 를 쓴다(서브에이전트 안에서도 부모 세션 ID 다)."""
    env = os.environ if env is None else env
    return env.get("CLAUDE_CODE_SESSION_ID") or None


# 새 세션이 부모나 다른 런타임의 세션을 자기 세션으로 읽지 않게 한다(aw context-usage --target self).
PARENT_SESSION_ENV = ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "AW_SESSION")


def child_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in PARENT_SESSION_ENV}


def session_state(session: str | None = None, env: dict | None = None) -> dict:
    """인자 없이 부르면 이 세션(working). 다른 세션은 백그라운드 목록 꼴을 확인하기 전까지 unknown."""
    own = session_id(env)
    if session is None or session == own:
        return {"SESSION": own or "", "STATE": "working" if own else "unknown"}
    return {"SESSION": session, "STATE": "unknown"}


# ---------------------------------------------------------------- model_for


def is_alias(model: str) -> bool:
    base = model[:-4] if model.endswith("[1m]") else model
    return base in MODEL_ALIASES


def model_for(prof: dict | None, tier: str, override: str | None = None) -> dict:
    """등급 → 모델. 모르는 등급이면 ValueError(종료 2)."""
    tiers = tuple(profile_mod.DEFAULTS["models"])
    if tier not in tiers:
        raise ValueError(f"모르는 등급 {tier}(쓸 수 있는 것: {', '.join(tiers)})")
    if override:
        model, source = override, "argument"
    else:
        model = profile_mod.model_for(_profile(prof), tier, NAME)
        source = "profile" if model else "default"
    out = {"MODEL": model or "", "EFFORT": "", "MODEL_SOURCE": source}
    if model and not (is_alias(model) or _MODEL_ID_RE.match(model)):
        out.update(MODEL="", MODEL_SOURCE="default", WARN=f"model-form:{model}")
    return out


def effort_for(prof: dict | None, role: str) -> dict:
    """역할 → 노력 수준. profile efforts.<역할>.claude-code. 없으면 비운다(띄운 세션의 노력 수준을 따른다)."""
    effort = profile_mod.effort_for(_profile(prof), role, NAME) or ""
    if effort and effort not in EFFORT_LEVELS:
        return {"EFFORT": "", "WARN": f"effort-form:{effort}"}
    return {"EFFORT": effort}


# ---------------------------------------------------------------- agents gen (install_guard)


def tools_for(capabilities: list[str], prof: dict | None) -> tuple[list[str] | None, list[str], list[str]]:
    """능력 → (tools 허용 목록 또는 None, disallowedTools, 경고).

    browser 도구 이름은 프로젝트가 정한다(README tool_available). 그래서 browser 가 있으면
    허용 목록을 두지 않고, 능력에 없는 도구를 disallowedTools 로 뺀다.
    """
    caps = list(capabilities)
    if "browser" in caps and _profile(prof)["verify"]["kind"] != "browser":
        caps.remove("browser")
    allowed: list[str] = []
    warns = []
    for cap in caps:
        if cap not in CAPABILITY_TOOLS:
            warns.append(f"unknown-capability:{cap}")
            continue
        allowed += [t for t in CAPABILITY_TOOLS[cap] if t not in allowed]
    if "browser" in caps:
        return None, [t for t in MAPPED_TOOLS if t not in allowed], warns
    return allowed + [t for t in BASE_TOOLS if t not in allowed], [], warns


def hook_python() -> str:
    """훅이 aw 를 부를 실행 파일. agents gen 을 돌린 실행 파일을 그대로 쓴다.

    PATH 의 python3 은 3.11 보다 낮을 수 있다(예: 운영체제 기본 판). 그러면 훅이 실패하고 가드가 막지 못한다.
    awf 는 3.11 미만에서 불러올 수 없으므로, 이 함수가 도는 실행 파일은 지원 판이다.
    """
    return sys.executable or "python3"


def guard_command(guard_role: str, profile_path: str | None = None) -> str:
    parts = [hook_python(), str(REPO_ROOT / "scripts" / "aw.py")]
    if profile_path:
        parts += ["--profile", str(profile_path)]
    parts += ["hook", "guard", "--runtime", NAME, "--role", guard_role]
    return " ".join(shlex.quote(p) for p in parts)


def context_hook_command(guard_role: str, profile_path: str | None = None) -> str:
    parts = [hook_python(), str(REPO_ROOT / "scripts" / "aw.py")]
    if profile_path:
        parts += ["--profile", str(profile_path)]
    parts += ["hook", "context", "--runtime", NAME, "--role", guard_role]
    return " ".join(shlex.quote(p) for p in parts)


def _q(value: str) -> str:
    # JSON 문자열은 YAML 큰따옴표 스칼라로도 읽힌다.
    return json.dumps(str(value), ensure_ascii=False)


def render_agent(role: dict, prof: dict | None, *, profile_path: str | None = None) -> tuple[str, list[str]]:
    tools, disallowed, warns = tools_for(role["capabilities"], prof)
    mf = model_for(prof, role["tier"])
    if mf.get("WARN"):
        warns.append(mf["WARN"])
    guard_role = role.get("guard_role") or role["name"]
    lines = [
        "---",
        f"{GENERATED_MARK} 생성됨 — 직접 고치지 말 것, 원본 roles/{role['source'].name}",
        f"name: {AGENT_PREFIX}{role['name']}",
        f"description: {_q(role['description'])}",
    ]
    if tools is not None:
        lines.append("tools: " + ", ".join(tools))
    if disallowed:
        lines.append("disallowedTools: " + ", ".join(disallowed))
    if mf["MODEL"]:
        lines.append(f"model: {_q(mf['MODEL'])}")
    effort = effort_for(prof, role["name"])
    if effort.get("WARN"):
        warns.append(effort["WARN"])
    if effort["EFFORT"]:
        lines.append(f"effort: {_q(effort['EFFORT'])}")
    lines += [
        "skills:",
        f"  - {_q(role['skill'])}",
        "hooks:",
        "  PreToolUse:",
        f"    - matcher: {_q(GUARD_MATCHER)}",
        "      hooks:",
        "        - type: command",
        f"          command: {_q(guard_command(guard_role, profile_path))}",
        "  PostToolUse:",
        "    - hooks:",
        "        - type: command",
        f"          command: {_q(context_hook_command(role['name'], profile_path))}",
        "---",
    ]
    return "\n".join(lines) + "\n" + role["body"].lstrip("\n"), [f"{role['name']}:{w}" for w in warns]


def skill_ref_for(skill: str, skills_dir: Path, base: Path, scope: str) -> tuple[str, str | None]:
    """역할 정의의 skills 칸에 쓸 이름과 경고.

    프로젝트 링크 설치면 스킬 이름 그대로, 플러그인 설치면 `<플러그인>:<스킬>` 이다(ADR 0021).
    둘 다 아니면 이름 그대로 쓰고 `skill-not-linked` 를 알린다.
    """
    if (skills_dir / skill / "SKILL.md").is_file():
        return skill, None
    from awf import PLUGIN_NAME, plugins
    if scope != "user" and plugins.installs(NAME, base):
        return f"{PLUGIN_NAME}:{skill}", None
    return skill, f"skill-not-linked:{skill}"


def is_generated(path: Path) -> bool:
    try:
        head = Path(path).read_text(encoding="utf-8").splitlines()[:5]
    except (OSError, UnicodeDecodeError):
        return False
    return any(line.startswith(GENERATED_MARK) for line in head)


def gen_agents(roles_dir: Path, target: Path | None, prof: dict | None, *, scope: str = "project",
               home: Path | None = None) -> dict:
    """roles/*.md → <대상>/.claude/agents/aw-<역할>.md. 생성 표지가 없는 파일은 건드리지 않는다."""
    if scope == "user":
        base = Path(home or Path.home())
        profile_path = None  # 사용자 범위 정의는 모든 프로젝트에 쓰인다
    else:
        if target is None or not Path(target).is_dir():
            raise ValueError(f"대상 폴더가 없다: {target}")
        base = Path(target).expanduser().resolve()
        profile_path = (prof or {}).get("_path")
    agents_dir = base / ".claude" / "agents"
    skills_dir = base / ".claude" / "skills"
    roles, bad = read_roles(roles_dir)
    total = len(roles) + len(bad)
    if total == 0:
        raise ValueError(f"역할 정의가 없다: {roles_dir}")
    restart = not agents_dir.is_dir()
    made, skipped, warns = [], [], list(bad)
    for role in roles:
        dest = agents_dir / f"{AGENT_PREFIX}{role['name']}.md"
        if dest.exists() and not is_generated(dest):
            skipped.append(dest.name)
            continue
        skill_ref, skill_warn = skill_ref_for(role["skill"], skills_dir, base, scope)
        if skill_warn:
            warns.append(f"{role['name']}:{skill_warn}")
        text, role_warns = render_agent({**role, "skill": skill_ref}, prof, profile_path=profile_path)
        warns += role_warns
        if not (dest.exists() and dest.read_text(encoding="utf-8") == text):
            fsutil.atomic_write(dest, text)
        made.append(dest.name)
    return {
        "ROLE_FILES": f"{len(made)}/{total}",
        "GUARD": "attached",
        "CONTEXT_HOOK": "attached",
        "RESTART": "yes" if restart else "no",
        "AGENTS_DIR": str(agents_dir),
        "SKIPPED": skipped,
        "WARN": warns,
        "_bad": len(bad),
    }


# ---------------------------------------------------------------- context_usage


def projects_dir(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    root = env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(root).expanduser() / "projects"


def find_transcript(target: str, env: dict | None = None) -> tuple[Path | None, str | None]:
    """(대화 기록 경로, 못 찾은 이유). target: self · session:<ID> · instance:<이름>."""
    env = os.environ if env is None else env
    root = projects_dir(env)
    if target == "self" or target.startswith("instance:"):
        sid = env.get("CLAUDE_CODE_SESSION_ID", "")
    elif target.startswith("session:"):
        sid = target.split(":", 1)[1]
    else:
        raise ValueError(f"모르는 target {target}(self · session:<ID> · instance:<이름>)")
    if not sid:
        return None, "no-session-id"
    if not _SESSION_RE.match(sid):
        return None, "bad-session-id"
    if not target.startswith("instance:"):
        found = sorted(root.glob(f"*/{sid}.jsonl"))
        return (found[0], None) if found else (None, "transcript-not-found")
    name = target.split(":", 1)[1]
    candidates = []
    for meta in root.glob(f"*/{sid}/subagents/agent-*.meta.json"):
        if _read_json(meta).get("name") != name:
            continue
        log = meta.with_name(meta.name[: -len(".meta.json")] + ".jsonl")
        if log.is_file():
            candidates.append(log)
    if not candidates:
        return None, "transcript-not-found"
    return max(candidates, key=lambda p: p.stat().st_mtime), None


def _scan_usage(lines) -> tuple[tuple[int, str] | None, tuple[int, str] | None]:
    main = side = None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "assistant":
            continue
        msg = entry.get("message")
        usage = msg.get("usage") if isinstance(msg, dict) else None
        if not isinstance(usage, dict) or msg.get("model") == "<synthetic>":
            continue
        try:
            tokens = sum(int(usage.get(k) or 0) for k in USAGE_KEYS)
        except (TypeError, ValueError):
            continue
        record = (tokens, str(msg.get("model") or ""))
        if entry.get("isSidechain"):
            side = record
        else:
            main = record
    return main, side


def last_usage(path: Path, tail_bytes: int | None = None) -> tuple[int, str] | None:
    """마지막 assistant 응답의 (입력 토큰 + 캐시 읽기 + 캐시 만들기, 모델). 없으면 None.

    본 대화 줄을 먼저 쓰고, 본 대화 줄이 없을 때만(서브에이전트 기록) 곁가지 줄을 쓴다.
    tail_bytes 를 주면 파일 끝 그만큼만 먼저 읽는다(훅이 긴 기록을 매번 다 읽지 않게).
    끝부분에 본 대화 줄이 없으면 처음부터 다시 읽는다. 단 서브에이전트 기록(`subagents/` 아래)은
    끝부분의 곁가지 줄을 그대로 쓴다.
    """
    path = Path(path)
    if tail_bytes and path.stat().st_size > tail_bytes:
        with open(path, "rb") as fh:
            fh.seek(-tail_bytes, os.SEEK_END)
            chunk = fh.read().decode("utf-8", errors="replace")
        main, side = _scan_usage(chunk.splitlines()[1:])  # 첫 줄은 잘렸을 수 있다
        if main:
            return main
        if side and "subagents" in path.parts:
            return side  # 서브에이전트 기록은 모두 곁가지 줄이다
    with open(path, encoding="utf-8", errors="replace") as fh:
        main, side = _scan_usage(fh)
    return main or side


def pick_window(prof: dict | None, model: str, tokens: int, window: int | None = None) -> tuple[int, str]:
    if window:
        return int(window), "known"
    cdir = cache_dir(prof)
    if cdir and model:
        windows = _read_json(cdir / "windows.json")
        sizes = []
        for key, value in windows.items():
            if key != model and not key.startswith(model + "["):
                continue
            size = value.get("window") if isinstance(value, dict) else None
            if isinstance(size, int) and size > tokens:
                sizes.append(size)
        if sizes:
            return min(sizes), "known"
        if model in _read_json(cdir / "windows-seen.json"):
            return LARGE_WINDOW, "observed"
        if tokens >= OBSERVE_RATIO * SMALL_WINDOW:
            _update_cache(cdir / "windows-seen.json",
                          lambda seen: seen.setdefault(model, {"tokens": tokens, "at": fsutil.now_iso()}))
    return LARGE_WINDOW, "assumed"


def context_usage(prof: dict | None, *, transcript: str | None = None, target: str = "self",
                  window: int | None = None, threshold_pct: int | None = None,
                  subagent_tokens: int | None = None, unknown_window_tokens: int | None = None,
                  env: dict | None = None, tail_bytes: int | None = None) -> dict:
    """컨텍스트 사용률과 인계 판정. 측정하지 못하면 CONTEXT_PCT=unknown 과 REASON(실패 아님)."""
    limits = _profile(prof)["limits"]
    pct = int(threshold_pct if threshold_pct is not None else limits["handoff_context_pct"])
    if transcript:
        path, reason = Path(transcript).expanduser(), None
        if not path.is_file():
            path, reason = None, "transcript-not-found"
    else:
        lookup = target
        if prof and target.startswith("instance:"):
            record = _read_json(instance_path(prof, NAME, target.removeprefix("instance:")))
            session = record.get("result", {}).get("SESSION")
            if session:
                lookup = f"session:{session}"
        path, reason = find_transcript(lookup, env)
    unknown = {"CONTEXT_PCT": "unknown", "HANDOFF": "unknown"}
    if path is None:
        return {**unknown, "REASON": reason}
    try:
        found = last_usage(path, tail_bytes)
    except OSError:
        return {**unknown, "REASON": "transcript-unreadable"}
    if found is None:
        return {**unknown, "REASON": "no-usage"}
    tokens, model = found
    size, source = pick_window(prof, model, tokens, window)
    if source == "assumed" and unknown_window_tokens:
        handoff_at = int(unknown_window_tokens)
    else:
        handoff_at = size * pct // 100
    is_instance = target.startswith("instance:") or "subagents" in path.parts
    if is_instance:
        handoff_at = min(handoff_at, int(subagent_tokens or limits["subagent_handoff_tokens"]))
    return {
        "CONTEXT_TOKENS": tokens,
        "CONTEXT_WINDOW": size,
        "WINDOW_SOURCE": source,
        "CONTEXT_PCT": tokens * 100 // size,
        "MODEL": model,
        "HANDOFF_AT": handoff_at,
        "HANDOFF": "yes" if tokens >= handoff_at else "no",
    }


# ---------------------------------------------------------------- hook guard


def deny_output(reason: str) -> str:
    reason = " ".join(str(reason).split()) or "거부"
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"{GUARD_REASON_PREFIX} {reason}",
    }}, ensure_ascii=False)


def role_from_agent_type(agent_type) -> str | None:
    if isinstance(agent_type, str) and agent_type.startswith(AGENT_PREFIX):
        return agent_type[len(AGENT_PREFIX):] or None
    return None


def hook_guard(raw: str, *, role: str | None = None, prof: dict | None = None, guard=None,
               profile_error: str | None = None) -> tuple[str, int]:
    """PreToolUse 훅 입력 → (출력, 종료 코드). 허용이면 빈 출력, 거부면 deny JSON 한 줄. 종료 코드는 늘 0.

    역할은 --role(생성한 정의가 넘긴다) → 훅 입력 agent_type(aw-<역할>) 순으로 정한다.
    역할을 알 수 없는 세션(러너 · 감독 · 사람)에는 허용표를 적용하지 않는다(guard-policy 규칙 5).
    profile 검사에 실패했으면(profile_error) 가드 대상 호출을 거부한다.
    """
    try:
        data = json.loads(raw)
    except ValueError:
        return deny_output("훅 입력 JSON 을 읽지 못했다"), 0
    if not isinstance(data, dict):
        return deny_output("훅 입력 JSON 이 객체가 아니다"), 0
    if data.get("hook_event_name", "PreToolUse") != "PreToolUse":
        return "", 0
    role = role or role_from_agent_type(data.get("agent_type"))
    if not role:
        return "", 0
    tool = data.get("tool_name")
    tool_input = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    if tool != "Bash" and tool not in WRITE_TOOLS:
        return "", 0
    if profile_error:
        return deny_output(f"profile 을 쓸 수 없다: {profile_error}"), 0
    if guard is None:
        try:
            from awf import guard  # noqa: PLC0415 — 가드 모듈이 없어도 이 모듈은 읽힌다
        except ImportError:
            return deny_output("가드 모듈(awf.guard)이 없다"), 0
    # 가드는 상대 경로를 prof["_cwd"] 기준으로 푼다. 훅 입력의 cwd 가 명령을 실행하는 폴더다.
    gprof = dict(prof or {})
    cwd = data.get("cwd")
    if isinstance(cwd, str) and os.path.isdir(cwd):
        gprof["_cwd"] = cwd
    try:
        if tool == "Bash":
            command = tool_input.get("command")
            if not isinstance(command, str) or not command.strip():
                return deny_output("Bash 입력에 command 가 없다"), 0
            ok, reason = guard.check_bash(role, command, prof=gprof)
        else:
            path = tool_input.get(WRITE_TOOLS[tool])
            if not isinstance(path, str) or not path:
                return deny_output(f"{tool} 입력에 경로가 없다"), 0
            ok, reason = guard.check(role, "fs.write", path=path, prof=gprof)
    except Exception as exc:  # noqa: BLE001 — 판정 실패는 거부로 닫는다
        return deny_output(f"가드 판정 실패: {exc}"), 0
    return ("", 0) if ok else (deny_output(reason), 0)


# ---------------------------------------------------------------- hook context (인계 훅)


def _hook_state_path(prof: dict | None, session: str, agent: str | None) -> Path:
    cdir = cache_dir(prof)
    base = cdir / "hook-context" if cdir else Path(tempfile.gettempdir()) / "aw-hook-context"
    return base / f"{session}-{agent or 'main'}.json"


def _prune_hook_states(folder: Path, now: float | None = None) -> None:
    """새 상태 파일을 만들 때 HOOK_STATE_TTL_DAYS 일 넘게 안 바뀐 상태 파일과 그 잠금 파일을 지운다.

    잠금 파일은 처음 만든 뒤 mtime 이 바뀌지 않는다. 그래서 짝인 상태 파일이 오래됐거나 없을 때만 지운다
    (쓰고 있는 세션의 잠금 파일을 지우면 두 프로세스가 서로 다른 파일에 잠금을 잡는다).
    """
    limit = (now or time.time()) - HOOK_STATE_TTL_DAYS * 86400

    def old(f: Path) -> bool:
        try:
            return f.stat().st_mtime < limit
        except OSError:
            return True  # 없는 파일

    with contextlib.suppress(OSError):
        for state in folder.glob("*.json"):
            lock = Path(str(state) + ".lock")
            if old(state) and old(lock):
                for f in (state, lock):
                    with contextlib.suppress(OSError):
                        f.unlink()
        for lock in folder.glob("*.json.lock"):
            state = Path(str(lock)[: -len(".lock")])
            if not state.exists() and old(lock):
                with contextlib.suppress(OSError):
                    lock.unlink()


def _scope_from_event(data: dict) -> str | None:
    """감독 · 러너 스킬을 부른 이벤트면 그 범위. Skill 도구 호출과 슬래시 명령 둘 다 본다."""
    event = data.get("hook_event_name")
    if event == "PostToolUse" and data.get("tool_name") == "Skill":
        tool_input = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
        name = str(tool_input.get("skill") or "").rsplit(":", 1)[-1]
        return SCOPE_SKILLS.get(name)
    if event == "UserPromptSubmit":
        words = str(data.get("prompt") or "").strip().split(maxsplit=1)
        if words and words[0].startswith("/"):
            return SCOPE_SKILLS.get(words[0][1:].rsplit(":", 1)[-1])
    return None


def _hook_transcript(data: dict, session: str, agent: str | None, env: dict | None) -> Path | None:
    """본 세션이면 훅 입력의 transcript_path, 서브에이전트면 <세션>/subagents/agent-<ID>.jsonl."""
    given = data.get("transcript_path")
    given = Path(given).expanduser() if isinstance(given, str) and given else None
    if agent is None:
        if given and given.is_file():
            return given
        path, _ = find_transcript(f"session:{session}", env)
        return path
    if given:
        candidate = given.with_suffix("") / "subagents" / f"agent-{agent}.jsonl"
        if candidate.is_file():
            return candidate
    found = sorted(projects_dir(env).glob(f"*/{session}/subagents/agent-{agent}.jsonl"))
    return found[0] if found else None


def handoff_notice(result: dict, scope: str, role: str | None, remind_every: int) -> str:
    """기준을 넘었을 때 모델에게 넣는 지시. 결정 질문이 열려 있으면 인계하지 않는다는 규칙을 함께 쓴다."""
    head = (f"{CONTEXT_REASON_PREFIX} 컨텍스트 {result['CONTEXT_PCT']}%({result['CONTEXT_TOKENS']} 토큰, "
            f"창 {result['CONTEXT_WINDOW']} · {result['WINDOW_SOURCE']})가 인계 기준 {result['HANDOFF_AT']} 토큰을 넘었다. "
            "새 작업을 시작하지 않는다.")
    if scope == "supervise":
        body = ("지금 이벤트를 끝까지 처리하고 새 러너를 더 띄우지 않는다. 그 뒤 supervise 스킬 "
                "references/handoff.md 의 감독 인계를 한다(연쇄 인계 가드 포함). "
                "사람의 판정을 기다리는 게이트는 그대로 둔다(백엔드에 있다).")
    elif scope == "runner":
        body = ("지금 역할 보고 처리를 끝낸 뒤, 질문이나 완료 보고를 보내기 전에 run-item 스킬 "
                "references/finish.md 의 러너 인계를 한다(연쇄 인계 가드 포함). "
                "답을 기다리는 질문이 있으면 답을 받을 때까지 인계하지 않는다.")
    elif role == "review":
        body = ("지금 보는 파일까지 끝내고 지적을 CONTEXT_HANDOFF 의 file= 경로 인계 파일에 적은 뒤 "
                "HANDOFF 두 줄로 끝낸다. 입력에 CONTEXT_HANDOFF 가 없으면 인계하지 않고 계속한다.")
    else:
        body = (f"지금 작업 단위를 끊기 좋은 지점까지만 마치고 stage-{role} 스킬 공통 규칙의 인계를 한다"
                "(CONTEXT_HANDOFF 의 file= 경로에 인계 파일 → aw handoff check → HANDOFF · CONTEXT_PCT 두 줄). "
                "결정 질문이 있으면 인계하지 않고 needs_decision 으로 보고한다. "
                "입력에 CONTEXT_HANDOFF 가 없으면 인계하지 않고 계속한다.")
    return f"{head} {body} 인계하지 않으면 이 알림은 훅 호출 {remind_every}번 뒤 다시 온다(올 때마다 간격이 두 배로 는다)."


def hook_context(raw: str, *, role: str | None = None, scope: str | None = None, prof: dict | None = None,
                 env: dict | None = None) -> tuple[str, int]:
    """PostToolUse · UserPromptSubmit 훅 입력 → (출력, 종료 코드). 종료 코드는 늘 0(열린 쪽으로 실패한다).

    대상: 역할 서브에이전트(--role 또는 agent_type aw-<역할>), 감독 · 러너 세션(--scope 또는
    이 세션이 supervise · run-item 스킬을 부른 뒤). 그 밖의 세션에는 아무것도 쓰지 않고 내지 않는다.
    limits.handoff_check_every 호출마다 한 번 재고, 기준을 넘으면 additionalContext 로 인계 지시를 넣는다.
    넘은 뒤에는 limits.handoff_remind_every 호출 뒤 다시 재서 알리고, 알릴 때마다 간격을 두 배로 늘린다.
    """
    try:
        data = json.loads(raw)
    except ValueError:
        return "", 0
    if not isinstance(data, dict):
        return "", 0
    event = data.get("hook_event_name")
    if event not in CONTEXT_HOOK_EVENTS:
        return "", 0
    session = data.get("session_id")
    if not isinstance(session, str) or not _SESSION_RE.match(session):
        return "", 0
    agent = data.get("agent_id")
    agent = agent if isinstance(agent, str) and agent else None
    if agent and not _SESSION_RE.match(agent):
        return "", 0
    agent_role = role_from_agent_type(data.get("agent_type"))
    if agent_role and not (REPO_ROOT / "roles" / f"{agent_role}.md").is_file():
        agent_role = None  # aw- 로 시작하지만 이 저장소의 역할이 아니다
    if agent:
        # 서브에이전트 호출. aw-* 역할만 잰다. 본 세션의 --scope 훅은 서브에이전트 호출을 건너뛴다(역할 훅이 잰다).
        role = role or agent_role
        if not role:
            return "", 0
        scope = "role"
    elif role or agent_role:
        role, scope = role or agent_role, "role"  # --agent aw-<역할> 로 띄운 본 세션
    limits = _profile(prof)["limits"]
    every = max(1, int(limits.get("handoff_check_every", 5)))
    remind = max(1, int(limits.get("handoff_remind_every", 10)))
    path = _hook_state_path(prof, session, agent)
    latched = _scope_from_event(data) if scope is None else None
    if scope is None and latched is None and not path.is_file():
        return "", 0  # 역할 밖 세션: 잠금 파일도 만들지 않는다
    tool_use = data.get("tool_use_id")
    measure = False
    try:
        with fsutil.file_lock(path, timeout=2):
            st = _read_json(path)
            if scope is None:
                scope = latched or st.get("scope")
                if scope not in HOOK_SCOPES:
                    return "", 0  # 역할 밖 세션: 파일을 만들지 않는다
            recent = st.get("recent_tool_uses") if isinstance(st.get("recent_tool_uses"), list) else []
            if tool_use and tool_use in recent:
                return "", 0  # 같은 호출에 훅이 두 번 걸렸다(정의 훅과 설정 훅, 병렬 호출 포함)
            if not st:
                _prune_hook_states(path.parent)
            calls = int(st.get("calls") or 0) + 1
            nxt = int(st.get("next_check") or 1)
            if latched and not st.get("scope"):
                nxt = calls  # 스킬을 부른 때 바로 한 번 잰다
            measure = calls >= nxt
            if tool_use:
                recent = (recent + [tool_use])[-RECENT_TOOL_USES:]
            st.update(scope=scope, role=role, calls=calls, recent_tool_uses=recent,
                      next_check=calls + every if measure else nxt)
            fsutil.write_json(path, st)
    except (fsutil.LockTimeout, OSError, ValueError, TypeError):
        return "", 0
    if not measure:
        return "", 0
    transcript = _hook_transcript(data, session, agent, env)
    if transcript is None:
        return "", 0
    try:
        result = context_usage(prof, transcript=str(transcript), tail_bytes=TAIL_BYTES, env=env)
    except Exception:  # noqa: BLE001 — 측정 실패는 일을 막지 않는다
        return "", 0
    over = result.get("HANDOFF") == "yes"
    gap = every  # 아래 갱신이 실패하면 첫 잠금이 정한 간격이 그대로다
    with contextlib.suppress(fsutil.LockTimeout, OSError, ValueError, TypeError):
        with fsutil.file_lock(path, timeout=2):
            st = _read_json(path)
            st["last"] = {k: result.get(k) for k in ("CONTEXT_PCT", "HANDOFF", "REASON")}
            if over:
                # 인계하지 않기로 한 세션(열린 질문 · 연쇄 인계 가드 · CONTEXT_HANDOFF 없음)에 같은 지시가
                # 쌓이지 않게 재알림 간격을 알릴 때마다 두 배로 늘린다.
                notices = int(st.get("notices") or 0) + 1
                gap = remind * 2 ** min(notices - 1, 6)
                st["notices"] = notices
                st["next_check"] = int(st.get("calls") or 0) + gap
            else:
                st["notices"] = 0
            fsutil.write_json(path, st)
    if not over:
        return "", 0
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": event,
        "additionalContext": handoff_notice(result, scope, role, gap),
    }}, ensure_ascii=False), 0


# ---------------------------------------------------------------- 상태 줄 도우미 · usage_limits


def statusline(raw: str, prof: dict | None) -> str:
    """상태 줄 입력(stdin JSON) → 창 크기 · 사용 한도 캐시 갱신, 짧은 상태 줄 한 줄."""
    try:
        data = json.loads(raw)
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    model = data.get("model") if isinstance(data.get("model"), dict) else {}
    cw = data.get("context_window") if isinstance(data.get("context_window"), dict) else {}
    model_id, size = model.get("id"), cw.get("context_window_size")
    cdir = cache_dir(prof)
    if cdir and isinstance(model_id, str) and isinstance(size, int) and size > 0:
        path = cdir / "windows.json"
        if (_read_json(path).get(model_id) or {}).get("window") != size:
            _update_cache(path, lambda w: w.update({model_id: {"window": size, "at": fsutil.now_iso()}}))
    limits = data.get("rate_limits")
    if cdir and isinstance(limits, dict) and limits and _read_json(cdir / "quota.json").get("rate_limits") != limits:
        epoch = int(datetime.datetime.now().timestamp())
        _update_cache(cdir / "quota.json",
                      lambda q: q.update(rate_limits=limits, at=fsutil.now_iso(), at_epoch=epoch))
    label = model.get("display_name") or model_id or "?"
    used = cw.get("total_input_tokens")
    if isinstance(used, int) and isinstance(size, int) and size > 0:
        return f"{label} {used * 100 // size}%"
    return str(label)


def usage_limits(prof: dict | None, now_epoch: int | None = None) -> dict:
    cdir = cache_dir(prof)
    data = _read_json(cdir / "quota.json") if cdir else {}
    limits = data.get("rate_limits") if isinstance(data.get("rate_limits"), dict) else {}
    best = None
    for window, value in limits.items():
        used = value.get("used_percentage") if isinstance(value, dict) else None
        if isinstance(used, (int, float)) and (best is None or used > best[1]):
            best = (window, used)
    if best is None:
        return {"QUOTA_USED_PCT": "", "QUOTA_WINDOW": "", "QUOTA_AGE_S": ""}
    now_epoch = now_epoch if now_epoch is not None else int(datetime.datetime.now().timestamp())
    age = now_epoch - int(data.get("at_epoch") or now_epoch)
    return {"QUOTA_USED_PCT": int(best[1]), "QUOTA_WINDOW": best[0], "QUOTA_AGE_S": max(age, 0)}


# ---------------------------------------------------------------- headless_run · resume_role(cli)


def build_headless_cmd(*, model: str | None = None, effort: str | None = None, max_turns: int | None = None,
                       resume: str | None = None, name: str | None = None, schema_text: str | None = None) -> list[str]:
    """프롬프트는 stdin 으로 준다. 이어 가기는 세션 ID 로만 한다(--continue 금지)."""
    cmd = [CLI, "-p", "--output-format", "json"]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    if max_turns:
        cmd += ["--max-turns", str(int(max_turns))]
    if resume:
        if not _SESSION_RE.match(resume):
            raise ValueError(f"세션 ID 꼴이 아니다: {resume}")
        cmd += ["--resume", resume]
    if name:
        cmd += ["-n", name]
    if schema_text:
        cmd += ["--json-schema", schema_text]
    return cmd


def build_resume_cmd(session: str, **kwargs) -> list[str]:
    """headless 로 띄운 역할을 세션 ID 로 이어 간다(resume_role 의 cli 꼴). 메시지는 stdin."""
    return build_headless_cmd(resume=session, **kwargs)


def parse_headless_result(stdout: str) -> dict:
    try:
        data = json.loads(stdout)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    session = data.get("session_id")
    out = {"SESSION": session if isinstance(session, str) and _SESSION_RE.fullmatch(session) else ""}
    usage = data.get("usage")
    if isinstance(usage, dict):
        with contextlib.suppress(TypeError, ValueError):
            out["TOKENS"] = sum(int(usage.get(k) or 0) for k in USAGE_KEYS)
            out["CACHED_TOKENS"] = int(usage.get("cache_read_input_tokens") or 0)
            if "output_tokens" in usage:
                out["OUTPUT_TOKENS"] = int(usage["output_tokens"])
    if isinstance(data.get("result"), str):
        out["_result"] = data["result"]
    return out


def headless_run(prompt_file: str, workspace: str, out_dir: str, *, name: str = "headless",
                 model: str | None = None, effort: str | None = None, max_turns: int | None = None,
                 resume: str | None = None, schema: str | None = None, runner=subprocess.run,
                 agent: str | None = None, agent_root: Path | None = None) -> dict:
    """세션 하나를 끝까지 돌린다. 원문은 <out_dir>/<name>.json, 마지막 메시지는 <name>.out.md."""
    if not _FILE_NAME_RE.match(name):
        raise ValueError(f"name 꼴이 아니다: {name}")
    schema_text = Path(schema).read_text(encoding="utf-8") if schema else None
    cmd = build_headless_cmd(model=model, effort=effort, max_turns=max_turns, resume=resume, name=name,
                             schema_text=schema_text)
    if agent:
        cmd += ["--agent", agent]
        if agent_root:
            cmd += ["--add-dir", str(agent_root)]
    with open(prompt_file, "rb") as stdin:
        proc = runner(cmd, cwd=workspace, stdin=stdin, capture_output=True, env=child_env())
    stdout = proc.stdout.decode("utf-8", "replace") if isinstance(proc.stdout, bytes) else (proc.stdout or "")
    out_dir = Path(out_dir)
    fsutil.atomic_write(out_dir / f"{name}.json", stdout)
    parsed = parse_headless_result(stdout)
    out = {"SESSION": parsed.get("SESSION", ""), "EXIT": proc.returncode}
    if "_result" in parsed:
        output = out_dir / f"{name}.out.md"
        fsutil.atomic_write(output, parsed["_result"])
        out["OUTPUT"] = str(output)
    for key in ("TOKENS", "CACHED_TOKENS", "OUTPUT_TOKENS"):
        if key in parsed:
            out[key] = parsed[key]
    if proc.returncode != 0:
        out["ERROR"] = "runtime"
    return out


# ---------------------------------------------------------------- 다른 런타임의 러너가 부르는 단계 역할(cli)


def _agent_root(prof: dict, workspace: Path, role: str) -> Path | None:
    """생성한 역할 정의가 있는지 확인한다. 연결된 작업 공간에서는 메인 정의도 찾는다."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", role):
        raise ValueError(f"role 이름 꼴이 아니다: {role}")
    file = Path("agents") / f"{AGENT_PREFIX}{role}.md"
    main = Path(prof.get("_main_checkout") or prof["_project_root"]).resolve()
    folders = [(workspace / ".claude", None)]
    if workspace != main and profile_mod._main_checkout(workspace) == main:
        folders.append((main / ".claude", main))
    folders.append((Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"), None))
    for folder, extra in folders:
        path = folder / file
        if path.is_file():
            if is_generated(path):
                return extra
            break
    raise BackendError(2, "no-role", f"aw agents gen --runtime {NAME} 으로 {role} 역할을 설치한다")


def _run_role(prof: dict, record: dict, instance: str, text: str, *, resume: str | None = None) -> dict:
    workspace = Path(record["workspace"])
    root = _agent_root(prof, workspace, record["role"])
    results = Path(prof["paths"]["state_dir"]) / "runtime" / NAME / "results"
    results.mkdir(parents=True, exist_ok=True)
    out_dir = tempfile.mkdtemp(dir=results, prefix=f"{instance}-")
    with tempfile.TemporaryDirectory() as folder:
        prompt = Path(folder) / "input.txt"
        prompt.write_text(text, encoding="utf-8")
        result = headless_run(str(prompt), str(workspace), out_dir, name=instance,
                              agent=AGENT_PREFIX + record["role"], agent_root=root, resume=resume,
                              model=record["model"], effort=record["effort"])
    session = result.get("SESSION") or ""
    if not _SESSION_RE.fullmatch(session) or not result.get("OUTPUT") or (resume and resume != session):
        result.update(ERROR="runtime", REASON="role-result-incomplete")
    return result


def spawn_role(prof: dict, *, role: str, instance: str, input_text: str, workspace: str | None = None,
               tier: str | None = None, model: str | None = None, effort: str | None = None) -> dict:
    path = instance_path(prof, NAME, instance)
    folder = Path(workspace or Path.cwd()).expanduser().resolve(strict=True)
    with fsutil.file_lock(path):
        if path.is_file():
            old = fsutil.read_json(path)
            if old["role"] != role or old["workspace"] != str(folder) or not old.get("result"):
                raise BackendError(3, "instance-conflict", "같은 이름의 역할이 있거나 시작 결과가 확인되지 않았다")
            return {"INSTANCE": instance, "EXISTING": "yes", **old["result"]}
        selected = model_for(prof, tier, model) if tier else {"MODEL": model}
        record = {"role": role, "workspace": str(folder), "model": selected["MODEL"],
                  "effort": effort or effort_for(prof, role)["EFFORT"]}
        fsutil.write_json(path, record)
        try:
            result = _run_role(prof, record, instance, input_text)
        except (BackendError, FileNotFoundError):
            path.unlink()
            raise
        if result.get("SESSION"):
            fsutil.write_json(path, {**record, "result": result})
        return {"INSTANCE": instance, **result, "WARN": selected.get("WARN")}


def resume_role(prof: dict, *, instance: str, message: str) -> dict:
    path = instance_path(prof, NAME, instance)
    with fsutil.file_lock(path):
        if not path.is_file():
            return {"RESUMED": "no"}
        record = fsutil.read_json(path)
        session = record.get("result", {}).get("SESSION")
        if not session:
            raise BackendError(3, "instance-conflict", "역할 시작 결과를 확인하지 못했다")
        result = _run_role(prof, record, instance, message, resume=session)
        if not result.get("ERROR"):
            result["RESUMED"] = "yes"
        return result


# ---------------------------------------------------------------- spawn_role · resume_role(tool)


def spawn_role_args(role: str, instance: str, input_text: str, *, model: str | None = None,
                    agents_dir: Path | None = None) -> dict:
    """같은 런타임의 러너는 Agent 도구를 이 인자로 부른다.

    model 은 Agent 도구가 받는 별칭일 때만 넣는다. 전체 모델 ID 는 역할 정의의 model 이 쓰인다.
    """
    if agents_dir is not None and not (Path(agents_dir) / f"{AGENT_PREFIX}{role}.md").is_file():
        raise RoleNotInstalled(f"역할 정의가 없다: {AGENT_PREFIX}{role}(aw agents gen 으로 만든다)")
    args = {"subagent_type": f"{AGENT_PREFIX}{role}", "name": instance, "description": instance,
            "prompt": input_text}
    if model and model in AGENT_TOOL_MODELS:
        args["model"] = model
    return args


def resume_role_args(instance: str, message: str) -> dict:
    """같은 세션이 띄운 인스턴스는 SendMessage 도구로 잇는다. 다른 세션의 인스턴스는 RESUMED=no."""
    return {"to": instance, "message": message}


# ---------------------------------------------------------------- launch_session


def launch_name(name: str, op_key: str | None) -> str:
    return f"{name}-{op_key[:6]}" if op_key else name


def build_launch_cmd(prompt_text: str, *, name: str, op_key: str | None = None, model: str | None = None,
                     effort: str | None = None) -> list[str]:
    cmd = [CLI, "--bg", "-n", launch_name(name, op_key)]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    cmd.append(prompt_text)
    return cmd


def manual_command(workspace: str, prompt_file: str, name: str, *, model: str | None = None,
                   effort: str | None = None) -> str:
    cmd = [CLI, "-n", name]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    return (f"cd {shlex.quote(str(workspace))} && {shlex.join(cmd)} "
            f"\"$(cat {shlex.quote(str(prompt_file))})\"")


SHORT_ID_RE = re.compile(r"^[0-9a-f]{8}$")


def parse_launch_id(stdout: str) -> str:
    """--bg 출력의 마지막 낱말. 짧은 ID 꼴(16진 8자)일 때만 쓴다. 출력 꼴은 문서에 없어 예비로만 쓴다."""
    lines = [line.strip() for line in (stdout or "").splitlines() if line.strip()]
    word = lines[-1].split()[-1] if lines else ""
    return word if SHORT_ID_RE.match(word) else ""


def find_session_id(name: str, *, runner=subprocess.run, tries: int = 5, wait: float = 1.0,
                    sleep=None) -> str:
    """`claude agents --json` 에서 이름이 같은 세션 중 가장 늦게 시작한 세션의 짧은 ID 를 찾는다(실측).

    --bg 직후에는 목록에 아직 없을 수 있어 tries 번까지 wait 초 간격으로 다시 본다. 못 찾으면 빈 값.
    """
    sleep = time.sleep if sleep is None else sleep
    for n in range(max(tries, 1)):
        if n:
            sleep(wait)
        try:
            proc = runner([CLI, "agents", "--json"], capture_output=True, text=True)
            rows = json.loads(proc.stdout or "[]") if proc.returncode == 0 else []
        except (OSError, ValueError):
            rows = []
        hits = [r for r in rows if isinstance(r, dict) and r.get("name") == name and r.get("id")]
        if hits:
            return str(max(hits, key=lambda r: r.get("startedAt") or 0)["id"])
    return ""


def recover_launch(receipt: str, *, runner=subprocess.run) -> dict | None:
    """응답을 잃은 띄우기(영수증에 launching 만 있음)의 세션을 이름으로 찾아 영수증을 마저 쓴다.

    찾으면 LAUNCHED=already 출력, 못 찾거나 고칠 영수증이 아니면 None.
    """
    receipt_path = Path(receipt)
    old = _read_json(receipt_path)
    if not old.get("launching") or old.get("new_session") or not old.get("new_session_name"):
        return None
    found = find_session_id(old["new_session_name"], runner=runner, tries=1)
    if not found:
        return None
    record = {k: v for k, v in old.items() if k != "launching"}
    record.update(new_session=found, prompt_outcome="delivered")
    fsutil.write_json(receipt_path, record)
    return {"LAUNCHED": "already", "NEW_SESSION": found, "NEW_SESSION_NAME": record["new_session_name"],
            "SURFACE": record.get("surface", ""), "PROMPT_OUTCOME": "delivered", "RECEIPT": str(receipt_path),
            "WARN": [f"응답을 잃은 띄우기를 {CLI} agents 목록에서 찾아 영수증을 고쳤다"]}


def launch_session(workspace: str, prompt_file: str, receipt: str, *, surface: str = "interactive",
                   name: str = "session", op_key: str | None = None, model: str | None = None,
                   effort: str | None = None, run: str = "", task: str = "", generation: int | None = None,
                   dry_run: bool = False, env: dict | None = None, runner=subprocess.run, sleep=None) -> dict:
    """새 세션을 띄운다. 대화 화면은 열 수 없어 background 로 띄우고 사람이 붙는다."""
    env = os.environ if env is None else env
    if surface not in ("interactive", "background", "manual"):
        raise ValueError(f"모르는 surface {surface}")
    receipt_path = Path(receipt)
    old = _read_json(receipt_path)
    if op_key and old.get("op_key") == op_key:
        if old.get("new_session"):
            return {"LAUNCHED": "already", "NEW_SESSION": old["new_session"],
                    "NEW_SESSION_NAME": old.get("new_session_name", ""), "SURFACE": old.get("surface", ""),
                    "PROMPT_OUTCOME": old.get("prompt_outcome", "unknown"), "RECEIPT": str(receipt_path)}
        if old.get("launching"):
            # 응답을 잃었다. 다시 띄우지 않는다. 목록에서 이름으로 찾으면 영수증을 마저 쓴다.
            recovered = None if dry_run else recover_launch(str(receipt_path), runner=runner)
            if recovered:
                return recovered
            return {"LAUNCHED": "no", "SURFACE": old.get("surface", ""), "PROMPT_OUTCOME": "unknown",
                    "RECEIPT": str(receipt_path), "ERROR": "unconfirmed-launch",
                    "WARN": f"{CLI} agents 목록에서 이름 {old.get('new_session_name', '')} 을 찾는다"}
    session_name = launch_name(name, op_key)
    record = {"run": run, "task": task, "from_session": env.get("CLAUDE_CODE_SESSION_ID", ""),
              "new_session": "", "new_session_name": session_name, "surface": surface,
              "workspace": str(workspace), "prompt": str(prompt_file), "prompt_outcome": "unknown",
              "op_key": op_key or "", "generation_at_launch": generation if generation is not None else "",
              "model": model or "", "effort": effort or "", "launched_at": fsutil.now_iso()}
    if surface == "manual":
        fsutil.write_json(receipt_path, record)
        return {"LAUNCHED": "no", "SURFACE": "manual", "NEW_SESSION_NAME": session_name,
                "PROMPT_OUTCOME": "unknown", "RECEIPT": str(receipt_path),
                "MANUAL": manual_command(workspace, prompt_file, session_name, model=model, effort=effort)}
    prompt_text = Path(prompt_file).read_text(encoding="utf-8")
    cmd = build_launch_cmd(prompt_text, name=name, op_key=op_key, model=model, effort=effort)
    warns = ["interactive-unsupported"] if surface == "interactive" else []
    record["surface"] = "background"
    if dry_run:
        return {"LAUNCHED": "dry-run", "SURFACE": "background", "NEW_SESSION_NAME": session_name,
                "PROMPT_OUTCOME": "unknown", "RECEIPT": str(receipt_path),
                "CMD": " ".join(shlex.quote(p) for p in cmd[:-1]) + " <프롬프트>", "WARN": warns}
    fsutil.write_json(receipt_path, {**record, "launching": True})
    proc = runner(cmd, cwd=workspace, capture_output=True, text=True, env=child_env())
    new_id = ""
    if proc.returncode == 0:
        # --bg 출력의 마지막 낱말이 ID 가 아닐 때가 있다(실측: "session"). 목록에서 이름으로 찾는다.
        new_id = find_session_id(session_name, runner=runner, sleep=sleep) or parse_launch_id(proc.stdout)
    record.update(new_session=new_id, prompt_outcome="delivered" if new_id else "unknown")
    fsutil.write_json(receipt_path, record if new_id else {**record, "launching": True})
    out = {"LAUNCHED": "yes" if new_id else "no", "NEW_SESSION": new_id, "NEW_SESSION_NAME": session_name,
           "SURFACE": "background", "PROMPT_OUTCOME": record["prompt_outcome"], "RECEIPT": str(receipt_path)}
    if new_id:
        warns.append(f"attach: {CLI} attach {new_id}")
    elif proc.returncode == 0:
        out["ERROR"] = "unconfirmed-launch"
        warns.append(f"{CLI} agents --json 에서 이름 {session_name} 을 찾지 못했다. 같은 op_key 로 다시 부르면 다시 찾는다")
    else:
        out["ERROR"] = "runtime"
    out["WARN"] = warns
    return out
