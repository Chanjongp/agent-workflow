"""profile/v1 검증기. 계약: contracts/profile/v1/README.md

검사 규칙의 원본은 scripts/awf/profile.py 의 check() 다. 이 모듈은 TOML 을 읽어 넘기고 개인정보만 더 본다.
"""

from __future__ import annotations

import tomllib

from ..profile import check
from ._common import pii_errors


def validate(text: str) -> list[str]:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return [f"TOML 을 읽지 못했다: {exc}"]
    return check(raw) + pii_errors(text)
