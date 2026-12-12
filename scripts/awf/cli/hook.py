"""aw hook — 런타임이 부르는 진입점.

- `aw hook guard`: 도구 호출 전 훅 입력(stdin JSON)을 가드(guard-policy/v1)로 판정한다.
  허용이면 아무것도 내지 않고, 거부면 런타임의 거부 꼴을 낸다. 어댑터를 불러오지 못하면 종료 2(호출을 막는다).
- `aw hook context`: 도구 호출 뒤 · 프롬프트 제출 훅 입력(stdin JSON)으로 컨텍스트를 재고, 인계 기준
  (`limits.handoff_context_pct`)을 넘으면 인계 지시를 런타임의 추가 문맥 꼴로 낸다. 무엇이 실패해도 종료 0 이다
  (작업을 막지 않는다). 대상은 역할 서브에이전트와 감독 · 러너 세션뿐이다.
- `aw hook statusline`: 상태 줄 입력(stdin JSON)으로 창 크기 · 사용 한도 캐시를 고치고 한 줄을 낸다.
"""

from __future__ import annotations

import sys

from .. import adapters
from .. import profile as profile_mod
from . import _runtime
from ._util import fail


def register(sub) -> None:
    p = sub.add_parser("hook", help="런타임 훅 진입점")
    ops = p.add_subparsers(dest="op", required=True)
    g = ops.add_parser("guard", help="도구 호출 전 가드 판정(stdin: 훅 입력 JSON)")
    _runtime.add_runtime_arg(g)
    g.add_argument("--role", help="guard-policy 역할 이름(없으면 훅 입력에서 찾는다)")
    g.set_defaults(func=run_guard)
    c = ops.add_parser("context", help="인계 훅: 컨텍스트를 재고 기준을 넘으면 인계 지시를 낸다(stdin: 훅 입력 JSON)")
    _runtime.add_runtime_arg(c)
    c.add_argument("--role", help="역할 이름(역할 정의의 훅이 넘긴다. 없으면 훅 입력의 에이전트 이름에서 찾는다)")
    c.add_argument("--scope", choices=["supervise", "runner"],
                   help="이 세션을 감독 · 러너로 정한다(없으면 세션이 supervise · run-item 스킬을 부른 뒤부터)")
    c.set_defaults(func=run_context)
    s = ops.add_parser("statusline", help="상태 줄 도우미(stdin: 상태 줄 입력 JSON)")
    _runtime.add_runtime_arg(s)
    s.set_defaults(func=run_statusline)


def run_guard(args) -> int:
    raw = sys.stdin.read()
    prof, profile_error = None, None
    try:
        prof = _runtime.load_profile_optional(args)
    except (profile_mod.ProfileError, OSError, ValueError) as exc:
        profile_error = str(exc)
    try:
        rt = _runtime.runtime_module(args, prof)
    except adapters.AdapterError as exc:
        return fail(f"[aw-guard] {exc}")
    if not hasattr(rt, "hook_guard"):
        return fail(f"[aw-guard] {rt.NAME} 어댑터는 훅 가드를 구현하지 않았다")
    out, code = rt.hook_guard(raw, role=args.role, prof=prof, profile_error=profile_error)
    if out:
        print(out)
    return code


def run_context(args) -> int:
    """열린 쪽으로 실패한다: profile · 어댑터 · 측정 어느 것이 실패해도 아무것도 내지 않고 종료 0."""
    try:
        raw = sys.stdin.read()
    except (OSError, ValueError):
        return 0
    try:
        prof = _runtime.load_profile_optional(args)
    except Exception:  # noqa: BLE001 — 깨진 profile(문법 오류 포함)도 막지 않고 기본값으로 잰다
        prof = None
    try:
        rt = _runtime.runtime_module(args, prof)
        if not hasattr(rt, "hook_context"):
            return 0
        out, _code = rt.hook_context(raw, role=args.role, scope=args.scope, prof=prof)
    except Exception:  # noqa: BLE001 — 인계 훅은 작업을 막지 않는다
        return 0
    if out:
        print(out)
    return 0


def run_statusline(args) -> int:
    raw = sys.stdin.read()
    try:
        prof = _runtime.load_profile_optional(args)
    except profile_mod.ProfileError:
        prof = None
    try:
        rt = _runtime.runtime_module(args, prof)
    except adapters.AdapterError as exc:
        return fail(str(exc))
    if not hasattr(rt, "statusline"):
        return fail(f"{rt.NAME} 어댑터는 상태 줄 도우미를 구현하지 않았다")
    line = rt.statusline(raw, prof)
    if line:
        print(line)
    return 0
