"""agent-workflow 계층 스택 그림의 원본 HTML 을 만든다 (stack-diagram 템플릿 기반)."""
import argparse
import pathlib

parser = argparse.ArgumentParser(description="stack-diagram 템플릿으로 그림 HTML 원본을 만든다.")
parser.add_argument("output", type=pathlib.Path)
parser.add_argument("--template", type=pathlib.Path, required=True)
args = parser.parse_args()

W, H = 1330, 1200
tpl = args.template.read_text(encoding="utf-8")
head = tpl[: tpl.index("</style>")]
head = head.replace('<html lang="en">', '<html lang="ko">')
head = head.replace('--font-body: "Hiragino Sans"', '--font-body: "Apple SD Gothic Neo", "Noto Sans KR", "Hiragino Sans"')
head = head.replace('--font-display: "Geist", "Hiragino Sans"', '--font-display: "Geist", "Apple SD Gothic Neo", "Noto Sans KR", "Hiragino Sans"')
head = head.replace("width: 1000px; height: 540px;", f"width: {W}px; height: {H}px;")
head = head.replace("width:1000px; height:540px;", f"width:{W}px; height:{H}px;")
head = head.replace("<title><!-- TITLE --></title>", "<title>agent-workflow 계층 스택</title>")

CSS = """
.group.gn { border:1.5px solid var(--color-rule-2); background: var(--color-paper-2); }
.group.gn-nested { border:1.2px dashed var(--color-rule-2); }
.group.gn-nested > .g-label { color: var(--color-ink-2); font-weight:600; }
.group.base { border:1.5px solid var(--color-ink-2); background: var(--color-paper-2); }
.group.side { border:1.5px dashed var(--color-accent-soft); background: var(--color-accent-tint); }
.rail { position:absolute; width:140px; }
.rail .id { font-family: var(--font-display); font-size:22px; font-weight:800; color: var(--color-accent); line-height:1; }
.rail.warm .id { color: var(--color-g1-ink); }
.rail.plain .id { color: var(--color-ink-2); font-size:17px; }
.rail .nm { font-family: var(--font-display); font-size:14px; font-weight:700; margin-top:6px; color: var(--color-ink); }
.rail .sk { font-family: var(--font-mono); font-size:10px; color: var(--color-muted); margin-top:6px; letter-spacing:.04em; }
.rail .out { font-family: var(--font-mono); font-size:10px; color: var(--color-accent); margin-top:4px; letter-spacing:.04em; line-height:1.5; }
.rail .cap { font-size:10.5px; color: var(--color-neutral); margin-top:6px; line-height:1.5; }
.tier { position:absolute; font-family: var(--font-mono); font-size:9.5px; letter-spacing:.08em; color: var(--color-muted); }
"""

parts = [head, CSS, "</style>\n</head>\n<body>\n<div class=\"page\">\n"]
parts.append("""
  <header class="head">
    <div>
      <div class="kicker">agent-workflow / docs/diagrams / 2026-12</div>
      <h1>agent-workflow 계층 스택</h1>
    </div>
    <p class="lede">위층은 무엇을 만들지 정하고, 아래층은 어떻게 실행할지 맡는다. 계층 사이는 대화가 아니라 계약(버전 붙은 형식)으로만 넘긴다.</p>
  </header>
  <div class="scroller">
  <div class="canvas">
""")

groups, nodes, edges, rails = [], [], [], []


def group(cls, x, y, w, h, label=""):
    lab = f'<div class="g-label">{label}</div>' if label else ""
    groups.append(f'    <div class="group {cls}" style="left:{x}px; top:{y}px; width:{w}px; height:{h}px;">{lab}</div>')


def node(icon, cx, top, name, role, tile="tile", dark_icon=None):
    if dark_icon:
        img = f'<img class="lt" src="%%ICON_{icon}%%" alt=""><img class="dk" src="%%ICON_{dark_icon}%%" alt="">'
    else:
        img = f'<img src="%%ICON_{icon}%%" alt="">'
    nodes.append(
        f'    <div class="node" style="left:{cx-66}px;top:{top}px">'
        f'<div class="{tile}">{img}</div>'
        f'<div class="name"><span>{name}</span></div><div class="role"><span>{role}</span></div></div>'
    )


def rail(x, y, ident, name, skill="", out="", cap="", cls=""):
    html = f'<div class="id">{ident}</div><div class="nm">{name}</div>'
    if skill:
        html += f'<div class="sk">{skill}</div>'
    if out:
        html += f'<div class="out">{out}</div>'
    if cap:
        html += f'<div class="cap">{cap}</div>'
    rails.append(f'    <div class="rail {cls}" style="left:{x}px;top:{y}px">{html}</div>')


def edge(cls, d, label=None, lx=0, ly=0, anchor="start", accent=False):
    edges.append(f'      <path class="{cls}" d="{d}" marker-end="url(#ar)"/>')
    if label:
        c = "el a" if accent else "el"
        edges.append(f'      <text class="{c}" x="{lx}" y="{ly}" text-anchor="{anchor}">{label}</text>')


# ── 스택 본체: x 220..1130 ──────────────────────────────────────────
BX, BW, BH = 220, 910, 128
CX = [450, 590, 730, 870, 1010]
stack = [
    # (T, id, 이름, 스킬, 내는 계약, 노드들)
    (20, "L1", "설계", "design-intake", "→ spec/v1", [
        ("triage", "설계 판정", "full · none"),
        ("convert", "변환 · 검증", "외부 산출물 → spec"),
        ("number", "번호 · 이동", "SPEC-NNNN · MOVED"),
    ]),
    (184, "L2", "계획", "plan-decompose", "→ work-item/v1", [
        ("split", "단계 분해", "단계 ≥ 2 → 작업 항목"),
        ("actable", "AC · 결정 표 이동", "tracker.hierarchy"),
    ]),
    (348, "L4", "감독", "supervise", "→ gate/v1 · dispatch", [
        ("route", "경로 판단", "standard · direct"),
        ("slot", "판단 슬롯", "judgment_slots 5"),
        ("inbox", "게이트 인박스", "순위 · 질문 묶음"),
        ("mergeq", "머지 대기열", "security → merge"),
        ("watch", "인계 · 생존 감시", "handoff · liveness"),
    ]),
    (512, "L3", "실행 러너", "run-item", "→ dispatch · ledger", [
        ("state", "상태 · 재개", "state/v1 재판정"),
        ("rollback", "되돌림", "rollback_max 2"),
        ("checks", "검사 게이트", "CHECKS"),
        ("review", "리뷰 자동 판정", "R-n 판정표"),
        ("align", "머지 전 정렬", "rebase · 충돌"),
    ]),
    (676, "L3a", "단계 역할", "stage-* · roles/", "→ stage-report/v1", [
        ("analyze", "analyze", "작업 항목 · plan/v1"),
        ("implement", "implement", "코드 · CHECKS"),
        ("ship", "ship", "리뷰 · 커밋 · PR"),
        ("verify", "verify", "AC → SC 검증"),
    ]),
]
for T, ident, name, skill, out, ns in stack:
    group("gb", BX, T, BW, BH)
    rail(BX + 18, T + 16, ident, name, skill, out)
    for (icon, nm, role), cx in zip(ns, CX):
        node(icon, cx, T + 18, nm, role)

# 계층 사이 계약 (아래 = 지시 · 입력, 위 = 보고)
DX, UX = 262, 662
gaps = [
    (148, "spec/v1", None),
    (312, "work-item/v1", None),
    (476, "dispatch 기동 명세", "dispatch 완료 보고 · decision + card"),
    (640, "role-input/v1", "stage-report/v1"),
]
for b, down, up in gaps:
    y1, y2 = b + 4, b + 32
    edge("e", f"M{DX} {y1} V{y2}", down, DX + 10, b + 22, accent=True)
    if up:
        edge("n", f"M{UX} {y2} V{y1}", up, UX + 10, b + 22)
# L4 → L1: design 경로 (L2 를 지나는 세로 통로)
edge("n", "M1100 344 V152", "design 경로", 1092, 254, anchor="end")
# L3a → 어댑터
edge("n dash", "M262 808 V836", "backend · runtime · tracker 호출", 272, 826)

# ── 사람: 왼쪽 세로 기둥 (L1..L4) ─────────────────────────────────
group("ga", 20, 20, 140, 456)
rail(34, 36 + 0, "사람", "", cls="warm")
node("user", 90, 80, "요청 · 설계 승인", "DESIGN 게이트")
node("judge", 90, 366, "게이트 판정", "결정 · 승인 · 보안 · 머지")
edge("e", "M126 110 H216", "설계 승인", 171, 102, anchor="middle", accent=True)
edge("e", "M126 388 H216", "요청 · 판정 답", 171, 380, anchor="middle", accent=True)
edge("n", "M216 404 H126", "gate", 171, 420, anchor="middle")

# ── L5 기록: 오른쪽 세로 기둥 (L1..L3a) ───────────────────────────
group("side", 1170, 20, 140, 784)
rail(1184, 690, "L5", "기록", "record-*")
LX = 1240
node("drift", LX, 58, "drift 판정", "판정 6종")
node("adr", LX, 250, "ADR", "record-adr")
node("cir", LX, 395, "CIR", "구현 뒤 · 확인 먼저")
node("ledger", LX, 540, "ledger/v1", "모든 계약 기록")
edge("n dash", "M1204 88 H1134", "drift", 1169, 80, anchor="middle")
edge("n", "M1134 570 H1204", "ledger", 1169, 562, anchor="middle")

# ── 어댑터 띠 ────────────────────────────────────────────────────
AT = 840
group("gn", 20, AT, 1290, 176)
rail(36, AT + 16, "어댑터", "도구 차이를 숨김", "adapters/", "", "구현 · 대응표", cls="plain")
NT, TT = AT + 12, AT + 52
sub = [
    (190, "오케스트레이터 · backend", [("inline", 268, "inline", "구현 · 서브에이전트"), ("orca", 408, "Orca", "구현 · 별도 워커")]),
    (500, "런타임 · runtime", [("implement", 578, "Claude Code", "구현 · headless"), ("analyze", 718, "Codex", "구현 · headless")]),
    (810, "트래커 · tracker", [("local", 888, "local", "구현 · 마크다운 파일"), ("ship", 1028, "GitHub", "분석 · 수용 기준")]),
]
for x, lab, ns in sub:
    group("gn-nested", x, NT, 296, 152, lab)
    for icon, cx, nm, role in ns:
        node(icon, cx, TT, nm, role)
group("gn-nested", 1120, NT, 176, 152, "설계 원본")
node("design", 1208, TT, "EGM · PRD", "변환기 → L1")

# ── 기반: 가로 공통 ─────────────────────────────────────────────
FT = 1052
group("base", 20, FT, 1290, 128)
rail(36, FT + 16, "가로 공통", "모든 계층이 쓴다", "", "", "설정 · 상태 · 인계 · 가드 · 문체", cls="plain")
for (icon, nm, role), cx in zip([
    ("profile", "profile/v1", "프로젝트 값 한곳"),
    ("state", "state/v1", "상태 · Run · 게이트"),
    ("handoff", "handoff/v1", "컨텍스트 40% 인계"),
    ("guard", "guard-policy/v1", "역할별 허용표"),
    ("style", "style pack", "ko-ste-lite"),
], [300, 500, 700, 900, 1100]):
    node(icon, cx, FT + 18, nm, role)

parts.append("    <!-- GROUPS -->\n" + "\n".join(groups) + "\n")
parts.append("    <!-- RAILS -->\n" + "\n".join(rails) + "\n")
parts.append(f"""    <!-- EDGES -->
    <svg class="edges" viewBox="0 0 {W} {H}" aria-hidden="true">
      <defs>
        <marker id="ar" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" fill="context-stroke"/>
        </marker>
      </defs>
{chr(10).join(edges)}
    </svg>
""")
parts.append("    <!-- NODES -->\n" + "\n".join(nodes) + "\n")
parts.append("""
  </div>
  </div>

  <div class="legend">
    <span><span class="sw"></span>아래로 넘기는 계약 (지시 · 입력)</span>
    <span><span class="sw n"></span>위로 올리는 보고</span>
    <span><span class="sw n dash"></span>어댑터 호출 · drift 되먹임</span>
  </div>

  <div class="foot">
    <span>agent-workflow · 계층은 위에서 아래로: 의도 → 산출물 → 조율 → 실행 → 도구 → 기반</span>
    <span>icons: Lucide · made with <a href="https://github.com/caru-ini/stack-diagram" target="_blank" rel="noopener">stack-diagram</a> · <a href="../../THIRD_PARTY_NOTICES.md">외부 자산 고지</a></span>
  </div>

</div>
</body>
</html>
""")
args.output.write_text("".join(parts), encoding="utf-8")
print("wrote", args.output)
