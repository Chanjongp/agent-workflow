"""state/v1 상태 파일 연산. 계약: contracts/state/v1/README.md

- 파일: <state_dir>/items/<key>.json. 러너만 쓴다.
- 쓰기: 잠금 파일(fcntl.flock) 안에서 다시 읽기 → 고치기 → 계약 검증 → 임시 파일 → os.replace.
- 소유 잠금: run_key 를 주면 owner.run_key 와 대조한다. 다르면 쓰지 않는다(종료 3).
  run_key 를 주지 않은 init · resume 은 환경변수 AW_RUN_KEY, 그것도 없으면 `manual` 을 쓴다.
- 시각: profile time.zone 기준. 테스트는 환경변수 AW_NOW(ISO 8601)로 고정할 수 있다.
"""

from __future__ import annotations

import contextlib
import copy
import datetime
import fcntl
import json
import os
import re
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts import state as state_contract
from .contracts._common import pii_errors

KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
RUN_KEY_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
ROUTES = ("standard", "direct", "design")
ROLLBACK_KEYS = state_contract.ROLLBACK_KEYS
FINISHED = state_contract.FINISHED
MANAGED = {"version", "key", "created_at", "updated_at", "owner"}
DEFAULT_RUN_KEY = "manual"


class StateError(Exception):
    """CLI 가 종료 코드로 바꾸는 오류. code: 1 판정 실패 · 2 사용 오류 · 3 충돌."""

    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- 시각

def zone(prof: dict) -> datetime.tzinfo:
    name = (prof.get("time") or {}).get("zone", "local")
    if name == "local":
        return datetime.datetime.now().astimezone().tzinfo
    if name == "UTC":
        return datetime.timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise StateError(f"time.zone {name!r} 를 찾지 못했다") from exc


def now(prof: dict) -> datetime.datetime:
    tz = zone(prof)
    fixed = os.environ.get("AW_NOW")
    if fixed:
        dt = datetime.datetime.fromisoformat(fixed)
        return (dt if dt.tzinfo else dt.replace(tzinfo=tz)).astimezone(tz)
    return datetime.datetime.now(tz)


def iso(dt: datetime.datetime) -> str:
    return dt.isoformat(timespec="seconds")


# ---------------------------------------------------------------- 파일

def check_key(key: str) -> str:
    if not KEY_RE.match(key or ""):
        raise StateError(f"상태 키 꼴이 아니다(영숫자 · . _ - 128자 이하): {key!r}")
    if key.startswith("new-") and len(key) == 4:
        raise StateError("new- 키에는 slug 가 있어야 한다")
    return key


def items_dir(prof: dict) -> Path:
    return Path(prof["paths"]["state_dir"]) / "items"


def path_for(prof: dict, key: str) -> Path:
    return items_dir(prof) / f"{check_key(key)}.json"


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def locked(path: Path):
    """path 옆의 <이름>.lock 에 배타 잠금을 건다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def validate(data: dict) -> list[str]:
    return state_contract.validate_data(data) + pii_errors(json.dumps(data, ensure_ascii=False))


def read(prof: dict, key: str) -> dict:
    p = path_for(prof, key)
    if not p.exists():
        raise StateError(f"상태가 없다: {key} ({p})")
    return json.loads(p.read_text(encoding="utf-8"))


def _save(prof: dict, path: Path, data: dict) -> None:
    data["updated_at"] = iso(now(prof))
    errors = validate(data)
    if errors:
        raise StateError("상태 검증 실패(쓰지 않았다):\n" + "\n".join(f"  - {e}" for e in errors))
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def default_run_key(run_key: str | None = None) -> str:
    value = run_key or os.environ.get("AW_RUN_KEY") or DEFAULT_RUN_KEY
    if not RUN_KEY_RE.match(value):
        raise StateError(f"run_key 꼴이 아니다: {value!r}")
    return value


def check_owner(data: dict, run_key: str | None) -> None:
    owner = data.get("owner")
    if run_key and owner and owner.get("run_key") != run_key:
        raise StateError(f"다른 실행({owner.get('run_key')})이 {data.get('key')} 를 쥐고 있다", 3)


def _take_owner(prof: dict, data: dict, run_key: str, force: bool) -> None:
    owner = data.get("owner")
    if owner and owner.get("run_key") != run_key and not force:
        raise StateError(f"다른 실행({owner.get('run_key')})이 {data['key']} 를 쥐고 있다(--force 로만 가져온다)", 3)
    if not owner or owner.get("run_key") != run_key:
        data["owner"] = {"run_key": run_key, "since": iso(now(prof))}


def update(prof: dict, key: str, change, *, run_key: str | None = None) -> dict:
    """잠금 안에서 상태를 다시 읽고 change(data) 로 고친 뒤 검증해 쓴다. 고친 상태를 돌려준다."""
    p = path_for(prof, key)
    with locked(p):
        if not p.exists():
            raise StateError(f"상태가 없다: {key} ({p})")
        data = json.loads(p.read_text(encoding="utf-8"))
        check_owner(data, run_key)
        new = copy.deepcopy(data)
        change(new)
        _save(prof, p, new)
    return new


# ---------------------------------------------------------------- 연산

def work_dir_of(prof: dict, data: dict) -> Path:
    return Path(data.get("work_dir") or prof["paths"]["work_dir"])


def init(prof: dict, key: str, route: str, *, item: str | None = None, title: str | None = None,
         request_file: str | None = None, run_key: str | None = None, force: bool = False) -> tuple[dict, bool]:
    """상태를 만든다. 이미 있으면 소유를 잡고 준 값만 고친다. (상태, 새로 만들었는지)."""
    check_key(key)
    if route not in ROUTES:
        raise StateError(f"route {route!r} 는 {' · '.join(ROUTES)} 밖이다")
    run_key = default_run_key(run_key)
    p = path_for(prof, key)
    with locked(p):
        created = not p.exists()
        if created:
            stamp = iso(now(prof))
            work_dir = Path(prof["paths"]["work_dir"])
            data = {
                "version": 1, "key": key, "route": route, "stage": "intake", "status": "active",
                "created_at": stamp, "updated_at": stamp,
                "rollbacks": {k: 0 for k in ROLLBACK_KEYS},
                "owner": {"run_key": run_key, "since": stamp},
                "work_dir": str(work_dir), "ledger": str(work_dir / "ledger.md"),
            }
            if not key.startswith("new-"):
                data["item_id"] = key
        else:
            data = json.loads(p.read_text(encoding="utf-8"))
            if data.get("status") in FINISHED:
                raise StateError(f"{key} 는 이미 끝났다(status {data['status']})", 3)
            _take_owner(prof, data, run_key, force)
            data["route"] = route
            data["status"] = "active"
        if item:
            data["item_id"] = item
        if title:
            data["item_title"] = title
        if request_file:
            data["request_file"] = str(Path(request_file).expanduser().resolve())
        _save(prof, p, data)
    work_dir_of(prof, data).mkdir(parents=True, exist_ok=True)
    if created:
        from . import ledger
        ledger.append_row(prof, data, stage="intake", status="start",
                          summary=f"요청 접수, 경로 {route}", writes="-", next_step="analyze")
    return data, created


def resume(prof: dict, key: str, *, run_key: str | None = None, force: bool = False) -> dict:
    """소유를 이 실행으로 가져오고 status 를 active 로 둔다."""
    run_key = default_run_key(run_key)
    p = path_for(prof, key)
    with locked(p):
        data = read(prof, key)
        if data.get("status") in FINISHED:
            raise StateError(f"{key} 는 이미 끝났다(status {data['status']})", 3)
        _take_owner(prof, data, run_key, force)
        data["status"] = "active"
        _save(prof, p, data)
    return data


def done(prof: dict, key: str, *, run_key: str | None = None) -> dict:
    def change(data):
        data["stage"] = "done"
        data["status"] = "done"
        data["finished_at"] = iso(now(prof))
        data["owner"] = None
    return update(prof, key, change, run_key=run_key)


def parse_value(text: str):
    """JSON 리터럴이면 해석하고(숫자 · true · null · 목록 · 객체 · 따옴표 문자열), 아니면 글 그대로."""
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return text


def _segments(path: str) -> list[str]:
    parts = path.split(".")
    if not path or any(not p for p in parts):
        raise StateError(f"점 경로 꼴이 아니다: {path!r}")
    return parts


def get_path(data: dict, path: str | None):
    if not path:
        return data
    cur = data
    for seg in _segments(path):
        if not isinstance(cur, dict) or seg not in cur:
            raise StateError(f"값이 없다: {path}", 1)
        cur = cur[seg]
    return cur


def _set_path(data: dict, path: str, value) -> None:
    parts = _segments(path)
    if parts[0] in MANAGED:
        raise StateError(f"{parts[0]} 는 state set 으로 고치지 않는다(init · resume · done 이 관리한다)")
    cur = data
    for seg in parts[:-1]:
        nxt = cur.setdefault(seg, {})
        if not isinstance(nxt, dict):
            raise StateError(f"{path}: {seg} 가 객체가 아니다")
        cur = nxt
    cur[parts[-1]] = value


def settle_status(prof: dict, data: dict, run_key: str | None) -> None:
    """status 를 바꿨을 때 소유 · finished_at 을 계약에 맞춘다."""
    status = data.get("status")
    if status in FINISHED:
        data["owner"] = None
        data.setdefault("finished_at", iso(now(prof)))
        if status == "done":
            data["stage"] = "done"
    elif status in ("active", "waiting"):
        data.pop("finished_at", None)
        if status == "active" and not data.get("owner"):
            data["owner"] = {"run_key": default_run_key(run_key), "since": iso(now(prof))}


def set_values(prof: dict, key: str, pairs: list[tuple[str, object]], *, run_key: str | None = None) -> dict:
    def change(data):
        before = data.get("status")
        for path, value in pairs:
            _set_path(data, path, value)
        if data.get("status") != before:
            settle_status(prof, data, run_key)
    return update(prof, key, change, run_key=run_key)


def incr(prof: dict, key: str, path: str, *, run_key: str | None = None) -> tuple[int, int | None, bool]:
    """정수 값을 1 올린다. 없는 값 · 중첩 객체는 0 에서 만든다(예: followups_count.rebase).

    rollbacks.<checks|verify|decision> 은 limits.rollback_max 와 비교한다.
    review 는 상한 대신 limits.review_followup_round 로 거르므로 OVER 를 내지 않는다(state/v1 되돌림 절).
    돌려주는 값: (올린 값, 상한 또는 None, 넘었는지).
    """
    parts = _segments(path)
    if parts[0] in MANAGED:
        raise StateError(f"{parts[0]} 는 올릴 수 없다")
    result = {}

    def change(data):
        cur = data
        for seg in parts[:-1]:
            nxt = cur.setdefault(seg, {})
            if not isinstance(nxt, dict):
                raise StateError(f"{path}: {seg} 가 객체가 아니다")
            cur = nxt
        value = cur.get(parts[-1], 0)
        if not isinstance(value, int) or isinstance(value, bool):
            raise StateError(f"{path} 는 정수가 아니다: {value!r}")
        cur[parts[-1]] = value + 1
        result["value"] = value + 1

    update(prof, key, change, run_key=run_key)
    limit = None
    over = False
    if len(parts) == 2 and parts[0] == "rollbacks":
        limit = int(prof["limits"]["rollback_max"])
        over = parts[1] != "review" and result["value"] > limit
    return result["value"], limit, over


def append(prof: dict, key: str, path: str, value, *, run_key: str | None = None) -> int:
    result = {}

    def change(data):
        try:
            cur = get_path(data, path)
        except StateError:
            cur = []
            _set_path(data, path, cur)
        if not isinstance(cur, list):
            raise StateError(f"{path} 는 목록이 아니다")
        cur.append(value)
        result["count"] = len(cur)

    update(prof, key, change, run_key=run_key)
    return result["count"]


def list_states(prof: dict) -> list[dict]:
    out = []
    folder = items_dir(prof)
    for p in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            out.append({"key": p.stem, "status": "unreadable"})
    return out
