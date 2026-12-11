"""마크다운 PRD → spec/v1 초안. 대응표와 규칙: 같은 폴더 README.md

사용: `convert(text) -> (spec_markdown, questions)`. questions 는 decision/v1 `Q-n` 질문 줄 목록이다.
`aw design convert --from markdown-prd <원본> -o <초안>` 이 이 파일을 경로로 불러 쓴다.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from awf import specdraft  # noqa: E402

SOURCE = "markdown-prd"

# 원본 절 제목(정규화, 괄호 꼬리는 떼고도 찾는다) → spec 절 키.
HEADINGS = {
    # overview
    "요약": "overview", "summary": "overview", "배경": "overview", "background": "overview",
    "context": "overview", "소개": "overview", "introduction": "overview",
    # problem
    "문제 정의": "problem", "problem statement": "problem", "현재 문제": "problem", "pain points": "problem",
    # goals
    "goals": "goals", "objectives": "goals", "성공 지표": "goals", "success metrics": "goals",
    "요구사항": "goals", "requirements": "goals", "기능 요구사항": "goals", "functional requirements": "goals",
    # non_goals
    "non-goals": "non_goals", "하지 않을 것": "non_goals", "하지 않는 것": "non_goals",
    # boundaries
    "범위 밖": "boundaries", "out of scope": "boundaries", "범위 제외": "boundaries",
    # flows
    "사용자 스토리": "flows", "user stories": "flows", "사용자 흐름": "flows", "user flows": "flows",
    "use cases": "flows", "사용 사례": "flows", "시나리오": "flows",
    # tech_plan
    "기술 설계": "tech_plan", "technical design": "tech_plan", "design": "tech_plan", "설계": "tech_plan",
    "architecture": "tech_plan", "아키텍처": "tech_plan", "데이터 모델": "tech_plan", "data model": "tech_plan",
    # steps
    "마일스톤": "steps", "milestones": "steps", "phases": "steps", "릴리스 계획": "steps", "release plan": "steps",
    # acceptance
    "인수 조건": "acceptance", "acceptance criteria": "acceptance", "완료 조건": "acceptance",
    "definition of done": "acceptance",
    # alternatives
    "대안": "alternatives", "alternatives considered": "alternatives",
    # nfr · risks · terms
    "non-functional requirements": "nfr", "nfr": "nfr", "위험": "risks", "risks and mitigations": "risks",
    "glossary": "terms", "정의": "terms",
    # decisions · decided
    "미결 사항": "decisions", "열린 질문": "decisions", "open questions": "decisions", "확인 필요": "decisions",
    "decisions needed": "decisions",
    "결정 사항": "decided", "decisions made": "decided", "decided": "decided",
}

# 명세에 옮기지 않는 절(구현 · 작업 목록 · 테스트 계획 · 참고 · 이력). spec/v1 규칙 2.
DROP = {"구현", "implementation", "구현 계획", "implementation plan", "작업 목록", "tasks", "테스트 계획",
        "test plan", "참고", "references", "부록", "appendix", "변경 이력", "changelog", "revision history"}
# 제목 아래 머리 줄 중 `키: 값` 꼴(작성자 · 날짜 · 상태). 사람 이름이 들어가므로 옮기지 않는다.
META_LINE = re.compile(r"^\s*(?:[-*]\s+)?\**[^:：\s][^:：]{0,24}\**\s*[:：]")


def _table() -> dict[str, str]:
    table = specdraft.base_table()
    table.update(HEADINGS)
    return table


def convert(text: str, *, today: str | None = None) -> tuple[str, list[str]]:
    src = specdraft.split_source(text, _table(), drop=DROP)
    src.preamble = "\n".join(ln for ln in src.preamble.splitlines() if not META_LINE.match(ln)).strip()
    return specdraft.assemble(src, source=SOURCE, today=today)
