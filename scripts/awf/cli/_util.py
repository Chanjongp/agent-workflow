"""CLI 모듈이 함께 쓰는 출력 · profile 도구."""

from __future__ import annotations

import json
import sys

from .. import profile as profile_mod


def emit(**pairs) -> None:
    """`KEY=value` 줄을 출력한다. 값의 줄바꿈은 공백으로 바꾼다."""
    for key, value in pairs.items():
        if value is None:
            value = ""
        if isinstance(value, (list, tuple)):
            value = ",".join(str(v) for v in value)
        print(f"{key.upper()}={str(value).replace(chr(10), ' ')}")


def emit_json(data) -> None:
    json.dump(data, sys.stdout, ensure_ascii=False, indent=2)
    print()


def load_profile(args, slug: str = "_") -> dict:
    return profile_mod.load(getattr(args, "profile", None), slug=slug)


def fail(message: str, code: int = 2) -> int:
    print(message, file=sys.stderr)
    return code


def guarded(func):
    """연산 함수를 감싼다. profile 오류와 `code` 속성이 있는 예외를 종료 코드로 바꾼다."""
    def wrapper(args):
        try:
            return func(args)
        except profile_mod.ProfileError as exc:
            return fail(str(exc), 2)
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", None)
            if isinstance(code, int):
                return fail(str(exc), code)
            raise
    return wrapper
