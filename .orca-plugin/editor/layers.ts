// 계층별 현황. 같은 스냅샷에서 전체 표와 선택한 계층의 상세를 그린다.
import { LAYER_INFO, type AwGate, type DoneRow, type Layer, type LayerCell, type LayersSnapshot, type OpenRow, type Route } from '../src/layers/schema'
import { PROJECT_REQUIRED } from '../src/target'
import type { ModelControls } from './models'
import { dataTable, empty, h, heading, icon } from './ui'

const ROUTE_LABEL: Record<Route | 'all', string> = {
  all: '전체', standard: 'standard', direct: 'direct', design: 'design', unknown: '경로 모름'
}

export interface LayersViewState {
  route: Route | 'all'
  layer: Layer | null
  expanded: Set<string>
}

function band(snap: LayersSnapshot, view: LayersViewState, rerender: () => void, models: ModelControls): HTMLElement {
  const hints: Record<Layer, string> = {
    L1: `명세 ${snap.specs.length}건`,
    L2: '작업 항목 분해',
    L3: '준비 · 검사 · 정렬',
    L3a: '분석 · 구현 · 전달 · 검증',
    L4: `판정 대기 ${snap.pending.length}건`,
    L5: 'ADR · CIR · drift'
  }
  return h('nav', { class: 'lband', 'aria-label': '계층 선택' },
    ...LAYER_INFO.map(({ k, name, skill }) => {
      const runtime = models.runtimeName(k)
      const summary = models.summary(k)
      const b = h('button',
        { type: 'button', class: `lcard ly-${k}`, title: skill,
          'aria-pressed': String(view.layer === k), 'data-layer': k, 'data-focus': k },
        h('span', { class: 'lname' }, icon(k, 18), name, h('span', { class: 'mono' }, k)),
        h('span', { class: 'n' }, String(snap.counts[k]), h('small', {}, '건 진행 중')),
        h('span', { class: 'hint' }, hints[k]),
        runtime && h('span', { class: 'lmodel', title: `${runtime} · ${summary}` },
          h('strong', {}, runtime), h('span', { class: 'mono' }, summary))
      )
      b.addEventListener('click', () => {
        view.layer = view.layer === k ? null : k
        rerender()
      })
      return b
    })
  )
}

function tags(row: OpenRow): HTMLElement {
  return h('div', { class: 'ltags mono' }, ...row.tags.map((t) => h('span', {}, t)))
}

function details(row: OpenRow): HTMLElement | null {
  return row.details.length ? h('ul', { class: 'details' }, ...row.details.map((d) => h('li', {}, d))) : null
}

const POSITION = { now: '현재', next: '다음', done: '지나온 층', none: '해당 없음' }

// 러너가 항목을 맡고 있거나 게이트가 판정을 기다리면 일반 위치 기호 대신 그 상태를 쓴다.
function statusLabel(cell: LayerCell): string | undefined {
  if (cell.s === 'done' || (cell.s === 'next' && cell.bad)) {
    return cell.label === '✓' ? undefined : cell.label
  }
  return undefined
}

export function stepInfo(cell: LayerCell): string {
  // 같은 계층을 다시 거칠 때 note에는 이미 지난 단계가 들어갈 수 있다.
  const label = cell.s === 'done' ? undefined : cell.label
  const text = statusLabel(cell) || [POSITION[cell.s], label].filter(Boolean).join(' · ')
  return cell.note ? `${text} (${cell.note})` : text
}

function marker(kind: LayerCell['s']): HTMLElement {
  return h('span', { class: `marker ${kind}`, 'aria-hidden': 'true' }, kind === 'done' && icon('check', 13))
}

function position(cell: LayerCell, k: Layer): HTMLElement {
  if (cell.s === 'now') {
    return h('span', { class: 'stage' }, h('span', { class: 'compact' }, k),
      h('span', { class: 'sr' }, '현재 '), cell.label || '진행 중')
  }
  const label = statusLabel(cell)
  if (label) return h('span', { class: cell.bad ? 'warning' : 'muted' }, label)
  return h('span', {}, h('span', { class: 'sr' }, stepInfo(cell)), marker(cell.s))
}

// 표에서는 위치만 비교하고, 요청을 펼치면 단계 이름과 메모를 모두 읽을 수 있다.
function openRow(row: OpenRow, view: LayersViewState, index: number): HTMLElement {
  const key = `${row.source}:${row.key}`
  const current = row.cells[row.current]
  const stages = LAYER_INFO.filter(({ k }) => row.cells[k].s !== 'none')
  const title = h('span', { class: 'title' }, row.title)
  const id = `steps-${index}`
  const more = stages.length > 1 ? h('tr', { id, class: 'steps' },
    h('td', { colspan: String(LAYER_INFO.length + 2) },
      h('dl', {}, ...stages.flatMap(({ k, name }) => [
        h('dt', {}, `${k} ${name}`),
        h('dd', { class: row.cells[k].bad ? 'bad-text' : k === row.current ? 'active' : '' }, stepInfo(row.cells[k]))
      ])))) : null
  let request = title
  if (more) {
    more.hidden = !view.expanded.has(key)
    const toggle = h('button', {
      type: 'button', class: 'disclose', 'data-focus': key,
      'aria-expanded': String(!more.hidden), 'aria-controls': id
    }, title, icon('more', 14))
    toggle.addEventListener('click', () => {
      more.hidden = !more.hidden
      if (more.hidden) view.expanded.delete(key)
      else view.expanded.add(key)
      toggle.setAttribute('aria-expanded', String(!more.hidden))
    })
    request = toggle
  }
  return h('tbody', {},
    h('tr', { class: `request${row.bad ? ' bad' : ''}` },
      h('th', { scope: 'row' }, request, tags(row)),
      ...LAYER_INFO.map(({ k }) => {
        const cell = row.cells[k]
        return h('td', { class: `c ly-${k} ${cell.s}`, title: stepInfo(cell) }, position(cell, k))
      }),
      h('td', { class: 'det' },
        current.note && (row.source === 'item' || !more || !row.details.length || current.bad) &&
          h('span', { class: current.bad ? 'bad-text' : 'note' }, current.note),
        details(row))
    ), more)
}

function overview(snap: LayersSnapshot, view: LayersViewState, rerender: () => void): HTMLElement {
  const grouped = LAYER_INFO.flatMap(({ k }) => snap.open.filter((row) => row.current === k))
  const pending = h('button', { type: 'button', class: 'pending', 'data-focus': 'pending' },
    icon('clock'), `판정 대기 ${snap.pending.length}건`, icon('more', 14))
  pending.addEventListener('click', () => {
    view.layer = 'L4'
    rerender()
    document.querySelector<HTMLElement>('[data-layer="L4"]')?.focus({ preventScroll: true })
  })
  return h('section', { class: 'lsec' },
    h('div', { class: 'lbar' },
      heading('진행 중인 요청', grouped.length),
      snap.pending.length > 0 && pending,
      grouped.length > 0 && h('div', { class: 'legend' },
        marker('done'), '지나온 층', marker('now'), '현재', marker('next'), '다음 단계')
    ),
    grouped.length ? h('table', { class: 'matrix', 'aria-label': '진행 중인 요청' },
      h('thead', {}, h('tr', {},
        h('th', {}, '요청'),
        ...LAYER_INFO.map(({ k, name }) => h('th', { class: 'c' }, k, h('span', {}, ` ${name}`))),
        h('th', {}, '상태와 다음 행동')
      )),
      ...grouped.map((row, i) => openRow(row, view, i))
    ) : empty('진행 중인 요청이 없어요. 계층을 선택하면 명세와 게이트도 볼 수 있어요.')
  )
}

function changeCell(d: DoneRow): string {
  if (!d.change) return '—'
  const ref = d.changeState && /^\d+$/.test(d.change) ? `#${d.change}` : d.change
  return d.changeState ? `${ref} ${d.changeState}` : ref
}

function doneTable(rows: readonly DoneRow[], view: LayersViewState, rerender: () => void): HTMLElement {
  const routes: (Route | 'all')[] = ['all', 'standard', 'direct', 'design', 'unknown']
  const filters = h('div', { class: 'filters', role: 'group', 'aria-label': '경로' },
    ...routes
      .map((r) => ({ r, n: r === 'all' ? rows.length : rows.filter((d) => d.route === r).length }))
      .filter(({ r, n }) => r === 'all' || n > 0 || r === view.route)
      .map(({ r, n }) => {
        const b = h('button', {
          type: 'button', 'aria-pressed': String(view.route === r), 'data-route': r, 'data-focus': r
        }, ROUTE_LABEL[r], h('span', {}, String(n)))
        b.addEventListener('click', () => {
          view.route = r
          rerender()
        })
        return b
      })
  )
  const shown = rows.filter((d) => view.route === 'all' || d.route === view.route)
  return h('section', { class: 'lsec' },
    h('div', { class: 'lbar' }, heading('끝난 작업 항목', shown.length), (rows.length > 0 || view.route !== 'all') && filters),
    shown.length
      ? dataTable('끝난 작업 항목', ['제목', '작업 항목', '경로', '거친 층', '전달물', '끝난 때'],
        shown.map((d) => [
          d.status === 'closed' ? `${d.title} (닫힘)` : d.title,
          h('span', { class: 'mono' }, d.key), ROUTE_LABEL[d.route],
          h('div', { class: 'path mono' }, ...d.layers.map((k) => h('span', { class: `ly-${k}` }, k))),
          changeCell(d), d.finishedAt ? d.finishedAt.slice(0, 10) : '—'
        ]))
      : empty('끝난 작업 항목이 없어요.', 'check')
  )
}

function activeCards(rows: OpenRow[]): HTMLElement {
  return h('div', { class: 'grid' },
    ...rows.map((row) => {
      const cell = row.cells[row.current]
      return h('article', { class: `card ly-${row.current}${row.bad ? ' bad' : ''}` },
        h('div', { class: 'card-head' },
          h('span', { class: 'stage' }, cell.label || '진행 중'),
          cell.note ? h('span', { class: cell.bad ? 'bad-text' : 'muted' }, cell.note) : null),
        h('div', { class: 'title' }, row.title), details(row), tags(row))
    })
  )
}

function referenceTable(title: string, columns: string[], rows: (string | HTMLElement)[][]): HTMLElement {
  return h('section', { class: 'lsec' },
    h('div', { class: 'lbar' }, heading(title, rows.length)),
    rows.length ? dataTable(title, columns, rows) : empty('표시할 기록이 없어요.')
  )
}

/** 현재 위치와 별개로 연결된 명세와 게이트는 담당 계층에서 모아 본다. */
function references(snap: LayersSnapshot, layer: Layer, gateCell: (gate: AwGate) => HTMLElement): HTMLElement | null {
  switch (layer) {
    case 'L1':
      return referenceTable('명세 색인', ['명세', '제목', '상태'],
        snap.specs.map((s) => [s.id, s.title, s.unreadable ? '파일 확인 필요' : s.status]))
    case 'L2':
      return referenceTable('승인 명세와 작업 항목', ['명세', '제목', '종료 / 전체', '연결한 항목'],
        snap.specs.filter((s) => s.status === 'approved').map((s) => [
          s.id, s.title, s.unreadable ? '확인 불가' : `${s.finished} / ${s.items.length}`, s.items.join(' · ')
        ]))
    case 'L4':
      return referenceTable('판정 대기 게이트', ['종류', '작업 항목', '질문', 'Run', '게이트'],
        snap.pending.map((g) => [g.kind, g.item, gateCell(g), g.run ?? '', g.id]))
    case 'L5':
      return referenceTable('명세별 기록', ['명세', '제목', '코드 일치 판정', '연결한 ADR · CIR'],
        snap.specs.map((s) => [
          s.id, s.title, s.unreadable ? '확인 불가' : s.codeSync || '기록 없음', s.records.join(' · ')
        ]))
    default:
      return null
  }
}

function focused(snap: LayersSnapshot, layer: Layer, back: () => void, gateCell: (gate: AwGate) => HTMLElement,
  models: ModelControls): HTMLElement {
  const info = LAYER_INFO.find(({ k }) => k === layer)!
  const rows = snap.open.filter((row) => row.current === layer)
  const button = h('button', { type: 'button', class: 'back', 'data-focus': 'back' }, icon('back'), '전체 계층')
  button.addEventListener('click', back)
  return h('section', { class: `lsec ly-${layer}` },
    h('div', { class: 'lbar' },
      h('h2', {}, `${layer} ${info.name} · 진행 중 ${rows.length}건`),
      h('span', { class: 'muted mono' }, info.skill), button
    ),
    models.panel(layer),
    layer === 'L4' && references(snap, layer, gateCell),
    layer === 'L4' && rows.length > 0 && h('h3', {}, '감독 중인 요청'),
    rows.length ? activeCards(rows) : empty('지금 이 계층에서 진행 중인 요청이 없어요.', layer),
    layer !== 'L4' && references(snap, layer, gateCell)
  )
}

export function renderLayers(snap: LayersSnapshot, view: LayersViewState, rerender: () => void,
  gateCell: (gate: AwGate) => HTMLElement, models: ModelControls): HTMLElement[] {
  const parts: HTMLElement[] = []
  if (snap.errors.length) {
    parts.push(h('div', { class: 'errors', role: 'alert' }, '일부 정보를 읽지 못했어요',
      h('ul', {}, ...snap.errors.map((e) => h('li', { class: 'mono' }, e)))))
  }
  if (!snap.project) {
    parts.push(empty(PROJECT_REQUIRED))
    return parts
  }
  parts.push(band(snap, view, rerender, models))
  if (view.layer) {
    parts.push(focused(snap, view.layer, () => {
      const previous = view.layer
      view.layer = null
      rerender()
      document.querySelector<HTMLElement>(`[data-layer="${previous}"]`)?.focus({ preventScroll: true })
    }, gateCell, models))
  } else {
    parts.push(overview(snap, view, rerender), doneTable(snap.done, view, rerender))
  }
  parts.push(h('div', { class: 'lfoot' }, snap.sources.join(' · ')))
  return parts
}
