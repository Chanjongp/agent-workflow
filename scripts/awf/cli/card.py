"""aw card <key> --stage S --done … --why … --evidence … [--auto …] [--review-round k --origin o] — gate/v1 카드.

로직은 awf.runner.build_card.

rollbacks · handoff 칸은 상태에서 채운다. 빈 칸은 unverified.
"""

from __future__ import annotations

import sys

from .. import runner
from ._util import fail, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("card", help="게이트 카드(gate/v1)")
    p.add_argument("key")
    p.add_argument("--stage", required=True, help="state/v1 단계 또는 gate kind")
    p.add_argument("--done", default="")
    p.add_argument("--why", default="")
    p.add_argument("--evidence", action="append", default=[], help="여러 번 주면 ` · ` 로 잇는다")
    p.add_argument("--auto", help="auto_handled 값(triage 의 CARD auto_handled 줄을 그대로 넘겨도 된다)")
    p.add_argument("--rollback", action="append", default=[], help="상태 밖 회차(예: plan=1 · retry=1)")
    p.add_argument("--review-round", type=int, help="R 질문 카드: 지적이 나온 리뷰 회차(triage 의 ROUND)")
    p.add_argument("--origin", choices=["review", "change-comment"],
                   help="R 질문 카드: review(ship 리뷰 자동 판정 뒤) · change-comment(전달물 코멘트)")
    p.set_defaults(func=guarded(run))


def run(args) -> int:
    text, errors = runner.build_card(load_profile(args, slug=args.key), args.key, stage=args.stage,
                                     done=args.done, why=args.why, evidence=args.evidence, auto=args.auto,
                                     extra_rollbacks=args.rollback, review_round=args.review_round,
                                     origin=args.origin)
    if errors:
        sys.stderr.write(text)
        return fail("gate/v1 카드 검증 실패:\n" + "\n".join(f"  - {e}" for e in errors), 2)
    sys.stdout.write(text)
    return 0
