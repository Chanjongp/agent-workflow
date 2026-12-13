"""aw triage <key> <R 줄 파일> — 리뷰 지적 자동 판정(overview 9절). 로직은 awf.runner.triage.

파일 안의 decision/v1 질문 줄을 모두 읽는다(ship 보고 파일을 그대로 넘겨도 된다). 상태는 고치지 않는다.
출력: KEY=value 줄 → `CARD auto_handled | …` 줄(있으면) → 게이트로 올릴 질문 줄 원문.
"""

from __future__ import annotations

from pathlib import Path

from .. import progress, runner
from ._util import emit, guarded, load_profile


def register(sub) -> None:
    p = sub.add_parser("triage", help="리뷰 지적 자동 판정")
    p.add_argument("key")
    p.add_argument("file")
    p.add_argument("--run-key")
    p.add_argument("--reasked", action="store_true", help="머리 없는 지적을 ship 에 이미 한 번 다시 받았다")
    p.add_argument("--round", type=int, help="리뷰 회차(기본: rollbacks.review + 1)")
    p.set_defaults(func=guarded(run))


def run(args) -> int:
    prof = load_profile(args, slug=args.key)
    out = runner.triage(prof, args.key, Path(args.file).read_text(encoding="utf-8"),
                        reasked=args.reasked, round_k=args.round)
    progress.record(prof, args.key, out["history"], args.run_key)
    for rule in out["rules"]:
        print(rule)
    emit(round=out["round"], gate=out["gate"], auto_apply=out["auto_apply"], auto_ignore=out["auto_ignore"],
         followup=out["followup"], reask=out["reask"], next=out["next"])
    if out["auto_handled"]:
        print(f"CARD auto_handled | {out['auto_handled']}")
    for line in out["gate_lines"]:
        print(line)
    return 0
