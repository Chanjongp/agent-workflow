// L1 명세, L2 작업 항목 연결, L5 기록은 명세별로 판단한다.
import { emptyCells, type OpenRow, type SpecInfo, type SpecSummary } from './schema'

function specRow(spec: SpecInfo, now: number): OpenRow {
  const cells = emptyCells()
  cells.L1 = { s: 'done', label: '✓', note: spec.status }
  const tags = [spec.id, ...spec.items]
  if (spec.lockSince !== null) {
    const minutes = Math.max(0, Math.round((now - spec.lockSince) / 60000))
    cells.L2 = { s: 'now', label: '분해 확인', note: `작업 항목 없음 · 잠금 ${minutes}분 전` }
    cells.L3 = { s: 'next', label: 'run-item' }
    cells.L3a = { s: 'next', label: 'analyze' }
    cells.L4 = { s: 'next' }
    return {
      key: spec.id,
      title: spec.title,
      tags,
      cells,
      current: 'L2',
      details: ['분해 잠금 파일이 남아 있어요. 작업 항목이 생기지 않으면 분해 상태를 확인하세요.'],
      bad: false,
      source: 'spec'
    }
  }
  if (spec.items.length > 0) cells.L2 = { s: 'done', label: '✓' }
  cells.L4 = { s: 'now', label: '착수 전', note: '러너 없음' }
  cells.L3 = { s: 'next' }
  cells.L3a = { s: 'next', label: 'analyze' }
  cells.L5 = { s: 'next', label: 'drift' }
  return {
    key: spec.id,
    title: spec.title,
    tags,
    cells,
    current: 'L4',
    details: [spec.items.length ? '남은 작업 항목에 러너 상태가 없어요.' : '아직 명세에 작업 항목이 연결되지 않았어요.'],
    bad: false,
    source: 'spec'
  }
}

function specDriftRow(spec: SpecInfo): OpenRow {
  const cells = emptyCells()
  cells.L1 = { s: 'done', label: '✓' }
  cells.L2 = { s: 'done', label: '✓' }
  cells.L3 = { s: 'done', label: '✓' }
  cells.L3a = { s: 'done', label: '✓' }
  cells.L4 = { s: 'done', label: '✓' }
  cells.L5 = { s: 'now', label: 'drift', note: spec.codeSync ? `code_sync ${spec.codeSync}` : 'code_sync 비어 있음' }
  return {
    key: spec.id,
    title: spec.title,
    tags: [spec.id, ...spec.items],
    cells,
    current: 'L5',
    details: [spec.codeSync ? '명세와 코드의 판정 결과를 확인하세요.' : '연결된 작업이 모두 끝났어요. 명세와 코드를 비교한 기록이 없어요.'],
    bad: false,
    source: 'spec'
  }
}

export function addSpecs(
  open: OpenRow[], specs: SpecInfo[], now: number,
  known: Set<string>, finished: Set<string>, queuedKeys: Set<string>
): SpecSummary[] {
  for (const spec of specs) {
    if (spec.unreadable || spec.status !== 'approved' || spec.codeSync === 'synced') {
      continue
    }
    const running = spec.items.some((i) => (known.has(i) && !finished.has(i)) || queuedKeys.has(i))
    if (running) {
      continue
    }
    if (spec.lockSince === null && spec.items.length > 0 && spec.items.every((i) => finished.has(i))) {
      open.push(specDriftRow(spec))
    } else {
      open.push(specRow(spec, now))
    }
  }

  return specs.map((spec) => ({
    id: spec.id, title: spec.title, status: spec.status, items: spec.items,
    unreadable: !!spec.unreadable,
    finished: spec.items.filter((id) => finished.has(id)).length,
    codeSync: spec.codeSync, records: spec.records ?? []
  }))
}
