"""decision/v1 검증기. 계약: contracts/decision/v1/README.md

파일 하나에 아래 세 꼴이 섞여 와도 된다.
- 질문 줄: `ID | 질문 | 선택지 | 권장 | 근거 | 선택지별 결과` (줄 머리에 `- ` 허용)
- 답 줄: `ANSWER: D-1: 2 / D-2: 1`
- 기록 표: 결정 필요 표(머리 행 + 구분 행)
"""

from __future__ import annotations

import re

from ._common import keyed_table, pii_errors
from ..markdown import split_row

ID_RE = re.compile(r"^(D-[0-9]+|Q-[0-9]+|R-[0-9]+|DESIGN|UI-[0-9]+)$")
OPTION_RE = re.compile(r"(?:^|\s/\s)([1-9])\)\s*")
OUTCOME_RE = re.compile(r"(?:^|\s/\s)([1-9])\s*→")
R_HEAD_RE = re.compile(r"^\[([a-z]+)/(Major|Minor|Nit)\]\s+\S+\s+—\s+\S")
R_UNCLASSIFIED_RE = re.compile(r"^\[unclassified\]\s+\S")
SPEC_TAIL = "[needs-spec-update]"
DECISION_CELL_RE = re.compile(r"^\S.* — \S.*$")
CLASSES = {"security", "policy", "scope", "defect", "design", "performance", "test",
           "convention", "docs", "format", "nit"}
ANSWER_ITEM_RE = re.compile(r"^(D-[0-9]+|Q-[0-9]+|R-[0-9]+|DESIGN|UI-[0-9]+):\s*(.+)$")
TABLE_COLUMNS = ["id", "question", "options", "recommend", "rationale", "outcomes"]


def parse_options(cell: str) -> list[int]:
    return [int(m.group(1)) for m in OPTION_RE.finditer(cell.strip())]


def validate_question_line(line: str) -> list[str]:
    cells = split_row(line) if line.strip().startswith("|") else [c.strip() for c in _split_pipes(line)]
    if len(cells) != 6:
        return [f"결정 줄은 6칸이어야 한다({len(cells)}칸): {line[:50]}"]
    qid, question, options, recommend, rationale, outcomes = cells
    return validate_question_cells(qid, question, options, recommend, rationale, outcomes)


def validate_question_cells(qid, question, options, recommend, rationale, outcomes) -> list[str]:
    errors: list[str] = []
    where = qid or "?"
    if not ID_RE.match(qid):
        errors.append(f"{where}: ID 는 D-n · Q-n · R-n · DESIGN 이어야 한다")
    elif qid.startswith("UI-"):
        errors.append(f"{where}: UI-n 은 v2 예약이라 v1 에서 쓰지 않는다")
    if SPEC_TAIL in question and (not qid.startswith("D-") or not question.rstrip().endswith(SPEC_TAIL)):
        errors.append(f"{where}: {SPEC_TAIL} 는 D-n 질문 칸 끝에만 붙인다")
    if not question:
        errors.append(f"{where}: 질문이 비어 있다")
    nums = parse_options(options)
    if not (2 <= len(nums) <= 4) or nums != list(range(1, len(nums) + 1)):
        errors.append(f"{where}: 선택지는 `1) … / 2) …` 꼴로 2~4개여야 한다")
    rec = recommend.strip()
    if not re.fullmatch(r"[1-9]", rec):
        errors.append(f"{where}: 권장은 선택지 번호 하나다")
    elif nums and int(rec) not in nums:
        errors.append(f"{where}: 권장 {rec} 가 선택지에 없다")
    if not rationale.strip():
        errors.append(f"{where}: 근거가 비어 있다")
    if outcomes.strip() != "outcome: unstated":
        outs = [int(m.group(1)) for m in OUTCOME_RE.finditer(outcomes.strip())]
        if nums and sorted(outs) != nums:
            errors.append(f"{where}: 선택지별 결과는 `1 → … / 2 → …` 로 선택지마다 하나씩 쓴다(모르면 outcome: unstated)")
    if qid.startswith("R-") and not R_UNCLASSIFIED_RE.match(question):
        m = R_HEAD_RE.match(question)
        if not m:
            errors.append(f"{where}: R 질문은 `[class/severity] <위치> — <요약>` 꼴로 시작한다(러너가 넘길 때 머리가 없으면 [unclassified])")
        elif m.group(1) not in CLASSES:
            errors.append(f"{where}: 모르는 분류 {m.group(1)}")
    if qid == "DESIGN" and "→" not in rationale:
        errors.append("DESIGN: 근거 칸은 `<근거> → <다음 명령>` 꼴이다")
    return errors


def _split_pipes(line: str) -> list[str]:
    # 칸 안의 `\|` 는 글자로 본다.
    parts, buf, i = [], [], 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if line[i] == "|":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(line[i])
        i += 1
    parts.append("".join(buf))
    return parts


QUESTION_HEAD_RE = re.compile(r"^(?:- )?((?:D|Q|R|UI)-[0-9]+|DESIGN) \|")


def is_question_line(line: str) -> bool:
    return bool(QUESTION_HEAD_RE.match(line.strip()))


def parse_question_line(line: str) -> dict | None:
    """질문 줄 → 칸 사전. 6칸이 아니면 None. 꼴 검사는 validate_question_line 이 한다.

    돌려주는 키: id · question · options(안 글 목록) · recommend(번호 또는 None) · rationale · outcomes
    · cls · severity(R 머리가 있을 때) · unclassified · line(원문).
    """
    s = line.strip()
    s = s[2:] if s.startswith("- ") else s
    cells = split_row(s) if s.startswith("|") else [c.strip() for c in _split_pipes(s)]
    if len(cells) != 6:
        return None
    qid, question, options, recommend, rationale, outcomes = cells
    head = R_HEAD_RE.match(question)
    rec = recommend.strip()
    return {
        "id": qid, "question": question, "rationale": rationale, "outcomes": outcomes,
        "options": [re.sub(r"^[1-9]\)\s*", "", part).strip()
                    for part in re.split(r"\s/\s(?=[1-9]\))", options.strip()) if part.strip()],
        "recommend": int(rec) if re.fullmatch(r"[1-9]", rec) else None,
        "cls": head.group(1) if head else None,
        "severity": head.group(2) if head else None,
        "unclassified": bool(R_UNCLASSIFIED_RE.match(question)),
        "line": s,
    }


def parse_answer(text: str) -> tuple[dict[str, str], list[str]]:
    """`D-1: 2 / D-2: 1` → {"D-1": "2", "D-2": "1"}."""
    answers: dict[str, str] = {}
    errors: list[str] = []
    for part in text.split(" / "):
        m = ANSWER_ITEM_RE.match(part.strip())
        if not m:
            errors.append(f"답 꼴이 `ID: n` 이 아니다: {part.strip()[:40]}")
            continue
        if m.group(1) in answers:
            errors.append(f"답에 {m.group(1)} 가 두 번 나온다")
        answers[m.group(1)] = m.group(2).strip()
    return answers, errors


def validate_table(text: str, *, require_decision: bool = False) -> list[str]:
    """결정 필요 표(기록 꼴). `없음` 한 줄이면 통과."""
    if text.strip() in ("없음", "none"):
        return []
    found = keyed_table(text, TABLE_COLUMNS)
    if found is None:
        return ["결정 필요 표가 없거나 열(ID · 질문 · 선택지 · 권장 · 근거 · 선택지별 결과)이 모자란다"]
    keys, rows = found
    errors: list[str] = []
    if require_decision and "decision" not in keys:
        errors.append("결정 필요 표에 decision 열이 없다")
    seen = set()
    for row in rows:
        qid = row.get("id", "")
        if qid in seen:
            errors.append(f"{qid}: 결정 표에 두 번 나온다")
        seen.add(qid)
        errors += validate_question_cells(qid, row.get("question", ""), row.get("options", ""),
                                          row.get("recommend", ""), row.get("rationale", ""), row.get("outcomes", ""))
        cell = row.get("decision", "").strip()
        if cell and cell != "-" and not DECISION_CELL_RE.match(cell):
            errors.append(f"{qid}: decision 칸은 `<답> — <출처>` 꼴이다(정하기 전이면 비워 둔다)")
    return errors


def validate(text: str) -> list[str]:
    errors: list[str] = []
    lines = text.splitlines()
    table_lines: list[str] = []
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("<!--"):
            continue
        if s.startswith("|"):
            table_lines.append(s)
            continue
        if s.startswith("ANSWER:"):
            errors += parse_answer(s[len("ANSWER:"):].strip())[1]
            continue
        row = s[2:] if s.startswith("- ") else s
        errors += validate_question_line(row)
    if table_lines:
        errors += validate_table("\n".join(table_lines))
    if not any(line.strip() and not line.strip().startswith(("#", "<!--")) for line in lines):
        errors.append("결정 줄 · 답 · 표가 하나도 없다")
    errors += pii_errors(text)
    return errors
