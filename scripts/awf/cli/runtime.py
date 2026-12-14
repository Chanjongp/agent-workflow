"""aw runtime — runtime/v1 역할 · 세션 연산과 넘겨받음 확인(takeover).

연산을 내는 쪽은 awf.session.provider 가 고른다: 세션 연산을 내는 오케스트레이터(profile `orchestrator.kind`),
아니면 계층에 맞는 런타임 어댑터. 출력은 `KEY=value` 줄이다.
"""

from __future__ import annotations

import inspect
import shlex
import sys
import tempfile
import time
from pathlib import Path

from .. import adapters, usage
from .. import fsutil
from .. import profile as profile_mod
from .. import session as session_mod
from ..backend_base import BackendError
from . import _runtime
from ._ops import add_session, backend, op, read_text
from ._util import emit


def register(sub) -> None:
    p = sub.add_parser("runtime", help="역할 · 세션 연산(runtime/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("headless_run", help="프롬프트를 끝까지 돌리고 마지막 메시지 파일을 남긴다")
    _runtime.add_runtime_arg(o)
    o.add_argument("--workspace", required=True)
    o.add_argument("--prompt", required=True, help="@<파일> 또는 한 줄 프롬프트")
    o.add_argument("--key", help="사용량을 남길 상태 키")
    o.add_argument("--layer", choices=usage.LAYERS, default="L3a")
    o.add_argument("--rework", action="store_true")
    o.add_argument("--out-dir", help="마지막 메시지 폴더(기본: 임시 폴더)")
    o.add_argument("--name", default="headless")
    o.add_argument("--tier")
    o.add_argument("--model")
    o.add_argument("--effort")
    o.add_argument("--max-turns", type=int)
    o.add_argument("--resume", help="재개할 세션 ID")
    o.add_argument("--schema", help="마지막 메시지의 JSON 스키마 파일")
    o.set_defaults(func=op(run_headless))

    o = ops.add_parser("check_role", help="세션을 시작하지 않고 역할 정의를 확인한다")
    _runtime.add_runtime_arg(o)
    o.add_argument("--role", required=True)
    o.add_argument("--workspace")
    o.set_defaults(func=op(run_role))

    o = ops.add_parser("spawn_role", help="새 컨텍스트로 역할을 띄운다")
    _runtime.add_runtime_arg(o)
    o.add_argument("--role", required=True)
    o.add_argument("--instance", required=True)
    o.add_argument("--input", required=True, help="@<역할 입력 파일>")
    o.add_argument("--workspace")
    o.add_argument("--tier")
    o.add_argument("--model")
    o.add_argument("--effort")
    o.set_defaults(func=op(run_role))

    o = ops.add_parser("resume_role", help="같은 역할 인스턴스에 메시지를 보낸다")
    _runtime.add_runtime_arg(o)
    o.add_argument("--instance", required=True)
    o.add_argument("--message", required=True, help="@<파일> 또는 한 줄 메시지")
    o.set_defaults(func=op(run_role))

    o = ops.add_parser("model_for", help="모델 등급을 런타임 모델로 바꾼다")
    _runtime.add_runtime_arg(o)
    o.add_argument("--tier", required=True)
    o.add_argument("--override")
    o.set_defaults(func=op(run_model))

    o = ops.add_parser("tool_available", help="논리 도구의 연결 여부를 확인한다")
    _runtime.add_runtime_arg(o)
    o.add_argument("--tool", required=True)
    o.set_defaults(func=op(run_tool_available))

    o = ops.add_parser("launch_session", help="새 세션을 띄워 프롬프트를 넘긴다(영수증을 쓴다)")
    o.add_argument("--workspace", required=True, help="새 세션의 작업 공간(절대 경로)")
    o.add_argument("--prompt", required=True, help="프롬프트 글 또는 @<파일>")
    o.add_argument("--receipt", required=True, help="영수증 경로")
    o.add_argument("--surface", default="interactive", choices=["interactive", "background", "manual"])
    o.add_argument("--name", default="session")
    o.add_argument("--layer", choices=profile_mod.SESSION_LAYERS, help="profile 에서 모델 · 노력 수준을 읽을 계층")
    o.add_argument("--runtime", help="세션을 띄울 런타임(기본: 계층 설정 또는 runtime.targets 의 첫 값)")
    o.add_argument("--model")
    o.add_argument("--effort")
    o.add_argument("--op-key")
    o.add_argument("--run", default="", help="감독 인계면 Run ID(영수증에 띄우기 전 세대를 적는다)")
    o.add_argument("--task", default="")
    o.add_argument("--retry-op", help="응답을 잃은 띄우기를 같은 요청으로 다시 보낸다(RETRY 줄이 쓰는 값)")
    o.add_argument("--dry-run", action="store_true")
    add_session(o)
    o.set_defaults(func=op(run_launch))

    o = ops.add_parser("session_state", help="세션 상태(working · idle · closed · unknown)")
    add_session(o)
    o.set_defaults(func=op(run_state))

    o = ops.add_parser("takeover", help="넘겨받음 확인(TAKEOVER=done · pending · failed · not-launched)")
    o.add_argument("--run", required=True)
    o.add_argument("--receipt", required=True)
    o.add_argument("--wait", type=int, default=0, help="기다릴 초(기본 0 = 한 번만 본다)")
    add_session(o)
    o.set_defaults(func=op(run_takeover))

    o = ops.add_parser("close_session", help="넘겨받음이 확인된 이 세션을 닫는다(턴이 끝난 뒤 닫도록 예약)")
    o.add_argument("--run", required=True)
    o.add_argument("--receipt", required=True)
    o.add_argument("--no-wait-idle", action="store_true", help="턴이 끝나기를 기다리지 않고 닫는다")
    add_session(o)
    o.set_defaults(func=op(run_close))


def _prompt_file(value: str, receipt: Path) -> str:
    if value.startswith("@"):
        path = Path(value[1:]).expanduser()
        path.read_text(encoding="utf-8")  # 없으면 여기서 OSError
        return str(path)
    path = receipt.with_name(receipt.stem + "-prompt.txt")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    return str(path)


def _emit(out: dict) -> None:
    warns = out.pop("WARN", None) or []
    emit(**out)
    for w in [warns] if isinstance(warns, str) else warns:
        emit(WARN=w)


def _implementation(args, *, require_profile: bool = False):
    prof = _runtime.load_profile_optional(args)
    if prof is None and getattr(args, "workspace", None):
        prof = _runtime.load_profile_optional(args, start=Path(args.workspace).expanduser())
    if require_profile and prof is None:
        raise BackendError(2, "profile", "프로젝트 profile 이 필요하다")
    try:
        layer = usage.LAYER_KEYS[args.layer] if args.op == "headless_run" else "role"
        rt = _runtime.runtime_module(args, prof, layer=layer, instance=getattr(args, "instance", None))
    except ValueError as exc:
        raise BackendError(2, "usage", str(exc)) from exc
    except adapters.AdapterError as exc:
        raise BackendError(2, "runtime", str(exc)) from exc
    impl = getattr(rt, args.op, None)
    if not callable(impl):
        raise BackendError(2, "unsupported", f"{rt.NAME} 는 {args.op} 의 CLI 호출을 내지 않는다")
    return impl, prof, rt


def run_headless(args) -> int:
    impl, prof, rt = _implementation(args, require_profile=bool(args.key))
    start = time.monotonic_ns()
    model = args.model
    try:
        if args.tier:
            selected = rt.model_for(prof, args.tier, model)
            if selected.get("WARN"):
                emit(WARN=selected["WARN"])
            model = selected["MODEL"]
        out_dir = Path(args.out_dir).expanduser() if args.out_dir else tempfile.mkdtemp(prefix="aw-runtime-")
        workspace = str(Path(args.workspace).expanduser().resolve(strict=True))
        kw = dict(name=args.name, model=model, effort=args.effort, max_turns=args.max_turns,
                  resume=args.resume, schema=args.schema)
        if args.prompt.startswith("@"):
            out = impl(str(Path(args.prompt[1:]).expanduser()), workspace, out_dir, **kw)
        else:
            with tempfile.TemporaryDirectory(prefix="aw-prompt-") as folder:
                prompt = Path(folder) / "prompt.txt"
                prompt.write_text(args.prompt, encoding="utf-8")
                out = impl(str(prompt), workspace, out_dir, **kw)
    except ValueError as exc:
        raise BackendError(2, "usage", str(exc)) from exc
    if args.key:
        usage.measured(prof, args.key, args.layer, out, start, rework=args.rework)
    _emit(out)
    return int(bool(out.get("ERROR") or out.get("EXIT")))


def run_role(args) -> int:
    impl, prof, _ = _implementation(args, require_profile=True)
    try:
        if args.op == "check_role":
            out = impl(prof, role=args.role, workspace=args.workspace)
        elif args.op == "spawn_role":
            text = read_text(args.input[1:]) if args.input.startswith("@") else args.input
            out = impl(prof, instance=args.instance, role=args.role, input_text=text, workspace=args.workspace,
                       tier=args.tier, model=args.model, effort=args.effort)
        else:
            text = read_text(args.message[1:]) if args.message.startswith("@") else args.message
            out = impl(prof, instance=args.instance, message=text)
    except ValueError as exc:
        raise BackendError(2, "usage", str(exc)) from exc
    _emit(out)
    return int(bool(out.get("ERROR") or out.get("EXIT")))


def run_model(args) -> int:
    impl, prof, _ = _implementation(args)
    try:
        _emit(impl(prof, args.tier, args.override))
    except ValueError as exc:
        raise BackendError(2, "usage", str(exc)) from exc
    return 0


def run_tool_available(args) -> int:
    impl, prof, _ = _implementation(args)
    _emit(impl(prof, args.tool))
    return 0


def run_launch(args) -> int:
    b = backend(args)
    targets = b.prof["runtime"]["targets"]
    runtime = args.runtime or profile_mod.runtime_for(b.prof, args.layer)
    if runtime not in targets:
        emit(ERROR="usage", REASON=f"런타임 {runtime} 이 runtime.targets 에 없다")
        return 2
    try:
        name, mod = session_mod.provider(b.prof, runtime)
    except adapters.AdapterError as exc:
        emit(ERROR="runtime", REASON=str(exc))
        return 2
    receipt = Path(args.receipt).expanduser()
    if not receipt.is_absolute():
        receipt = receipt.resolve()
    me = session_mod.own_session(b.prof, args.session)
    params = inspect.signature(mod.launch_session).parameters
    if args.retry_op and "retry_op" not in params:
        emit(ERROR="usage", REASON=f"{name} 의 launch_session 은 --retry-op 를 받지 않는다")
        return 2
    old = fsutil.read_json(receipt) if receipt.is_file() else {}
    if not args.retry_op and not args.dry_run and me and old.get("from_session") == me:
        # 이 세션이 이미 띄웠다(op_key 와 상관없이). 다시 띄우려면 사람이 영수증을 옮긴다(handoff failed 처리)
        if old.get("new_session"):
            _emit({"LAUNCHED": "already", "NEW_SESSION": old["new_session"],
                   "NEW_SESSION_NAME": old.get("new_session_name", ""), "SURFACE": old.get("surface", ""),
                   "PROMPT_OUTCOME": old.get("prompt_outcome", "unknown"), "RECEIPT": str(receipt)})
            return 0
        if old.get("launching"):
            recover = getattr(mod, "recover_launch", None)
            recovered = recover(str(receipt)) if recover else None
            if recovered:
                _emit(recovered)
                return 0
            out = {"LAUNCHED": "no", "SURFACE": old.get("surface", ""), "PROMPT_OUTCOME": "unknown",
                   "RECEIPT": str(receipt), "ERROR": "unconfirmed-launch",
                   "WARN": ["응답을 잃은 띄우기가 있다. 새로 띄우지 않는다"]}
            if old.get("operation_id"):
                out["RETRY"] = _retry_cmd(old["operation_id"])
            _emit(out)
            return 1
    model, effort = args.model, args.effort
    if args.layer:
        if model is None:
            model = profile_mod.model_for(b.prof, args.layer, runtime)
        if effort is None:
            effort = profile_mod.effort_for(b.prof, args.layer, runtime)
    generation = b.run_generation(args.run).get("GENERATION") if args.run else None
    kw = dict(surface=args.surface, name=args.name, op_key=args.op_key, model=model, effort=effort,
              run=args.run, task=args.task, generation=generation, dry_run=args.dry_run)
    if "retry_op" in params:
        kw["retry_op"] = args.retry_op
    if "from_session" in params:
        kw["from_session"] = me
    if "runtime" in params:
        kw["runtime"] = runtime
    out = mod.launch_session(str(Path(args.workspace).expanduser()), _prompt_file(args.prompt, receipt),
                             str(receipt), **kw)
    retry = out.pop("RETRY_OP", None)
    if retry:
        out["RETRY"] = _retry_cmd(retry)
    _emit(out)
    return 0 if out.get("LAUNCHED") in ("yes", "already", "dry-run") or out.get("SURFACE") == "manual" else 1


def _retry_cmd(op_id: str) -> str:
    """같은 띄우기를 다시 보내는 명령: 지금 명령줄에서 --retry-op · --dry-run 을 빼고 --retry-op <값> 을 붙인다."""
    argv = [a for a in sys.argv[1:] if a != "--dry-run"]
    if "--retry-op" in argv:
        i = argv.index("--retry-op")
        del argv[i:i + 2]
    return shlex.join(["aw", *argv, "--retry-op", op_id])


def run_state(args) -> int:
    b = backend(args)
    _emit(session_mod.state_of(b.prof, args.session))
    return 0


def run_takeover(args) -> int:
    b = backend(args)
    out = session_mod.takeover(b, args.run, Path(args.receipt).expanduser(),
                               lambda s: session_mod.state_of(b.prof, s), wait_s=args.wait,
                               me=session_mod.own_session(b.prof, args.session))
    _emit(out)
    return 0


def run_close(args) -> int:
    b = backend(args)
    name, mod = session_mod.provider(b.prof)
    # 이 세션만 닫는다. 넘겨받음은 run.current(확인하는 세션 기준)로 보므로 다른 세션을 닫을 근거가 없다
    me = session_mod.own_session(b.prof, args.session)
    target = me
    check = session_mod.takeover(b, args.run, Path(args.receipt).expanduser(),
                                 lambda s: session_mod.state_of(b.prof, s), wait_s=0, me=me)
    emit(TAKEOVER=check["TAKEOVER"])
    fn = getattr(mod, "close_session", None)
    if not callable(fn):
        emit(CLOSED="manual", REASON=f"{name} 는 close_session 을 내지 않는다. 사람이 닫는다")
        return 0
    if not target:
        emit(CLOSED="manual", REASON="닫을 세션 ID 를 모른다")
        return 0
    _emit(fn(target, str(Path(args.receipt).expanduser()), takeover_done=check["TAKEOVER"] == "done",
             wait_idle=not args.no_wait_idle))
    return 0
