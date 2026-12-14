"""aw usage — 계층별 토큰 · 실행 시간 · 되돌림을 읽는다."""

from .. import usage
from ..backend_base import BackendError
from . import _runtime
from ._util import emit_json, guarded, load_profile


def register(sub):
    p = sub.add_parser("usage", help="작업별 실행 비용을 계층별로 집계한다")
    p.add_argument("key")
    p.add_argument("--capture", choices=usage.LAYERS, help="전용 세션의 누적치를 이 계층에 기록한다")
    p.add_argument("--transcript", help="현재 세션 대신 읽을 전용 세션 기록")
    p.add_argument("--since", help="측정 시작 시각(시간대 포함)")
    p.add_argument("--until", help="측정 종료 시각(시간대 포함)")
    p.add_argument("--rework", action="store_true")
    _runtime.add_runtime_arg(p)
    p.set_defaults(func=guarded(run))


def run(args):
    prof = load_profile(args)
    if args.capture:
        rt = _runtime.runtime_module(args, prof, layer=usage.LAYER_KEYS[args.capture])
        if not hasattr(rt, "session_usage"):
            raise BackendError(2, "unsupported", "이 런타임은 전용 세션 누적치를 제공하지 않는다")
        try:
            out = rt.session_usage(args.transcript, since=args.since, until=args.until)
        except (ValueError, OSError):
            raise BackendError(2, "usage", "전용 세션의 사용량을 확인하지 못했다") from None
        usage.record(prof, args.key, args.capture, out, out["DURATION_MS"], snapshot=True, rework=args.rework)
    elif args.transcript or args.rework or args.since or args.until:
        raise BackendError(2, "usage", "누적치를 기록할 계층을 지정한다")
    emit_json(usage.summary(prof, args.key))
    return 0
