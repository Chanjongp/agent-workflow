"""런타임 중립 단계 역할 원본과 CLI 역할의 인스턴스 경로."""

from __future__ import annotations

import re
from pathlib import Path

from . import frontmatter, profile

ROLE_FIELDS = ("name", "description", "stage", "tier", "skill", "capabilities")


def instance_path(prof: dict, runtime: str, instance: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", instance):
        raise ValueError(f"instance 이름 꼴이 아니다: {instance}")
    return Path(prof["paths"]["state_dir"]) / "runtime" / runtime / "instances" / f"{instance}.json"


def instance_runtime(prof: dict, instance: str) -> str | None:
    """재개와 같은 이름의 재시도는 이미 시작한 런타임에 보낸다."""
    matches = [rt for rt in dict.fromkeys(prof["runtime"]["targets"]) if instance_path(prof, rt, instance).is_file()]
    if len(matches) > 1:
        raise ValueError("여러 런타임에 같은 인스턴스가 있다. --runtime 으로 지정한다")
    return matches[0] if matches else None


def read_roles(roles_dir: Path) -> tuple[list[dict], list[str]]:
    roles, bad = [], []
    for source in sorted(Path(roles_dir).glob("*.md")):
        if source.name == "README.md":
            continue
        try:
            data, body = frontmatter.split(source.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            bad.append(f"bad-role:{source.name}:{exc}")
            continue
        missing = [key for key in ROLE_FIELDS if not data.get(key)]
        if missing:
            bad.append(f"bad-role:{source.name}:필드 없음 {'/'.join(missing)}")
            continue
        if data["name"] != source.stem:
            bad.append(f"bad-role:{source.name}:name 이 파일 이름과 다르다")
            continue
        if data["tier"] not in profile.DEFAULTS["models"]:
            bad.append(f"bad-role:{source.name}:모르는 등급 {data['tier']}")
            continue
        capabilities = data["capabilities"]
        if isinstance(capabilities, str):
            capabilities = [capabilities]
        if not isinstance(capabilities, list) or not all(isinstance(cap, str) for cap in capabilities):
            bad.append(f"bad-role:{source.name}:capabilities 가 이름 목록이 아니다")
            continue
        roles.append({**data, "capabilities": capabilities, "body": body, "source": source})
    return roles, bad
