"""state/v1 검증기. 계약: contracts/state/v1/README.md

schema.json 으로 꼴을 보고, 필드 사이 규칙(상태 ↔ 단계, 소유 잠금, 시각 순서, 키 ↔ item_id)을 더 본다.
"""

from __future__ import annotations

import datetime
import json
import re

from .. import REPO_ROOT
from ..schema import validate as schema_validate
from ._common import pii_errors

SCHEMA_PATH = REPO_ROOT / "contracts" / "state" / "v1" / "schema.json"

STAGES = ["intake", "analyze", "approval", "workspace", "implement", "checks", "ship",
          "verify", "security", "align", "merge", "done"]
ROLE_STAGES = ["analyze", "implement", "ship", "verify"]
ROLLBACK_KEYS = ["checks", "review", "verify", "decision"]
FINISHED = {"done", "closed"}
COMMIT_FIELD = re.compile(r'"(?:verified_sha|verify_last_sha|pre_rebase_sha)"\s*:\s*"[0-9a-f]{40}"')


def parse_time(value: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def validate(text: str) -> list[str]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return [f"JSON 을 읽지 못했다: {exc}"]
    errors = validate_data(data)
    errors += state_pii_errors(text)
    return errors


def state_pii_errors(text: str) -> list[str]:
    """커밋 전용 필드의 전체 SHA 안에 우연히 이어진 숫자는 연락처가 아니다."""
    return pii_errors(COMMIT_FIELD.sub(" ", text))


def validate_data(data) -> list[str]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = schema_validate(data, schema)
    if not isinstance(data, dict):
        return errors
    stage, status = data.get("stage"), data.get("status")
    if (status == "done") != (stage == "done"):
        errors.append("status done 과 stage done 은 함께 쓴다")
    owner = data.get("owner")
    if status == "active" and not owner:
        errors.append("status active 인데 owner 가 없다(러너가 소유를 잡고 일한다)")
    if status in FINISHED and owner:
        errors.append(f"status {status} 인데 owner 가 남아 있다(끝나면 소유를 푼다)")
    finished = data.get("finished_at")
    if status in FINISHED and not finished:
        errors.append(f"status {status} 는 finished_at 이 있어야 한다")
    if status in ("active", "waiting") and finished:
        errors.append(f"status {status} 인데 finished_at 이 있다")
    errors += _time_order(data)
    key = data.get("key", "")
    item_id = data.get("item_id")
    if isinstance(key, str) and isinstance(item_id, str):
        if not key.startswith("new-") and item_id != key:
            errors.append(f"key {key} 는 작업 항목 ID 인데 item_id {item_id} 와 다르다")
    if isinstance(key, str) and key.startswith("new-") and len(key) == len("new-"):
        errors.append("new- 키에는 slug 가 있어야 한다")
    for role in (data.get("roles") or {}):
        if role not in ROLE_STAGES:
            errors.append(f"roles 의 키 {role} 는 {ROLE_STAGES} 밖이다")
    return errors


def _time_order(data: dict) -> list[str]:
    errors = []
    created = parse_time(data.get("created_at", ""))
    for field in ("updated_at", "finished_at"):
        value = data.get(field)
        if not isinstance(value, str):
            continue
        later = parse_time(value)
        if created and later and later < created:
            errors.append(f"{field} 가 created_at 보다 이르다")
    owner = data.get("owner")
    if isinstance(owner, dict):
        since = parse_time(owner.get("since", ""))
        updated = parse_time(data.get("updated_at", ""))
        if since and updated and since > updated:
            errors.append("owner.since 가 updated_at 보다 늦다")
    return errors
