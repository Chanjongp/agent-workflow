"""handoff/v1 인계 파일 이름 · 회차 · 연쇄 인계 가드. 계약: contracts/handoff/v1/README.md

| scope | 경로 | m |
| role:<stage> | <work_dir>/handoffs/<stage>-<round>-h<m>.md | 같은 <stage>-<round>- 파일 수 + 1 |
| runner | <state_dir>/handoffs/<key>/runner-w<m>.md | runner-w 파일 수 + 1 |
| supervisor | <state_dir>/runs/<run>/handoff.md | 하나를 덮어쓴다(rotate 로 옛 파일을 handoff-<시각>.md 로 옮긴다) |

연쇄 인계 가드
- 역할 단위: 같은 <stage>-<round>- 파일 수가 limits.handoff_max_per_stage_round 에 이르면 LIMIT.
- 세션 단위(러너 · 감독): 이 세션을 띄운 인계 파일(가장 최근 것)의 수정 시각부터
  limits.handoff_chain_guard_minutes 가 지나지 않았으면 CHAIN_GUARD.

후속 회차: 되돌림으로 세지 않는 재실행은 <k> 뒤에 접미사를 붙인다.
코멘트 반영 c<j> · 보안 수정 s<j> · 파생 재생성 g<j> · rebase delta r<j>. j 는 상태 followups_count.<종류>.
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path

from . import state as state_mod
from .contracts import handoff as handoff_contract

ROLE_STAGES = ("analyze", "implement", "ship", "verify", "review")
ROUND_RE = re.compile(r"^[1-9][0-9]*(?:[csgr][1-9][0-9]*)?$")
FOLLOWUP_SUFFIX = {"comment": "c", "security": "s", "regenerate": "g", "rebase": "r"}
FOLLOWUP_STAGES = ("implement", "ship", "review")
ROLE_FILE_RE = re.compile(r"^([a-z]+)-([0-9a-z]+)-h([0-9]+)\.md$")


def role_round(data: dict, stage: str) -> str:
    """역할 인계 파일의 <round>. 계약의 역할별 회차 표."""
    rb = data.get("rollbacks") or {}
    if stage == "analyze":
        return str(rb.get("decision", 0) + 1)
    if stage == "implement":
        return str(rb.get("checks", 0) + rb.get("review", 0) + rb.get("verify", 0) + 1)
    if stage == "ship":
        return "1"
    if stage == "verify":
        return str(data.get("verify_run") or 1)
    if stage == "review":
        return str(data.get("review_round") or rb.get("review", 0) + 1)
    raise state_mod.StateError(f"역할 인계 단계 {stage!r} 는 {' · '.join(ROLE_STAGES)} 밖이다")


def followup_round(data: dict, stage: str, kind: str) -> str:
    """후속 재실행 회차 <k><접미사><j>. implement 는 implement 회차, ship · review 는 리뷰 회차가 k 다."""
    if kind not in FOLLOWUP_SUFFIX:
        raise state_mod.StateError(f"후속 종류 {kind!r} 는 {' · '.join(FOLLOWUP_SUFFIX)} 밖이다")
    if stage not in FOLLOWUP_STAGES:
        raise state_mod.StateError(f"후속 회차는 {' · '.join(FOLLOWUP_STAGES)} 에만 붙는다: {stage}")
    j = (data.get("followups_count") or {}).get(kind, 0)
    if not isinstance(j, int) or j < 1:
        raise state_mod.StateError(f"followups_count.{kind} 가 0 이다. aw state incr <key> followups_count.{kind} 를 먼저 부른다")
    k = role_round(data, "implement") if stage == "implement" else str((data.get("rollbacks") or {}).get("review", 0) + 1)
    return f"{k}{FOLLOWUP_SUFFIX[kind]}{j}"


def files_with_prefix(folder: Path, prefix: str) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(p for p in folder.iterdir() if p.name.startswith(prefix) and p.name.endswith(".md"))


def parse_scope(scope: str) -> tuple[str, str | None]:
    if scope in ("runner", "supervisor"):
        return scope, None
    if scope.startswith("role:") and scope[5:] in ROLE_STAGES:
        return "role", scope[5:]
    raise state_mod.StateError(f"scope 꼴은 role:<{'|'.join(ROLE_STAGES)}> · runner · supervisor 다: {scope!r}")


def role_files(data: dict, stage: str, round_: str) -> list[Path]:
    folder = Path(data.get("work_dir") or ".") / "handoffs"
    return files_with_prefix(folder, f"{stage}-{round_}-h")


def chain_guard(prof: dict, files: list[Path]) -> dict:
    """세션 단위 연쇄 인계 가드. 가장 최근 인계 파일의 수정 시각을 이 세션이 뜬 시각으로 본다.

    돌려주는 키: guard(bool, 기준 시간이 지나지 않았으면 True) · age_min(분, 인계로 뜨지 않았으면 None) · since(파일).
    """
    if not files:
        return {"guard": False, "age_min": None, "since": None}
    latest = max(files, key=lambda p: p.stat().st_mtime)
    started = datetime.datetime.fromtimestamp(latest.stat().st_mtime, tz=state_mod.zone(prof))
    age = (state_mod.now(prof) - started).total_seconds() / 60
    minutes = int(prof["limits"]["handoff_chain_guard_minutes"])
    return {"guard": age < minutes, "age_min": max(int(age), 0), "since": latest}


def next_path(prof: dict, key: str, scope: str, round_: str | None = None, followup: str | None = None) -> dict:
    """다음 인계 파일 경로.

    돌려주는 키: path · chain(이미 있는 수) · limit(bool) · round · existing(경로 목록),
    러너 · 감독은 guard(세션 단위 가드) 도 돌려준다.
    """
    kind, stage = parse_scope(scope)
    limit_n = int(prof["limits"]["handoff_max_per_stage_round"])
    if kind == "supervisor":
        folder = Path(prof["paths"]["state_dir"]) / "runs" / key
        archived = files_with_prefix(folder, "handoff-")
        current = [folder / "handoff.md"] if (folder / "handoff.md").exists() else []
        return {"path": folder / "handoff.md", "chain": len(archived), "limit": False, "round": None,
                "existing": archived, "guard": chain_guard(prof, current + archived)}
    data = state_mod.read(prof, key)
    if kind == "runner":
        folder = Path(prof["paths"]["state_dir"]) / "handoffs" / key
        existing = files_with_prefix(folder, "runner-w")
        return {"path": folder / f"runner-w{len(existing) + 1}.md", "chain": len(existing), "limit": False,
                "round": None, "existing": existing, "guard": chain_guard(prof, existing)}
    if followup:
        if round_:
            raise state_mod.StateError("--round 와 --followup 은 함께 쓰지 않는다")
        round_ = followup_round(data, stage, followup)
    round_ = round_ or role_round(data, stage)
    if not ROUND_RE.match(round_):
        raise state_mod.StateError(f"round 꼴은 <k> 또는 <k>c<j> · <k>s<j> · <k>g<j> · <k>r<j> 다: {round_!r}")
    existing = role_files(data, stage, round_)
    folder = Path(data.get("work_dir") or prof["paths"]["work_dir"]) / "handoffs"
    return {"path": folder / f"{stage}-{round_}-h{len(existing) + 1}.md", "chain": len(existing),
            "limit": len(existing) >= limit_n, "round": round_, "existing": existing}


def rotate_supervisor(prof: dict, run: str) -> Path | None:
    """감독 인계 파일을 덮기 전에 옛 파일을 handoff-<시각>.md 로 옮긴다. 옮긴 경로 또는 None."""
    path = Path(prof["paths"]["state_dir"]) / "runs" / run / "handoff.md"
    if not path.exists():
        return None
    stamp = state_mod.now(prof).strftime("%Y%m%dT%H%M%S")
    target = path.with_name(f"handoff-{stamp}.md")
    n = 1
    while target.exists():
        n += 1
        target = path.with_name(f"handoff-{stamp}-{n}.md")
    path.rename(target)
    return target


def parse_role_file(path: str | Path) -> tuple[str, str, int] | None:
    """<stage>-<round>-h<m>.md → (stage, round, m)."""
    m = ROLE_FILE_RE.match(Path(path).name)
    return (m.group(1), m.group(2), int(m.group(3))) if m else None


def check(path: str | Path) -> list[str]:
    return handoff_contract.validate(Path(path).read_text(encoding="utf-8"))
