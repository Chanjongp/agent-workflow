"""aw context-usage — 컨텍스트 사용률과 인계 판정(runtime/v1 context_usage).

측정하지 못하면 CONTEXT_PCT=unknown · HANDOFF=unknown · REASON 을 내고 종료 0 이다(일을 멈추지 않는다).
"""

from __future__ import annotations

from .. import adapters
from .. import profile as profile_mod
from . import _runtime
from ._util import emit, fail


def register(sub) -> None:
    p = sub.add_parser("context-usage", help="컨텍스트 사용률 → 인계 판정")
    _runtime.add_runtime_arg(p)
    p.add_argument("--transcript", help="대화 기록 파일(주면 --target 대신 이 파일을 잰다)")
    p.add_argument("--target", default="self", help="self · instance:<이름> · session:<ID>")
    p.add_argument("--window", type=int, help="창 크기(토큰). 주면 WINDOW_SOURCE=known")
    p.add_argument("--threshold-pct", type=int, help="인계 기준 %%(기본 limits.handoff_context_pct)")
    p.add_argument("--subagent-tokens", type=int, help="역할 인스턴스 인계 기준 토큰(기본 limits.subagent_handoff_tokens)")
    p.add_argument("--unknown-window-tokens", type=int, help="창 크기를 가정할 때 인계 기준 토큰")
    p.set_defaults(func=run)


def run(args) -> int:
    try:
        prof = _runtime.load_profile_optional(args)
    except profile_mod.ProfileError as exc:
        emit(context_pct="unknown", handoff="unknown", reason=f"profile-invalid: {exc}")
        return 0
    try:
        instance = args.target.removeprefix("instance:") if args.target.startswith("instance:") else None
        rt = _runtime.runtime_module(args, prof, layer="role" if instance else None, instance=instance)
        # 계층별로 다른 세션을 열 수 있다. 현재 세션은 설정 변경 뒤에도 같은 런타임에서 잰다.
        if prof and not args.runtime and not args.transcript and args.target == "self":
            for name in prof["runtime"]["targets"]:
                candidate = adapters.load_runtime(name)
                if candidate.session_id():
                    rt = candidate
                    break
        if not hasattr(rt, "context_usage"):
            emit(context_pct="unknown", handoff="unknown", reason=f"unsupported:{rt.NAME}")
            return 0
        result = rt.context_usage(
            prof, transcript=args.transcript, target=args.target, window=args.window,
            threshold_pct=args.threshold_pct, subagent_tokens=args.subagent_tokens,
            unknown_window_tokens=args.unknown_window_tokens,
        )
    except (adapters.AdapterError, ValueError) as exc:
        return fail(str(exc))
    emit(**result)
    return 0
