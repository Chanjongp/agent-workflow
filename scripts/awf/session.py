"""runtime/v1 세션 연산(launch_session · session_state · close_session)과 넘겨받음 확인(TAKEOVER).

세션 연산을 누가 내는지는 profile 로 고른다.
- `orchestrator.kind` 가 세션 연산을 내는 오케스트레이터(어댑터 폴더에 session.py 가 있다)면 그 모듈.
- 아니면 `runtime.targets` 의 첫 런타임 어댑터.

넘겨받음 확인은 백엔드(run.current · run.generation)와 세션 상태만 읽는다. 계약: contracts/runtime/v1 넘겨받음 확인.
"""

from __future__ import annotations

import datetime
import importlib.util
import sys
import time
from pathlib import Path
from types import ModuleType

from . import adapters
from . import fsutil

TAKEOVER_WAIT_S = 240
FAIL_AFTER_S = 30
POLL_S = 5


def orchestrator_session_module(kind: str) -> ModuleType | None:
    """오케스트레이터 어댑터의 session.py. 없으면 None."""
    path = adapters.ADAPTERS_DIR / "orchestrator" / kind / "session.py"
    if not path.is_file():
        return None
    name = f"awf_adapter_orchestrator_{kind.replace('-', '_')}_session"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def provider(prof: dict, runtime: str | None = None) -> tuple[str, ModuleType]:
    """(이름, 모듈). 오케스트레이터가 세션 연산을 내면 그것, 아니면 런타임 어댑터."""
    kind = (prof.get("orchestrator") or {}).get("kind", "inline")
    mod = orchestrator_session_module(kind) if kind != "inline" else None
    if mod is not None:
        return kind, mod
    name = runtime or (prof.get("runtime") or {}).get("targets", ["claude-code"])[0]
    return name, adapters.load_runtime(name)


def own_session(prof: dict, explicit: str | None = None) -> str:
    """이 세션 ID(backend_base.find_session 과 같은 순서)."""
    from .backend_base import find_session
    return find_session(explicit, prof) or ""


def state_of(prof: dict, session: str | None) -> dict:
    _, mod = provider(prof)
    fn = getattr(mod, "session_state", None)
    if not callable(fn):
        return {"SESSION": session or "", "STATE": "unknown", "REASON": "session_state 연산이 없다"}
    return fn(session)


def _gen(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _age_s(receipt: dict) -> float | None:
    try:
        at = datetime.datetime.fromisoformat(str(receipt.get("launched_at")))
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.astimezone()
    return (datetime.datetime.now(datetime.timezone.utc) - at).total_seconds()


def takeover_once(backend, run: str, receipt: dict, state_fn, me: str = "") -> dict:
    """한 번 본다. TAKEOVER 가 done · not-launched 면 끝, 아니면 새 세션 상태를 함께 돌려준다.

    me 는 확인하는 세션이다. 영수증은 Run 마다 하나라 넘겨받은 새 세션도 옛 세션의 영수증을 본다.
    영수증의 from_session 이 me 가 아니면 이 세션이 띄운 것이 아니므로 not-launched 다.
    """
    if not receipt:
        return {"TAKEOVER": "not-launched"}
    if me and receipt.get("from_session") and receipt["from_session"] != me:
        return {"TAKEOVER": "not-launched", "REASON": "영수증을 남긴 세션이 이 세션이 아니다"}
    current = backend.run_current().get("RUN")
    now_gen = _gen(backend.run_generation(run).get("GENERATION"))
    before = _gen(receipt.get("generation_at_launch"))
    out = {"CURRENT_RUN": current or "none", "GENERATION": now_gen if now_gen is not None else "",
           "GENERATION_AT_LAUNCH": before if before is not None else ""}
    if current != run and now_gen is not None and before is not None and now_gen > before:
        return {**out, "TAKEOVER": "done"}
    new = receipt.get("new_session") or ""
    st = state_fn(new).get("STATE", "unknown") if new else "unknown"
    out["NEW_SESSION_STATE"] = st
    if current != run and (now_gen is None or before is None):
        out["REASON"] = "세대 번호를 비교할 수 없어 넘겨받음을 확정하지 못했다"
    return out


def takeover(backend, run: str, receipt_path: str | Path, state_fn, *, wait_s: int = 0, me: str = "",
             sleep=time.sleep, clock=time.monotonic) -> dict:
    """runtime/v1 넘겨받음 확인. wait_s 동안 POLL_S 간격으로 본다.

    done: run.current 가 그 Run 이 아니고 세대가 띄우기 전보다 크다.
    failed: 띄운 뒤 FAIL_AFTER_S 가 지났고 새 세션이 두 번 연달아 idle 인데 Run 이 그대로다.
            또는 대기가 끝났고 새 세션이 idle · unknown · closed 다.
    pending: 대기가 끝났고 새 세션이 working 이다.
    """
    receipt = fsutil.read_json(Path(receipt_path)) if Path(receipt_path).is_file() else {}
    start = clock()
    idle = 0
    while True:
        out = takeover_once(backend, run, receipt, state_fn, me)
        waited = int(clock() - start)
        if "TAKEOVER" in out:
            return {**out, "TAKEOVER_WAIT_S": waited}
        st = out.get("NEW_SESSION_STATE", "unknown")
        idle = idle + 1 if st in ("idle", "closed") else 0
        age = _age_s(receipt)
        launched_for = max(waited, int(age) if age is not None else 0)
        if launched_for >= FAIL_AFTER_S and idle >= 2:
            return {**out, "TAKEOVER": "failed", "TAKEOVER_WAIT_S": waited}
        if waited >= wait_s:
            if st == "working":
                verdict = "pending"
            elif launched_for >= max(wait_s, TAKEOVER_WAIT_S):
                verdict = "failed"
            else:
                verdict = "pending"
            return {**out, "TAKEOVER": verdict, "TAKEOVER_WAIT_S": waited}
        sleep(POLL_S)
