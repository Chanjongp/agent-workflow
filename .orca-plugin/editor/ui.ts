// 에디터의 공통 DOM 생성과 시각 표시. 외부 값은 텍스트 노드에 넣는다.
export type Child = Node | string | null | undefined | false

export function h(tag: string, attrs: Record<string, string> = {}, ...children: Child[]): HTMLElement {
  const el = document.createElement(tag)
  for (const [key, value] of Object.entries(attrs)) {
    el.setAttribute(key, value)
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) {
      continue
    }
    el.append(typeof child === 'string' ? document.createTextNode(child) : child)
  }
  return el
}

export function ago(ms: number | null, now: number): string {
  if (ms === null) {
    return '-'
  }
  const s = Math.max(0, Math.round((now - ms) / 1000))
  if (s < 45) {
    return '방금'
  }
  const m = Math.round(s / 60)
  if (m < 60) {
    return `${m}분 전`
  }
  const hours = Math.round(m / 60)
  if (hours < 48) {
    return `${hours}시간 전`
  }
  return `${Math.round(hours / 24)}일 전`
}

// 격리된 에디터에서 외부 폰트나 아이콘을 불러오지 않는다.
const PATHS = {
  layers: 'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  run: 'M2 12h5l3-9 4 18 3-9h5',
  refresh: 'M20 10a8 8 0 1 0-1 7M20 4v6h-6',
  terminal: 'M4 5l7 7-7 7M13 19h7',
  open: 'M6 18 18 6M7 6h11v11',
  back: 'M20 12H4m7-7-7 7 7 7',
  more: 'M9 5l7 7-7 7',
  check: 'm5 12 5 5L20 7',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  L1: 'M4 16 16 4a2.8 2.8 0 0 1 4 4L8 20l-5 1zM14 6l4 4M13 21h8',
  L2: 'M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4',
  L3: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M10 8l6 4-6 4z',
  L3a: 'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  L4: 'M2 12Q12-4 22 12 12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  L5: 'M6 3h13v18H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM4 19a2 2 0 0 1 2-2h13M8 8h7M8 12h5'
}

export function icon(name: keyof typeof PATHS, size = 16): SVGSVGElement {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('width', String(size))
  svg.setAttribute('height', String(size))
  svg.setAttribute('aria-hidden', 'true')
  const path = document.createElementNS(ns, 'path')
  path.setAttribute('d', PATHS[name])
  svg.append(path)
  return svg
}

export function heading(label: string, count?: number): HTMLElement {
  return h('h2', {}, label, count === undefined ? null : h('span', { class: 'count' }, String(count)))
}

export function empty(message: string, symbol: keyof typeof PATHS = 'layers'): HTMLElement {
  return h('div', { class: 'empty' }, icon(symbol, 20), message)
}

// 좁은 에디터에서도 표를 옆으로 밀지 않고 각 값을 구분할 수 있게 한다.
export function dataTable(title: string, columns: string[], rows: (string | HTMLElement)[][]): HTMLElement {
  return h('table', { class: 'data', 'aria-label': title },
    h('thead', {}, h('tr', {}, ...columns.map((c) => h('th', { scope: 'col' }, c)))),
    h('tbody', {}, ...rows.map((row) =>
      h('tr', {}, ...row.map((v, i) => h('td', { 'data-label': columns[i] }, v || '—')))))
  )
}
