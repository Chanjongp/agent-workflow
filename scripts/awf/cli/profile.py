"""aw profile show · check — profile/v1. 로직은 awf.profile."""

from __future__ import annotations

import json
import tomllib

from .. import plugins
from .. import profile as profile_mod
from ..contracts._common import pii_errors
from ._util import emit, emit_json, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("profile", help="프로젝트 설정(profile/v1)")
    ops = p.add_subparsers(dest="op", required=True)
    o = ops.add_parser("show", help="기본값을 채우고 경로를 펼친 profile")
    o.add_argument("--json", action="store_true")
    o.add_argument("--slug", default="_", help="paths.work_dir 의 {slug}")
    o.set_defaults(func=guarded(run_show))
    o = ops.add_parser("check", help="profile 계약 검사")
    o.set_defaults(func=guarded(run_check))


def _flat(prefix: str, value, out: dict) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _flat(f"{prefix}_{k}" if prefix else k, v, out)
    elif isinstance(value, list) and any(isinstance(v, (dict, list)) for v in value):
        out[prefix] = json.dumps(value, ensure_ascii=False)
    elif isinstance(value, bool):
        out[prefix] = "true" if value else "false"
    else:
        out[prefix] = value


def run_show(args) -> int:
    prof = load_profile(args, slug=args.slug)
    if args.json:
        emit_json(prof)
        return 0
    flat: dict = {}
    _flat("", {k: v for k, v in prof.items() if not k.startswith("_")}, flat)
    emit(profile=prof["_path"], profile_local=",".join(prof["_local_paths"]), project_root=prof["_project_root"],
         **{k.replace("-", "_"): v for k, v in flat.items()})
    return 0


def run_check(args) -> int:
    path = profile_mod.find(getattr(args, "profile", None))
    if not path.exists():
        raise profile_mod.ProfileError(f"profile 이 없다: {path}")
    text = path.read_text(encoding="utf-8")
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        print(f"PROFILE=fail\n  - TOML 을 읽지 못했다: {exc}")
        return 1
    errors = pii_errors(text)
    try:
        local_paths = profile_mod.find_local(path)
    except profile_mod.ProfileError as exc:
        local_paths, errors = [], errors + [str(exc)]
    for local in local_paths:
        local_text = local.read_text(encoding="utf-8")
        try:
            local_raw = tomllib.loads(local_text)
        except tomllib.TOMLDecodeError as exc:
            errors.append(f"{local}: TOML 을 읽지 못했다: {exc}")
            continue
        errors += [f"{local}: {e}" for e in profile_mod.check_local(local_raw) + pii_errors(local_text)]
        raw = profile_mod.apply_local(raw, local_raw)
    errors = profile_mod.check(raw) + errors
    if errors:
        print("PROFILE=fail")
        for e in errors:
            print(f"  - {e}")
        return 1
    emit(profile="ok", path=path, local=",".join(str(p) for p in local_paths))
    # 경고만 낸다: 플러그인 설치와 프로젝트 링크가 겹치면 같은 스킬이 두 번 보인다(ADR 0019 의 4번).
    runtimes = ((raw.get("runtime") or {}).get("targets")) or profile_mod.DEFAULTS["runtime"]["targets"]
    for line in plugins.dual(list(runtimes), path.parent.parent):
        print(f"WARN=dual-install:{line}")
    return 0
