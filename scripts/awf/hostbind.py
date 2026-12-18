"""호스트 바인딩(ADR 0034): profile 의 `eval.bindings` 를 호스트 쪽 설정(봇 자동화 · cron 줄 등)과 맞춘다.

- 원본은 바인딩 선언이다. 호스트 쪽 설정은 선언에서 만든 결과다.
- 어느 호스트 설정이 어느 바인딩에서 나왔는지는 `state_dir/eval/host-state.json` 이 기억한다(주 키는 호스트 쪽 ID).
- 호스트 어댑터(`adapters/host/<이름>/adapter.py`)는 `plan(ctx, bindings, state)` 과 `apply(ctx, action)` 을 구현한다.
  인터페이스는 `adapters/host/README.md` 에 있다. core 는 어댑터를 이름으로만 불러온다.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
from collections import defaultdict
from pathlib import Path

from . import REPO_ROOT, adapters, fsutil
from . import profile as profile_mod
from .evalset import EvalError, eval_dir

HOST_STATE = "host-state.json"
OPS = ("CREATE", "UPDATE", "REPLACE", "REMOVE", "ORPHAN", "KEEP")
APPLY_ORDER = {"CREATE": 0, "UPDATE": 0, "REPLACE": 0, "REMOVE": 1, "ORPHAN": 1, "KEEP": 2}
BINDING_DEFAULTS = {"schedule": "weekly", "time": "18:00", "day": 5, "timezone": "", "run_mode": "inline",
                    "runtime": "", "deliver": "chat", "extra_prompt": "", "enabled": True}

PROMPT = """[{marker}] agent-workflow 게이트 eval 정기 실행이다.

1. 스킬 파일 {skill} 을 읽고 `{mode}` 모드를 실행 모드 `{run_mode}` 로 따른다.
2. `aw` 는 PATH 에서 찾지 말고 `{aw} --profile {profile}` 로 부른다.
3. 정책 · profile · 저장소 · 트래커는 바꾸지 않는다. 보고서만 만든다.
4. 마지막 메시지에 보고서 경로와 `KEY=value` 요약 줄을 쓴다.
"""


def aw_path() -> str:
    return str(REPO_ROOT / "scripts" / "aw")


def split_host(host: str) -> tuple[str, str]:
    name, _, target = str(host).partition(":")
    return name, target


def bindings(prof: dict) -> list[dict]:
    return [{**BINDING_DEFAULTS, **b} for b in (prof.get("eval") or {}).get("bindings") or []]


def runtime_for(prof: dict, binding: dict) -> str:
    """headless 런타임: 바인딩 값 → runtime.layers.record → runtime.targets 첫 값(ADR 0029 순서)."""
    rt = prof.get("runtime") or {}
    return binding.get("runtime") or (rt.get("layers") or {}).get("record") or (rt.get("targets") or ["claude-code"])[0]


def _extra(prof: dict, binding: dict) -> str:
    path = binding.get("extra_prompt")
    if not path:
        return ""
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = Path(prof.get("_project_root") or ".") / p
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise EvalError(f"바인딩 {binding['id']} 의 extra_prompt 를 읽지 못했다: {p} ({exc})") from exc


def stable_paths(prof: dict) -> tuple[str, str, list[str]]:
    """정기 실행이 쓸 profile 경로와 프로젝트 루트. 워크트리에서 불러도 메인 체크아웃을 가리킨다.

    워크트리는 지워질 수 있고, 체크아웃마다 경로가 달라 바인딩이 번갈아 바뀐 것으로 보이기 때문이다.
    """
    warnings = []
    path = Path(str(prof.get("_path") or ""))
    root = Path(str(prof.get("_project_root") or path.parent.parent))
    main = profile_mod._main_checkout(root)
    if main and main.resolve() != root.resolve():
        candidate = main / profile_mod.PROFILE_RELPATH
        if candidate.is_file():
            path, root = candidate, main
        else:
            warnings.append(f"워크트리의 profile 을 쓴다({path}). 메인 체크아웃에 profile 이 없다")
    if os.environ.get(profile_mod.LOCAL_ENV):
        warnings.append(f"{profile_mod.LOCAL_ENV} 는 호스트에서 보이지 않는다. 정기 실행은 이 개인 파일 없이 profile 을 읽는다")
    return str(path), str(root), warnings


def owner_hash(prof: dict) -> str:
    """표지에 넣는 사용자 · 체크아웃 구분값(state_dir 해시). 같은 프로젝트 이름의 다른 사람 설정을 건드리지 않는다."""
    return hashlib.sha256(str(Path(prof["paths"]["state_dir"]).expanduser()).encode()).hexdigest()[:6]


def make_ctx(prof: dict, run=None) -> dict:
    """호스트 어댑터가 받는 문맥. `run` 은 명령 실행기(테스트에서 가짜로 바꾼다)."""
    project = (prof.get("project") or {}).get("name") or "project"
    profile_path, project_root, warnings = stable_paths(prof)
    aw = aw_path()
    owner = owner_hash(prof)
    q = shlex.quote

    def marker(binding_id: str) -> str:
        return f"aw-eval:{project}:{owner}:{binding_id}"

    def prompt(binding: dict) -> str:
        text = PROMPT.format(marker=marker(binding["id"]), skill=q(str(REPO_ROOT / "skills" / "record-eval" / "SKILL.md")),
                             mode=binding["mode"], run_mode=binding["run_mode"], aw=q(aw), profile=q(profile_path))
        if binding["run_mode"] == "headless":
            text += f"5. headless 모드의 런타임은 `{runtime_for(prof, binding)}` 다.\n"
        extra = _extra(prof, binding)
        return text + (f"\n## 이 바인딩의 추가 지시\n\n{extra}\n" if extra else "")

    def precheck(binding: dict) -> str:
        return f"{q(aw)} --profile {q(profile_path)} eval gates --count-new --binding {q(binding['id'])}"

    def command(binding: dict) -> str:
        """사람 화면 없이 도는 호스트(cron 등)가 실행할 한 줄. verifiers 는 headless 세션 하나가 inline 으로 묶는다."""
        base = f"{q(aw)} --profile {q(profile_path)}"
        if binding["mode"] == "gates":
            return f"{base} eval gates --report"
        runtime = runtime_for(prof, binding)
        prompt_file = eval_dir(prof) / "prompts" / f"{binding['id']}.md"
        extra = ""
        for flag, table in (("--model", "models"), ("--effort", "efforts")):
            value = ((prof.get(table) or {}).get("record") or {}).get(runtime)
            if value:
                extra += f" {flag} {q(str(value))}"
        return (f"{base} runtime headless_run --runtime {q(runtime)} --layer L5 --workspace {q(project_root)}"
                f" --prompt {q('@' + str(prompt_file))}{extra}")

    def write_prompt(binding: dict) -> Path:
        """headless 세션에 줄 프롬프트 파일. 그 세션이 또 headless 를 띄우지 않게 실행 모드를 inline 으로 둔다."""
        path = eval_dir(prof) / "prompts" / f"{binding['id']}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, prompt({**binding, "run_mode": "inline"}))
        return path

    def default_run(argv: list[str]) -> tuple[int, str, str]:
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)
        return proc.returncode, proc.stdout, proc.stderr

    return {"project": project, "profile_path": profile_path, "project_root": project_root, "aw": aw,
            "marker": marker, "prompt": prompt, "precheck": precheck, "command": command, "write_prompt": write_prompt,
            "run": run or default_run, "spec_hash": spec_hash, "warnings": warnings}


def spec_hash(binding: dict, *parts: str) -> str:
    data = json.dumps({**binding, "_parts": parts}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()[:16]


def state_path(prof: dict) -> Path:
    return eval_dir(prof) / HOST_STATE


def read_state(prof: dict) -> dict:
    path = state_path(prof)
    return fsutil.read_json(path) if path.exists() else {}


def plan(prof: dict, ctx: dict) -> list[dict]:
    by_adapter: dict[str, list[dict]] = defaultdict(list)
    for b in bindings(prof):
        name, _ = split_host(b["host"])
        by_adapter[name].append(b)
    state = read_state(prof)
    names = set(by_adapter) | {e.get("adapter") for e in state.values() if e.get("adapter")}
    actions: list[dict] = []
    for name in sorted(names):
        try:
            mod = adapters.load("host", name)
        except adapters.AdapterError as exc:
            raise EvalError(str(exc)) from exc
        own = {bid: e for bid, e in state.items() if e.get("adapter") == name}
        try:
            planned = mod.plan(ctx, by_adapter.get(name, []), own)
        except EvalError:
            raise
        except Exception as exc:  # noqa: BLE001 — 어댑터의 실패를 종료 코드 있는 오류로 바꾼다
            raise EvalError(f"호스트 어댑터 {name} 의 plan 이 실패했다: {exc}") from exc
        for action in planned:
            if action.get("op") not in OPS:
                raise EvalError(f"호스트 어댑터 {name} 가 모르는 연산을 냈다: {action.get('op')}")
            actions.append({**action, "adapter": name})
    return sorted(actions, key=lambda a: (APPLY_ORDER[a["op"]], a.get("binding") or "", a["op"]))


def drift(actions: list[dict]) -> int:
    return sum(1 for a in actions if a["op"] != "KEEP")


def apply(prof: dict, ctx: dict, actions: list[dict]) -> list[dict]:
    """KEEP 이 아닌 연산을 적용 순서(만들기 · 바꾸기 → 지우기)대로 돌리고 host-state 를 갱신한다."""
    path = state_path(prof)
    path.parent.mkdir(parents=True, exist_ok=True)
    results = []
    failed_make: set[str] = set()
    with fsutil.file_lock(path):
        state = read_state(prof)
        for action in actions:
            if action["op"] == "KEEP":
                continue
            bid = action.get("binding")
            if action["op"] == "REMOVE" and bid in failed_make:
                # 다른 호스트로 옮기다 새 설정 만들기가 실패했다. 옛 설정을 지우면 정기 실행이 사라진다
                results.append({"op": "REMOVE", "binding": bid, "adapter": action["adapter"], "ok": False,
                                "manual": [], "error": "같은 바인딩의 만들기가 실패해 옛 설정을 지우지 않았다"})
                continue
            mod = adapters.load("host", action["adapter"])
            try:
                res = mod.apply(ctx, action)
            except Exception as exc:  # noqa: BLE001 — 한 연산의 실패가 나머지를 막지 않게 기록만 한다
                res = {"ok": False, "error": str(exc)}
            if not res.get("ok") and bid and action["op"] in ("CREATE", "REPLACE", "UPDATE"):
                failed_make.add(bid)
            if res.get("ok") and bid:
                entry = res.get("entry")
                if entry is not None:
                    state[bid] = {**entry, "adapter": action["adapter"]}
                elif state.get(bid, {}).get("adapter") == action["adapter"]:
                    state.pop(bid, None)
                fsutil.write_json(path, state)
            results.append({"op": action["op"], "binding": bid, "adapter": action["adapter"],
                            "ok": bool(res.get("ok")), "manual": res.get("manual") or [],
                            "error": res.get("error") or ""})
    return results
