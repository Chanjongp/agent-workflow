"""ledger/v1 단계 기록 표와 drift 판정 순위. 계약: contracts/ledger/v1/README.md

- 단계 기록: <work_dir>/ledger.md 의 표 | time | stage | status | summary | writes | next |.
  표 줄은 덧붙이기만 한다. 표 앞의 머리 목록(item · workspace · branch · change · verified_sha · state)은
  줄을 더할 때마다 상태의 최신 값으로 다시 쓴다.
- pick_verdict: drift 판정 여럿 중 가장 나쁜 것 하나(L5 가 쓴다).
"""

from __future__ import annotations

from pathlib import Path

from . import markdown
from . import state as state_mod
from .contracts import ledger as ledger_contract

TABLE_HEAD = "| time | stage | status | summary | writes | next |\n| --- | --- | --- | --- | --- | --- |"
VERDICTS = ledger_contract.VERDICTS  # 나쁜 것부터


def pick_verdict(verdicts: list[str]) -> str:
    """판정 6종 중 순위가 가장 나쁜 것. 모르는 판정이나 빈 목록이면 ValueError."""
    values = [v.strip() for v in verdicts if v and v.strip()]
    if not values:
        raise ValueError("판정이 없다")
    unknown = [v for v in values if v not in VERDICTS]
    if unknown:
        raise ValueError(f"모르는 판정 {unknown}(6종: {' · '.join(VERDICTS)})")
    return min(values, key=VERDICTS.index)


def path_of(data: dict) -> Path:
    if data.get("ledger"):
        return Path(data["ledger"])
    return Path(data["work_dir"]) / "ledger.md" if data.get("work_dir") else Path("ledger.md")


def cell(value) -> str:
    text = " ".join(str(value if value is not None else "").split())
    return text.replace("|", "\\|") or "-"


def writes_cell(writes) -> str:
    if isinstance(writes, (list, tuple)):
        parts = [" ".join(str(w).split()) for w in writes if str(w).strip()]
        if not parts or parts == ["none"]:
            return "none" if parts else "-"
        writes = "; ".join(p[2:] if p.startswith("- ") else p for p in parts)
    return cell(writes)


def _head(prof: dict, data: dict) -> str:
    title = f"# ledger — {data['key']}" + (f" {data['item_title']}" if data.get("item_title") else "")
    items = []
    if data.get("item_id"):
        items.append(f"- item: {data['item_id']}")
    for field in ("workspace", "branch"):
        if data.get(field):
            items.append(f"- {field}: {data[field]}")
    if data.get("change_ref"):
        rel = f" ({data['link_relation']})" if data.get("link_relation") else ""
        items.append(f"- change: {data['change_ref']}{rel}")
    if data.get("verified_sha"):
        items.append(f"- verified_sha: {data['verified_sha']}")
    items.append(f"- state: {state_mod.path_for(prof, data['key'])}")
    return title + "\n\n" + "\n".join(items)


def row_text(prof: dict, *, stage: str, status: str, summary: str, writes="-", next_step: str = "-") -> str:
    stamp = state_mod.now(prof).strftime("%Y-%m-%d %H:%M")
    cells = [stamp, cell(stage), cell(status), cell(summary), writes_cell(writes), cell(next_step)]
    return "| " + " | ".join(cells) + " |"


def append_row(prof: dict, data: dict, *, stage: str, status: str, summary: str, writes="-",
               next_step: str = "-") -> Path:
    """상태 사전 data 의 ledger 에 한 줄을 더한다. 상태 파일은 고치지 않는다."""
    row = row_text(prof, stage=stage, status=status, summary=summary, writes=writes, next_step=next_step)
    errors = ledger_contract.validate(TABLE_HEAD + "\n" + row + "\n")
    if errors:
        raise state_mod.StateError("ledger 줄 검증 실패(쓰지 않았다):\n" + "\n".join(f"  - {e}" for e in errors))
    path = path_of(data)
    with state_mod.locked(path):
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        start = next((i for i, line in enumerate(lines) if line.lstrip().startswith("|")), None)
        table = lines[start:] if start is not None else TABLE_HEAD.splitlines()
        while table and not table[-1].strip():
            table.pop()
        text = _head(prof, data) + "\n\n" + "\n".join(table + [row]) + "\n"
        state_mod.atomic_write(path, text)
    return path


def add(prof: dict, key: str, *, stage: str, status: str, summary: str, writes="-", next_step: str = "-",
        run_key: str | None = None) -> Path:
    data = state_mod.read(prof, key)
    if run_key and data.get("owner") and data["owner"].get("run_key") != run_key:
        raise state_mod.StateError(f"다른 실행({data['owner'].get('run_key')})이 {key} 를 쥐고 있다", 3)
    if not data.get("ledger") and not data.get("work_dir"):
        data["ledger"] = str(Path(prof["paths"]["work_dir"]) / "ledger.md")
    path = append_row(prof, data, stage=stage, status=status, summary=summary, writes=writes, next_step=next_step)
    if state_mod.read(prof, key).get("ledger") != str(path):
        state_mod.set_values(prof, key, [("ledger", str(path))])
    return path


def rows(path: Path) -> list[dict]:
    """단계 기록 표의 줄들(머리 · 구분 줄 제외). 열 키: time · stage · status · summary · writes · next."""
    if not path.exists():
        return []
    keys = ["time", "stage", "status", "summary", "writes", "next"]
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = markdown.split_row(line)
        if len(cells) != len(keys) or cells[0] == "time" or set(cells[0]) <= {"-", ":"}:
            continue
        out.append(dict(zip(keys, cells)))
    return out


def show(prof: dict, key: str) -> str:
    path = path_of(state_mod.read(prof, key))
    if not path.exists():
        raise state_mod.StateError(f"ledger 가 없다: {path}", 1)
    return path.read_text(encoding="utf-8")
