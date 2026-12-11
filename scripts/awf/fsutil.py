"""원자적 쓰기 · 잠금 · ID 할당. inline 오케스트레이터 · local 트래커가 같이 쓴다.

- 쓰기는 같은 폴더의 임시 파일 → fsync → os.replace. 읽는 쪽은 잠그지 않는다.
- 잠금은 `<파일>.lock` 에 fcntl.flock(LOCK_EX). 잠금 파일은 지우지 않는다(지우면 다른 프로세스가 다른 inode 를 잠근다).
- ID 는 `<seq 폴더>/<종류>` 파일의 숫자를 잠금 안에서 1 올려 받는다.
"""

from __future__ import annotations

import contextlib
import datetime
import fcntl
import json
import os
import secrets
import time
from pathlib import Path
from typing import Callable, Iterator

LOCK_TIMEOUT = 10.0
LOCK_POLL = 0.05


class LockTimeout(RuntimeError):
    """잠금을 시간 안에 잡지 못했다. CLI 는 종료 1 · ERROR=lock-timeout 으로 낸다."""

    code = 1
    error = "lock-timeout"

    @property
    def reason(self) -> str:
        return str(self)


def now_iso() -> str:
    """시간대가 붙은 지금 시각(초 단위)."""
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def atomic_write(path: str | os.PathLike, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_json(path: str | os.PathLike, data) -> None:
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def read_json(path: str | os.PathLike):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def create_exclusive(path: str | os.PathLike, text: str) -> None:
    """새 파일을 만든다. 이미 있으면 FileExistsError(같은 ID 를 덮지 않는다)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())


def append_line(path: str | os.PathLike, line: str) -> None:
    """줄 하나를 O_APPEND 로 한 번에 더한다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (line.rstrip("\n") + "\n").encode("utf-8")
    fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o644)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


@contextlib.contextmanager
def file_lock(path: str | os.PathLike, timeout: float = LOCK_TIMEOUT) -> Iterator[None]:
    """`<path>.lock` 을 배타 잠금한다. timeout 안에 못 잡으면 LockTimeout."""
    lock_path = Path(str(path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LockTimeout(f"잠금을 {timeout:.0f}초 안에 잡지 못했다: {lock_path}")
                time.sleep(LOCK_POLL)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def next_number(seq_dir: str | os.PathLike, kind: str, scan: Callable[[], int] | None = None) -> int:
    """`<seq_dir>/<kind>` 의 숫자를 1 올려 돌려준다. 파일이 없으면 scan() 의 최대값에서 시작한다."""
    seq_path = Path(seq_dir) / kind
    with file_lock(seq_path):
        try:
            last = int(seq_path.read_text(encoding="utf-8").strip() or 0)
        except FileNotFoundError:
            last = scan() if scan else 0
        value = last + 1
        atomic_write(seq_path, f"{value}\n")
    return value
