"""aw validate <계약> <파일> — scripts/validate.py 와 같다.

- `aw validate plan <계획> --against <작업 항목 파일>`: 계획 검사에 더해 T-nn ↔ 작업 항목 AC 대응을 본다.
- `aw validate work-item <파일> --body-only`: frontmatter 없이 본문만 본다(원격 트래커 본문 · 게시 전 초안).
"""

from __future__ import annotations

from pathlib import Path

from .. import contracts
from ..contracts import plan as plan_c
from ..contracts import work_item as work_item_c
from ..contracts._common import split_doc
from ..contracts.spec import strip_lead_comments
from ._util import fail


def register(sub) -> None:
    p = sub.add_parser("validate", help="계약 검증")
    p.add_argument("contract", choices=contracts.NAMES)
    p.add_argument("files", nargs="+")
    p.add_argument("--against", metavar="WORK_ITEM", help="plan: 이 작업 항목의 AC 와 T-nn 대응을 함께 본다")
    p.add_argument("--body-only", action="store_true", help="work-item: frontmatter 를 보지 않고 본문만 본다")
    p.set_defaults(func=run)


def _body_errors(text: str) -> list[str]:
    data, body, errors = split_doc(strip_lead_comments(text))
    return errors or work_item_c.validate_body(body if data else text)


def run(args) -> int:
    if args.against and args.contract != "plan":
        return fail("--against 는 plan 계약에만 쓴다")
    if args.body_only and args.contract != "work-item":
        return fail("--body-only 는 work-item 계약에만 쓴다")
    item_text = None
    if args.against:
        try:
            item_text = Path(args.against).read_text(encoding="utf-8")
        except OSError as exc:
            return fail(f"작업 항목 파일을 읽지 못했다: {exc}")
    bad = 0
    for f in args.files:
        if args.body_only:
            errors = _body_errors(Path(f).read_text(encoding="utf-8"))
        else:
            errors = contracts.validate_file(args.contract, f)
        if item_text is not None:
            errors += plan_c.validate_against(Path(f).read_text(encoding="utf-8"), item_text)
        print(("FAIL " if errors else "OK   ") + f)
        for e in errors:
            print(f"  - {e}")
        bad += bool(errors)
    return 1 if bad else 0
