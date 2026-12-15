"""aw tracker — 트래커 쓰기 래퍼(tracker/v1). profile tracker.kind 가 어댑터를 고른다.

어댑터: awf.tracker_local(local) · adapters/tracker/github/adapter.py(github). 본문 가드는 awf.bodyguard.

쓰기 연산은 --key(상태 키, 기본: 환경 변수 AW_KEY)와 --role 이 필요하다. 작업 항목을 대상으로 하는 연산은
키를 주지 않으면 항목 ID 를 키로 쓴다(상태 키는 작업 항목 ID 다). 종료 코드: 3 충돌 · 4 범위 위반 · 5 첨부 일부 실패.
"""

from __future__ import annotations

import os

from .. import profile as profile_mod
from ..tracker_base import TrackerBase, TrackerError, open_tracker
from ._ops import op, read_text
from ._util import emit, emit_json


def _tracker(args) -> TrackerBase:
    return open_tracker(profile_mod.load(getattr(args, "profile", None)))


def _key(args, rid: str | None = None, t: TrackerBase | None = None) -> str:
    key = getattr(args, "key", None) or os.environ.get("AW_KEY")
    if key:
        return key
    if rid and t is not None and t.target_of(rid) == "item":
        return rid
    raise TrackerError(2, "usage", "--key(상태 키)가 필요하다")


def _common(o, role_default: str | None = None) -> None:
    o.add_argument("--key", help="상태 키(기본: AW_KEY, 항목 대상이면 항목 ID)")
    if role_default:
        o.add_argument("--role", default=role_default)
    else:
        o.add_argument("--role", required=True)


def register(sub) -> None:
    p = sub.add_parser("tracker", help="트래커 쓰기 래퍼(tracker/v1)")
    ops = p.add_subparsers(dest="op", required=True)

    o = ops.add_parser("preflight", help="게시 설정과 보드 조회 확인")
    o.set_defaults(func=op(run_preflight))

    o = ops.add_parser("create", help="작업 항목 생성(work-item/v1 검사) → ITEM, LOCATION")
    o.add_argument("--dry-run", action="store_true", help="게시 전 초안과 경고를 JSON 으로 확인")
    o.add_argument("--kind", required=True)
    o.add_argument("--title", required=True)
    o.add_argument("--body", required=True, help="본문 파일(frontmatter 없이). - 는 표준 입력")
    o.add_argument("--parent")
    o.add_argument("--spec-ref")
    o.add_argument("--step")
    o.add_argument("--labels", help="쉼표 목록")
    o.add_argument("--depends-on", help="쉼표 목록")
    o.add_argument("--route", choices=["standard", "direct", "design"])
    o.add_argument("--attachment", action="append", help="<상대 경로>#<대체 글>, 여러 번")
    _common(o, "analyze")
    o.set_defaults(func=op(run_create))

    o = ops.add_parser("show", help="항목 · 전달물 · 기록 하나(JSON)")
    o.add_argument("id")
    o.add_argument("--target", choices=["item", "record"], help="github: 댓글이면 record(기본 item). local 은 무시")
    o.set_defaults(func=op(run_show))

    o = ops.add_parser("list", help="목록")
    o.add_argument("--what", choices=["items", "changes", "records"], default="items")
    o.add_argument("--json", action="store_true")
    o.set_defaults(func=op(run_list))

    o = ops.add_parser("records", help="한 대상의 기록 목록(JSON, 오래된 것부터)")
    o.add_argument("id")
    o.add_argument("--key")
    o.add_argument("--full", action="store_true")
    o.set_defaults(func=op(run_records))

    o = ops.add_parser("pull", help="본문을 받아 원본 사본을 남긴다 → BODY= UPDATED_AT=")
    o.add_argument("id")
    o.add_argument("--out", help="본문을 이 파일에도 쓴다(고칠 사본)")
    o.add_argument("--work-dir", help="원본 사본을 둘 작업 폴더(기본: 상태 work_dir)")
    o.add_argument("--target", choices=["item", "record"], help="github: 댓글이면 record(기본 item). local 은 무시")
    o.add_argument("--key")
    o.set_defaults(func=op(run_pull))

    o = ops.add_parser("push", help="본문 가드를 거쳐 민다(3 충돌 · 4 범위 위반)")
    o.add_argument("id")
    o.add_argument("file")
    o.add_argument("--base-updated", help="pull 이 준 UPDATED_AT(기본: 원본 사본의 값)")
    o.add_argument("--work-dir")
    o.add_argument("--attachment", action="append")
    _common(o)
    o.set_defaults(func=op(run_push))

    o = ops.add_parser("comment", help="기록 하나를 단다 → RECORD=REC-NNNN")
    o.add_argument("id")
    o.add_argument("file")
    o.add_argument("--attachment", action="append")
    _common(o)
    o.set_defaults(func=op(run_comment))

    o = ops.add_parser("edit-comment", help="이 키가 쓴 기록만 고친다")
    o.add_argument("record")
    o.add_argument("file")
    o.add_argument("--attachment", action="append")
    _common(o)
    o.set_defaults(func=op(run_edit_comment))

    o = ops.add_parser("check-ac", help="- [ ] AC-nn · SC-nn 줄을 체크한다")
    o.add_argument("id")
    o.add_argument("ids", nargs="+")
    _common(o, "verify")
    o.set_defaults(func=op(run_check_ac))

    o = ops.add_parser("status", help="작업 항목 상태(감독)")
    o.add_argument("id")
    o.add_argument("status", choices=["open", "in_progress", "done", "closed"])
    o.add_argument("--board-only", action="store_true", help="현재 이슈 상태를 확인하고 보드만 보충한다")
    _common(o, "supervisor")
    o.set_defaults(func=op(run_status))

    o = ops.add_parser("decide", help="결정 표의 빈 decision 칸을 채운다")
    o.add_argument("id")
    o.add_argument("qid", metavar="D-n")
    o.add_argument("answer")
    o.add_argument("--source", default="게이트", help="출처(예: 게이트 gate-0003)")
    _common(o, "analyze")
    o.set_defaults(func=op(run_decide))

    o = ops.add_parser("change-create", help="전달물 생성 → CHANGE(상태 키당 한 건)")
    o.add_argument("id", nargs="?", help="작업 항목 ID. 없으면(direct 경로) --key 로 상태 키를 주고 연결 없이 만든다")
    o.add_argument("--branch", required=True)
    o.add_argument("--base")
    o.add_argument("--title", required=True)
    o.add_argument("--body", required=True, help="본문 파일. - 는 표준 입력")
    o.add_argument("--relation", choices=["closes", "refs"], help="기본 closes. 작업 항목이 없으면 쓰지 않는다")
    o.add_argument("--workspace", help="브랜치를 확인할 작업 공간(기본: 상태 workspace, 그다음 프로젝트 루트)")
    _common(o, "ship")
    o.set_defaults(func=op(run_change_create))

    o = ops.add_parser("link", help="전달물과 작업 항목을 잇는다")
    o.add_argument("change")
    o.add_argument("id")
    o.add_argument("--relation", default="closes", choices=["closes", "refs"])
    _common(o, "ship")
    o.set_defaults(func=op(run_link))

    o = ops.add_parser("change-status", help="머지 상태(STATE · MERGEABLE · HEAD …)")
    o.add_argument("change")
    o.set_defaults(func=op(run_change_status))

    o = ops.add_parser("changed-files", help="전달물이 바꾼 파일(JSON)")
    o.add_argument("change")
    o.set_defaults(func=op(run_changed_files))

    o = ops.add_parser("merge", help="로컬 git 으로 머지(사람 또는 자동 머지 감독)")
    o.add_argument("change")
    o.add_argument("--expected-head", help="이 SHA 일 때만 머지한다(기본: 지금 머리)")
    o.add_argument("--method", choices=["rebase", "squash", "merge"])
    _common(o, "human")
    o.set_defaults(func=op(run_merge))


def run_preflight(args) -> int:
    emit(**_tracker(args).preflight())
    return 0


def run_create(args) -> int:
    split = lambda v: [x.strip() for x in v.split(",") if x.strip()] if v else None  # noqa: E731
    tracker = _tracker(args)
    create = tracker.preview_item if args.dry_run else tracker.create_item
    out = create(
        key=_key(args), role=args.role, kind=args.kind, title=args.title, body=read_text(args.body),
        labels=split(args.labels), parent=args.parent, spec_ref=args.spec_ref, step=args.step,
        depends_on=split(args.depends_on), route=args.route, attachments=args.attachment)
    if args.dry_run:
        emit_json(out)
    else:
        emit(**out)
    return 0


def run_show(args) -> int:
    t = _tracker(args)
    emit_json(t.show(args.id, args.target) if args.target else t.show(args.id))
    return 0


def run_list(args) -> int:
    kind = {"items": "item", "changes": "change", "records": "record"}[args.what]
    rows = _tracker(args).list_items(kind)
    if args.json:
        emit_json(rows)
        return 0
    cols = {"item": ["id", "kind", "status", "title"], "change": ["id", "item", "key", "status", "branch", "title"],
            "record": ["id", "target", "key", "role", "created_at"]}[kind]
    print("| " + " | ".join(cols) + " |")
    print("|" + " --- |" * len(cols))
    for r in rows:
        print("| " + " | ".join(str(r.get(c) or "").replace("|", "｜") for c in cols) + " |")
    emit(COUNT=len(rows))
    return 0


def run_records(args) -> int:
    emit_json(_tracker(args).list_records(rid=args.id, key=args.key or os.environ.get("AW_KEY"), full=args.full))
    return 0


def run_pull(args) -> int:
    emit(**_tracker(args).pull_body(rid=args.id, key=args.key or os.environ.get("AW_KEY"), work_dir=args.work_dir,
                                    out=args.out, target=args.target or "item"))
    return 0


def run_push(args) -> int:
    t = _tracker(args)
    emit(**t.push_body(key=_key(args, args.id, t), role=args.role, rid=args.id, body=read_text(args.file),
                                    base_updated=args.base_updated, work_dir=args.work_dir,
                                    attachments=args.attachment))
    return 0


def run_comment(args) -> int:
    t = _tracker(args)
    emit(**t.comment(key=_key(args, args.id, t), role=args.role, rid=args.id, body=read_text(args.file),
                                  attachments=args.attachment))
    return 0


def run_edit_comment(args) -> int:
    emit(**_tracker(args).edit_comment(key=_key(args), role=args.role, record=args.record,
                                       body=read_text(args.file), attachments=args.attachment))
    return 0


def run_check_ac(args) -> int:
    t = _tracker(args)
    emit(**t.check_ac(key=_key(args, args.id, t), role=args.role, item=args.id, ids=args.ids))
    return 0


def run_status(args) -> int:
    tracker = _tracker(args)
    if args.board_only and not hasattr(tracker, "sync_board"):
        raise tracker.unsupported("sync_board")
    operation = tracker.sync_board if args.board_only else tracker.set_status
    emit(**operation(key=args.key or os.environ.get("AW_KEY"), role=args.role, item=args.id, status=args.status))
    return 0


def run_decide(args) -> int:
    t = _tracker(args)
    emit(**t.set_decision(key=_key(args, args.id, t), role=args.role, item=args.id, qid=args.qid,
                                       answer=args.answer, source=args.source))
    return 0


def run_change_create(args) -> int:
    t = _tracker(args)
    emit(**t.create_change(key=_key(args, args.id, t), role=args.role, item=args.id, title=args.title,
                                        body=read_text(args.body), branch=args.branch, base=args.base,
                                        relation=args.relation, workspace=args.workspace))
    return 0


def run_link(args) -> int:
    t = _tracker(args)
    emit(**t.link(key=_key(args, args.id, t), role=args.role, change=args.change, item=args.id,
                               relation=args.relation))
    return 0


def run_change_status(args) -> int:
    emit(**_tracker(args).change_status(args.change))
    return 0


def run_changed_files(args) -> int:
    emit_json(_tracker(args).changed_files(args.change))
    return 0


def run_merge(args) -> int:
    emit(**_tracker(args).merge(key=args.key or os.environ.get("AW_KEY"), role=args.role, change=args.change,
                                expected_head=args.expected_head, method=args.method))
    return 0
