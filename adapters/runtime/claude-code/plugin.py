"""claude-code 런타임: 이 워크플로가 플러그인으로 설치되어 있는지 찾는다(ADR 0021).

core 는 `awf.plugins` 가 이 파일의 `installs()` 를 부른다. Claude Code 전용 경로 · 파일 이름은 이 파일에만 쓴다.

- 설정 폴더: 환경 변수 `CLAUDE_CONFIG_DIR`, 없으면 `~/.claude`.
- 설치 기록: `<설정 폴더>/plugins/installed_plugins.json` 의 `plugins["<플러그인>@<마켓플레이스>"]` 목록.
  항목의 `scope` 가 `user` 면 모든 프로젝트, `project` · `local` 이면 `projectPath` 프로젝트에만 쓰인다.
- 켜짐: `enabledPlugins` 를 사용자 → 프로젝트 → 개인 설정 순서로 읽어 마지막 값을 쓴다. 명시적으로 끈 것만 뺀다.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def config_dir(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    value = env.get("CLAUDE_CONFIG_DIR")
    return Path(value).expanduser() if value else Path.home() / ".claude"


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _same(a: str | os.PathLike, b: Path) -> bool:
    try:
        return Path(a).expanduser().resolve() == b.resolve()
    except (OSError, RuntimeError):
        return False


def _enabled(plugin_id: str, target: Path, cfg: Path) -> bool:
    value = None
    for settings in (cfg / "settings.json", target / ".claude" / "settings.json",
                     target / ".claude" / "settings.local.json"):
        enabled = _read_json(settings).get("enabledPlugins")
        if isinstance(enabled, dict) and plugin_id in enabled:
            value = enabled[plugin_id]
    return value is not False


def installs(target: str | os.PathLike, plugin: str, env: dict | None = None) -> list[str]:
    """대상 프로젝트에서 켜져 있는 `<plugin>@*` 설치. 각 값은 `<플러그인 ID>(scope=<범위>)`."""
    target = Path(target).expanduser().resolve()
    cfg = config_dir(env)
    plugins = _read_json(cfg / "plugins" / "installed_plugins.json").get("plugins")
    found: list[str] = []
    if not isinstance(plugins, dict):
        return found
    for plugin_id, entries in sorted(plugins.items()):
        if plugin_id.split("@", 1)[0] != plugin or not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            scope = entry.get("scope", "user")
            if scope != "user" and not _same(entry.get("projectPath") or "", target):
                continue
            if _enabled(plugin_id, target, cfg):
                found.append(f"{plugin_id}(scope={scope})")
    return found
