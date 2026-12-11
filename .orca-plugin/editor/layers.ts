// 층 보기 화면. board.ts 가 보드 파일의 view 가 "layers" 일 때 이 모듈로 그린다.
import type { DoneRow, Layer, LayersSnapshot, OpenRow, Route } from '../src/layers'
import { PROJECT_REQUIRED } from '../src/target'

const LAYER_INFO: readonly { k: Layer; name: string; skill: string }[] = [
  { k: 'L1', name: '설계', skill: 'design-intake' },
  { k: 'L2', name: '계획', skill: 'plan-decompose' },
  { k: 'L3', name: '실행 러너', skill: 'run-item' },
  { k: 'L3a', name: '단계 역할', skill: 'stage-*' },
  { k: 'L4', name: '감독', skill: 'supervise' },
  { k: 'L5', name: '기록', skill: 'record-*' }
]

const ROUTE_LABEL: Record<Route | 'all', string> = {
  all: '전체',
  standard: 'standard',
  direct: 'direct',
  design: 'design',
  unknown: '경로 모름'
}

export const LAYERS_STYLE = `
.ly-L1 { --lc: #3b82f6; } .ly-L2 { --lc: #14b8a6; } .ly-L3 { --lc: #f59e0b; }
.ly-L3a { --lc: #a855f7; } .ly-L4 { --lc: #ec4899; } .ly-L5 { --lc: #8b8f98; }
.lband { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; margin-bottom: 14px; }
.lcard { position: relative; overflow: hidden; background: var(--orca-card); border: 1px solid var(--orca-border);
  border-radius: var(--orca-radius, 8px); padding: 9px 10px 8px; }
.lcard::before { content: ""; position: absolute; inset: 0 0 auto 0; height: 3px; background: var(--lc); }
.lcard .code { color: var(--lc); font-weight: 700; font-size: 12px; }
.lcard .name { font-weight: 600; }
.lcard .n { font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }
.lcard .n small { font-size: 11px; font-weight: 400; color: var(--orca-muted-foreground); margin-left: 3px; }
.lsec h2 { font-size: 13px; margin: 18px 0 6px; }
table.lm td, table.lm th { padding: 7px 6px; }
table.lm th.c, table.lm td.c { text-align: center; width: 8.5%; }
table.lm td.req { width: 24%; }
table.lm td.det { width: 27%; font-size: 12px; }
table.lm td.det ul { margin: 0; padding-left: 16px; }
table.lm td.det li { overflow-wrap: anywhere; }
.pip { display: inline-block; min-width: 24px; padding: 1px 7px; border-radius: 999px; font-size: 11px; line-height: 17px; white-space: nowrap; }
.pip.done { background: color-mix(in srgb, var(--lc) 18%, transparent); color: var(--lc); }
.pip.now { background: var(--lc); color: #fff; font-weight: 700; box-shadow: 0 0 0 3px color-mix(in srgb, var(--lc) 28%, transparent); }
.pip.next { border: 1px dashed var(--lc); color: var(--lc); }
.pip.none { color: var(--orca-muted-foreground); }
.cnote { display: block; font-size: 11px; color: var(--orca-muted-foreground); margin-top: 2px; }
.cnote.bad, .bad-text { color: var(--orca-destructive); font-weight: 600; }
.ltags { display: flex; flex-wrap: wrap; gap: 3px; margin-top: 3px; }
.filters { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }
.filters button.on { background: var(--orca-primary); color: var(--orca-primary-foreground); border-color: transparent; }
.dot { display: inline-block; width: 24px; text-align: center; font-size: 10px; font-weight: 700; border-radius: 3px; margin-right: 2px;
  color: var(--orca-muted-foreground); background: var(--orca-muted); opacity: 0.55; }
.dot.on { background: var(--lc); color: #fff; opacity: 1; }
.lfoot { margin-top: 14px; font-size: 12px; color: var(--orca-muted-foreground); }
.lfoot ul { margin: 4px 0 0; padding-left: 18px; }
@media (max-width: 900px) { .lband { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
`

type Child = Node | string | null | undefined | false
type H = (tag: string, attrs?: Record<string, string>, ...children: Child[]) => HTMLElement

export interface LayersViewState {
  route: Route | 'all'
}

function band(h: H, snap: LayersSnapshot): HTMLElement {
  return h(
    'div',
    { class: 'lband' },
    ...LAYER_INFO.map((l) =>
      h(
        'div',
        { class: `lcard ly-${l.k}` },
        h('div', { class: 'code' }, l.k),
        h('div', { class: 'name' }, l.name),
        h('div', { class: 'muted mono' }, l.skill),
        h('div', { class: 'n' }, String(snap.counts[l.k]), h('small', {}, '건 진행 중'))
      )
    )
  )
}

function openRow(h: H, row: OpenRow): HTMLElement {
  return h(
    'tr',
    {},
    h(
      'td',
      { class: 'req' },
      h('div', { class: `title${row.bad ? ' bad-text' : ''}` }, row.title),
      h('div', { class: 'ltags' }, ...row.tags.map((t) => h('span', { class: 'tag mono' }, t)))
    ),
    ...LAYER_INFO.map((l) => {
      const c = row.cells[l.k]
      const text = c.s === 'none' ? '—' : c.label || ' '
      return h(
        'td',
        { class: `c ly-${l.k}` },
        h('span', { class: `pip ${c.s}` }, text),
        c.note ? h('span', { class: `cnote${c.bad ? ' bad' : ''}` }, c.note) : null
      )
    }),
    h('td', { class: 'det' }, row.details.length > 0 ? h('ul', {}, ...row.details.map((d) => h('li', {}, d))) : null)
  )
}

function changeCell(d: DoneRow): string {
  if (!d.change) {
    return '—'
  }
  const ref = /^\d+$/.test(d.change) ? `#${d.change}` : d.change
  return d.changeState ? `${ref} ${d.changeState}` : ref
}

function doneTable(h: H, rows: readonly DoneRow[], view: LayersViewState, rerender: () => void): HTMLElement {
  const routes: (Route | 'all')[] = ['all', 'standard', 'direct', 'design', 'unknown']
  const filters = h(
    'div',
    { class: 'filters' },
    ...routes
      .map((r) => ({ r, n: r === 'all' ? rows.length : rows.filter((d) => d.route === r).length }))
      .filter(({ r, n }) => r === 'all' || n > 0)
      .map(({ r, n }) => {
        const b = h('button', { type: 'button', class: view.route === r ? 'on' : '' }, `${ROUTE_LABEL[r]} ${n}`)
        b.addEventListener('click', () => {
          view.route = r
          rerender()
        })
        return b
      })
  )
  const shown = rows.filter((d) => view.route === 'all' || d.route === view.route)
  return h(
    'section',
    { class: 'lsec' },
    h('h2', {}, `끝난 작업 항목 ${shown.length}건`),
    filters,
    shown.length === 0
      ? h('div', { class: 'empty' }, '끝난 작업 항목이 없어요')
      : h(
          'table',
          {},
          h(
            'thead',
            {},
            h('tr', {}, h('th', {}, '작업 항목'), h('th', {}, '끝난 때'), h('th', {}, '전달물'), h('th', {}, '경로'), h('th', {}, '거친 층'), h('th', {}, '제목'))
          ),
          h(
            'tbody',
            {},
            ...shown.map((d) =>
              h(
                'tr',
                {},
                h('td', { class: 'mono' }, d.key),
                h('td', { class: 'mono' }, d.finishedAt ? d.finishedAt.slice(5, 10) : '—'),
                h('td', { class: 'mono' }, changeCell(d)),
                h('td', {}, h('span', { class: 'tag' }, ROUTE_LABEL[d.route])),
                h(
                  'td',
                  { style: 'white-space:nowrap' },
                  ...LAYER_INFO.map((l) => h('span', { class: `dot ly-${l.k}${d.layers.includes(l.k) ? ' on' : ''}` }, l.k))
                ),
                h('td', { class: 't' }, d.status === 'closed' ? `${d.title} (닫힘)` : d.title)
              )
            )
          )
        )
  )
}

export function renderLayers(h: H, snap: LayersSnapshot, view: LayersViewState, rerender: () => void): HTMLElement[] {
  const parts: HTMLElement[] = snap.project ? [band(h, snap)] : []
  if (snap.errors.length > 0) {
    parts.push(
      h('div', { class: 'errors' }, h('div', {}, '일부 정보를 읽지 못했어요'), h('ul', {}, ...snap.errors.map((e) => h('li', { class: 'mono' }, e))))
    )
  }
  if (!snap.project) {
    parts.push(h('div', { class: 'empty' }, PROJECT_REQUIRED))
    return parts
  }
  parts.push(
    h(
      'section',
      { class: 'lsec' },
      h('h2', {}, `진행 중인 요청 ${snap.open.length}건 — 지금 있는 층`),
      h('div', { class: 'muted' }, '굵은 칸 = 지금 위치 · 연한 칸 = 지나온 층 · 점선 = 다음에 갈 층 · — = 거치지 않음'),
      snap.open.length === 0
        ? h('div', { class: 'empty' }, '진행 중인 요청이 없어요')
        : h(
            'table',
            { class: 'lm' },
            h(
              'thead',
              {},
              h(
                'tr',
                {},
                h('th', {}, '요청'),
                ...LAYER_INFO.map((l) => h('th', { class: `c ly-${l.k}` }, `${l.k} ${l.name}`)),
                h('th', {}, '막힌 것 · 다음 행동')
              )
            ),
            h('tbody', {}, ...snap.open.map((r) => openRow(h, r)))
          )
    )
  )
  parts.push(doneTable(h, snap.done, view, rerender))
  parts.push(
    h(
      'div',
      { class: 'lfoot' },
      h('div', {}, `출처: ${snap.sources.join(' · ')}`),
      h(
        'ul',
        {},
        h('li', {}, 'agent-workflow 는 L1 · L2 · L3 · L3a · L4 · L5 의 6층이다. 진행 중 행은 작업 항목의 stage(state/v1)로 층을 정한다.'),
        h('li', {}, '작업 항목 상태가 없는 열린 Task 는 감독 대기열(L4)로 보인다. 명세 색인의 승인된 명세는 분해(L2) · 착수 전(L4) · drift 대기(L5)로 보인다.'),
        h('li', {}, '끝난 작업 항목이 거친 층: L3 · L3a · L4 는 모든 경로, spec_ref 가 있으면 L1 · L2, 명세 code_sync 가 synced 면 L5.')
      )
    )
  )
  return parts
}
