"""프로젝트 설정(profile/v1)을 읽고 기본값을 채운다.

찾는 순서: 인자로 받은 경로 → 환경변수 AW_PROFILE → 현재 폴더부터 위로 → 메인 체크아웃.

개인 덮어쓰기(profile.local.toml)는 팀 profile 위에 합친다. 낮은 쪽부터:
메인 체크아웃의 .agent-workflow/profile.local.toml → 찾은 profile 옆의 profile.local.toml → 환경변수 AW_PROFILE_LOCAL.
개인 파일에는 LOCAL_SECTIONS 의 키만 쓴다.
"""

from __future__ import annotations

import copy
import json
import os
import re
import string
import subprocess
import tomllib
from pathlib import Path

from . import REPO_ROOT
from .schema import validate

TOOL = "agent-workflow"
PROFILE_RELPATH = Path(".agent-workflow") / "profile.toml"
LOCAL_NAME = "profile.local.toml"
LOCAL_ENV = "AW_PROFILE_LOCAL"
# 개인이 바꿔도 다른 사람의 결과 · 팀 정책에 닿지 않는 키만 연다.
LOCAL_SECTIONS = ("models", "efforts", "paths", "limits", "orchestrator", "runtime", "time", "gates", "eval")
SESSION_LAYERS = ("design", "plan", "runner", "supervisor", "record")

DEFAULTS: dict = {
    "version": 1,
    "project": {"name": ""},
    "paths": {
        "authoring_rules": [],
        "knowledge_dir": "~/notes/{project}",
        "work_dir": "~/work/{project}/{slug}",
        "state_dir": "~/.local/state/{tool}/{project}",
        "specs_dir": "{knowledge_dir}/specs",
        "adr_dir": "{knowledge_dir}/adr",
        "cir_dir": "{knowledge_dir}/cir",
        "worktree_root": "~/work/{project}/_worktrees",
    },
    "tracker": {"kind": "local", "hierarchy": ["feature", "task"],
                "public_forbidden": [], "public_allow": [], "github": {"assignees": [], "spec_labels": True}},
    "orchestrator": {"kind": "inline"},
    "runtime": {"targets": ["claude-code"], "layers": {}},
    "stages": {"list": ["analyze", "implement", "ship", "verify"]},
    "delivery": {"kind": "pr", "ci_wait": "snapshot"},
    # 전달물을 만든 뒤 Claude 가 전달물을 리뷰하고 코멘트를 단다. 모델 · effort 는 models · efforts 의 change-review.
    "change_review": {"enabled": True, "runtime": "claude-code"},
    "verify": {"kind": "cli", "mask_before_capture": True},
    "checks": [],
    "commands": {},
    "hooks": {"post_change": []},
    "implement": {"blocker_patterns": ["TODO", "FIXME", "XXX", ".skip(", ".only("]},
    "routes": {"risk_areas": ["schema", "auth", "pii", "external-call", "api-contract"]},
    "merge": {"method": "rebase", "derived_paths": [], "regenerate": ""},
    "auto_merge": {"enabled": False, "safe_paths": []},
    "security": {"checklist": "", "escalation": ""},
    "models": {"deep": {}, "standard": {}, "change-review": {"claude-code": "claude-opus-5-5"}},
    "efforts": {"change-review": {"claude-code": "medium"}},
    "limits": {
        "judgment_slots": 5,
        "handoff_context_pct": 40,
        "subagent_handoff_tokens": 200000,
        "rollback_max": 2,
        "review_auto_triage": True,
        "review_followup_round": 3,
        "one_orchestrator_per_repo": True,
        "report_max_lines": 40,
        "handoff_max_per_stage_round": 3,
        "handoff_chain_guard_minutes": 20,
        "handoff_check_every": 5,
        "handoff_remind_every": 10,
        "gate_stale_days": 2,
        "stall_grace_min": 20,
        "ask_grace_min": 10,
        "watch_interval_s": 300,
        "watch_max_min": 115,
        "split_files": 12,
    },
    "gates": {"due_soon_days": 1},
    # 게이트 eval 을 정기 실행할 호스트 바인딩(ADR 0034). 봇 이름처럼 개인 값이라 보통 profile.local.toml 에 둔다.
    "eval": {"bindings": []},
    "time": {"zone": "local"},
    "vcs": {"base_branch": "main", "remote": "origin", "branch_pattern": "{kind}/{key}-{slug}"},
    "guard": {"policy": "", "deny_commands": []},
    "style": {"pack": "ko-ste-lite", "product_copy": False, "product_ux_doc": ""},
}

BRANCH_FIELDS = {"kind", "key", "slug"}


class ProfileError(ValueError):
    pass


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def schema() -> dict:
    path = REPO_ROOT / "contracts" / "profile" / "v1" / "schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def check(raw: dict) -> list[str]:
    """사용자가 쓴 profile(기본값을 채우기 전)을 계약에 비춰 검사한다."""
    errors = validate(raw, schema())
    if raw.get("version") != 1:
        errors.append("$.version: profile/v1 은 version = 1 이어야 한다")
    if not errors:
        for key in ("public_forbidden", "public_allow"):
            for i, pattern in enumerate(raw.get("tracker", {}).get(key, [])):
                try:
                    re.compile(pattern)
                except (re.error, OverflowError, RecursionError):
                    errors.append(f"$.tracker.{key}[{i}]: 정규식이 올바르지 않다")
    runtime = raw.get("runtime", {})
    targets: list = []
    if isinstance(runtime, dict):
        targets = runtime.get("targets", DEFAULTS["runtime"]["targets"])
        layers = runtime.get("layers", {})
        if isinstance(targets, list) and isinstance(layers, dict):
            for key, name in layers.items():
                if name not in targets:
                    errors.append(f"$.runtime.layers.{key}: 런타임 {name} 이 runtime.targets 에 없다")
    errors += _binding_errors(raw.get("eval"), targets if isinstance(targets, list) else [])
    vcs = raw.get("vcs")
    if isinstance(vcs, dict) and isinstance(vcs.get("branch_pattern"), str):
        errors += _branch_pattern_errors(vcs["branch_pattern"])
    return errors


def _binding_errors(section, targets: list) -> list[str]:
    """eval.bindings: ID 가 겹치지 않고, 호스트 어댑터가 설치되어 있어야 한다(ADR 0034). schedule 기본값은 weekly 다."""
    if not isinstance(section, dict) or not isinstance(section.get("bindings"), list):
        return []
    from . import adapters  # 순환 import 를 피하려고 여기서 부른다

    installed = adapters.names("host")
    errors, seen = [], set()
    for i, b in enumerate(section["bindings"]):
        if not isinstance(b, dict):
            continue
        bid = b.get("id")
        if isinstance(bid, str):
            if bid in seen:
                errors.append(f"$.eval.bindings[{i}].id: {bid} 가 두 번 나온다")
            seen.add(bid)
        name = str(b.get("host", "")).partition(":")[0]
        if name and name not in installed:
            errors.append(f"$.eval.bindings[{i}].host: 호스트 어댑터 {name} 가 없다(설치된 것: {', '.join(installed) or '없음'})")
        if b.get("runtime") and b["runtime"] not in targets:
            errors.append(f"$.eval.bindings[{i}].runtime: 런타임 {b['runtime']} 이 runtime.targets 에 없다")
        if b.get("schedule", "weekly") == "weekly" and "day" not in b:
            errors.append(f"$.eval.bindings[{i}].day: weekly 는 요일(0=일요일 ~ 6)이 필요하다")
    return errors


def _branch_pattern_errors(pattern: str) -> list[str]:
    try:
        fields = {f for _, f, _, _ in string.Formatter().parse(pattern) if f is not None}
    except ValueError as exc:
        return [f"$.vcs.branch_pattern: 자리표시자를 읽지 못했다({exc})"]
    errors = []
    if fields - BRANCH_FIELDS:
        errors.append(f"$.vcs.branch_pattern: 모르는 자리표시자 {sorted(fields - BRANCH_FIELDS)}(쓸 수 있는 것 {sorted(BRANCH_FIELDS)})")
    if "key" not in fields:
        errors.append("$.vcs.branch_pattern: 작업 항목마다 브랜치가 달라야 하므로 {key} 를 넣는다")
    return errors


def find(explicit: str | os.PathLike | None = None, start: Path | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    if os.environ.get("AW_PROFILE"):
        return Path(os.environ["AW_PROFILE"]).expanduser()
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        candidate = folder / PROFILE_RELPATH
        if candidate.exists():
            return candidate
    main = _main_checkout(here)
    if main and (main / PROFILE_RELPATH).is_file():
        return main / PROFILE_RELPATH
    raise ProfileError(f"{PROFILE_RELPATH} 를 찾지 못했다(AW_PROFILE 로 지정할 수 있다)")


def _main_checkout(start: Path) -> Path | None:
    """start 가 속한 저장소의 메인 체크아웃. 워크트리 · 서브모듈이어도 메인을 돌려준다. 없으면 None."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args: str) -> str | None:
        try:
            out = subprocess.run(["git", "-C", str(start), *args], capture_output=True, text=True,
                                 timeout=10, env=env)
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout if out.returncode == 0 else None

    listing = git("worktree", "list", "--porcelain")
    first = listing.split("\n\n", 1)[0].splitlines() if listing else []
    if not first or not first[0].startswith("worktree ") or "bare" in first[1:]:
        return None
    main = Path(first[0][len("worktree "):])
    if (main / ".git").exists():
        return main
    # 서브모듈은 첫 줄에 체크아웃 대신 .git/modules/<이름> 이 나온다. 지금 체크아웃의 최상위로 대신한다
    top = git("rev-parse", "--show-toplevel")
    return Path(top.strip()) if top and top.strip() else None


def find_local(profile_path: Path, *, main: Path | None = None) -> list[Path]:
    """합칠 개인 덮어쓰기 파일. 낮은 우선순위부터. AW_PROFILE_LOCAL 이 가리키는 파일이 없으면 오류."""
    explicit = None
    if os.environ.get(LOCAL_ENV):
        explicit = Path(os.environ[LOCAL_ENV]).expanduser()
        if not explicit.is_file():
            raise ProfileError(f"{LOCAL_ENV} 가 가리키는 개인 profile 파일이 없다: {explicit}")
    candidates = [profile_path.parent / LOCAL_NAME]
    if main is None and profile_path.parent.is_dir():
        main = _main_checkout(profile_path.parent.parent)
    if main:
        candidates.insert(0, main / PROFILE_RELPATH.parent / LOCAL_NAME)
    found: list[Path] = []
    for candidate in candidates:
        if not candidate.is_file() or any(candidate.samefile(f) for f in found):
            continue
        if explicit is not None and candidate.samefile(explicit):
            continue
        found.append(candidate)
    if explicit is not None:
        found.append(explicit)
    return found


def check_local(raw: dict) -> list[str]:
    """개인 덮어쓰기 파일에 팀 정책 키가 있는지 검사한다. 값 꼴은 합친 뒤 check() 가 본다."""
    return [f"$.{key}: 개인 profile 에는 쓸 수 없다(쓸 수 있는 것: {', '.join(LOCAL_SECTIONS)})"
            for key in raw if key not in LOCAL_SECTIONS]


def local_root(path: Path) -> Path:
    """개인 파일의 상대 경로 기준. 체크아웃의 .agent-workflow 안이면 그 체크아웃, 아니면 그 파일의 폴더."""
    path = Path(path).absolute()
    return path.parent.parent if path.parent.name == PROFILE_RELPATH.parent.name else path.parent


def _anchor(name, root: Path):
    """상대 경로를 root 기준 절대 경로로 바꾼다. 홈 · 절대 경로 · {knowledge_dir} 로 시작하는 값은 그대로 둔다.

    root 의 중괄호는 expand_paths 의 자리표시자로 읽히지 않게 겹쳐 쓴다.
    """
    if not isinstance(name, str) or name.startswith(("~", "{knowledge_dir}")) or Path(name).is_absolute():
        return name
    return str(Path(str(root).replace("{", "{{").replace("}", "}}")) / name)


def apply_local(raw: dict, local_raw: dict, root: Path | None = None) -> dict:
    """팀 profile 위에 개인 덮어쓰기를 합친다. LOCAL_SECTIONS 밖의 키는 버린다.

    root 를 주면 개인 작성 규칙의 상대 경로를 root 기준으로 바꾼다. 워크트리에서도 개인 파일 옆의 규칙을 읽는다.
    """
    local_raw = {k: v for k, v in local_raw.items() if k in LOCAL_SECTIONS}
    team, local = raw.get("paths"), local_raw.get("paths")
    if root is not None and isinstance(local, dict) and isinstance(local.get("authoring_rules"), list):
        local = local_raw["paths"] = {**local, "authoring_rules": [_anchor(n, root) for n in local["authoring_rules"]]}
    merged = _merge(raw, local_raw)
    if isinstance(team, dict) and isinstance(local, dict) and "authoring_rules" in local:
        first, more = team.get("authoring_rules", []), local["authoring_rules"]
        if isinstance(first, list) and isinstance(more, list):
            merged["paths"]["authoring_rules"] = first + more
    return merged


def read_local(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ProfileError(f"개인 profile 을 읽지 못했다({path}): {exc}") from exc


def load(explicit: str | os.PathLike | None = None, *, slug: str = "_", strict: bool = True) -> dict:
    path = find(explicit)
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    project_root = path.parent.parent
    main = _main_checkout(project_root)
    local_paths = find_local(path, main=main or project_root)
    errors: list[str] = []
    for local in local_paths:
        local_raw = read_local(local)
        errors += [f"{local}: {e}" for e in check_local(local_raw)]
        raw = apply_local(raw, local_raw, local_root(local))
    if strict:
        errors += check(raw)
    if strict and errors:
        raise ProfileError("profile 검사 실패:\n" + "\n".join(errors))
    prof = _merge(DEFAULTS, raw)
    prof["_path"] = str(path)
    prof["_local_paths"] = [str(p) for p in local_paths]
    prof["_project_root"] = str(project_root)
    if main and main.resolve() != project_root.resolve():
        prof["_main_checkout"] = str(main)
    if not prof["project"]["name"]:
        prof["project"]["name"] = path.parent.parent.name
    prof["paths"] = expand_paths(prof, slug=slug)
    return prof


def expand_paths(prof: dict, *, slug: str = "_") -> dict:
    """{project} · {slug} · {tool} · {knowledge_dir} 자리표시자와 ~ 를 펼친다."""
    values = {"project": prof["project"]["name"], "slug": slug, "tool": TOOL}
    paths = dict(prof["paths"])
    for key in ("knowledge_dir", "work_dir", "state_dir", "worktree_root"):
        paths[key] = str(Path(paths[key].format(**values)).expanduser())
    values["knowledge_dir"] = paths["knowledge_dir"]
    for key in ("specs_dir", "adr_dir", "cir_dir"):
        paths[key] = str(Path(paths[key].format(**values)).expanduser())
    root = Path(prof.get("_project_root", "."))
    try:
        paths["authoring_rules"] = list(dict.fromkeys(
            str((root / Path(name.format(**values)).expanduser()).absolute())
            for name in paths.get("authoring_rules", [])))
    except (KeyError, RuntimeError, ValueError, IndexError, AttributeError) as exc:
        raise ProfileError("작성 규칙 경로의 홈과 자리표시자를 확인한다") from exc
    return paths


def runtime_for(prof: dict, layer: str | None = None) -> str:
    """계층별 런타임을 정하지 않았으면 설치 목록의 첫 값을 쓴다."""
    runtime = prof.get("runtime") or DEFAULTS["runtime"]
    targets = runtime.get("targets") or DEFAULTS["runtime"]["targets"]
    return runtime.get("layers", {}).get(layer) or targets[0]


def model_for(prof: dict, tier: str, runtime: str) -> str | None:
    """역할 등급 또는 세션 계층 → 런타임별 모델 이름. 정하지 않았으면 None."""
    return prof.get("models", {}).get(tier, {}).get(runtime)


def effort_for(prof: dict, role: str, runtime: str) -> str | None:
    """역할 이름 또는 세션 계층 → 런타임별 노력 수준. 정하지 않았으면 None."""
    return prof.get("efforts", {}).get(role, {}).get(runtime)
