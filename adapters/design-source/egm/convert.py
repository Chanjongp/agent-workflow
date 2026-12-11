"""egm 설계 원본 → spec/v1 초안. 대응표와 규칙: 같은 폴더 README.md

사용: `convert(text) -> (spec_markdown, questions)`. questions 는 decision/v1 `Q-n` 질문 줄 목록이다.
`aw design convert --from egm <원본> -o <초안>` 이 이 파일을 경로로 불러 쓴다.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from awf import specdraft  # noqa: E402

SOURCE = "egm"
OPEN_KEY = "_open"

# 원본 절 제목(정규화) → spec 절 키. spec 절 키와 style pack 제목은 specdraft.base_table() 이 받는다.
HEADINGS = {
    "overview": "overview",
    "the problem": "problem",
    "problem statement": "problem",
    "goals": "goals",
    "non-goals": "non_goals",
    "open questions": OPEN_KEY,
    "critical user journeys": "flows",
    "cujs": "flows",
    "technical plan": "tech_plan",
    "architecture": "tech_plan",
    "alternatives considered": "alternatives",
    "non-functional requirements": "nfr",
    "acceptance criteria": "acceptance",
    "boundaries": "boundaries",
    "decisions needed": "decisions",
    "decided": "decided",
    "glossary": "terms",
}

# 명세에 옮기지 않는 절(파일 단위 구현 상세 · 검증 계획 · 참고 자료). spec/v1 규칙 2.
DROP = {"detailed implementation plan", "implementation plan", "verification plan", "additional resources",
        "future improvements"}
DROP_SUB = DROP | {"target files to create/modify"}
# 원본 꼬리의 생성 도구 표기 줄.
PROVENANCE = re.compile(r"^\s*\*Drafted with .*\*\s*$")


def _table() -> dict[str, str]:
    table = specdraft.base_table()
    table.update(HEADINGS)
    return table


def convert(text: str, *, today: str | None = None) -> tuple[str, list[str]]:
    src = specdraft.split_source(text, _table(), drop=DROP, drop_sub=DROP_SUB, extra_line_res=[PROVENANCE])
    # 제목 아래 머리 줄(작성자 · 상태 · 날짜, 승인 전 연결 줄)은 옮기지 않는다. 작성자는 사람 이름이다.
    src.preamble = ""
    q = specdraft.Questions()
    if OPEN_KEY in src.sections:
        open_text = src.sections.pop(OPEN_KEY)
        if "decisions" in src.sections:
            for line in open_text.splitlines():
                m = specdraft.BULLET_RE.match(line.strip())
                if m and not line.startswith((" ", "\t")) and m.group(1).strip() and not specdraft.is_none_text(m.group(1)):
                    specdraft.open_question(q, m.group(1).strip())
        else:
            # 결정 필요 표가 없으면 열린 질문 절이 그 자리다. 비어 있으면 열린 질문이 없다는 뜻이다.
            src.sections["decisions"] = open_text or "없음"
    return specdraft.assemble(src, source=SOURCE, today=today, q=q)
