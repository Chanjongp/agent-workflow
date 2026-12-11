// .awboard 파일을 여는 커스텀 에디터. 파일은 설정(보기 · Run · 갱신 간격 · 대상 프로젝트)만 담고,
// 화면은 워커가 답하는 스냅샷으로 그린다. 파일을 고치지 않는다.
import type { LayersSnapshot } from '../src/layers'
import type { BoardSnapshot, GateRow, Health, QueueRow, RecentRow, SupervisorCard, WorkerCard } from '../src/model'
import { parseTargetFields, type TargetFields } from '../src/target'
import { LAYERS_STYLE, renderLayers, type LayersViewState } from './layers'

interface BoardConfig {
  /** run = Run 하나의 감독 · 워커 보드, layers = 작업 항목별 agent-workflow 층 보기. */
  view: 'run' | 'layers'
  run: string
  refreshSeconds: number
  /** 층 보기에서 손으로 적은 항목. 워커가 검사한다. */
  manual: unknown
  /** 이 보드가 볼 프로젝트(profile · project · stateDir · specsDir · repo · orchestrator). 플러그인 설정 위에 겹친다. */
  target: TargetFields
}

const DEFAULT_CONFIG: BoardConfig = { view: 'run', run: 'auto', refreshSeconds: 10, manual: [], target: {} }
/** 에이전트 상태 이벤트로 다시 읽을 때 지킬 최소 간격. 이벤트는 모든 에이전트에서 온다. */
const EVENT_MIN_GAP_MS = 5000
const EVENT_DEBOUNCE_MS = 1500

const HEALTH_LABEL: Record<Health, string> = {
  working: '작업 중',
  idle: '쉬는 중',
  needs: '입력 대기',
  failed: '실패',
  dead: '멈춤 의심',
  unknown: '확인 불가'
}

const AGENT_STATE_LABEL: Record<string, string> = {
  working: '작업 중',
  waiting: '입력 대기',
  blocked: '막힘',
  done: '턴 끝',
  unknown: '상태 모름'
}

const STYLE = `
:root { color-scheme: light dark; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--orca-background); color: var(--orca-foreground);
  font: 13px/1.45 var(--orca-font-sans, system-ui, sans-serif); }
button, select { font: inherit; color: var(--orca-foreground); background: var(--orca-secondary);
  border: 1px solid var(--orca-border); border-radius: calc(var(--orca-radius, 8px) - 2px); padding: 3px 10px; cursor: pointer; }
button:disabled { opacity: 0.5; cursor: default; }
button:hover:not(:disabled), select:hover { background: var(--orca-accent); color: var(--orca-accent-foreground); }
button:focus-visible, select:focus-visible { outline: 2px solid var(--orca-ring); outline-offset: 1px; }
select { max-width: min(100%, 420px); }
.wrap { padding: 14px 16px 28px; max-width: 2200px; margin: 0 auto; }
.top { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin-bottom: 10px; }
.top h1 { font-size: 15px; margin: 0 6px 0 0; }
.muted { color: var(--orca-muted-foreground); }
.mono { font-family: var(--orca-font-mono, ui-monospace, monospace); font-size: 12px; }
.spacer { flex: 1; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.chip { border: 1px solid var(--orca-border); border-radius: 999px; padding: 2px 10px; background: var(--orca-card); }
.chip b { font-variant-numeric: tabular-nums; }
.chip.warn { border-color: #d9a400; }
.chip.danger { border-color: var(--orca-destructive); }
.errors { border: 1px solid var(--orca-destructive); border-radius: var(--orca-radius, 8px); padding: 8px 12px; margin-bottom: 12px; }
.errors ul { margin: 4px 0 0; padding-left: 18px; }
.errors li { word-break: break-all; }
.card { background: var(--orca-card); color: var(--orca-card-foreground); border: 1px solid var(--orca-border);
  border-left-width: 4px; border-radius: var(--orca-radius, 8px); padding: 10px 12px; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.h-working { border-left-color: #2f9e44; }
.h-idle { border-left-color: var(--orca-border); }
.h-needs { border-left-color: #d9a400; }
.h-failed, .h-dead { border-left-color: var(--orca-destructive); }
.h-unknown { border-left-color: #4c7bd9; }
.card-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.tag { border-radius: 4px; padding: 0 6px; background: var(--orca-muted); color: var(--orca-foreground); font-size: 12px; }
.badge { margin-left: auto; border-radius: 999px; padding: 0 8px; font-size: 12px; border: 1px solid currentColor; }
.b-working { color: #2f9e44; } .b-idle { color: var(--orca-muted-foreground); }
.b-needs { color: #b88a00; } .b-failed, .b-dead { color: var(--orca-destructive); } .b-unknown { color: #4c7bd9; }
.title { font-weight: 600; overflow-wrap: anywhere; }
.meta { display: flex; flex-wrap: wrap; gap: 4px 10px; font-size: 12px; color: var(--orca-muted-foreground); }
.supervisor { margin-bottom: 12px; }
.lastmsg { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 7.5em; overflow: auto; }
.grid { display: grid; gap: 12px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 420px), 1fr)); margin-bottom: 8px; }
.gates { border-top: 1px dashed var(--orca-border); padding-top: 6px; }
.gates ul { margin: 4px 0 0; padding-left: 18px; }
.gates li { overflow-wrap: anywhere; }
pre.tail { margin: 0; padding: 8px; border-radius: 6px; background: var(--orca-background); border: 1px solid var(--orca-border);
  font: 11.5px/1.4 var(--orca-font-mono, ui-monospace, monospace); white-space: pre-wrap; overflow-wrap: anywhere;
  height: 240px; overflow: auto; }
.foot { display: flex; align-items: center; gap: 8px; }
.foot .note { font-size: 12px; }
.more { margin: 0 0 16px; }
.lower { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr)); margin-top: 8px; }
.section h2 { font-size: 13px; margin: 0 0 6px; }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 4px 6px; border-bottom: 1px solid var(--orca-border); vertical-align: top; }
th { font-weight: 600; color: var(--orca-muted-foreground); font-size: 12px; }
td.t { overflow-wrap: anywhere; }
.empty { color: var(--orca-muted-foreground); padding: 8px 0; }
`

type Child = Node | string | null | undefined | false

function h(tag: string, attrs: Record<string, string> = {}, ...children: Child[]): HTMLElement {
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

function ago(ms: number | null, now: number): string {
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

function parseConfig(text: string): { config: BoardConfig; note: string | null } {
  if (text.trim() === '') {
    return { config: DEFAULT_CONFIG, note: null }
  }
  try {
    const raw: unknown = JSON.parse(text)
    const rec = typeof raw === 'object' && raw !== null ? (raw as Record<string, unknown>) : {}
    const run = typeof rec.run === 'string' && rec.run.trim() !== '' ? rec.run.trim() : DEFAULT_CONFIG.run
    const view = rec.view === 'layers' ? 'layers' : 'run'
    const fallback = view === 'layers' ? 30 : 10
    const sec = typeof rec.refreshSeconds === 'number' ? Math.min(600, Math.max(5, Math.trunc(rec.refreshSeconds))) : fallback
    return { config: { view, run, refreshSeconds: sec, manual: rec.manual ?? [], target: parseTargetFields(rec) }, note: null }
  } catch {
    return { config: DEFAULT_CONFIG, note: '보드 파일이 JSON 이 아니라 기본 설정으로 보여요' }
  }
}

const state = {
  config: DEFAULT_CONFIG,
  configNote: null as string | null,
  /** Run 선택 상자에서 고른 값. null 이면 보드 파일의 run 을 따른다. */
  run: null as string | null,
  snapshot: null as BoardSnapshot | null,
  layers: null as LayersSnapshot | null,
  layersView: { route: 'all' } as LayersViewState,
  error: null as string | null,
  loading: false,
  queued: false,
  /** 마지막으로 읽기를 끝낸 시각. 이벤트로 다시 읽을 때 최소 간격을 여기서 잰다. */
  lastRefreshAt: 0,
  /** 보드 파일의 대상 · 보기가 바뀔 때마다 1 오른다. 읽기 전에 잡은 값과 다르면 그 결과를 버린다. */
  targetGen: 0,
  focusNote: new Map<string, string>(),
  /** 감독 세션으로 이동 버튼의 결과. 4초 뒤 지운다. */
  supervisorNote: null as string | null
}

// 머리줄은 한 번 만들어 두고 내용만 고친다. 다시 그리면 열린 선택 상자와 누르던 버튼이 사라진다.
const runSelect = h('select', { 'aria-label': 'Run' }) as HTMLSelectElement
const metaText = h('span', { class: 'muted' })
const updatedText = h('span', { class: 'muted' })
const refreshButton = h('button', { type: 'button' }, '새로고침') as HTMLButtonElement
const supervisorButton = h('button', { type: 'button' }, '감독 세션으로 이동') as HTMLButtonElement
const supervisorNoteText = h('span', { class: 'muted' })
const titleText = h('h1', {}, 'Agent Workflow Board')
const header = h(
  'header',
  { class: 'top' },
  titleText,
  runSelect,
  supervisorButton,
  supervisorNoteText,
  metaText,
  h('span', { class: 'spacer' }),
  updatedText,
  refreshButton
)
const body = h('div')
const root = h('div', { class: 'wrap' }, header, body)
let runOptionsKey = ''
/** 선택 상자를 열어 둔 동안에는 목록을 바꾸지 않는다. 값을 고르면 포커스가 남아도 닫힌 것으로 본다. */
let selectOpen = false
let timer: ReturnType<typeof setInterval> | null = null
let eventTimer: ReturnType<typeof setTimeout> | null = null

function selectedRun(): string {
  return state.run ?? state.config.run
}

function updateHeader(now: number): void {
  const layers = state.config.view === 'layers'
  const project = state.layers?.project ?? state.config.target.project ?? ''
  titleText.textContent = layers ? `${project ? `${project} ` : ''}작업 항목 × agent-workflow 층` : 'Agent Workflow Board'
  runSelect.hidden = layers
  supervisorButton.hidden = layers
  supervisorNoteText.hidden = layers
  if (layers) {
    metaText.textContent = 'L1 설계 · L2 계획 · L3 러너 · L3a 단계 역할 · L4 감독 · L5 기록'
    updatedText.textContent = state.layers ? `갱신 ${ago(state.layers.generatedAt, now)} · ${state.config.refreshSeconds}초마다` : ''
    refreshButton.textContent = state.loading ? '갱신 중…' : '새로고침'
    return
  }
  const snap = state.snapshot
  const wanted = selectedRun()
  const runs = snap?.runs ?? []
  const ids = runs.map((r) => r.id)
  const extra = wanted !== 'auto' && !ids.includes(wanted) ? [wanted] : []
  const key = JSON.stringify([runs, extra])
  if (key !== runOptionsKey && !selectOpen) {
    runOptionsKey = key
    runSelect.replaceChildren(
      h('option', { value: 'auto' }, '자동 (대상 프로젝트의 Run)'),
      ...runs.map((r) => h('option', { value: r.id }, `${r.objective || r.id} · ${r.id}`)),
      ...extra.map((id) => h('option', { value: id }, `${id} (목록에 없음)`))
    )
  }
  if (!selectOpen) {
    runSelect.value = wanted
  }
  metaText.textContent = snap?.runId ? `${snap.objective} · ${snap.runId} · gen ${snap.generation ?? '-'}` : ''
  updatedText.textContent = snap ? `갱신 ${ago(snap.generatedAt, now)} · ${state.config.refreshSeconds}초마다` : ''
  refreshButton.textContent = state.loading ? '갱신 중…' : '새로고침'
  const worktree = snap?.supervisor?.worktreeId ?? null
  supervisorButton.disabled = worktree === null
  supervisorButton.title = worktree
    ? `감독 채팅이 열린 워크스페이스를 띄워요: ${worktree.split('::')[1] ?? worktree}. 채팅 탭이 안 보이면 그 워크스페이스에서 탭을 고르세요.`
    : '감독 채팅이 열린 워크스페이스를 찾지 못했어요'
  supervisorNoteText.textContent = state.supervisorNote ?? ''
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
      h('span', { class: 'tag' }, '감독'),
      h('span', { class: 'title' }, sup.title),
      h('span', { class: `badge b-${health}` }, AGENT_STATE_LABEL[sup.state] ?? sup.state)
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

function renderWorker(w: WorkerCard, now: number): HTMLElement {
  const note = state.focusNote.get(w.taskId) ?? w.tailNote
  let button: HTMLElement | null = null
  if (w.terminal) {
    button = h('button', { type: 'button' }, '터미널 열기')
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
      h('span', { class: `badge b-${w.health}` }, HEALTH_LABEL[w.health])
    ),
    h('div', { class: 'title' }, w.rest || w.title),
    h(
      'div',
      { class: 'meta' },
      w.agent ? h('span', {}, w.agent) : null,
      w.state ? h('span', {}, `state ${w.state}`) : null,
      h('span', {}, w.liveness),
      w.activity ? h('span', {}, w.activity) : null,
      w.lastActivity ? h('span', {}, `활동 ${w.lastActivity}`) : null,
      w.attention.length > 0 ? h('span', {}, `attention: ${w.attention.join(', ')}`) : null,
      w.waitingOnHuman && w.waitingOnHuman !== 'unknown' ? h('span', {}, `사람 대기: ${w.waitingOnHuman}`) : null,
      h('span', {}, `시작 ${ago(w.createdAt, now)}`)
    ),
    renderGates(w.gates, 3),
    w.tail.length > 0 ? h('pre', { class: 'tail', 'data-task': w.taskId }, w.tail.join('\n')) : null,
    h(
      'div',
      { class: 'foot' },
      button,
      note ? h('span', { class: 'note muted' }, note) : null,
      h('span', { class: 'spacer' }),
      w.dispatchId ? h('span', { class: 'mono muted' }, w.dispatchId) : null
    )
  )
}

function renderQueue(rows: readonly QueueRow[], now: number): HTMLElement {
  return h(
    'section',
    { class: 'section' },
    h('h2', {}, `대기 Task ${rows.length}`),
    rows.length === 0
      ? h('div', { class: 'empty' }, '기다리는 Task 가 없어요')
      : h(
          'table',
          {},
          h('thead', {}, h('tr', {}, h('th', {}, 'Task'), h('th', {}, '상태'), h('th', {}, '게이트'), h('th', {}, '만든 때'))),
          h(
            'tbody',
            {},
            ...rows.map((r) =>
              h(
                'tr',
                {},
                h('td', { class: 't' }, r.title),
                h('td', {}, r.status),
                h('td', {}, String(r.gates.length)),
                h('td', {}, ago(r.createdAt, now))
              )
            )
          )
        )
  )
}

function renderRecent(rows: readonly RecentRow[], now: number): HTMLElement {
  return h(
    'section',
    { class: 'section' },
    h('h2', {}, '최근 끝난 Task'),
    rows.length === 0
      ? h('div', { class: 'empty' }, '끝난 Task 가 없어요')
      : h(
          'table',
          {},
          h('thead', {}, h('tr', {}, h('th', {}, 'Task'), h('th', {}, '결과'), h('th', {}, '끝난 때'))),
          h(
            'tbody',
            {},
            ...rows.map((r) =>
              h('tr', {}, h('td', { class: 't' }, r.title), h('td', {}, r.status), h('td', {}, ago(r.completedAt, now)))
            )
          )
        )
  )
}

function chip(label: string, value: string, tone: '' | 'warn' | 'danger'): HTMLElement {
  return h('span', { class: `chip${tone ? ` ${tone}` : ''}` }, `${label} `, h('b', {}, value))
}

function render(): void {
  // 사용자가 위로 올려 둔 터미널 꼬리는 그 자리를 지키고, 맨 아래에 있던 것은 새 줄을 따라간다.
  const scroll = new Map<string, { top: number; pinned: boolean }>()
  body.querySelectorAll<HTMLElement>('pre.tail').forEach((pre) => {
    scroll.set(pre.dataset.task ?? '', {
      top: pre.scrollTop,
      pinned: pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 4
    })
  })

  const snap = state.snapshot
  const now = Date.now()
  updateHeader(now)

  if (state.config.view === 'layers') {
    const head: Child[] = []
    if (state.configNote) {
      head.push(h('div', { class: 'errors' }, state.configNote))
    }
    if (state.error) {
      head.push(h('div', { class: 'errors' }, state.layers ? `새로 읽지 못해 이전 화면을 보여요: ${state.error}` : `보드를 그리지 못했어요: ${state.error}`))
    }
    const main = state.layers
      ? renderLayers(h, state.layers, state.layersView, render)
      : [h('div', { class: 'empty' }, state.loading ? '불러오는 중…' : '아직 데이터가 없어요')]
    body.replaceChildren(...head.filter((p): p is Node => Boolean(p)), ...main)
    return
  }

  const parts: Child[] = []
  if (state.configNote) {
    parts.push(h('div', { class: 'errors' }, state.configNote))
  }
  if (state.error) {
    parts.push(
      h('div', { class: 'errors' }, snap ? `새로 읽지 못해 이전 화면을 보여요: ${state.error}` : `보드를 그리지 못했어요: ${state.error}`)
    )
  }
  if (snap && snap.errors.length > 0) {
    parts.push(
      h(
        'div',
        { class: 'errors' },
        h('div', {}, '일부 정보를 읽지 못했어요'),
        h('ul', {}, ...snap.errors.map((e) => h('li', { class: 'mono' }, e)))
      )
    )
  }
  if (!snap) {
    parts.push(h('div', { class: 'empty' }, state.loading ? '불러오는 중…' : '아직 데이터가 없어요'))
  } else if (!snap.runId) {
    parts.push(h('div', { class: 'empty' }, snap.supervisorNote ?? '표시할 Run 이 없어요'))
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
    parts.push(
      snap.workers.length === 0
        ? h('div', { class: 'empty' }, '지금 도는 워커가 없어요')
        : h('section', { class: 'grid' }, ...snap.workers.map((w) => renderWorker(w, now)))
    )
    if (snap.hiddenWorkers > 0) {
      parts.push(h('p', { class: 'more muted' }, `카드로 그리지 않은 워커 ${snap.hiddenWorkers}개가 더 있어요`))
    }
    parts.push(h('div', { class: 'lower' }, renderQueue(snap.queue, now), renderRecent(snap.recent, now)))
  }
  body.replaceChildren(...parts.filter((p): p is Node | string => Boolean(p)))

  body.querySelectorAll<HTMLElement>('pre.tail').forEach((pre) => {
    const prev = scroll.get(pre.dataset.task ?? '')
    pre.scrollTop = prev && !prev.pinned ? prev.top : pre.scrollHeight
  })
}

/**
 * 스냅샷을 다시 읽는다. 읽는 중에 사용자가 Run 을 바꾸거나 새로고침을 누르면(user) 끝난 뒤 한 번 더 읽고,
 * 주기 타이머·에이전트 이벤트(background)는 읽는 중이면 버린다.
 */
async function refresh(trigger: 'user' | 'background'): Promise<void> {
  if (state.loading) {
    if (trigger === 'user') {
      state.queued = true
    }
    return
  }
  state.loading = true
  render()
  const gen = state.targetGen
  if (state.config.view === 'layers') {
    try {
      const layers = await orca.plugin.request('board.layers', { manual: state.config.manual, target: state.config.target }, { timeoutMs: 90_000 })
      // 읽는 동안 보드 파일의 대상이 바뀌었으면 이 결과는 버리고 다시 읽는다.
      if (gen === state.targetGen) {
        state.layers = layers
        state.error = null
      } else {
        state.queued = true
      }
    } catch (e) {
      if (gen === state.targetGen) {
        const code = (e as { code?: unknown }).code
        state.error = `${typeof code === 'string' ? `${code}: ` : ''}${e instanceof Error ? e.message : String(e)}`
      } else {
        state.queued = true
      }
    } finally {
      state.loading = false
      state.lastRefreshAt = Date.now()
      render()
      if (state.queued) {
        state.queued = false
        void refresh('user')
      }
    }
    return
  }
  const wanted = selectedRun()
  try {
    const input = wanted === 'auto' ? { target: state.config.target } : { run: wanted, target: state.config.target }
    const snap = await orca.plugin.request('board.snapshot', input, { timeoutMs: 60_000 })
    // 읽는 동안 Run 이나 보드 파일의 대상을 바꿨으면 이 결과는 버리고 다시 읽는다.
    if (wanted === selectedRun() && gen === state.targetGen) {
      state.snapshot = snap
      state.error = null
    } else {
      state.queued = true
    }
  } catch (e) {
    if (gen !== state.targetGen) {
      state.queued = true
      return
    }
    const code = (e as { code?: unknown }).code
    state.error = `${typeof code === 'string' ? `${code}: ` : ''}${e instanceof Error ? e.message : String(e)}`
    // 다른 Run 으로 바꾼 뒤 실패했으면, 이전 Run 의 카드를 새 Run 의 것처럼 보이지 않게 지운다.
    if (wanted !== 'auto' && state.snapshot?.runId !== wanted) {
      state.snapshot = null
      state.error = `${wanted} 를 읽지 못했어요 — ${state.error}`
    }
  } finally {
    state.loading = false
    state.lastRefreshAt = Date.now()
    render()
    if (state.queued) {
      state.queued = false
      void refresh('user')
    }
  }
}

async function focusTerminal(w: WorkerCard): Promise<void> {
  if (!w.terminal) {
    return
  }
  try {
    const result = await orca.plugin.request('board.focus', { terminal: w.terminal })
    state.focusNote.set(w.taskId, result.ok ? '터미널을 띄웠어요' : (result.message ?? '터미널을 띄우지 못했어요'))
  } catch (e) {
    state.focusNote.set(w.taskId, e instanceof Error ? e.message : String(e))
  }
  render()
  setTimeout(() => {
    state.focusNote.delete(w.taskId)
    render()
  }, 4000)
}

let supervisorNoteTimer: ReturnType<typeof setTimeout> | null = null

async function openSupervisor(): Promise<void> {
  const worktree = state.snapshot?.supervisor?.worktreeId
  if (!worktree) {
    return
  }
  try {
    const result = await orca.plugin.request('board.openSupervisor', { worktree })
    state.supervisorNote = result.ok ? '감독 워크스페이스를 띄웠어요' : (result.message ?? '워크스페이스를 띄우지 못했어요')
  } catch (e) {
    state.supervisorNote = e instanceof Error ? e.message : String(e)
  }
  render()
  if (supervisorNoteTimer) {
    clearTimeout(supervisorNoteTimer)
  }
  supervisorNoteTimer = setTimeout(() => {
    supervisorNoteTimer = null
    state.supervisorNote = null
    render()
  }, 4000)
}

function schedule(): void {
  if (timer) {
    clearInterval(timer)
  }
  timer = setInterval(() => void refresh('background'), state.config.refreshSeconds * 1000)
}

function onAgentStatus(): void {
  // 층 보기는 파일 · gh 를 읽어 무겁다. 에이전트 이벤트로는 다시 읽지 않고 주기 갱신만 한다.
  if (eventTimer || state.config.view === 'layers') {
    return
  }
  const wait = Math.max(EVENT_DEBOUNCE_MS, state.lastRefreshAt + EVENT_MIN_GAP_MS - Date.now())
  eventTimer = setTimeout(() => {
    eventTimer = null
    void refresh('background')
  }, wait)
}

function start(): void {
  const style = document.createElement('style')
  style.textContent = STYLE + LAYERS_STYLE
  document.head.append(style)
  document.body.append(root)
  runSelect.addEventListener('pointerdown', () => {
    selectOpen = true
  })
  runSelect.addEventListener('keydown', () => {
    selectOpen = true
  })
  runSelect.addEventListener('blur', () => {
    selectOpen = false
    render()
  })
  runSelect.addEventListener('change', () => {
    selectOpen = false
    state.run = runSelect.value
    void refresh('user')
  })
  refreshButton.addEventListener('click', () => void refresh('user'))
  supervisorButton.addEventListener('click', () => void openSupervisor())
  render()

  const doc = orca.document
  if (!doc) {
    state.error = '이 파일은 Agent Workflow Board 커스텀 에디터로 열어야 해요'
    render()
    return
  }
  doc.onDidChange((d) => {
    const text = d.content.kind === 'text' ? d.content.text : ''
    const parsed = parseConfig(text)
    if (parsed.config.run !== state.config.run || JSON.stringify(parsed.config.target) !== JSON.stringify(state.config.target)) {
      state.run = null
    }
    if (JSON.stringify(parsed.config.target) !== JSON.stringify(state.config.target) || parsed.config.view !== state.config.view) {
      // 대상 프로젝트 · 보기가 바뀌면 이전 화면을 새 대상의 것처럼 보이지 않게 지우고, 읽는 중인 결과도 버리게 한다.
      state.targetGen += 1
      state.snapshot = null
      state.layers = null
      state.error = null
    }
    state.config = parsed.config
    state.configNote = parsed.note
    schedule()
    void refresh('user')
  })

  // 에이전트 상태가 바뀌면 다음 주기를 기다리지 않고 다시 읽는다. 잦은 이벤트는 묶고 최소 간격을 둔다.
  orca.on('agent.status.changed', onAgentStatus)
}

start()
