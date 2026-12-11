"""aw role-input <key> <role> [KEY=VALUE…] — 상태 · profile 로 role-input/v1 블록을 만든다. 로직은 awf.runner.

값이 `@<파일>` 이면 파일에서 읽는다(첫 줄 값, 나머지 이어지는 줄). 빈 값(`KEY=`)은 자동으로 채운 키를 뺀다.
`--followup <종류>` 는 되돌림으로 세지 않는 재실행의 회차(<k>c<j> 등)를 상태로 계산해 넣는다.
"""

from __future__ import annotations

import sys

from .. import runner
from ._util import fail, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("role-input", help="역할 입력 블록(role-input/v1)")
    p.add_argument("key")
    p.add_argument("role", choices=["analyze", "implement", "ship", "verify"])
    p.add_argument("pairs", nargs="*", metavar="KEY=VALUE")
    p.add_argument("--followup", choices=["comment", "security", "regenerate", "rebase"],
                   help="되돌림으로 세지 않는 재실행: implement 인계 회차 · ship REVIEW_ROUND 를 <k><c|s|g|r><j> 로")
    p.set_defaults(func=guarded(run))


def run(args) -> int:
    extras = []
    for item in args.pairs:
        if "=" not in item:
            return fail(f"KEY=VALUE 꼴이 아니다: {item}")
        k, v = item.split("=", 1)
        extras.append((k.strip(), v))
    text, errors = runner.build_role_input(load_profile(args, slug=args.key), args.key, args.role, extras,
                                           followup=args.followup)
    if errors:
        sys.stderr.write(text)
        return fail("role-input/v1 검증 실패:\n" + "\n".join(f"  - {e}" for e in errors), 2)
    sys.stdout.write(text)
    return 0
