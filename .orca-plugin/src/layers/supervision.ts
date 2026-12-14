// L4 감독 대기열. 같은 항목에 대한 재시도는 한 줄로 모은다.
import { emptyCells, short, type AwGate, type AwTask, type OpenRow } from './schema'

/** 화면에 이미 표시한 종류 · 작업 항목 · 단계는 질문 앞에서 한 번만 뺀다. */
export function pendingGates(gates: AwGate[]): AwGate[] {
  return gates.filter((g) => g.status === 'pending').map((g) => {
    const { kind, item, stage } = g
    let question = g.question.trim()
    if (kind && item) {
      for (const head of [`${kind} ${item} ${stage} `, `${kind} ${item} `]) {
        if (question.startsWith(head)) {
          question = question.slice(head.length)
          break
        }
      }
    }
    // 워커 질문 뒤의 메시지 ID와 추천 번호는 전송용 표지다. 추천 근거는 본문에 남긴다.
    if (g.options) question = question.replace(/\s+\[ask:[^\]\s]+\](?:\s+\[due:[^\]\s]+\])?(?:\s+\[rec:\d+\])?$/, '')
    return { ...g, question: short(question, g.options ? 300 : 240) }
  })
}

/** dispatch/v1 기동 명세의 `KEY: value` 줄. */
export function specLine(spec: string | undefined, name: string): string | null {
  const m = new RegExp(`^${name}:\\s*(.+)$`, 'm').exec(spec ?? '')
  return m ? m[1].trim() : null
}

function queueRow(task: AwTask, position: number): OpenRow {
  const cells = emptyCells()
  const title = specLine(task.spec, 'TITLE') ?? task.title
  const route = (specLine(task.spec, 'ROUTE') ?? '').split(/\s/)[0]
  const assigned = task.status === 'dispatched'
  cells.L4 = { s: 'now', label: assigned ? '상태 확인' : '대기열', note: `${task.id} ${task.status}` }
  if (route === 'design') {
    cells.L1 = { s: 'next', label: '설계' }
  } else {
    cells.L3 = { s: 'next', label: 'run-item' }
    cells.L3a = { s: 'next', label: 'analyze' }
  }
  const tags = [task.item, task.stage, ...(route ? [route] : [])]
  if (task.exempt) {
    tags.push('판단 슬롯 예외')
  }
  return {
    key: task.item,
    title,
    tags,
    cells,
    current: 'L4',
    details: [assigned ? '워커에 배정했지만 작업 항목 상태가 없어요.' : `대기열 ${position}번째 · 작업 항목 상태가 없어요.`],
    bad: false,
    source: 'queue'
  }
}

const OPEN_TASK = new Set(['pending', 'dispatched', 'ready', 'blocked'])

export function addQueue(open: OpenRow[], tasks: AwTask[], known: Set<string>): Set<string> {
  const queued = tasks
    .filter((t) => OPEN_TASK.has(t.status) && t.stage !== 'gate' && t.item !== '' && !known.has(t.item))
    .sort((a, b) => (a.created_at ?? a.id).localeCompare(b.created_at ?? b.id))
  const queuedKeys = new Set<string>()
  for (const t of queued) {
    if (queuedKeys.has(t.item)) {
      continue
    }
    queuedKeys.add(t.item)
    open.push(queueRow(t, queuedKeys.size))
  }

  return queuedKeys
}
