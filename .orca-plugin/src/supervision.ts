// 감독 현황 보기: 감독 세션 한 줄과, 러너(작업 항목마다 하나)별 단계 · ledger · 메시지 · 게이트를 모은다.
// 읽기만 한다. orca 는 Run 보기 스냅샷(buildSnapshot)에 inbox · 상태 파일을 더하고, inline 은 `<state_dir>/runs/<run>` 파일을 읽는다.
// Orca·Node 에 기대지 않는 순수 코드만 둔다: CLI 호출과 파일 읽기는 밖에서 받는다.
import {
  buildSnapshot,
  gateItemOf,
  parseTime,
  parseTitle,
  SAFE_ID,
  taskListArgs,
  workerListArgs,
  worktreeIdOf,
  type Exec,
  type GateRow,
  type Health,
  type ReadText,
  type RunOption,
  type SupervisorCard
} from './model'
import { PROJECT_REQUIRED, type OrchestratorKind } from './target'

export type SupervisionBackend = 'orca' | 'inline'

/** ledger/v1 단계 기록 표의 한 줄. `writes` 열은 경로를 담으므로 화면에 넘기지 않는다. */
export interface LedgerRow {
  time: string
  stage: string
  status: string
  summary: string
  next: string
}

/** up = 러너가 감독에게, down = 감독이 러너에게. */
export type MessageDirection = 'up' | 'down'
/** question = 러너 질문, done = 완료 보고, reply = 질문의 답, message = 그 밖의 후속 메시지. */
export type MessageType = 'question' | 'done' | 'reply' | 'message'
/**
 * 러너가 보낸 메시지를 감독이 어떻게 했는지.
 * answered · waiting 은 질문, handled · unhandled 는 완료 보고와 그 밖의 메시지. 알 수 없으면 null.
 */
export type MessageFlag = 'answered' | 'waiting' | 'handled' | 'unhandled'

export interface MessageRow {
  id: string
  direction: MessageDirection
  type: MessageType
  subject: string | null
  body: string
  createdAt: number | null
  outcome: string | null
  flag: MessageFlag | null
}

/** 화면에 보일 최근 몇 줄과 전체 수. note 는 원본이 없거나 읽지 못한 이유다. */
export interface Listed<T> {
  rows: T[]
  total: number
  note: string | null
}

export interface RunnerWork {
  /** state/v1 `stage` · `status` · `step`. */
  stage: string
  status: string
  step: string | null
  title: string | null
  updatedAt: number | null
}

export interface RunnerSection {
  taskId: string
  /** 작업 항목 ID. Task 제목에서 읽지 못했으면 null. */
  item: string | null
  title: string
  /** backend/v1 Task 단계(run · direct · analyze). */
  taskStage: string
  work: RunnerWork | null
  workNote: string | null
  health: Health
  agent: string | null
  liveness: string
  terminal: string | null
  terminalNote: string | null
  ledger: Listed<LedgerRow>
  messages: Listed<MessageRow>
  gates: GateRow[]
  gatesNote: string | null
}

export interface SupervisionSnapshot {
  project: string
  generatedAt: number
  /** 읽은 오케스트레이터. Run 을 찾지 못했으면 null. */
  backend: SupervisionBackend | null
  runId: string | null
  objective: string
  generation: number | null
  runs: RunOption[]
  supervisor: SupervisorCard | null
  supervisorNote: string | null
  runners: RunnerSection[]
  /** 섹션으로 그리지 않은 러너 수(maxRunners 초과). */
  hiddenRunners: number
  /** 러너 섹션에 붙이지 못한 메시지 수(끝난 러너의 메시지 등). 자동 안내는 세지 않는다. */
  otherMessages: number
  errors: string[]
}

export interface SupervisionIo {
  exec: Exec
  readText: ReadText
  listDir: (path: string) => Promise<string[] | null>
}

export interface SupervisionOptions {
  project: string
  /** profile `paths.state_dir` 를 펼친 절대 경로. */
  stateDir: string
  orchestrator: OrchestratorKind
  /** 'auto' 또는 orca Run id. inline 은 가장 최근 Run 을 고른다. */
  run?: string
  now: number
  maxRunners?: number
  maxLedgerRows?: number
  maxMessages?: number
  /** orca inbox 에서 읽을 최근 메일 수. */
  inboxLimit?: number
}

type Rec = Record<string, unknown>

const BODY_MAX = 600
const CELL_MAX = 240
/** state/v1 `key` 는 파일 이름으로 쓴다. 이 꼴일 때만 `<state_dir>/items/<key>.json` 을 읽는다. */
const ITEM_KEY = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/
const INLINE_ID = /^[a-z]+-\d{1,9}$/
const LEDGER_TIME = /^(?:\d{4}-)?\d{2}-\d{2} \d{2}:\d{2}$/
/** orca 워커 터미널이 보내는 진행 안내의 payload 키. 어댑터(adapter.py PROGRESS_KEYS)와 같다. */
const PROGRESS_KEYS = ['lastSeen', 'modelWait', 'stopReason', 'progress']
const MISSING = '원본 없음'

function isRec(v: unknown): v is Rec {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function str(v: unknown): string | null {
  return typeof v === 'string' && v !== '' ? v : null
}

function rows(v: unknown, key: string): Rec[] {
  const inner = isRec(v) && key in v ? v[key] : v
  return Array.isArray(inner) ? inner.filter(isRec) : []
}

function clip(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}

function errorText(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function parseJson(text: string | null): Rec | null {
  if (text === null) {
    return null
  }
  try {
    const v: unknown = JSON.parse(text)
    return isRec(v) ? v : null
  } catch {
    return null
  }
}

function listed<T>(all: readonly T[], max: number, note: string | null = null): Listed<T> {
  return { rows: all.slice(Math.max(0, all.length - max)), total: all.length, note }
}

// ---- ledger/v1 단계 기록 표 ----

function cells(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split(/(?<!\\)\|/)
    .map((c) => c.replace(/\\\|/g, '|').trim())
}

const LEDGER_KEYS: Record<string, keyof LedgerRow | 'writes'> = {
  time: 'time',
  stage: 'stage',
  step: 'stage',
  status: 'status',
  summary: 'summary',
  writes: 'writes',
  next: 'next'
}
/** 열 머리가 표시 문자열(style pack)이면 계약의 열 순서로 읽는다. */
const LEDGER_ORDER = ['time', 'stage', 'status', 'summary', 'writes', 'next'] as const

/**
 * `<work_dir>/ledger.md` 의 단계 기록 표(ledger/v1)를 읽는다.
 * 열 머리가 ASCII 키(`time` · `stage` …)면 그 키로, 표시 문자열이면 첫 칸이 시각인 6열 표를 계약의 열 순서로 읽는다.
 * drift 결과 표처럼 다른 표는 건너뛴다.
 */
export function parseLedger(text: string): LedgerRow[] {
  const lines = text.split(/\r?\n/)
  const out: LedgerRow[] = []
  let i = 0
  while (i < lines.length) {
    if (!lines[i].trim().startsWith('|') || !/^\|?\s*:?-{3,}/.test((lines[i + 1] ?? '').trim())) {
      i += 1
      continue
    }
    const header = cells(lines[i]).map((c) => c.toLowerCase())
    let end = i + 2
    while (end < lines.length && lines[end].trim().startsWith('|')) {
      end += 1
    }
    const body = lines.slice(i + 2, end).map(cells)
    i = end
    const named = header.map((c) => LEDGER_KEYS[c] ?? null)
    let columns: (keyof LedgerRow | 'writes' | null)[] | null = null
    if (named.includes('time') && named.includes('stage') && named.includes('status')) {
      columns = named
    } else if (header.length >= LEDGER_ORDER.length && body.length > 0 && LEDGER_TIME.test(body[0][0] ?? '')) {
      columns = header.map((_, n) => LEDGER_ORDER[n] ?? null)
    }
    if (!columns) {
      continue
    }
    for (const row of body) {
      const rec: LedgerRow = { time: '', stage: '', status: '', summary: '', next: '' }
      columns.forEach((key, n) => {
        if (key && key !== 'writes') {
          rec[key] = clip(row[n] ?? '', CELL_MAX)
        }
      })
      if (rec.time !== '' || rec.stage !== '') {
        out.push(rec)
      }
    }
  }
  return out
}

/** state/v1 `ledger`, 없으면 `<work_dir>/ledger.md`. 절대 경로의 `ledger.md` 만 받고 `..` 가 든 경로는 받지 않는다. */
export function ledgerPathOf(state: Rec): string | null {
  const direct = str(state.ledger)
  const workDir = str(state.work_dir)
  const path = direct ?? (workDir ? `${workDir.replace(/\/+$/, '')}/ledger.md` : null)
  const ok = path !== null && path.startsWith('/') && path.endsWith('/ledger.md') &&
    !path.split('/').includes('..') && !/[\0\r\n]/.test(path)
  return ok ? path : null
}

interface ItemRead {
  work: RunnerWork | null
  workNote: string | null
  ledger: Listed<LedgerRow>
}

async function readItem(io: SupervisionIo, stateDir: string, item: string | null, maxRows: number): Promise<ItemRead> {
  const none = (note: string): ItemRead => ({ work: null, workNote: note, ledger: { rows: [], total: 0, note } })
  if (item === null) {
    return none(`${MISSING} · Task 제목에서 작업 항목 ID 를 읽지 못했어요`)
  }
  const key = item.replace(/^#/, '')
  if (!ITEM_KEY.test(key)) {
    return none(`${MISSING} · 작업 항목 ID 꼴이 상태 파일 이름과 달라요`)
  }
  const state = parseJson(await io.readText(`${stateDir}/items/${key}.json`))
  if (!state) {
    return none(`${MISSING} · 작업 항목 상태 파일(items/${key}.json)이 없어요`)
  }
  const work: RunnerWork = {
    stage: str(state.stage) ?? '',
    status: str(state.status) ?? '',
    step: str(state.step),
    title: str(state.item_title),
    updatedAt: parseTime(state.updated_at)
  }
  const path = ledgerPathOf(state)
  if (path === null) {
    return { work, workNote: null, ledger: { rows: [], total: 0, note: `${MISSING} · 상태 파일에 ledger · work_dir 경로가 없어요` } }
  }
  const text = await io.readText(path)
  if (text === null) {
    return { work, workNote: null, ledger: { rows: [], total: 0, note: `${MISSING} · ledger 파일을 읽지 못했어요` } }
  }
  const all = parseLedger(text)
  return { work, workNote: null, ledger: listed(all, maxRows, all.length === 0 ? 'ledger 에 단계 기록 표가 없어요' : null) }
}

// ---- 메시지 ----

/** 보낸 쪽 · 받는 쪽을 `coordinator` 또는 워커 ID 로 맞춘 메시지. notice 는 자동 안내다. */
export interface Mail {
  id: string
  type: MessageType | 'notice'
  from: string
  to: string
  thread: string | null
  subject: string | null
  body: string
  createdAt: number | null
  outcome: string | null
  taskId: string | null
  /** 감독이 처리했는지. 원본에 표시가 없으면 null. */
  handled: boolean | null
}

function payloadOf(v: unknown): Rec {
  if (isRec(v)) {
    return v
  }
  return (typeof v === 'string' ? parseJson(v) : null) ?? {}
}

/**
 * `orchestration inbox --run <run> --full` 의 메일을 backend/v1 메시지 꼴로 읽는다(어댑터 `_msg_rec` 과 같은 규칙).
 * - `dispatch:<ctx>` 는 그 워커, `run:<run>` 은 감독(coordinator), 워커 터미널 핸들은 worker-list 의 terminal 로 워커를 찾는다.
 * - 워커에게 간 메일의 보낸 쪽이 세션 핸들(`orca_…`)이면 감독이 채팅에서 보낸 것이다.
 * - `escalation` 과 진행 안내(`status` + 진행 payload)는 자동 안내(notice)다.
 */
export function orcaMail(raw: unknown, terminals: ReadonlyMap<string, string>): Mail[] {
  return rows(raw, 'messages').flatMap((m): Mail[] => {
    const id = str(m.id)
    if (!id) {
      return []
    }
    const payload = payloadOf(m.payload)
    const kind = str(m.type) ?? ''
    const fromHandle = str(m.from_handle) ?? str(m.from) ?? ''
    const toHandle = str(m.to_handle) ?? str(m.to) ?? ''
    const who = (handle: string): string => {
      if (handle.startsWith('dispatch:')) {
        return handle.slice('dispatch:'.length)
      }
      if (handle.startsWith('run:')) {
        return 'coordinator'
      }
      return terminals.get(handle) ?? str(payload.dispatchId) ?? handle
    }
    let from = who(fromHandle)
    const to = who(toHandle)
    if (toHandle.startsWith('dispatch:') && fromHandle.startsWith('orca_')) {
      from = 'coordinator'
    }
    const thread = str(m.thread_id)
    let type: Mail['type']
    if (kind === 'question') {
      type = 'question'
    } else if (kind === 'worker_done') {
      type = 'done'
    } else if (kind === 'escalation' || (kind === 'status' && PROGRESS_KEYS.some((k) => k in payload))) {
      type = 'notice'
    } else if (from === 'coordinator' && to !== 'coordinator' && thread) {
      type = 'reply'
    } else {
      type = 'message'
    }
    return [{
      id,
      type,
      from,
      to,
      thread: type === 'question' ? id : type === 'reply' ? thread : null,
      subject: str(m.subject),
      body: str(m.body) ?? '',
      createdAt: parseTime(m.created_at),
      outcome: type === 'done' ? str(payload.outcome) : null,
      taskId: str(payload.taskId),
      handled: null
    }]
  })
}

/** inline 백엔드의 메시지 파일(`messages/{ask,msg}-NNNN.json`). 이미 backend/v1 꼴이다. */
export function inlineMail(records: readonly Rec[]): Mail[] {
  return records.flatMap((m): Mail[] => {
    const id = str(m.id)
    const type = str(m.type)
    if (!id) {
      return []
    }
    const known = type === 'question' || type === 'done' || type === 'reply' || type === 'message'
    return [{
      id,
      type: m.auto === true || !known ? 'notice' : type,
      from: str(m.from) ?? '',
      to: str(m.to) ?? '',
      thread: str(m.thread),
      subject: str(m.subject),
      body: str(m.body) ?? '',
      createdAt: parseTime(m.created_at),
      outcome: str(m.outcome),
      taskId: str(m.task),
      handled: typeof m.handled === 'boolean' ? m.handled : null
    }]
  })
}

/** 감독과 워커 사이의 메일이면 그 워커 ID. 자동 안내와 그 밖의 메일은 null. */
function workerOf(mail: Mail): string | null {
  if (mail.type === 'notice') {
    return null
  }
  if (mail.to === 'coordinator' && mail.from !== 'coordinator') {
    return mail.from
  }
  if (mail.from === 'coordinator' && mail.to !== 'coordinator') {
    return mail.to
  }
  return null
}

interface MailIndex {
  /** 워커(Dispatch) ID → Task ID. */
  workerTask: ReadonlyMap<string, string>
  /** Task ID → 작업 항목 ID. */
  taskItem: ReadonlyMap<string, string>
  /** 감독이 처리한 메시지 ID. 원본을 읽지 못했으면 null. */
  handled: ReadonlySet<string> | null
  /** 감독이 답한 질문 ID(답 메일과 별도로 남긴 기록). */
  answered: ReadonlySet<string>
}

/**
 * 메일을 러너 섹션(작업 항목)별로 나눈다. 같은 작업 항목의 앞선 Task · 워커(인계 전 러너)가 주고받은 것도 그 섹션에 넣는다.
 * 돌려주는 `other` 는 어느 섹션에도 붙이지 못한 메일 수다.
 */
export function assignMail(
  mails: readonly Mail[],
  sections: readonly { taskId: string; item: string | null }[],
  index: MailIndex
): { bySection: MessageRow[][]; other: number } {
  const replied = new Set(mails.filter((m) => m.type === 'reply' && m.thread).map((m) => m.thread))
  const bySection: MessageRow[][] = sections.map(() => [])
  let other = 0
  const sorted = [...mails].sort((a, b) => (a.createdAt ?? 0) - (b.createdAt ?? 0) || a.id.localeCompare(b.id))
  for (const mail of sorted) {
    const worker = workerOf(mail)
    if (worker === null) {
      continue
    }
    const taskId = index.workerTask.get(worker) ?? mail.taskId
    const item = taskId ? index.taskItem.get(taskId) ?? null : null
    // 같은 작업 항목에 러너 섹션이 둘이면 그 Task 의 섹션이 먼저다. Task 로 못 찾을 때만 작업 항목으로 찾는다.
    const byTask = taskId !== null ? sections.findIndex((s) => s.taskId === taskId) : -1
    const at = byTask >= 0 ? byTask : item !== null ? sections.findIndex((s) => s.item === item) : -1
    if (at < 0) {
      other += 1
      continue
    }
    const direction: MessageDirection = mail.to === 'coordinator' ? 'up' : 'down'
    let flag: MessageFlag | null = null
    if (direction === 'up' && mail.type === 'question') {
      flag = replied.has(mail.id) || index.answered.has(mail.id) ? 'answered' : 'waiting'
    } else if (direction === 'up') {
      const handled = mail.handled ?? (index.handled ? index.handled.has(mail.id) : null)
      flag = handled === null ? null : handled ? 'handled' : 'unhandled'
    }
    bySection[at].push({
      id: mail.id,
      direction,
      type: mail.type as MessageType,
      subject: mail.subject,
      body: clip(mail.body.trim(), BODY_MAX),
      createdAt: mail.createdAt,
      outcome: mail.outcome,
      flag
    })
  }
  return { bySection, other }
}

// ---- orca ----

/** 한 번의 스냅샷 안에서 같은 CLI 호출을 다시 띄우지 않는다(Run 보기 조립과 이 파일이 task-list · worker-list 를 함께 쓴다). */
function memoExec(exec: Exec): Exec {
  const seen = new Map<string, Promise<unknown>>()
  return (args) => {
    const key = JSON.stringify(args)
    let hit = seen.get(key)
    if (!hit) {
      hit = exec(args)
      seen.set(key, hit)
    }
    return hit
  }
}

/** 감독이 채팅에서 워커에게 보낸 메일의 보낸 쪽 핸들. 뒤의 값이 그 채팅의 Orca 세션 ID 다. */
const SESSION_HANDLE = 'orca_session_id:'

/**
 * 러너에게 메시지를 보낸 채팅 세션을 최근 것부터 돌려준다(세션마다 가장 최근 시각).
 * `run:<run>` 이름으로 보낸 답 메일에는 세션이 없으므로, 채팅에서 바로 보낸 메일만 쓴다.
 */
export function mailSenders(raw: unknown): { sessionId: string; at: number }[] {
  const latest = new Map<string, number>()
  for (const m of rows(raw, 'messages')) {
    const from = str(m.from_handle) ?? ''
    const at = parseTime(m.created_at)
    if (!from.startsWith(SESSION_HANDLE) || !(str(m.to_handle) ?? '').startsWith('dispatch:') || at === null) {
      continue
    }
    const sessionId = from.slice(SESSION_HANDLE.length)
    if (SAFE_ID.test(sessionId) && at > (latest.get(sessionId) ?? 0)) {
      latest.set(sessionId, at)
    }
  }
  return [...latest].map(([sessionId, at]) => ({ sessionId, at })).sort((a, b) => b.at - a.at)
}

/**
 * 인계 영수증과 채팅 제목으로 찾은 감독이 없거나, 그 뒤에 다른 채팅이 러너에게 메시지를 보냈으면 그 채팅을 감독으로 본다.
 * 영수증 없이 감독을 다시 연 세션(resume)과, 영수증의 세션이 이미 닫힌 경우를 찾기 위해서다.
 */
async function supervisorFromMail(exec: Exec, inboxRaw: unknown, current: SupervisorCard | null): Promise<SupervisorCard | null> {
  const since = current ? parseTime(current.launchedAt) : 0
  if (since === null) {
    return null
  }
  const candidates = mailSenders(inboxRaw).filter((c) => c.at > since && c.sessionId !== current?.sessionId).slice(0, 3)
  for (const { sessionId } of candidates) {
    const shown = await exec(['agent', 'show', sessionId, '--json']).catch(() => null)
    const place = rows(shown, 'places')[0]
    if (place) {
      return {
        sessionId,
        title: str(place.title) ?? sessionId,
        state: str(place.state) ?? 'unknown',
        lastMessage: clip(str(place.lastAssistantMessage) ?? '', BODY_MAX),
        updatedAt: typeof place.updatedAt === 'number' ? place.updatedAt : null,
        launchedAt: null,
        model: null,
        effort: null,
        source: 'mail',
        worktreeId: worktreeIdOf(place.worktreeId)
      }
    }
  }
  return null
}

/** orca 어댑터가 Run 을 열거나 이을 때 남긴 감독 세션(`orca-ledger.json` 의 `coordinators.<run>`). 형식이 맞지 않으면 null. */
export function recordedCoordinator(ledger: unknown, runId: string): { sessionId: string; since: string | null } | null {
  const all = isRec(ledger) && isRec(ledger.coordinators) ? ledger.coordinators : {}
  const entry = all[runId]
  const sessionId = isRec(entry) ? str(entry.session) : null
  return isRec(entry) && sessionId && SAFE_ID.test(sessionId) ? { sessionId, since: str(entry.since) } : null
}

/** 기록된 감독 세션이 아직 열려 있으면 그 세션의 카드. 닫혔으면 null 이고, 호출자가 다른 방법으로 찾는다. */
async function supervisorFromRecord(exec: Exec, ledger: unknown, runId: string): Promise<SupervisorCard | null> {
  const recorded = recordedCoordinator(ledger, runId)
  if (!recorded) {
    return null
  }
  const shown = await exec(['agent', 'show', recorded.sessionId, '--json']).catch(() => null)
  const place = rows(shown, 'places')[0]
  if (!place) {
    return null
  }
  return {
    sessionId: recorded.sessionId,
    title: str(place.title) ?? recorded.sessionId,
    state: str(place.state) ?? 'unknown',
    lastMessage: clip(str(place.lastAssistantMessage) ?? '', BODY_MAX),
    updatedAt: typeof place.updatedAt === 'number' ? place.updatedAt : null,
    launchedAt: recorded.since,
    model: null,
    effort: null,
    source: 'run',
    worktreeId: worktreeIdOf(place.worktreeId)
  }
}

function emptySnapshot(opts: SupervisionOptions, note: string, over: Partial<SupervisionSnapshot> = {}): SupervisionSnapshot {
  return {
    project: opts.project,
    generatedAt: opts.now,
    backend: null,
    runId: null,
    objective: '',
    generation: null,
    runs: [],
    supervisor: null,
    supervisorNote: note,
    runners: [],
    hiddenRunners: 0,
    otherMessages: 0,
    errors: [],
    ...over
  }
}

async function orcaSupervision(io: SupervisionIo, opts: SupervisionOptions): Promise<SupervisionSnapshot> {
  const exec = memoExec(io.exec)
  const maxRunners = opts.maxRunners ?? 12
  const base = await buildSnapshot(exec, io.readText, {
    run: opts.run,
    tailLines: 0,
    receiptsDir: `${opts.stateDir}/runs`,
    project: opts.project,
    now: opts.now,
    maxWorkers: maxRunners
  })
  if (!base.runId) {
    return emptySnapshot(opts, base.supervisorNote ?? '표시할 Run 이 없어요', { runs: base.runs, errors: base.errors })
  }
  const runId = base.runId
  const errors = [...base.errors]
  const limit = opts.inboxLimit ?? 300
  const quiet = (run: Promise<unknown>): Promise<unknown> => run.catch(() => null)
  const notes = { inbox: null as string | null }
  const [tasksRaw, workersRaw, inboxRaw, ledgerText] = await Promise.all([
    quiet(exec(taskListArgs(runId))),
    quiet(exec(workerListArgs(runId))),
    exec(['orchestration', 'inbox', '--run', runId, '--limit', String(limit), '--full', '--json']).catch((e: unknown) => {
      errors.push(`inbox: ${errorText(e)}`)
      notes.inbox = '메시지를 읽지 못했어요'
      return null
    }),
    io.readText(`${opts.stateDir}/orca-ledger.json`).catch(() => null)
  ])

  const tasks = rows(tasksRaw, 'tasks')
  const taskItem = new Map<string, string>()
  const workerTask = new Map<string, string>()
  for (const t of tasks) {
    const id = str(t.id)
    const title = str(t.task_title) ?? str(t.display_name) ?? str(t.title) ?? ''
    const item = parseTitle(title).item
    if (id && item) {
      taskItem.set(id, item)
    }
    const dispatch = str(t.dispatch_id)
    if (id && dispatch) {
      workerTask.set(dispatch, id)
    }
  }
  const terminals = new Map<string, string>()
  for (const w of rows(workersRaw, 'workers')) {
    const terminal = str(w.terminal)
    const dispatch = str(w.dispatchId)
    if (terminal && dispatch) {
      terminals.set(terminal, dispatch)
    }
  }
  // 어댑터 기록 파일: 앞선 워커(인계 전 러너)의 Task 와 감독 처리 표시. 메시지 ID 와 시각만 있다.
  const ledger = parseJson(ledgerText)
  for (const [dispatch, value] of Object.entries(isRec(ledger?.dispatches) ? ledger.dispatches : {})) {
    const task = isRec(value) ? str(value.task) : null
    if (task && !workerTask.has(dispatch)) {
      workerTask.set(dispatch, task)
    }
  }
  const handled = ledger && isRec(ledger.handled) ? new Set(Object.keys(ledger.handled)) : null
  const answered = new Set(Object.keys(ledger && isRec(ledger.answered) ? ledger.answered : {}))

  const mails = orcaMail(inboxRaw, terminals)
  for (const mail of mails) {
    // 완료 보고 · 질문의 payload 가 워커와 Task 를 함께 준다. 기록 파일에 없는 워커를 이 값으로 잇는다.
    const worker = workerOf(mail)
    if (worker && mail.taskId && !workerTask.has(worker)) {
      workerTask.set(worker, mail.taskId)
    }
  }
  if (notes.inbox === null && rows(inboxRaw, 'messages').length >= limit) {
    notes.inbox = `최근 메일 ${limit}개에서 찾았어요`
  }

  const maxLedger = opts.maxLedgerRows ?? 5
  const [recorded, fromMail, itemReads] = await Promise.all([
    supervisorFromRecord(exec, ledger, runId),
    supervisorFromMail(exec, inboxRaw, base.supervisor),
    Promise.all(base.workers.map((w) => readItem(io, opts.stateDir, w.issue, maxLedger)))
  ])
  // 같은 세션을 인계 영수증으로도 찾았으면 영수증의 모델 · effort 를 잇는다.
  const same = recorded && base.supervisor?.sessionId === recorded.sessionId ? base.supervisor : null
  const fromRecord = recorded && same ? { ...recorded, model: same.model, effort: same.effort } : recorded
  const assigned = assignMail(mails, base.workers.map((w) => ({ taskId: w.taskId, item: w.issue })), {
    workerTask,
    taskItem,
    handled,
    answered
  })
  const gatesNote = base.unavailable.includes('gate-list') ? '게이트를 읽지 못했어요' : null
  const runners: RunnerSection[] = base.workers.map((w, i) => ({
    taskId: w.taskId,
    item: w.issue,
    title: itemReads[i].work?.title ?? (w.rest || w.title),
    taskStage: w.stage,
    work: itemReads[i].work,
    workNote: itemReads[i].workNote,
    health: w.health,
    agent: w.agent,
    liveness: w.liveness,
    terminal: w.terminal,
    terminalNote: w.terminal ? null : `${MISSING} · 이 러너의 터미널 핸들이 없어요`,
    ledger: itemReads[i].ledger,
    messages: listed(assigned.bySection[i], opts.maxMessages ?? 8, notes.inbox),
    gates: w.gates,
    gatesNote
  }))
  return {
    project: opts.project,
    generatedAt: opts.now,
    backend: 'orca',
    runId,
    objective: base.objective,
    generation: base.generation,
    runs: base.runs,
    supervisor: fromRecord ?? fromMail ?? base.supervisor,
    supervisorNote: fromRecord
      ? null
      : fromMail
        ? '러너에게 가장 최근에 메시지를 보낸 채팅으로 찾았어요'
        : base.supervisor
          ? base.supervisorNote
          : `${MISSING} · Run 을 열거나 이은 세션의 기록, 인계 영수증의 세션, 제목에 Run 목표가 든 채팅, 러너에게 메시지를 보낸 채팅 가운데 열려 있는 것이 없어요`,
    runners,
    hiddenRunners: base.hiddenWorkers,
    otherMessages: assigned.other,
    errors
  }
}

// ---- inline ----

async function readRecords(io: SupervisionIo, dir: string, prefixes: readonly string[]): Promise<Rec[]> {
  const names = ((await io.listDir(dir)) ?? [])
    .filter((n) => n.endsWith('.json') && prefixes.some((p) => n.startsWith(`${p}-`)))
    .sort()
  const all = await Promise.all(names.map(async (n) => parseJson(await io.readText(`${dir}/${n}`))))
  return all.filter((v): v is Rec => v !== null)
}

function inlineOptions(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []
}

/** inline 은 러너가 감독 세션 안에서 돈다. Run 의 coordinator 세션과 세대가 워커를 띄운 때와 같으면 살아 있다(backend_inline.liveness). */
function inlineHealth(worker: Rec | null, run: Rec): { health: Health; liveness: string } {
  if (!worker) {
    return { health: 'dead', liveness: 'missing' }
  }
  const coordinator = isRec(run.coordinator) ? str(run.coordinator.session) : null
  const alive =
    worker.state !== 'done' && coordinator !== null && coordinator === str(worker.session) &&
    run.generation === worker.generation_at_start
  return alive ? { health: 'working', liveness: 'alive' } : { health: 'dead', liveness: 'exited' }
}

async function pickInlineRun(io: SupervisionIo, opts: SupervisionOptions, maxRuns: number): Promise<{ id: string; run: Rec; tasks: Rec[] } | null> {
  const names = ((await io.listDir(`${opts.stateDir}/runs`)) ?? []).filter((n) => /^run-[A-Za-z0-9-]{1,60}$/.test(n)).sort().reverse()
  let first: { id: string; run: Rec; tasks: Rec[] } | null = null
  let seen = 0
  for (const name of names) {
    if (seen >= maxRuns) {
      break
    }
    const run = parseJson(await io.readText(`${opts.stateDir}/runs/${name}/run.json`))
    // inline 의 목표 첫 낱말은 project 다. 예전 파일에는 목표가 없을 수 있다.
    const owner = (str(run?.objective) ?? '').trim().split(/\s+/, 1)[0]
    if (!run || (owner !== '' && owner !== opts.project)) {
      continue
    }
    seen += 1
    const tasks = await readRecords(io, `${opts.stateDir}/runs/${name}/tasks`, ['task'])
    const found = { id: name, run, tasks }
    // 러너가 도는 Run 을 먼저 고른다. 없으면 가장 최근 Run 이다.
    if (tasks.some((t) => t.status === 'dispatched')) {
      return found
    }
    first ??= found
  }
  return first
}

async function inlineSupervision(io: SupervisionIo, opts: SupervisionOptions): Promise<SupervisionSnapshot> {
  const picked = await pickInlineRun(io, opts, 5)
  if (!picked) {
    return emptySnapshot(opts, `${opts.project} 프로젝트의 inline Run 이 없어요`)
  }
  const dir = `${opts.stateDir}/runs/${picked.id}`
  const [workers, messages, gateRecords] = await Promise.all([
    readRecords(io, `${dir}/workers`, ['wrk']),
    readRecords(io, `${dir}/messages`, ['ask', 'msg']),
    readRecords(io, `${dir}/gates`, ['gate'])
  ])
  const dispatched = picked.tasks
    .filter((t) => t.status === 'dispatched' && str(t.id) !== null)
    .sort((a, b) => (parseTime(a.created_at) ?? 0) - (parseTime(b.created_at) ?? 0))
  const maxRunners = opts.maxRunners ?? 12
  const drawn = dispatched.slice(0, maxRunners)

  const taskItem = new Map<string, string>()
  for (const t of picked.tasks) {
    const id = str(t.id)
    const item = str(t.item)
    if (id && item) {
      taskItem.set(id, item)
    }
  }
  const workerTask = new Map<string, string>()
  const latestWorker = new Map<string, Rec>()
  for (const w of [...workers].sort((a, b) => (str(a.started_at) ?? '').localeCompare(str(b.started_at) ?? ''))) {
    const id = str(w.id)
    const task = str(w.task)
    if (id && task) {
      workerTask.set(id, task)
      latestWorker.set(task, w)
    }
  }
  const pending: GateRow[] = gateRecords
    .filter((g) => g.status === 'pending' && INLINE_ID.test(str(g.id) ?? ''))
    .map((g) => {
      const question = str(g.question) ?? ''
      return {
        id: str(g.id) ?? '',
        taskId: str(g.task),
        item: str(g.item) ?? gateItemOf(question),
        question,
        options: inlineOptions(g.options),
        createdAt: parseTime(g.created_at)
      }
    })

  const sections = drawn.map((t) => ({ taskId: str(t.id) ?? '', item: str(t.item) }))
  const assigned = assignMail(inlineMail(messages), sections, { workerTask, taskItem, handled: null, answered: new Set() })
  const maxLedger = opts.maxLedgerRows ?? 5
  const itemReads = await Promise.all(sections.map((s) => readItem(io, opts.stateDir, s.item, maxLedger)))
  const runners: RunnerSection[] = drawn.map((t, i) => {
    const { taskId, item } = sections[i]
    const state = inlineHealth(latestWorker.get(taskId) ?? null, picked.run)
    return {
      taskId,
      item,
      title: itemReads[i].work?.title ?? str(t.title) ?? item ?? taskId,
      taskStage: str(t.stage) ?? '',
      work: itemReads[i].work,
      workNote: itemReads[i].workNote,
      health: state.health,
      agent: null,
      liveness: state.liveness,
      terminal: null,
      terminalNote: `${MISSING} · inline 러너는 감독 세션 안에서 돌아서 따로 열 터미널이 없어요`,
      ledger: itemReads[i].ledger,
      messages: listed(assigned.bySection[i], opts.maxMessages ?? 8),
      gates: pending.filter((g) => g.taskId === taskId || (item !== null && g.item === item)),
      gatesNote: null
    }
  })

  const coordinator = isRec(picked.run.coordinator) ? picked.run.coordinator : {}
  const session = str(coordinator.session)
  const supervisor: SupervisorCard | null = session && SAFE_ID.test(session)
    ? {
        sessionId: session,
        title: '감독 세션',
        state: 'unknown',
        lastMessage: '',
        updatedAt: parseTime(coordinator.since),
        launchedAt: null,
        model: null,
        effort: null,
        source: 'run',
        worktreeId: null
      }
    : null
  return {
    project: opts.project,
    generatedAt: opts.now,
    backend: 'inline',
    runId: picked.id,
    objective: str(picked.run.objective) ?? '',
    generation: typeof picked.run.generation === 'number' ? picked.run.generation : null,
    runs: [],
    supervisor,
    supervisorNote: supervisor
      ? `${MISSING} · inline Run 은 감독 세션 ID 만 남겨요. 상태와 화면 위치를 읽을 곳이 없어요`
      : `${MISSING} · Run 기록(run.json)에 감독 세션(coordinator)이 없어요`,
    runners,
    hiddenRunners: dispatched.length - drawn.length,
    otherMessages: assigned.other,
    errors: []
  }
}

/**
 * 감독 현황 스냅샷. `orchestrator` 가 정한 쪽을 읽는다.
 * auto 는 orca Run 을 먼저 찾고, 없거나 읽지 못하면 inline Run 을 읽는다.
 */
export async function buildSupervision(io: SupervisionIo, opts: SupervisionOptions): Promise<SupervisionSnapshot> {
  if (!opts.project) {
    return emptySnapshot(opts, PROJECT_REQUIRED)
  }
  if (opts.orchestrator === 'inline') {
    return inlineSupervision(io, opts)
  }
  if (opts.orchestrator === 'orca') {
    return orcaSupervision(io, opts)
  }
  let fromOrca: SupervisionSnapshot | null = null
  let orcaError: unknown = null
  try {
    fromOrca = await orcaSupervision(io, opts)
    if (fromOrca.runId) {
      return fromOrca
    }
  } catch (e) {
    orcaError = e
  }
  const fromInline = await inlineSupervision(io, opts)
  if (fromInline.runId) {
    return orcaError === null ? fromInline : { ...fromInline, errors: [`orca: ${errorText(orcaError)}`, ...fromInline.errors] }
  }
  if (fromOrca) {
    return fromOrca
  }
  throw orcaError
}
