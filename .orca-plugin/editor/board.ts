// .awboard 파일을 여는 커스텀 에디터. 파일은 설정(보기 · Run · 갱신 간격 · 대상 프로젝트)만 담고,
// 화면은 워커가 답하는 스냅샷으로 그린다. 파일을 고치지 않는다.
import type { LayersSnapshot } from '../src/layers'
import type { BoardSnapshot } from '../src/model'
import type { SupervisionSnapshot } from '../src/supervision'
import type { ModelSettings } from '../src/model-settings'
import { ago, empty, h, icon, type Child } from './ui'
import { renderRun } from './run'
import { DEFAULT_CONFIG, parseConfig, refreshSeconds, type View } from './config'
import { STYLE } from './styles'
import { renderLayers, type LayersViewState } from './layers'
import { gateControls } from './gates'
import { modelControls } from './models'
import { renderSupervision, type SupervisionViewState } from './supervision'

/** 에이전트 상태 이벤트로 다시 읽을 때 지킬 최소 간격. 이벤트는 모든 에이전트에서 온다. */
const EVENT_MIN_GAP_MS = 5000
const EVENT_DEBOUNCE_MS = 1500

const state = {
  config: DEFAULT_CONFIG,
  view: DEFAULT_CONFIG.view,
  configNote: null as string | null,
  /** Run 선택 상자에서 고른 값. null 이면 보드 파일의 run 을 따른다. */
  run: null as string | null,
  snapshot: null as BoardSnapshot | null,
  layers: null as LayersSnapshot | null,
  supervision: null as SupervisionSnapshot | null,
  /** 감독 현황의 배치와 고른 탭. 보드 파일의 supervisionLayout 으로 시작하고, 화면에서 바꿔도 파일은 그대로다. */
  supervisionView: { layout: DEFAULT_CONFIG.supervisionLayout, tab: null } as SupervisionViewState,
  layersView: { route: 'all', layer: null, expanded: new Set<string>() } as LayersViewState,
  /** 계층별 모델 · effort. 층 보기와 함께 읽는다. */
  models: null as ModelSettings | null,
  modelsError: null as string | null,
  /** 모델을 저장할 때마다 1 오른다. 저장 전에 보낸 읽기 결과가 저장한 값을 덮지 않게 한다. */
  modelsGen: 0,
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
const layersButton = h('button', { type: 'button' }, icon('grid'), '계층별 현황')
const runButton = h('button', { type: 'button' }, icon('run'), 'Orca Run')
const supervisionButton = h('button', { type: 'button' }, icon('L4'), '감독 현황')
const runSelect = h('select', { 'aria-label': 'Run' }) as HTMLSelectElement
const metaText = h('span', { class: 'muted' })
const updatedText = h('span', { class: 'updated' })
const refreshLabel = h('span', {}, '새로고침')
const refreshButton = h('button', { type: 'button', class: 'refresh', title: '새로고침', 'aria-label': '새로고침' },
  icon('refresh'), refreshLabel)
const supervisorButton = h('button', { type: 'button' }, '감독 세션으로 이동', icon('open')) as HTMLButtonElement
const supervisorNoteText = h('span', { class: 'muted', role: 'status' })
const titleText = h('h1', {}, 'Agent Workflow Board')
const header = h('header', { class: 'top' },
  h('div', { class: 'project' }, icon('layers', 24), titleText),
  h('nav', { class: 'view-switch', 'aria-label': '보드 보기' }, layersButton, runButton, supervisionButton),
  h('div', { class: 'sync' }, updatedText, refreshButton)
)
const runBar = h('div', { class: 'run-bar' }, runSelect, metaText, supervisorButton, supervisorNoteText)
const body = h('main')
const decisions = gateControls(
  (input) => orca.plugin.request('board.gateDecision', { ...input, target: state.config.target }, { timeoutMs: 90_000 }),
  render,
  () => refresh('user')
)
const models = modelControls(
  (change) => orca.plugin.request('board.setModel', { ...change, target: state.config.target }, { timeoutMs: 20_000 }),
  () => ({ settings: state.models, error: state.modelsError }),
  (next) => {
    state.modelsGen += 1
    state.models = next
    state.modelsError = null
  },
  render
)
const root = h('div', { class: 'wrap' }, header, runBar, body, decisions.dialog)
let runOptionsKey = ''
/** 선택 상자를 열어 둔 동안에는 목록을 바꾸지 않는다. 값을 고르면 포커스가 남아도 닫힌 것으로 본다. */
let selectOpen = false
/**
 * 본문의 선택 상자(모델 · effort)를 여는 동안에는 본문을 다시 그리지 않는다. 다시 그리면 열린 목록이 닫힌다.
 * 값을 고르지 않고 닫으면 알 길이 없으므로 BODY_SELECT_HOLD_MS 가 지나면 다시 그린다. 포커스는 data-focus 로 되찾는다.
 */
const BODY_SELECT_HOLD_MS = 20_000
let bodySelectOpenedAt: number | null = null
let renderDeferred = false
let timer: ReturnType<typeof setInterval> | null = null
let eventTimer: ReturnType<typeof setTimeout> | null = null

function selectedRun(): string {
  return state.run ?? state.config.run
}

function currentSnapshot(): LayersSnapshot | BoardSnapshot | SupervisionSnapshot | null {
  return state.view === 'layers' ? state.layers : state.view === 'supervision' ? state.supervision : state.snapshot
}

function updateHeader(now: number): void {
  const layers = state.view === 'layers'
  const supervision = state.view === 'supervision'
  // Run 선택 줄은 Run 보기와 감독 현황이 함께 쓴다. 두 스냅샷 모두 Run 목록 · 목표 · 세대를 담는다.
  const snap = supervision ? state.supervision : state.snapshot
  const current = currentSnapshot()
  const project = current?.project ?? state.config.target.project ?? ''
  titleText.textContent = project ? project : 'Agent Workflow Board'
  layersButton.setAttribute('aria-pressed', String(layers))
  runButton.setAttribute('aria-pressed', String(state.view === 'run'))
  supervisionButton.setAttribute('aria-pressed', String(supervision))
  runBar.hidden = layers || (!snap?.runs.length && selectedRun() === 'auto')
  const seconds = refreshSeconds(state.config, state.view)
  updatedText.textContent = current ? `${ago(current.generatedAt, now)} 갱신 · ${seconds}초마다` : ''
  body.setAttribute('aria-busy', String(state.loading))
  refreshButton.setAttribute('aria-busy', String(state.loading))
  refreshLabel.textContent = state.loading ? '갱신 중' : '새로고침'
  if (layers) return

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
  const worktree = snap?.supervisor?.worktreeId ?? null
  // 감독 현황은 감독 세션 줄에 이동 버튼과 결과 안내를 둔다.
  supervisorButton.hidden = supervision || !snap?.runId
  supervisorNoteText.hidden = supervision
  supervisorButton.disabled = worktree === null
  supervisorButton.title = worktree
    ? `감독 채팅이 열린 워크스페이스를 띄워요: ${worktree.split('::')[1] ?? worktree}. 채팅 탭이 안 보이면 그 워크스페이스에서 탭을 고르세요.`
    : '감독 채팅이 열린 워크스페이스를 찾지 못했어요'
  supervisorNoteText.textContent = state.supervisorNote ?? ''
}

function render(): void {
  if (bodySelectOpenedAt !== null && Date.now() - bodySelectOpenedAt < BODY_SELECT_HOLD_MS) {
    renderDeferred = true
    updateHeader(Date.now())
    return
  }
  renderDeferred = false
  bodySelectOpenedAt = null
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

  const layers = state.view === 'layers'
  const parts: Child[] = []
  const focus = (document.activeElement as HTMLElement | null)?.dataset.focus
  if (state.configNote) parts.push(h('div', { class: 'errors', role: 'alert' }, state.configNote))
  if (state.error) {
    const previous = currentSnapshot()
    parts.push(h('div', { class: 'errors', role: 'alert' }, previous
      ? `새로 읽지 못해 이전 화면을 보여요. ${state.error}`
      : `보드를 그리지 못했어요. ${state.error}`))
  }

  if (layers) {
    if (state.layers) parts.push(...renderLayers(state.layers, state.layersView, render, decisions.cell, models))
    else if (!state.error) parts.push(empty(state.loading ? '불러오는 중…' : '아직 데이터가 없어요'))
  } else if (state.view === 'supervision') {
    if (state.supervision || !state.error) {
      parts.push(...renderSupervision(state.supervision, now, state.loading, state.supervisionView, {
        rerender: render,
        focusTerminal: (runner) => void focusTerminal(runner),
        openSupervisor: () => void openSupervisor(),
        focusNote: state.focusNote,
        supervisorNote: state.supervisorNote
      }))
    }
  } else if (snap || !state.error) {
    parts.push(...renderRun(snap, now, state.loading, state.focusNote, focusTerminal))
  }
  body.replaceChildren(...parts.filter((p): p is Node | string => Boolean(p)))
  if (focus) {
    // 외부 ID는 선택자에 넣지 않는다. 사라진 버튼의 대체 위치는 클릭한 쪽에서 정한다.
    Array.from(body.querySelectorAll<HTMLElement>('[data-focus]'))
      .find((button) => button.dataset.focus === focus)?.focus({ preventScroll: true })
  }

  body.querySelectorAll<HTMLElement>('pre.tail').forEach((pre) => {
    const prev = scroll.get(pre.dataset.task ?? '')
    pre.scrollTop = prev && !prev.pinned ? prev.top : pre.scrollHeight
  })
}

/**
 * 스냅샷을 다시 읽는다. 읽는 중에 사용자가 새로고침을 누르면(user) 끝난 뒤 한 번 더 읽고,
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
  // 기존 데이터를 읽는 동안에는 클릭 중인 버튼과 선택한 텍스트를 그대로 둔다.
  if (trigger === 'background' && currentSnapshot()) updateHeader(Date.now())
  else render()
  const gen = state.targetGen
  const { target, manual } = state.config
  try {
    if (state.view === 'layers') {
      const [layers] = await Promise.all([
        orca.plugin.request('board.layers', { target, manual }, { timeoutMs: 90_000 }),
        loadModels(gen)
      ])
      if (gen === state.targetGen) state.layers = layers
    } else {
      const run = selectedRun()
      const input = run === 'auto' ? { target } : { run, target }
      if (state.view === 'supervision') {
        const snap = await orca.plugin.request('board.supervision', input, { timeoutMs: 60_000 })
        if (gen === state.targetGen) state.supervision = snap
      } else {
        const snap = await orca.plugin.request('board.snapshot', input, { timeoutMs: 60_000 })
        if (gen === state.targetGen) state.snapshot = snap
      }
    }
    if (gen === state.targetGen) state.error = null
  } catch (e) {
    if (gen === state.targetGen) {
      const code = (e as { code?: unknown })?.code
      state.error = `${typeof code === 'string' ? `${code}: ` : ''}${e instanceof Error ? e.message : String(e)}`
    }
  } finally {
    if (gen === state.targetGen) {
      state.loading = false
      state.lastRefreshAt = Date.now()
      render()
      if (state.queued) {
        state.queued = false
        void refresh('user')
      }
    }
  }
}

/** 모델 설정은 따로 읽는다. 읽지 못해도 층 보기는 그대로 그린다. */
async function loadModels(gen: number): Promise<void> {
  const mine = state.modelsGen
  try {
    const next = await orca.plugin.request('board.models', { target: state.config.target }, { timeoutMs: 20_000 })
    if (gen === state.targetGen && mine === state.modelsGen) {
      state.models = next
      state.modelsError = null
    }
  } catch (e) {
    if (gen === state.targetGen && mine === state.modelsGen) {
      state.modelsError = e instanceof Error ? e.message : String(e)
    }
  }
}

// 이전 보기에서 보낸 느린 요청이 새 화면과 타이머 상태를 덮어쓰지 않게 한다.
function resetRequests(): void {
  decisions.close()
  state.targetGen += 1
  state.loading = false
  state.queued = false
  state.error = null
  if (eventTimer) clearTimeout(eventTimer)
  eventTimer = null
}

function switchView(view: View): void {
  if (state.view === view) return
  state.view = view
  selectOpen = false
  resetRequests()
  schedule()
  void refresh('user')
}

async function focusTerminal(w: { taskId: string; terminal: string | null }): Promise<void> {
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
  const worktree = (state.view === 'supervision' ? state.supervision : state.snapshot)?.supervisor?.worktreeId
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
  timer = setInterval(() => void refresh('background'), refreshSeconds(state.config, state.view) * 1000)
}

function onAgentStatus(): void {
  // 층 보기는 파일 · gh 를 읽어 무겁다. 에이전트 이벤트로는 다시 읽지 않고 주기 갱신만 한다.
  if (eventTimer || state.view === 'layers') {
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
  style.textContent = STYLE
  document.documentElement.lang = 'ko'
  document.head.append(style)
  document.body.append(root)
  layersButton.addEventListener('click', () => switchView('layers'))
  runButton.addEventListener('click', () => switchView('run'))
  supervisionButton.addEventListener('click', () => switchView('supervision'))
  runSelect.addEventListener('pointerdown', () => {
    selectOpen = true
  })
  runSelect.addEventListener('keydown', () => {
    selectOpen = true
  })
  runSelect.addEventListener('blur', () => {
    selectOpen = false
    updateHeader(Date.now())
  })
  runSelect.addEventListener('change', () => {
    selectOpen = false
    state.run = runSelect.value
    resetRequests()
    state.snapshot = null
    state.supervision = null
    void refresh('user')
  })
  refreshButton.addEventListener('click', () => void refresh('user'))
  // 캡처 단계에서 먼저 닫힘을 기록해, 선택 상자의 change 처리기가 다시 그릴 수 있게 한다.
  const isSelect = (e: Event) => (e.target as HTMLElement | null)?.tagName === 'SELECT'
  body.addEventListener('pointerdown', (e) => {
    if (isSelect(e)) bodySelectOpenedAt = Date.now()
  }, true)
  const closed = () => {
    bodySelectOpenedAt = null
    if (renderDeferred) render()
  }
  body.addEventListener('keydown', (e) => {
    if (!isSelect(e) || e.key === 'Tab') return
    if (e.key === 'Escape' || e.key === 'Enter') closed()
    else bodySelectOpenedAt = Date.now()
  }, true)
  body.addEventListener('change', (e) => {
    if (isSelect(e)) bodySelectOpenedAt = null
  }, true)
  body.addEventListener('focusout', (e) => {
    if (isSelect(e)) closed()
  })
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
    const targetChanged = JSON.stringify(parsed.config.target) !== JSON.stringify(state.config.target)
    if (targetChanged || parsed.config.run !== state.config.run) {
      state.run = null
      state.snapshot = null
      state.supervision = null
      state.focusNote.clear()
      state.supervisorNote = null
    }
    if (targetChanged) {
      state.models = null
      state.modelsError = null
    }
    if (targetChanged || parsed.config.layer !== state.config.layer || JSON.stringify(parsed.config.manual) !== JSON.stringify(state.config.manual)) {
      state.layers = null
      state.layersView = { route: 'all', layer: parsed.config.layer, expanded: new Set() }
    }
    if (targetChanged || parsed.config.supervisionLayout !== state.config.supervisionLayout) {
      state.supervisionView = { layout: parsed.config.supervisionLayout, tab: null }
    }
    resetRequests()
    state.view = parsed.config.view
    state.config = parsed.config
    state.configNote = parsed.note
    schedule()
    void refresh('user')
  })

  // 에이전트 상태가 바뀌면 다음 주기를 기다리지 않고 다시 읽는다. 잦은 이벤트는 묶고 최소 간격을 둔다.
  orca.on('agent.status.changed', onAgentStatus)
}

start()
