// state/v1의 현재 단계는 러너, 단계 역할, 감독 중 하나가 맡는다.
import { emptyCells, short, LAYERS, type AwGate, type AwItem, type DoneRow, type Layer, type LayersInput, type OpenRow, type PrState, type Route, type SpecInfo } from './schema'

/** state/v1 단계 순서와 그 단계를 맡는 층. */
const STAGES: readonly (readonly [string, Layer])[] = [
  ['intake', 'L4'],
  ['analyze', 'L3a'],
  ['approval', 'L4'],
  ['workspace', 'L3'],
  ['implement', 'L3a'],
  ['checks', 'L3'],
  ['ship', 'L3a'],
  ['verify', 'L3a'],
  ['security', 'L4'],
  ['align', 'L3'],
  ['merge', 'L4']
]

const STATUS_NOTE: Record<string, string> = {
  active: '진행 중',
  waiting: '게이트 · 대기열 대기',
  blocked: '환경 문제로 막힘',
  failed: '되돌림 상한에서 멈춤'
}

export function layerOfStage(stage: string): Layer | null {
  return STAGES.find(([s]) => s === stage)?.[1] ?? null
}

export function routeOf(route: string): Route {
  return route === 'standard' || route === 'direct' || route === 'design' ? route : 'unknown'
}

/** 전달물 참조가 PR 번호면 그 번호. */
export function prNumberOf(change: string | null | undefined): number | null {
  const m = /^#?(\d{1,9})$/.exec((change ?? '').trim())
  return m ? Number(m[1]) : null
}

function changeTag(change: string, prs: Map<number, PrState>): string {
  const n = prNumberOf(change)
  if (n === null) {
    return `change ${change}`
  }
  const pr = prs.get(n)
  return pr ? `PR #${n} ${pr.state}` : `change ${change}`
}

// ---- 진행 중: 작업 항목(state/v1) ----

export function itemRow(item: AwItem, input: LayersInput, pending: AwGate[]): OpenRow {
  const cells = emptyCells()
  // 직접 경로에는 구현 승인 단계가 없다. 관측한 현재 단계는 항상 남긴다.
  const stages = STAGES.filter(([stage]) => item.route !== 'direct' || stage !== 'approval' || stage === item.stage)
  const index = stages.findIndex(([s]) => s === item.stage)
  const current = stages[index][1]
  const bad = item.status === 'failed' || item.status === 'blocked'
  const passed = new Map<Layer, string[]>()
  const ahead = new Map<Layer, string[]>()
  stages.forEach(([stage, layer], i) => {
    const into = i < index ? passed : i > index ? ahead : null
    into?.set(layer, [...(into.get(layer) ?? []), stage])
  })
  // 지난 단계만 있는 층은 ✓, 남은 단계가 있는 층은 다음이다. 남은 단계 이름을 칸에 적는다.
  for (const [layer, stages] of passed) {
    cells[layer] = { s: 'done', label: '✓', note: stages.join(' · ') }
  }
  for (const [layer, stages] of ahead) {
    if (layer !== current) {
      cells[layer] = { s: 'next', label: stages.join(' · '), note: passed.has(layer) ? `${passed.get(layer)?.join(' · ')} ✓` : undefined }
    }
  }
  // 단계 역할이 도는 동안 러너(L3)도 그 항목을 잡고 있다.
  if (current === 'L3a') {
    cells.L3 = { s: 'done', label: '러너', note: bad ? '멈춤' : undefined, bad }
  }
  cells[current] = { s: 'now', label: item.stage, note: STATUS_NOTE[item.status] ?? item.status, bad }
  const spec = item.spec_ref ? input.specs.find((s) => s.id === item.spec_ref) : undefined
  if (item.spec_ref) {
    cells.L1 = { s: 'done', label: '✓', note: item.spec_ref }
    cells.L2 = { s: 'done', label: '✓', note: spec && !spec.unreadable ? `명세 항목 ${spec.items.length}개` : undefined }
    cells.L5 = { s: 'next', label: 'drift', note: spec?.codeSync ? `code_sync ${spec.codeSync}` : 'code_sync 비어 있음' }
  } else if (item.route === 'design') {
    cells.L1 = { s: 'next', label: '설계' }
  }
  const ids = new Set([item.key, item.item_id ?? ''].filter(Boolean))
  const gates = pending.filter((g) => ids.has(g.item))
  if (gates.length > 0 && current !== 'L4') {
    cells.L4 = { s: 'next', label: `게이트 ${gates.length}`, note: '판정 대기', bad: true }
  }

  const details: string[] = []
  const latest = input.awTasks
    .filter((t) => ids.has(t.item))
    .sort((a, b) => (a.created_at ?? '').localeCompare(b.created_at ?? ''))
    .at(-1)
  if (latest && typeof latest.result === 'string' && latest.result.trim() !== '') {
    details.push(`${latest.id} ${latest.status}: ${short(latest.result, 240)}`)
  } else if (latest) {
    details.push(`${latest.id} ${latest.status}`)
  }
  for (const g of gates) {
    details.push(`게이트 ${g.id} ${g.kind} · ${short(g.question, 160)}`)
  }
  if (item.review_round) details.push(`리뷰 ${item.review_round}회차`)
  if (item.verify_run) details.push(`검증 ${item.verify_run}회차`)
  const r = item.rollbacks ?? {}
  const counted = Object.entries(r).filter(([, n]) => typeof n === 'number' && n > 0)
  if (counted.length > 0) {
    details.push(`되돌림 ${counted.map(([k, n]) => `${k} ${n}`).join(' · ')}`)
  }
  const tags: string[] = [item.item_id || item.key]
  if (item.change_ref) {
    tags.push(changeTag(item.change_ref, input.prs))
  }
  if (item.spec_ref) {
    tags.push(item.spec_ref)
    if (item.step) tags.push(item.step)
  }
  tags.push(item.route)
  return {
    key: item.key,
    title: item.item_title || latest?.title || item.key,
    tags,
    cells,
    current,
    details,
    bad,
    source: 'item'
  }
}

// ---- 끝난 작업 항목 ----

const CLOSED_ITEM = new Set(['done', 'closed'])

export function isClosedItem(item: AwItem): boolean {
  return CLOSED_ITEM.has(item.status) || item.stage === 'done'
}

/** 끝난 작업 항목이 거친 층. 러너(L3) · 단계 역할(L3a) · 감독(L4)은 모든 경로가 거친다. */
export function passedLayers(item: AwItem, specs: readonly SpecInfo[]): Layer[] {
  const out = new Set<Layer>(['L3', 'L3a', 'L4'])
  if (item.route === 'design') {
    out.add('L1')
  }
  const spec = item.spec_ref ? specs.find((s) => s.id === item.spec_ref) : undefined
  if (item.spec_ref) {
    out.add('L1')
    out.add('L2')
  }
  if (spec?.codeSync === 'synced') {
    out.add('L5')
  }
  return LAYERS.filter((l) => out.has(l))
}

export function doneRows(input: LayersInput, max: number): DoneRow[] {
  return input.awItems
    .filter(isClosedItem)
    .map((item): DoneRow => {
      const n = prNumberOf(item.change_ref)
      const pr = n === null ? undefined : input.prs.get(n)
      return {
        key: item.item_id || item.key,
        title: item.item_title || item.key,
        status: item.status,
        finishedAt: pr?.mergedAt ?? item.finished_at ?? item.updated_at ?? null,
        route: routeOf(item.route),
        layers: passedLayers(item, input.specs),
        change: item.change_ref ?? null,
        changeState: pr?.state ?? null
      }
    })
    .sort((a, b) => (b.finishedAt ?? '').localeCompare(a.finishedAt ?? ''))
    .slice(0, max)
}
