// 스냅샷을 조립한다. 파일과 CLI 읽기는 layers/sources.ts에서만 한다.
import { doneRows, isClosedItem, itemRow, layerOfStage } from './layers/items'
import { emptyCells, LAYERS, type Layer, type LayersInput, type LayersSnapshot, type ManualEntry, type OpenRow } from './layers/schema'
import { addSpecs } from './layers/specs'
import { addQueue, pendingGates } from './layers/supervision'

export * from './layers/schema'
export { layerOfStage, passedLayers, prNumberOf, routeOf } from './layers/items'
export { specLine } from './layers/supervision'
export { gatherLayers, parseSpecIndex, yamlList, type LayersIo, type LayersOptions } from './layers/sources'

function manualRow(m: ManualEntry, i: number): OpenRow {
  const cells = emptyCells()
  cells[m.layer] = { s: 'now', label: m.label ?? '', note: undefined }
  return {
    key: `board-${i}`,
    title: m.title,
    tags: [...(m.tags ?? []), '보드 파일'],
    cells,
    current: m.layer,
    details: m.note ? [m.note] : [],
    bad: false,
    source: 'board'
  }
}

export function assembleLayers(input: LayersInput, maxDone = 50): LayersSnapshot {
  const open: OpenRow[] = []
  const errors = [...input.errors]
  /** 진행 중이거나 끝난 작업 항목의 키 · 작업 항목 ID. */
  const known = new Set<string>()
  const finished = new Set<string>()

  const pending = pendingGates(input.awGates)
  for (const item of input.awItems) {
    const ids = [item.key, item.item_id ?? ''].filter(Boolean)
    ids.forEach((k) => known.add(k))
    if (isClosedItem(item)) {
      ids.forEach((k) => finished.add(k))
      continue
    }
    if (!layerOfStage(item.stage)) {
      errors.push(`${item.key}의 실행 단계를 확인할 수 없어 계층 집계에서 제외했어요.`)
      continue
    }
    open.push(itemRow(item, input, pending))
  }

  const queued = addQueue(open, input.awTasks, known)
  const specs = addSpecs(open, input.specs, input.now, known, finished, queued)
  input.manual.forEach((m, i) => open.push(manualRow(m, i)))

  const counts = Object.fromEntries(LAYERS.map((l) => [l, 0])) as Record<Layer, number>
  for (const row of open) {
    counts[row.current] += 1
  }
  return {
    generatedAt: input.now,
    project: input.project,
    counts,
    open,
    specs,
    pending,
    done: doneRows(input, maxDone),
    sources: input.sources,
    errors
  }
}

/** 보드 파일의 manual 칸을 검사한다. 맞지 않는 항목은 버린다. */
export function parseManual(raw: unknown): ManualEntry[] {
  if (!Array.isArray(raw)) {
    return []
  }
  const out: ManualEntry[] = []
  for (const v of raw.slice(0, 20)) {
    if (!v || typeof v !== 'object' || typeof v.title !== 'string' || !LAYERS.includes(v.layer as Layer)) {
      continue
    }
    out.push({
      title: v.title.slice(0, 200),
      layer: v.layer as Layer,
      label: typeof v.label === 'string' ? v.label.slice(0, 40) : undefined,
      note: typeof v.note === 'string' ? v.note.slice(0, 400) : undefined,
      tags: Array.isArray(v.tags) ? v.tags.filter((t: unknown): t is string => typeof t === 'string').slice(0, 6) : undefined
    })
  }
  return out
}
