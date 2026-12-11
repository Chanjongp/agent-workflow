"""aw guard — 쓰기 가드(guard-policy/v1). 허용이면 종료 0, 거부면 종료 4. 로직은 awf.guard."""

from __future__ import annotations

import os
import shlex

from .. import guard as guard_mod
from .. import profile as profile_mod
from ._ops import op
from ._util import emit


def register(sub) -> None:
    p = sub.add_parser("guard", help="쓰기 가드(guard-policy/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("check", help="역할 · 행위(· 경로)를 판정한다")
    o.add_argument("--role", required=True)
    o.add_argument("--action", required=True)
    o.add_argument("--path")
    _ctx(o)
    o.set_defaults(func=op(run_check))

    o = ops.add_parser("bash", help="셸 명령을 행위로 나눠 판정한다")
    o.add_argument("--role", required=True)
    o.add_argument("command", nargs="+", help="-- 뒤에 셸 명령")
    _ctx(o)
    o.set_defaults(func=op(run_bash))

    o = ops.add_parser("policy", help="쓸 정책을 검증하고 경로를 보인다")
    o.set_defaults(func=op(run_policy))


def _ctx(o) -> None:
    o.add_argument("--state", help="상태 파일(기본: AW_STATE, 그다음 state_dir 에서 찾는다)")
    o.add_argument("--cwd", help="명령을 실행하는 폴더(기본: 지금 폴더)")


def _prof(args) -> dict:
    try:
        prof = profile_mod.load(getattr(args, "profile", None))
    except profile_mod.ProfileError:
        if getattr(args, "profile", None) or os.environ.get("AW_PROFILE"):
            raise
        prof = {}
    if getattr(args, "state", None):
        prof["_state_path"] = args.state
    if getattr(args, "cwd", None):
        prof["_cwd"] = os.path.abspath(args.cwd)
    return prof


def _out(ok: bool, reason: str) -> int:
    emit(ALLOW="yes" if ok else "no")
    if not ok:
        emit(REASON=reason)
        return 4
    return 0


def run_check(args) -> int:
    return _out(*guard_mod.check(args.role, args.action, args.path, _prof(args)))


def run_bash(args) -> int:
    command = args.command[0] if len(args.command) == 1 else shlex.join(args.command)
    emit(ACTIONS=[f"{a}{'@' + p if p else ''}" for a, p in guard_mod.classify_bash(command)])
    return _out(*guard_mod.check_bash(args.role, command, _prof(args)))


def run_policy(args) -> int:
    try:
        policy = guard_mod.load_policy(_prof(args))
    except guard_mod.PolicyError as exc:
        emit(POLICY="invalid", REASON=str(exc))
        return 1
    emit(POLICY="ok", PATH=policy["_path"], DENY_COMMANDS=policy["_deny_commands"])
    return 0
