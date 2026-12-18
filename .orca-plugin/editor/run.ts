// Orca Run 전용 카드와 목록. 터미널을 여는 동작은 보드에서 받는다.
import type { BoardSnapshot, GateRow, Health, QueueRow, RecentRow, SupervisorCard, WorkerCard } from '../src/model'
import { ago, dataTable, empty, h, heading, icon, type Child } from './ui'

export const HEALTH_LABEL: Record<Health, string> = {
  working: '작업 중',
  idle: '쉬는 중',
  needs: '입력 대기',
  failed: '실패',
  dead: '멈춤 의심',
  unknown: '확인 불가'
}

export const AGENT_STATE_LABEL: Record<string, string> = {
  working: '작업 중',
  waiting: '입력 대기',
  blocked: '막힘',
  done: '턴 끝',
  unknown: '상태 모름'
}

function renderGates(gates: readonly GateRow[], limit: number): HTMLElement | null {
  if (gates.length === 0) {
    return null
  }
  const shown = gates.slice(0, limit)
  return h(
    'div',
    { class: 'gates' },
    h('span', { class: 'muted' }, `판정 대기 게이트 ${gates.length}`),
    h('ul', {}, ...shown.map((g) => h('li', {}, g.question))),
    gates.length > limit ? h('span', { class: 'muted' }, `… 외 ${gates.length - limit}개`) : null
  )
}

function renderSupervisor(snap: BoardSnapshot, now: number): HTMLElement {
  const sup: SupervisorCard | null = snap.supervisor
  if (!sup) {
    return h(
      'section',
      { class: 'card supervisor h-unknown' },
      h('div', { class: 'title' }, '감독'),
      h('div', { class: 'muted' }, snap.supervisorNote ?? '감독 정보가 없어요')
    )
  }
  const health: Health =
    sup.state === 'working' ? 'working' : sup.state === 'waiting' || sup.state === 'blocked' ? 'needs' : 'idle'
  return h(
    'section',
    { class: `card supervisor h-${health}` },
    h(
      'div',
      { class: 'card-head' },
      h('span', { class: 'supervisor-mark' }, icon('L4', 18), '감독'),
      h('span', { class: 'title' }, sup.title),
      h('span', { class: 'badge' }, AGENT_STATE_LABEL[sup.state] ?? sup.state)
    ),
    h(
      'div',
      { class: 'meta' },
      h('span', {}, `마지막 활동 ${ago(sup.updatedAt, now)}`),
      sup.model ? h('span', {}, `${sup.model}${sup.effort ? ` · ${sup.effort}` : ''}`) : null,
      sup.launchedAt ? h('span', {}, `인계 ${sup.launchedAt.replace('T', ' ').slice(0, 16)}`) : null,
      h('span', { class: 'mono' }, sup.sessionId.slice(0, 8)),
      snap.supervisorNote ? h('span', {}, snap.supervisorNote) : null
    ),
    sup.lastMessage ? h('p', { class: 'lastmsg' }, sup.lastMessage) : null
  )
}

function renderWorker(
  w: WorkerCard, now: number, focusNote: string | undefined,
  focusTerminal: (w: { taskId: string; terminal: string | null }) => void
): HTMLElement {
  const note = focusNote ?? w.tailNote
  let button: HTMLElement | null = null
  if (w.terminal) {
    button = h('button', { type: 'button', 'data-focus': `terminal:${w.taskId}` }, icon('terminal'), '터미널 열기')
    button.addEventListener('click', () => void focusTerminal(w))
  }
  return h(
    'article',
    { class: `card h-${w.health}` },
    h(
      'div',
      { class: 'card-head' },
      w.stage ? h('span', { class: 'tag' }, w.stage) : null,
      w.issue ? h('span', { class: 'tag mono' }, w.issue) : null,
      h('span', { class: 'badge' }, HEALTH_LABEL[w.health])
    ),
    h('div', { class: 'title' }, w.rest || w.title),
    h(
      'div',
      { class: 'meta' },
      w.agent ? h('span', {}, w.agent) : null,
      w.state ? h('span', {}, `상태 ${w.state}`) : null,
      h('span', {}, w.liveness),
      w.activity ? h('span', {}, w.activity) : null,
      w.lastActivity ? h('span', {}, `활동 ${w.lastActivity}`) : null,
      w.attention.length > 0 ? h('span', {}, `확인 필요 · ${w.attention.join(', ')}`) : null,
      w.waitingOnHuman && w.waitingOnHuman !== 'unknown' ? h('span', {}, `응답 대기 · ${w.waitingOnHuman}`) : null,
      h('span', {}, `시작 ${ago(w.createdAt, now)}`)
    ),
    renderGates(w.gates, 3),
    w.tail.length > 0 ? h('pre', { class: 'tail', 'data-task': w.taskId }, w.tail.join('\n')) : null,
    h(
      'div',
      { class: 'foot' },
      button,
      note ? h('span', { class: 'note muted', role: 'status' }, note) : null,
      h('span', { class: 'spacer' }),
      w.dispatchId ? h('span', { class: 'mono muted' }, w.dispatchId) : null
    )
  )
}

function renderQueue(rows: readonly QueueRow[], now: number, gatesKnown: boolean): HTMLElement {
  return h('section', {}, heading('대기 Task', rows.length),
    rows.length
      ? dataTable('대기 Task', ['Task', '상태', '게이트', '만든 때'],
        rows.map((r) => [r.title, r.status, gatesKnown ? String(r.gates.length) : '?', ago(r.createdAt, now)]))
      : empty('대기 중인 Task가 없어요.', 'clock')
  )
}

function renderRecent(rows: readonly RecentRow[], now: number): HTMLElement {
  return h('section', {}, heading('최근 끝난 Task', rows.length),
    rows.length
      ? dataTable('최근 끝난 Task', ['Task', '결과', '끝난 때'],
        rows.map((r) => [r.title, r.status, ago(r.completedAt, now)]))
      : empty('끝난 Task가 없어요.', 'check')
  )
}

function chip(label: string, value: string, tone: '' | 'warn' | 'danger'): HTMLElement {
  return h('span', { class: `chip${tone ? ` ${tone}` : ''}` }, `${label} `, h('b', {}, value))
}

export function renderRun(
  snap: BoardSnapshot | null,
  now: number,
  loading: boolean,
  focusNote: ReadonlyMap<string, string>,
  focusTerminal: (w: { taskId: string; terminal: string | null }) => void
): Child[] {
  const parts: Child[] = []
  if (snap && snap.errors.length > 0) {
    parts.push(
      h(
        'div',
        { class: 'errors', role: 'alert' },
        h('div', {}, '일부 정보를 읽지 못했어요'),
        h('ul', {}, ...snap.errors.map((e) => h('li', { class: 'mono' }, e)))
      )
    )
  }
  if (!snap) {
    parts.push(empty(loading ? '불러오는 중…' : '아직 데이터가 없어요', 'run'))
  } else if (!snap.runId) {
    parts.push(empty(snap.supervisorNote ?? '표시할 Run이 없어요.', 'run'))
  } else {
    const c = snap.counts
    const gatesKnown = !snap.unavailable.includes('gate-list')
    parts.push(
      h(
        'div',
        { class: 'chips' },
        chip('워커', String(c.workers), ''),
        chip('판정 대기 게이트', gatesKnown ? String(c.gates) : '?', !gatesKnown || c.gates > 0 ? 'warn' : ''),
        chip('입력 대기', String(c.needs), c.needs > 0 ? 'warn' : ''),
        chip('실패', String(c.failed), c.failed > 0 ? 'danger' : ''),
        chip('멈춤 의심', String(c.dead), c.dead > 0 ? 'danger' : ''),
        c.unknown > 0 ? chip('확인 불가', String(c.unknown), 'warn') : null,
        chip('대기 Task', String(c.queue), '')
      )
    )
    parts.push(renderSupervisor(snap, now))
    if (snap.workers.length) parts.push(heading('워커 현황'))
    parts.push(
      snap.workers.length === 0
        ? empty('실행 중인 워커가 없어요.', 'terminal')
        : h('section', { class: 'grid' }, ...snap.workers.map((w) => renderWorker(w, now, focusNote.get(w.taskId), focusTerminal)))
    )
    if (snap.hiddenWorkers > 0) {
      parts.push(h('p', { class: 'more muted' }, `카드로 그리지 않은 워커 ${snap.hiddenWorkers}개가 더 있어요`))
    }
    parts.push(h('div', { class: 'lower' }, renderQueue(snap.queue, now, gatesKnown), renderRecent(snap.recent, now)))
  }
  return parts
}
