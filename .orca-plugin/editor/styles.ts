// Orca가 프레임의 테마와 글꼴을 바꾸면 열어 둔 보드도 함께 바뀐다.
export const STYLE = `
:root {
  color-scheme: light;
  --bg: var(--orca-background, #f7f8fa);
  --ink: var(--orca-foreground, #1b2331);
  --paper: color-mix(in srgb, var(--orca-card, white) 94%, white);
  --dim: color-mix(in srgb, var(--ink) 70%, var(--bg));
  --line: color-mix(in srgb, var(--ink) 14%, var(--paper));
  --thin: color-mix(in srgb, var(--ink) 9%, var(--paper));
  --soft: color-mix(in srgb, var(--ink) 4%, var(--paper));
  --accent: #006c61;
  --blue: #215db9;
  --cyan: #00657e;
  --green: #127449;
  --amber: #915100;
  --red: #b92b39;
  --slate: #505f7b;
  --radius: clamp(8px, var(--orca-radius, 10px), 12px);
  --mono: var(--orca-font-mono, ui-monospace, monospace);
}
:root.dark {
  color-scheme: dark;
  --paper: color-mix(in srgb, var(--bg) 96%, var(--ink));
  --accent: #66debf;
  --blue: #91baff;
  --cyan: #74d6ed;
  --green: #80dcad;
  --amber: #f6be70;
  --red: #ff9299;
  --slate: #bdc8dc;
}
* { box-sizing: border-box; min-width: 0; }
[hidden] { display: none !important; }
:empty.updated, :empty.muted, .compact { display: none; }
.sr { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 14px/1.5 var(--orca-font-sans, system-ui, sans-serif);
  font-variant-numeric: tabular-nums; overflow-wrap: anywhere; word-break: keep-all; }
.wrap { max-width: 1680px; margin: auto; padding: 0 clamp(14px, 2.2vw, 36px) 28px; }
h1, h2 { display: flex; align-items: center; gap: 8px; margin: 0; letter-spacing: -.025em; font-weight: 660; }
h1 { font-size: 20px; } h2 { font-size: 16px; }
.muted, .meta, .updated, .ltags, .legend, .lfoot, .hint { color: var(--dim); font-size: 12px; }
.mono { font: 12px/1.5 var(--mono); }
svg { flex: none; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
button, select { max-width: 100%; min-height: 34px; padding: 5px 11px; font: inherit; font-size: 13px; font-weight: 550;
  color: var(--ink); background: var(--paper); border: 1px solid var(--line); border-radius: 7px; cursor: pointer; }
button { display: inline-flex; align-items: center; justify-content: center; gap: 7px; }
button:disabled { opacity: .55; cursor: default; }
button:focus-visible, select:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
@media (hover: hover) {
  button:hover:enabled, select:hover { border-color: var(--dim); }
  tbody:hover .request, .data tbody tr:hover { background: var(--soft); }
}
@media (prefers-reduced-motion: no-preference) {
  button, select, .disclose svg { transition: background-color 150ms, color 150ms, border-color 150ms, transform 150ms; }
  button:active:enabled { transform: scale(.98); transition-duration: 90ms; }
  @media (hover: hover) { .lcard:hover { transform: translateY(-2px); } }
  .refresh[aria-busy=true] svg { animation: spin .95s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
}

/* 프로젝트와 보기 */
.top, .project, .sync, .run-bar, .view-switch, .filters, .lbar, .card-head, .foot, .meta, .legend, .path {
  display: flex; align-items: center; flex-wrap: wrap; gap: 8px;
}
.top { gap: 12px 24px; padding: 18px 0; }
.project { flex-wrap: nowrap; gap: 10px; }
.project svg { color: var(--accent); stroke-width: 2; }
.sync, .back, .legend, .filters, .lname .mono, .badge { margin-left: auto; }
.sync { gap: 14px; }
.refresh { min-width: 96px; }
.view-switch { padding: 3px; border: 1px solid var(--thin); border-radius: 10px; background: var(--soft); gap: 2px; }
.view-switch button, .filters button { color: var(--dim); background: transparent; border-color: transparent; min-height: 30px; }
.view-switch button[aria-pressed=true], .filters button[aria-pressed=true] {
  color: var(--ink); background: var(--paper); border-color: var(--line); box-shadow: 0 1px 3px #0001;
}
.view-switch button[aria-pressed=true] svg { color: var(--accent); }
.run-bar { gap: 10px 16px; margin-bottom: 18px; }
.run-bar select { width: min(100%, 340px); }
.run-bar .muted:first-of-type { flex: 1 1 200px; }
.errors, .empty { margin-bottom: 12px; border: 1px solid var(--line); border-radius: var(--radius); padding: 14px 16px; }
.errors { border-color: color-mix(in srgb, var(--red) 55%, transparent); background: color-mix(in srgb, var(--red) 6%, var(--paper)); }
.errors ul, .gates ul { margin: 4px 0 0; padding-left: 18px; }
.empty { display: flex; align-items: center; justify-content: center; gap: 10px; min-height: 90px;
  background: var(--paper); color: var(--dim); }

/* 계층 선택과 표 */
.ly-L1 { --lc: var(--blue); } .ly-L2 { --lc: var(--cyan); } .ly-L3 { --lc: var(--green); }
.ly-L3a { --lc: var(--accent); } .ly-L4 { --lc: var(--amber); } .ly-L5 { --lc: var(--slate); }
.lband, .chips { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; }
.lcard { display: flex; flex-direction: column; align-items: stretch; justify-content: flex-start;
  text-align: left; padding: 14px 16px; gap: 4px; border-radius: var(--radius); }
.lcard:hover:enabled, .lcard[aria-pressed=true] { border-color: var(--lc); background: color-mix(in srgb, var(--lc) 6%, var(--paper)); }
.lcard[aria-pressed=true] { box-shadow: inset 0 0 0 1px var(--lc); }
.lname { display: flex; align-items: center; gap: 8px; font-size: 14px; font-weight: 620; }
.lname svg, .lname .mono { color: var(--lc); }
.lname .mono { font-weight: 600; }
.n { margin-top: 6px; font-size: 26px; font-weight: 640; line-height: 1.2; }
.n small { margin-left: 6px; font-weight: 450; font-size: 12px; color: var(--dim); }
.hint { font-weight: 400; }
.lmodel { display: grid; min-width: 0; margin-top: 2px; font-size: 12px; font-weight: 450; color: var(--dim); }
.lmodel strong { font-weight: 600; color: var(--ink); }
.lmodel .mono { font-size: 11.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.models { margin-bottom: 18px; }
.models .lbar { margin-bottom: 8px; }
.models h3 { margin: 0; font-size: 14px; }
.models select { width: 100%; min-width: 132px; }
.runtime-picker { display: flex; align-items: center; gap: 8px 14px; flex-wrap: wrap; font-weight: 560; margin: 10px 0; }
.runtime-picker select { width: auto; min-width: 200px; }
.models .data td:first-child { width: 30%; }
.mrow { display: flex; flex-direction: column; font-weight: 560; }
.mrow small { font-weight: 400; font-size: 12px; color: var(--dim); }
.mnotes { display: grid; gap: 3px; margin: 8px 0 0; padding: 0; list-style: none; font-size: 12px; color: var(--dim); }
.mnotes .saved { color: var(--green); }
.mnotes .mono { overflow-wrap: anywhere; }
.lsec { margin-top: 22px; }
.lbar { gap: 10px 14px; margin-bottom: 10px; min-height: 32px; }
.count, .tag { border-radius: 5px; font-size: 12px; padding: 2px 7px; background: var(--thin); }
.count { line-height: 17px; }
.pending { padding: 4px 8px; min-height: 30px; color: var(--amber); background: color-mix(in srgb, var(--amber) 9%, var(--paper));
  border-color: color-mix(in srgb, var(--amber) 25%, transparent); }
.legend { gap: 6px; } .legend span + span { margin-left: 8px; }
.filters { gap: 4px; }
.filters button span { font-size: 12px; color: var(--dim); }
table { width: 100%; border-collapse: separate; border-spacing: 0; background: var(--paper);
  border: 1px solid var(--line); border-radius: var(--radius); font-size: 13px; }
th, td { padding: 10px 14px; text-align: left; vertical-align: middle; }
thead th { font-size: 12px; font-weight: 550; color: var(--dim); background: var(--soft); padding-block: 9px; }
thead th:first-child { border-top-left-radius: var(--radius); }
thead th:last-child { border-top-right-radius: var(--radius); }
tbody :is(th, td) { border-top: 1px solid var(--thin); }
tbody th { font-weight: 400; }
.gate-question { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 6px 16px; }
.gate-buttons { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; }
.gate-buttons button { min-width: 48px; }
.gate-feedback { grid-column: 1 / -1; margin: 0; }
.gate-feedback:empty { display: none; }
.gate-yes { color: var(--green); border-color: color-mix(in srgb, var(--green) 45%, var(--line));
  background: color-mix(in srgb, var(--green) 10%, var(--paper)); }
.gate-no { color: var(--red); }
.gate-others { color: var(--accent); }
.gate-dialog { width: min(460px, calc(100vw - 32px)); padding: 22px; color: var(--ink); background: var(--paper);
  border: 1px solid var(--line); border-radius: var(--radius); box-shadow: 0 18px 56px #0004; }
.gate-dialog::backdrop { background: #0008; }
.gate-dialog form { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; overflow-wrap: anywhere; }
.gate-dialog p, .gate-options { margin: 0; }
.gate-dialog :is(p, ol):empty { display: none; }
.gate-options { padding-left: 24px; }
.gate-dialog label { font-weight: 600; }
.gate-dialog textarea { width: 100%; padding: 9px 11px; resize: vertical; color: var(--ink); background: var(--bg);
  border: 1px solid var(--line); border-radius: 7px; font: inherit; }
.gate-dialog textarea:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.matrix { table-layout: fixed; }
.matrix th:first-child { width: 25%; }
.matrix th:last-child { width: 25%; }
.matrix .c { text-align: center; padding-inline: 3px; }
.marker { display: inline-grid; place-items: center; vertical-align: middle; width: 16px; height: 16px; border-radius: 50%; }
.marker.done { background: color-mix(in srgb, var(--green) 15%, transparent); color: var(--green); }
.marker.done svg { stroke-width: 2.6; }
.marker.now { width: 16px; height: 12px; border-radius: 4px; border: 1px solid var(--accent);
  background: color-mix(in srgb, var(--accent) 15%, transparent); }
.marker.next { width: 13px; height: 13px; border: 1.5px dashed var(--dim); }
.marker.none { width: 10px; height: 1px; background: var(--line); }
.stage, .path span, .badge { display: inline-flex; align-items: center; max-width: 100%; border-radius: 6px;
  padding: 3px 8px; color: var(--lc); background: color-mix(in srgb, var(--lc) 11%, var(--paper)); font-size: 12px; font-weight: 620; }
.stage { gap: 6px; border: 1px solid color-mix(in srgb, var(--lc) 18%, transparent); }
.bad .stage, .bad .title, .bad-text { --lc: var(--red); color: var(--red); }
.title { font-weight: 590; font-size: 14px; }
.ltags { display: flex; flex-wrap: wrap; gap: 2px 10px; margin-top: 3px; }
.disclose { border: 0; padding: 0; min-height: 24px; text-align: left; background: none; }
.disclose svg { color: var(--dim); }
.disclose:hover, .disclose[aria-expanded=true] { color: var(--accent); }
.disclose[aria-expanded=true] svg { transform: rotate(90deg); }
.steps td { background: var(--soft); }
.steps dl { display: grid; grid-template-columns: minmax(74px, max-content) 1fr; gap: 6px 16px; margin: 0; }
.steps .active { color: var(--accent); font-weight: 600; }
.steps dt { color: var(--dim); font-weight: 550; }
.steps dd { margin: 0; }
.det, .details { color: var(--dim); }
.details { padding: 0; margin: 0; list-style: none; }
.details li + li, .det span + .details { margin-top: 4px; }
.path { gap: 4px; }
.path span { padding: 2px 5px; }
.lfoot { margin-top: 16px; }
.lsec h3, .lower h2, main > h2 { margin: 18px 0 10px; }
.lsec h3 { font-size: 14px; }
.supervisor-mark { display: inline-flex; align-items: center; gap: 6px; color: var(--accent); font-weight: 600; }

/* Run과 계층 상세 */
.chips { grid-template-columns: repeat(auto-fit, minmax(min(124px, 100%), 1fr)); gap: 0; margin-bottom: 16px;
  background: var(--paper); border-radius: var(--radius); border: 1px solid var(--line); }
.chip { display: flex; flex-direction: column; padding: 12px 16px; gap: 4px; font-size: 13px; color: var(--dim); }
.chip b { color: var(--ink); font-size: 22px; line-height: 1.25; }
.warning, .warn b { color: var(--amber); } .danger b { color: var(--red); }
.grid, .lower { display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr)); }
.lower { gap: 0 18px; }
.card { display: flex; flex-direction: column; gap: 8px; background: var(--paper); border: 1px solid var(--line);
  border-radius: var(--radius); padding: 16px; }
.supervisor { margin-bottom: 16px; }
.h-working { --lc: var(--green); } .h-idle { --lc: var(--dim); }
.h-needs { --lc: var(--amber); } .h-failed, .h-dead { --lc: var(--red); } .h-unknown { --lc: var(--blue); }
.badge { gap: 6px; }
.badge::before { content: ''; width: 6px; height: 6px; background: currentColor; border-radius: 50%; }
.meta { gap: 4px 12px; }
.lastmsg { margin: 0; white-space: pre-wrap; max-height: 7.5em; overflow: auto; }
.gates { padding: 10px 14px; border-radius: 6px; background: color-mix(in srgb, var(--amber) 7%, transparent); }
.gates .muted { color: var(--amber); }
.tail { margin: 0; padding: 10px; border-radius: 6px; background: var(--bg); border: 1px solid var(--thin);
  font: 12px/1.5 var(--mono); white-space: pre-wrap; height: 240px; overflow: auto; }
.foot { margin-top: auto; }
.spacer { flex: 1; }
.foot:has(.spacer:only-child) { display: none; }

/* 감독 현황 */
.sup-bar .muted { flex: 1 1 160px; }
.sup-bar h2 { margin: 0; }
.runner { margin-bottom: 14px; }
.runner .card-head .title, .sup-row .card-head .title { flex: 1 1 200px; }
.sup-stage { color: var(--ink); font-weight: 600; }
.source-note { margin: 0; padding: 6px 10px; border-radius: 6px; background: var(--soft); border: 1px dashed var(--line); }
.sup-grid { display: grid; gap: 14px 18px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); align-items: start; }
.sup-block { display: grid; gap: 8px; align-content: start; }
.sup-block h3 { display: flex; align-items: center; gap: 8px; margin: 4px 0 0; font-size: 13px; color: var(--dim); font-weight: 600; }
.sup-block p { margin: 0; }
/* ledger 표는 열이 다섯이라 한 줄을 다 쓴다. 시각 · 단계 · 상태 값은 낱말 가운데에서 끊지 않는다. */
.sup-grid > .sup-block:first-child { grid-column: 1 / -1; }
.sup-block .data th:nth-child(-n+3), .sup-block .data td:nth-child(-n+3) { white-space: nowrap; }
.msgs, .sup-gates { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.msg { padding: 8px 12px; border: 1px solid var(--thin); border-left: 3px solid var(--slate); border-radius: 6px; background: var(--bg); }
.msg-down { border-left-color: var(--accent); }
.msg-open { border-left-color: var(--amber); }
.msg-head { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; font-size: 12px; }
.msg-way { font-weight: 620; }
.msg-head .muted { margin-left: auto; }
.msg-body { margin: 6px 0 0; white-space: pre-wrap; max-height: 9em; overflow: auto; font-size: 13px; }
.sup-gates li { padding: 8px 12px; border-radius: 6px; background: color-mix(in srgb, var(--amber) 7%, transparent); }
.sup-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.sup-tabs button { background: transparent; border-color: var(--thin); color: var(--dim); }
.sup-tabs button[aria-selected=true] { color: var(--ink); background: var(--paper); border-color: var(--accent);
  box-shadow: inset 0 -2px 0 var(--accent); }
.warn-count { color: var(--amber); background: color-mix(in srgb, var(--amber) 12%, var(--paper)); }

@media (max-width: 1180px) {
  .lcard { padding: 12px; }
  .matrix thead .c span { display: none; }
  .matrix th:first-child, .matrix th:last-child { width: 22%; }
  .stage { padding: 3px 5px; }
}
@media (max-width: 970px) {
  .lband { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .lcard { display: grid; grid-template-columns: 1fr auto; align-items: center; gap: 6px; }
  .lname { flex-wrap: wrap; gap: 5px; }
  .lname .mono { margin-left: 0; }
  .hint, .lmodel { grid-column: 1 / -1; }
  .n { margin: 0; font-size: 20px; }
  .n small { position: absolute; clip-path: inset(50%); width: 1px; overflow: hidden; }
  .matrix, .matrix tbody, .matrix td, .matrix th { display: block; }
  .matrix th:first-child { width: auto; }
  .matrix .c:not(.now), .matrix thead, .legend { display: none; }
  .matrix .request { display: grid; grid-template-columns: 1fr auto; align-items: center; padding: 12px 14px; gap: 6px 12px; }
  .matrix tbody + tbody { border-top: 1px solid var(--thin); }
  .request :is(th, td) { border: none; padding: 0; }
  .matrix .c { padding: 0; }
  .compact { display: inline; }
  .det { grid-column: 1 / -1; }
  .stage { padding-inline: 8px; }
  .det:empty { display: none; }
  .chips { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 780px) {
  .top { display: grid; grid-template-columns: 1fr auto; gap: 14px 8px; }
  .sync { grid-column: 2; grid-row: 1; flex-wrap: nowrap; gap: 8px; }
  .view-switch { grid-column: 1 / -1; }
  .view-switch button { flex: 1; padding-inline: 5px; }
  .refresh { min-width: 38px; padding: 8px; }
  .refresh span { display: none; }
  .data, .data tbody { display: block; }
  .data thead { display: none; }
  .data tr { display: grid; padding: 12px 14px; gap: 8px; }
  .data tr + tr { border-top: 1px solid var(--thin); }
  .data td { border: none; padding: 0; display: grid; grid-template-columns: 76px minmax(0, 1fr); gap: 8px; }
  .models .data td:first-child { width: auto; }
  .data td::before { content: attr(data-label); font-size: 12px; color: var(--dim); }
}
@media (max-width: 580px) {
  .top { padding-block: 12px; }
  h1 { font-size: 18px; }
  .lband { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .hint { display: none; }
  .gate-question { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .gate-question .gate-buttons { justify-content: flex-start; }
  .n { font-size: 17px; }
  .lcard { padding: 10px; }
  .lname { font-size: 13px; }
  .matrix .request { grid-template-columns: 1fr auto; gap: 8px; }
  .matrix .request th { display: contents; }
  .request th > :first-child { grid-column: 1 / -1; justify-self: start; }
  .matrix .ltags { margin: 0; }
  .matrix .c { max-width: 44vw; text-align: left; }
  .matrix .stage { flex-wrap: wrap; }
  .pending { margin-left: auto; }
  .chip { font-size: 12px; padding: 10px; }
}
@media (max-width: 420px) {
  .updated { max-width: 72px; text-align: right; }
  .lname { gap: 4px; }
  .lname svg { width: 15px; }
}
@media (pointer: coarse), (max-width: 820px) {
  button, select, .view-switch button, .filters button, .pending, .disclose { min-height: 44px; }
  .refresh { min-width: 44px; }
}
`
