"""할 일 목록 저장소. 할 일은 JSON 파일 하나에 목록으로 저장한다."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Todo:
    id: int
    title: str
    done: bool = False


class TodoStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _load(self) -> list[Todo]:
        if not self.path.exists():
            return []
        return [Todo(**row) for row in json.loads(self.path.read_text(encoding="utf-8"))]

    def _save(self, todos: list[Todo]) -> None:
        self.path.write_text(json.dumps([asdict(t) for t in todos], ensure_ascii=False, indent=2), encoding="utf-8")

    def add(self, title: str) -> Todo:
        todos = self._load()
        todo = Todo(id=max((t.id for t in todos), default=0) + 1, title=title)
        todos.append(todo)
        self._save(todos)
        return todo

    def list(self, include_done: bool = True) -> list[Todo]:
        return [t for t in self._load() if include_done or not t.done]

    def complete(self, todo_id: int) -> Todo:
        todos = self._load()
        for t in todos:
            if t.id == todo_id:
                t.done = True
                self._save(todos)
                return t
        raise KeyError(todo_id)
