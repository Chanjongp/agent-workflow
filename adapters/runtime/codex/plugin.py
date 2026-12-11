"""codex 런타임: 이 워크플로가 플러그인으로 설치되어 있는지 찾는다(ADR 0021).

core 는 `awf.plugins` 가 이 파일의 `installs()` 를 부른다. Codex 전용 경로 · 키는 이 파일에만 쓴다.

- 설정 폴더: 환경 변수 `CODEX_HOME`, 없으면 `~/.codex`.
- 설치 기록: `<설정 폴더>/config.toml` 의 `[plugins."<플러그인>@<마켓플레이스>"]`. `enabled = false` 만 뺀다.
- Codex 플러그인은 사용자 단위라 모든 프로젝트에 쓰인다(codex-cli 0.177.1 실측: `plugin add` 에 범위 선택이 없다).
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path


def config_dir(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    value = env.get("CODEX_HOME")
    return Path(value).expanduser() if value else Path.home() / ".codex"


def installs(target: str | os.PathLike, plugin: str, env: dict | None = None) -> list[str]:
    """켜져 있는 `<plugin>@*` 설치. 각 값은 `<플러그인 ID>(scope=user)`. target 은 범위가 없어 쓰지 않는다."""
    try:
        data = tomllib.loads((config_dir(env) / "config.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    plugins = data.get("plugins")
    if not isinstance(plugins, dict):
        return []
    return [f"{pid}(scope=user)" for pid, conf in sorted(plugins.items())
            if pid.split("@", 1)[0] == plugin and not (isinstance(conf, dict) and conf.get("enabled") is False)]
