"""ledger/v1 검증기. 계약: contracts/ledger/v1/README.md

파일 하나에 아래 셋 중 하나 이상이 있어야 한다. 있는 것만 검사한다.
- 단계 기록 표: 열 time · stage · status · summary · writes · next
- drift 결과 표: 열 doc · verdict · rationale · trace · action (선택 decision · step · diff · recorded)
- drift 칸: frontmatter 의 code_sync · code_checked · code_ref · code_note (선택 code_anchors · code_live)
"""

from __future__ import annotations

import datetime
import re

from .. import markdown, style
from ._common import pii_errors, split_doc
from .stage_report import STATUSES as REPORT_STATUSES
from .state import STAGES

STAGE_COLUMNS = ["time", "stage", "status", "summary", "writes", "next"]
STAGE_STATUSES = {"start", *REPORT_STATUSES}
DRIFT_REQUIRED = ["doc", "verdict", "rationale", "trace", "action"]
VERDICTS = ["code-drift", "ledger-behind", "retire", "pending", "unverifiable", "synced"]  # 나쁜 것부터
IMMEDIATE = {"synced", "pending", "unverifiable"}
RECORDED = {"auto", "chosen", "held"}
NO_TRACE = {"none", "unverified", "-"}
DRIFT_FIELDS = {"code_sync", "code_checked", "code_ref", "code_note", "code_anchors", "code_live"}

TIME_RE = re.compile(r"^(?:[0-9]{4}-)?[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}$")
WRITE_RE = re.compile(r"^\S.* · (body|record|change) · \S.*$")
SPECIAL_RE = re.compile(r"^(verify n/a|checks skipped)(?: — (.*))?$")
DOC_RE = re.compile(r"^(SPEC|ADR|CIR)-[0-9]{4}\b")
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
LEAD_COMMENTS_RE = re.compile(r"\A(?:[ \t]*<!--.*?-->[ \t]*\n)+(?=---[ \t]*\n)", re.S)


def validate(text: str) -> list[str]:
    data, body, errors = split_doc(LEAD_COMMENTS_RE.sub("", text, count=1))
    found = False
    if any(k.startswith("code_") for k in data):
        found = True
        errors += validate_drift_fields(data)
    for header, rows in markdown.tables(body):
        keys = _keys(header)
        if "verdict" in keys:
            found = True
            errors += _drift_table(keys, header, rows)
        elif "time" in keys:
            if "stage" not in keys and "step" in keys:
                keys = ["stage" if k == "step" else k for k in keys]
            found = True
            errors += _stage_table(keys, header, rows)
    if not found:
        errors.append("단계 기록 표 · drift 결과 표 · drift 칸 중 어느 것도 없다")
    errors += pii_errors(text)
    return errors


def _keys(header: list[str]) -> list[str]:
    aliases = style.column_aliases(contract="ledger")
    return [aliases.get(markdown.normalize_title(h), markdown.normalize_title(h)) for h in header]


def _rows(keys: list[str], header: list[str], rows: list[dict]) -> list[dict[str, str]]:
    norm = [markdown.normalize_title(h) for h in header]
    return [{keys[i]: row.get(norm[i], "") for i in range(len(header))} for row in rows]


def _stage_table(keys: list[str], header: list[str], rows: list[dict]) -> list[str]:
    missing = [k for k in STAGE_COLUMNS if k not in keys]
    if missing:
        return [f"단계 기록 표에 열 {', '.join(missing)} 가 없다"]
    errors = []
    for n, row in enumerate(_rows(keys, header, rows), start=1):
        where = f"단계 기록 {n}행"
        for col in STAGE_COLUMNS:
            if not row.get(col, "").strip():
                errors.append(f"{where}: {col} 칸이 비어 있다(값이 없으면 - 를 쓴다)")
        if row.get("time") and not TIME_RE.match(row["time"]):
            errors.append(f"{where}: time 은 `YYYY-MM-DD HH:MM` 또는 `MM-DD HH:MM` 이다")
        stage, status = row.get("stage", ""), row.get("status", "")
        if stage and stage not in STAGES:
            errors.append(f"{where}: stage {stage!r} 는 state/v1 단계 값이 아니다")
        if status and status not in STAGE_STATUSES:
            errors.append(f"{where}: status {status!r} 는 {sorted(STAGE_STATUSES)} 밖이다")
        errors += _special_summary(where, stage, row.get("summary", ""))
        errors += _writes(where, row.get("writes", ""))
    return errors


def _special_summary(where: str, stage: str, summary: str) -> list[str]:
    m = SPECIAL_RE.match(summary.strip())
    if not m:
        return []
    errors = []
    want = "verify" if m.group(1) == "verify n/a" else "checks"
    if stage != want:
        errors.append(f"{where}: `{m.group(1)}` 요약은 stage {want} 줄에만 쓴다")
    if not (m.group(2) or "").strip():
        errors.append(f"{where}: `{m.group(1)} — <이유>` 로 이유를 쓴다")
    return errors


def _writes(where: str, cell: str) -> list[str]:
    cell = cell.strip()
    if cell in ("", "-", "none"):
        return []
    return [f"{where}: writes 꼴은 `<대상> · <body|record|change> · <위치>`(여럿이면 `; `)다: {part.strip()[:40]}"
            for part in cell.split("; ") if not WRITE_RE.match(part.strip())]


def _drift_table(keys: list[str], header: list[str], rows: list[dict]) -> list[str]:
    missing = [k for k in DRIFT_REQUIRED if k not in keys]
    if missing:
        return [f"drift 결과 표에 열 {', '.join(missing)} 가 없다"]
    errors = []
    for n, row in enumerate(_rows(keys, header, rows), start=1):
        where = f"drift 결과 {n}행"
        doc, verdict = row.get("doc", "").strip(), row.get("verdict", "").strip()
        trace = row.get("trace", "").strip()
        if not DOC_RE.match(doc):
            errors.append(f"{where}: doc 은 SPEC-NNNN · ADR-NNNN · CIR-NNNN 으로 시작한다")
        if verdict not in VERDICTS:
            errors.append(f"{where}: 판정 {verdict!r} 는 6종({' · '.join(VERDICTS)}) 밖이다")
        for col in ("rationale", "trace", "action"):
            if not row.get(col, "").strip():
                errors.append(f"{where}: {col} 칸이 비어 있다(없으면 none)")
        if verdict == "ledger-behind" and trace.lower() in NO_TRACE:
            errors.append(f"{where}: ledger-behind 는 결정 흔적이 있어야 한다(흔적이 없으면 code-drift)")
        if verdict == "code-drift" and trace and trace.lower() not in NO_TRACE:
            errors.append(f"{where}: code-drift 는 결정 흔적이 없는 차이다(trace 는 none 또는 unverified)")
        if "recorded" in keys:
            rec = row.get("recorded", "").strip()
            if rec not in RECORDED:
                errors.append(f"{where}: recorded 는 auto · chosen · held 중 하나다")
            elif verdict in IMMEDIATE and rec != "auto":
                errors.append(f"{where}: {verdict} 는 바로 기록한다(recorded auto)")
            elif verdict in VERDICTS and verdict not in IMMEDIATE and rec == "auto":
                errors.append(f"{where}: {verdict} 는 사람이 고른 것만 기록한다(chosen 또는 held)")
    return errors


def validate_drift_fields(data: dict) -> list[str]:
    """명세 · ADR · CIR frontmatter 의 drift 칸. 다른 계약 검증기도 부를 수 있다."""
    errors = []
    for key in data:
        if key.startswith("code_") and key not in DRIFT_FIELDS:
            errors.append(f"모르는 drift 칸 {key}")
    sync = data.get("code_sync")
    if sync in (None, ""):
        others = [k for k in ("code_checked", "code_ref", "code_note") if data.get(k) not in (None, "")]
        if others:
            errors.append(f"code_sync 가 비었는데(미점검) {', '.join(others)} 가 있다")
        return errors
    if sync not in VERDICTS:
        errors.append(f"code_sync {sync!r} 는 6종({' · '.join(VERDICTS)}) 밖이다")
    checked = data.get("code_checked")
    try:
        datetime.date.fromisoformat(str(checked))
    except ValueError:
        errors.append("code_checked 는 점검한 날짜(YYYY-MM-DD)다")
    if not SHA_RE.match(str(data.get("code_ref") or "")):
        errors.append("code_ref 는 판정에 쓴 기준 커밋(16진수 7~40자)이다")
    note = data.get("code_note")
    if sync != "synced" and not str(note or "").strip():
        errors.append(f"code_sync {sync} 는 code_note 에 반영되지 않은 결정과 근거를 쓴다")
    anchors = data.get("code_anchors")
    if anchors is not None and not isinstance(anchors, list):
        errors.append("code_anchors 는 목록이다(찾을 이름이 없으면 [none])")
    if isinstance(anchors, list) and "none" in anchors and len(anchors) > 1:
        errors.append("code_anchors 의 none 은 혼자 쓴다")
    live = data.get("code_live")
    if live is not None and not isinstance(live, bool):
        errors.append("code_live 는 true · false 다")
    return errors
