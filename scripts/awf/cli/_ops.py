"""백엔드 · local 트래커 · 가드 CLI 가 함께 쓰는 도구: 오류 출력, 파일 읽기, 세션, 백엔드 고르기."""

from __future__ import annotations

import sys
from pathlib import Path

from .. import profile as profile_mod
from ..backend_base import IMPLEMENTED, BackendBase, backend_class, find_session
from ._util import emit


def read_text(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).expanduser().read_text(encoding="utf-8")


def op(func):
    """연산 함수를 감싼다. `.code` · `.error` 가 있는 예외를 `ERROR=` · `REASON=` 줄과 종료 코드로 바꾼다."""
    def wrapper(args):
        try:
            return func(args) or 0
        except profile_mod.ProfileError as exc:
            emit(ERROR="profile", REASON=str(exc).splitlines()[0])
            print(str(exc), file=sys.stderr)
            return 2
        except OSError as exc:
            emit(ERROR="io", REASON=str(exc))
            return 2
        except Exception as exc:  # noqa: BLE001
            code, error = getattr(exc, "code", None), getattr(exc, "error", None)
            if not isinstance(code, int) or error is None:
                raise
            emit(ERROR=error)
            if getattr(exc, "reason", ""):
                emit(REASON=exc.reason)
            extra = dict(getattr(exc, "extra", {}) or {})
            violations = extra.pop("violations", None) or extra.pop("errors", None) or []
            for key, value in extra.items():
                emit(**{key: value})
            for v in violations:
                print(f"  - {v}")
            return code
    return wrapper


def add_session(p) -> None:
    p.add_argument("--session", help="이 세션 ID(기본: AW_SESSION, 그다음 런타임 어댑터)")


def backend(args) -> BackendBase:
    prof = profile_mod.load(getattr(args, "profile", None))
    kind = (prof.get("orchestrator") or {}).get("kind", "inline")
    cls = backend_class(kind)
    if cls is None:
        raise profile_mod.ProfileError(f"orchestrator.kind {kind} 는 이 CLI 로 구현되지 않았다(구현된 것: {', '.join(sorted(IMPLEMENTED))})")
    return cls(prof, find_session(getattr(args, "session", None), prof))
