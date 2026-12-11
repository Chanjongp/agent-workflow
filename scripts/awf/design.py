"""설계 원본 → spec/v1 초안 변환(L1). 어댑터: adapters/design-source/<이름>/convert.py

어댑터 폴더 이름에 하이픈이 있어 import 문으로 부를 수 없으므로 경로로 불러온다.
core 는 어댑터를 이름으로 고르기만 한다.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

from . import REPO_ROOT, docedit, fsutil
from .contracts import spec as spec_contract

SOURCES_DIR = REPO_ROOT / "adapters" / "design-source"
ENTRY = "convert.py"
_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class DesignError(ValueError):
    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


def names() -> list[str]:
    if not SOURCES_DIR.is_dir():
        return []
    return sorted(p.name for p in SOURCES_DIR.iterdir() if (p / ENTRY).is_file())


def load(name: str) -> ModuleType:
    if not _NAME_RE.match(name or ""):
        raise DesignError(f"설계 원본 이름 꼴이 아니다: {name}")
    path = SOURCES_DIR / name / ENTRY
    if not path.is_file():
        raise DesignError(f"설계 원본 어댑터 {name} 가 없다(있는 것: {', '.join(names()) or '없음'})")
    module_name = f"awf_design_source_{name.replace('-', '_')}"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


def convert_text(name: str, text: str, *, source_ref: str | None = None, today: str | None = None
                 ) -> tuple[str, list[str], list[str]]:
    """(spec 초안, Q-n 질문 줄, 검증 오류)."""
    module = load(name)
    spec_text, questions = module.convert(text, today=today)
    if source_ref:
        try:
            spec_text = docedit.set_key(spec_text, "source_ref", source_ref)
        except docedit.DocError:
            pass
    return spec_text, list(questions), spec_contract.validate(spec_text)


def convert_file(name: str, src: str | Path, out: str | Path, *, force: bool = False, today: str | None = None) -> dict:
    src, out = Path(src).expanduser(), Path(out).expanduser()
    if not src.is_file():
        raise DesignError(f"설계 원본 파일이 없다: {src}")
    if out.exists() and not force:
        raise DesignError(f"초안 파일이 이미 있다(사람이 고친 내용을 덮지 않는다. 덮으려면 --force): {out}", 3)
    spec_text, questions, errors = convert_text(name, src.read_text(encoding="utf-8"), source_ref=src.name, today=today)
    fsutil.atomic_write(out, spec_text)
    return {"spec": str(out), "questions": questions, "errors": errors}
