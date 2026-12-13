"""aw report apply <key> <보고 파일> — 역할 보고 검증 · ledger 한 줄 · 다음 행동. 로직은 awf.runner.apply_report.

종료 코드: 0 다음 행동을 정했다(상한을 넘어 게이트로 가는 경우 포함) · 1 보고 꼴이 틀려 다시 받아야 한다(NEXT=reask).
`--mode align` 은 머지 전 정렬 중인 보고다(stage 를 align 으로 두고 NEXT 에 align · ship · review · done 이 나온다).
"""

from __future__ import annotations

import os
from pathlib import Path

from .. import runner
from ._util import emit, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("report", help="역할 보고(stage-report/v1) 처리")
    ops = p.add_subparsers(dest="op", required=True)
    o = ops.add_parser("apply", help="보고 검증 → 상태 · ledger → 다음 행동")
    o.add_argument("key")
    o.add_argument("file")
    o.add_argument("--stage", help="띄운 역할의 단계(보고 STAGE 와 다르면 reask)")
    o.add_argument("--summary", help="ledger summary 칸(기본: 보고에서 만든다)")
    o.add_argument("--run-key")
    o.add_argument("--mode", choices=["align"], help="머지 전 정렬 중인 보고(stage 를 align 으로 둔다)")
    o.add_argument("--human-merged", action="store_true",
                   help="정렬: 사람이 코드 충돌을 합쳤다(RANGE_DIFF=changed, delta 재리뷰)")
    o.set_defaults(func=guarded(run_apply))


def run_apply(args) -> int:
    text = Path(args.file).read_text(encoding="utf-8")
    out = runner.apply_report(load_profile(args, slug=args.key), args.key, text, stage=args.stage,
                              summary=args.summary, run_key=args.run_key or os.environ.get("AW_RUN_KEY"),
                              mode=args.mode, human_merged=args.human_merged)
    for e in out["errors"]:
        print(f"  - {e}")
    emit(status=out["status"], next=out["next"], rollback_key=out["rollback_key"], over=out["over"],
         decisions=out["decisions"])
    extra = {k: out.get(k) for k in ("kind", "value", "limit", "dispatch", "resume_from", "missing",
                                      "range_diff", "rollback_input_file", "chain", "ledger", "change_review")}
    emit(**{k: v for k, v in extra.items() if v not in (None, "", [])})
    if out["question"]:
        print(f"QUESTION={out['question']}")
    return out["exit"]
