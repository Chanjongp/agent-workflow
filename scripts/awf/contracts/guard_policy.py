"""guard-policy/v1 검증기. 계약: contracts/guard-policy/v1/README.md

TOML 을 읽어 schema.json 으로 꼴을 보고, 행위 어휘 · 공통 금지 · 트래커 허용표와 역할 허용표 사이 규칙을 본다.
"""

from __future__ import annotations

import json
import tomllib

from .. import REPO_ROOT
from ..schema import validate as schema_validate
from ._common import pii_errors

SCHEMA_PATH = REPO_ROOT / "contracts" / "guard-policy" / "v1" / "schema.json"

ACTIONS = [
    "tracker.write", "tracker.write_direct", "vcs.read", "vcs.add", "vcs.restore", "vcs.rm_mv_apply",
    "vcs.commit", "vcs.push", "vcs.push_force_lease", "vcs.rebase", "vcs.branch", "checks.run",
    "fs.write", "state.write",
]
COMMON_DENY = ["tracker.write_direct", "vcs.branch", "state.write"]
ROLES = ["analyze", "implement", "ship", "verify"]
OPTIONAL_ROLES = ["review"]  # ship 이 띄우는 하위 리뷰어(읽기 전용)
ACTORS = [*ROLES, *OPTIONAL_ROLES, "runner", "supervisor", "planner"]
TRACKER_WRITE_OPS = ["create_item", "push_body", "comment", "edit_comment", "check_ac", "set_decision",
                     "set_status", "create_change", "link", "merge"]
TRACKER_READ_OPS = ["get_item", "pull_body", "change_status", "changed_files", "list_records"]


def validate(text: str) -> list[str]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return [f"TOML 을 읽지 못했다: {exc}"]
    return validate_data(data) + pii_errors(text)


def validate_data(data: dict) -> list[str]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = schema_validate(data, schema)
    common = data.get("common") if isinstance(data.get("common"), dict) else {}
    deny = common.get("deny") if isinstance(common.get("deny"), list) else []
    for action in deny:
        if action not in ACTIONS:
            errors.append(f"common.deny 의 {action} 는 행위 어휘 밖이다")
    for action in COMMON_DENY:
        if action not in deny:
            errors.append(f"common.deny 에 공통 금지 {action} 가 없다")
    roles = data.get("roles") if isinstance(data.get("roles"), dict) else {}
    allows: dict[str, list[str]] = {}
    for role, spec in roles.items():
        if not isinstance(spec, dict):
            continue
        allow = spec.get("allow") if isinstance(spec.get("allow"), list) else []
        allows[role] = allow
        for action in allow:
            if action not in ACTIONS:
                errors.append(f"roles.{role}.allow 의 {action} 는 행위 어휘 밖이다")
            elif action in deny:
                errors.append(f"roles.{role}.allow 의 {action} 는 공통 금지라 허용할 수 없다")
        if "vcs.push_force_lease" in allow and "vcs.push" not in allow:
            errors.append(f"roles.{role}: vcs.push_force_lease 는 vcs.push 와 함께만 허용한다")
        if spec.get("write_roots") and "fs.write" not in allow:
            errors.append(f"roles.{role}: write_roots 가 있으면 fs.write 를 허용해야 한다")
    errors += _tracker(data.get("tracker"), allows)
    return errors


def _tracker(tracker, allows: dict[str, list[str]]) -> list[str]:
    if not isinstance(tracker, dict):
        return []
    errors = []
    write = tracker.get("write") if isinstance(tracker.get("write"), dict) else {}
    for op, actors in write.items():
        if op not in TRACKER_WRITE_OPS:
            errors.append(f"tracker.write 의 연산 {op} 는 tracker/v1 쓰기 연산이 아니다")
            continue
        for actor in actors if isinstance(actors, list) else []:
            if actor not in ACTORS:
                errors.append(f"tracker.write.{op} 의 주체 {actor} 는 {ACTORS} 밖이다")
            elif actor in allows and "tracker.write" not in allows[actor]:
                errors.append(f"tracker.write.{op} 에 {actor} 가 있는데 roles.{actor}.allow 에 tracker.write 가 없다")
    limits = tracker.get("limits") if isinstance(tracker.get("limits"), dict) else {}
    for op in limits:
        if op not in TRACKER_WRITE_OPS:
            errors.append(f"tracker.limits 의 연산 {op} 는 tracker/v1 쓰기 연산이 아니다")
        elif op not in write:
            errors.append(f"tracker.limits.{op} 가 있는데 tracker.write 에 {op} 가 없다")
    return errors
