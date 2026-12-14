"""aw agents gen — roles/*.md 를 런타임의 역할 정의로 만든다(runtime/v1 install_guard)."""

from __future__ import annotations

from pathlib import Path

from .. import REPO_ROOT, adapters
from .. import profile as profile_mod
from . import _runtime
from ._util import emit, fail


def register(sub) -> None:
    p = sub.add_parser("agents", help="역할 정의 생성")
    ops = p.add_subparsers(dest="op", required=True)
    g = ops.add_parser("gen", help="roles/*.md → 대상 프로젝트의 런타임 역할 정의")
    _runtime.add_runtime_arg(g)
    g.add_argument("--target", help="대상 프로젝트 폴더(scope=project 에서 필수)")
    g.add_argument("--roles-dir", default=str(REPO_ROOT / "roles"), help="런타임 중립 역할 정의 폴더")
    g.add_argument("--scope", choices=["project", "user"], default="project")
    g.set_defaults(func=run_gen)


def run_gen(args) -> int:
    if args.scope == "project" and not args.target:
        return fail("--target 이 필요하다")
    target = Path(args.target).expanduser().resolve() if args.target else None
    try:
        prof = _runtime.load_profile_optional(args, start=target)
        rt = _runtime.runtime_module(args, prof, layer="role")
        if not hasattr(rt, "gen_agents"):
            return fail(f"{rt.NAME} 어댑터는 역할 정의 생성을 구현하지 않았다")
        result = rt.gen_agents(Path(args.roles_dir), target, prof, scope=args.scope)
    except (profile_mod.ProfileError, adapters.AdapterError, OSError, ValueError) as exc:
        return fail(str(exc))
    bad = result.pop("_bad", 0)
    emit(**result)
    return 5 if bad else 0
