// Run 보기: orca 오케스트레이션 CLI 의 JSON 을 보드 스냅샷으로 조립한다.
// Task 제목은 agent-workflow orca 어댑터의 직렬화(`<stage> <item> <제목>[ <꼬리>]…`)를 먼저 읽고, 아니면 `#<키>` 꼬리표를 찾는다.
// Orca·Node 에 기대지 않는 순수 코드만 둔다: CLI 호출(exec)과 파일 읽기(readText)는 밖에서 받는다.
import { PROJECT_REQUIRED } from './target'

export type Exec = (args: string[]) => Promise<unknown>
export type ReadText = (path: string) => Promise<string | null>

/**
 * 카드 색을 정하는 워커 상태.
 * - needs: 사람(또는 코디네이터)의 답·승인·안내를 기다린다(attention input·approval·guidance, waitingOnHuman).
 * - failed: 워커가 실패했거나 끊겼다(attention failure·interruption, state failed).
 * - dead: Task 는 dispatched 인데 워커가 끝났거나(liveness exited) 워커 기록이 없다.
 * - unknown: Orca 가 살아 있는지 확인하지 못했다(liveness unverifiable 등). 멈춤으로 읽지 않는다.
 */
export type Health = 'working' | 'idle' | 'needs' | 'failed' | 'dead' | 'unknown'

export interface GateRow {
  id: string
  taskId: string | null
  /** 질문에서 읽은 작업 항목. 카드와 게이트를 맞출 때 쓴다. */
  item: string | null
  question: string
  options: string[]
  createdAt: number | null
}

export interface WorkerCard {
  taskId: string
  dispatchId: string | null
  title: string
  issue: string | null
  stage: string
  /** 단계 · 키 · 꼬리를 뗀 제목. */
  rest: string
  agent: string | null
  state: string | null
  liveness: string
  activity: string | null
  lastActivity: string | null
  attention: string[]
  waitingOnHuman: string | null
  terminal: string | null
  terminalState: string | null
  workspacePath: string | null
  createdAt: number | null
  health: Health
  gates: GateRow[]
  tail: string[]
  tailNote: string | null
}

export interface SupervisorCard {
  sessionId: string
  title: string
  state: string
  lastMessage: string
  updatedAt: number | null
  launchedAt: string | null
  model: string | null
  effort: string | null
  /** receipt = 인계 영수증, title = 채팅 제목, mail = 러너에게 메시지를 보낸 채팅, run = Run 을 열거나 이은 세션의 기록(inline 은 run.json 의 coordinator, orca 는 orca-ledger.json 의 coordinators). */
  source: 'receipt' | 'title' | 'mail' | 'run'
  /** 감독 채팅이 열린 워크스페이스(`<repo id>::<절대 경로>`). 감독 세션으로 이동 버튼이 이 값을 연다. */
  worktreeId: string | null
}

export interface QueueRow {
  taskId: string
  title: string
  status: string
  issue: string | null
  stage: string
  createdAt: number | null
  gates: GateRow[]
}

export interface RecentRow {
  taskId: string
  title: string
  status: string
  completedAt: number | null
}

export interface RunOption {
  id: string
  objective: string
}

export interface BoardCounts {
  workers: number
  gates: number
  queue: number
  needs: number
  failed: number
  dead: number
  unknown: number
}

export interface BoardSnapshot {
  project: string
  generatedAt: number
  runId: string | null
  objective: string
  generation: number | null
  runs: RunOption[]
  supervisor: SupervisorCard | null
  supervisorNote: string | null
  workers: WorkerCard[]
  /** 보드가 카드로 그리지 않은 dispatched Task 수(maxWorkers 초과). */
  hiddenWorkers: number
  queue: QueueRow[]
  recent: RecentRow[]
  counts: BoardCounts
  /** 읽지 못한 출처(gate-list, worker-list …). 그 출처에 기댄 숫자는 믿을 수 없다. */
  unavailable: string[]
  errors: string[]
}

export interface BoardSummary {
  runId: string | null
  objective: string
  counts: BoardCounts
}

export interface SnapshotOptions {
  inline?: boolean
  /** 'auto' 또는 Run id. */
  run?: string
  tailLines: number
  /** 감독 인계 영수증 폴더. `<폴더>/<run id>/launch-receipt.json`(runtime/v1)을 읽는다. 보통 `<state_dir>/runs`. 절대 경로. */
  receiptsDir: string
  /** profile `project.name`. 비어 있으면 Run 을 읽지 않는다. */
  project: string
  now: number
  maxWorkers?: number
  maxRecent?: number
}

type Rec = Record<string, unknown>

const CLOSED_TASK = new Set(['completed', 'failed', 'cancelled', 'canceled', 'done'])
const NEEDS_ATTENTION = new Set(['input', 'approval', 'guidance'])
const FAILED_ATTENTION = new Set(['failure', 'interruption'])
/** CLI 인자로 넘기는 id·핸들. 첫 글자가 `-` 이면 플래그로 읽히므로 막는다. */
export const SAFE_ID = /^[A-Za-z0-9_][A-Za-z0-9_.:-]{0,199}$/
/** `orca agent show` 의 worktreeId 모양: `<repo id>::/절대/경로`. 경로에 줄바꿈·NUL 은 받지 않는다. */
export const WORKTREE_ID = /^[A-Za-z0-9_-]{1,100}::\/[^\0\r\n]{0,1000}$/
const RUN_ID = /^run_[A-Za-z0-9_]{1,100}$/
const LINE_MAX = 400
const MESSAGE_MAX = 600

function isRec(v: unknown): v is Rec {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function str(v: unknown): string | null {
  return typeof v === 'string' && v !== '' ? v : null
}

function num(v: unknown): number | null {
  if (typeof v === 'number' && Number.isFinite(v)) {
    return v
  }
  if (typeof v === 'string' && /^\d+$/.test(v)) {
    return Number(v)
  }
  return null
}

function strings(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []
}

/** `{ runs: [...] }` 처럼 key 아래의 배열, 또는 배열 자체. */
function rows(v: unknown, key: string): Rec[] {
  const inner = isRec(v) && key in v ? v[key] : v
  return Array.isArray(inner) ? inner.filter(isRec) : []
}

function errorText(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function clip(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}

/** task·gate 시각은 "2026-12-01 05:21:54" 꼴의 UTC 다(Z 없음). ISO 와 ms 숫자도 받는다. */
export function parseTime(v: unknown): number | null {
  if (typeof v === 'number' && Number.isFinite(v)) {
    return v
  }
  if (typeof v !== 'string' || v === '') {
    return null
  }
  const iso = /[zZ]$|[+-]\d\d:?\d\d$/.test(v) ? v : `${v.replace(' ', 'T')}Z`
  const t = Date.parse(iso)
  return Number.isNaN(t) ? null : t
}

/** agent-workflow orca 어댑터가 Task 제목 · 게이트 질문 끝에 붙이는 꼬리(`[exempt]`, `[due:…]`, `[ask:…]` …). */
const TAIL = /\s*\[(?:exempt|due:\d{4}-\d{2}-\d{2}|handoff:\d+|retry:[A-Za-z0-9_-]+|plan:\d+|change:[^\]\s]+|moved:[A-Za-z0-9_-]+|ask:[^\]\s]+|task:[^\]\s]+|rec:\d+)\]/g
/** backend/v1 Task 단계(워커 단계 + 게이트를 담는 단계). 어댑터 직렬화의 첫 낱말이다. */
const TASK_STAGES = new Set(['analyze', 'run', 'direct', 'approval', 'security', 'merge', 'stall', 'environment', 'gate'])
const STAGE_WORD = /^[a-z][a-z0-9-]{0,23}$/
const ITEM_WORD = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/

export interface TitleParts {
  /** 단계(어댑터 직렬화의 첫 낱말). 직렬화가 아니면 꼬리표 앞의 짧은 머리. */
  stage: string
  /** 작업 항목 키(둘째 낱말) 또는 `#<키>` 꼬리표. */
  item: string | null
  /** 단계 · 키 · 꼬리를 뗀 사람 제목. */
  rest: string
}

/**
 * Task 제목을 단계 · 작업 항목 · 사람 제목으로 나눈다.
 * 1. 어댑터 직렬화 `<stage> <item> <제목>[ <꼬리>]…` 이면 그대로 나눈다.
 * 2. 아니면 처음 나오는 `#<키>` 를 작업 항목으로, 그 앞의 짧은 머리를 단계로 본다.
 */
export function parseTitle(title: string): TitleParts {
  const plain = title.replace(TAIL, '').trim()
  const words = plain.split(/\s+/)
  if (words.length >= 2 && TASK_STAGES.has(words[0]) && ITEM_WORD.test(words[1])) {
    return { stage: words[0], item: words[1], rest: words.slice(2).join(' ') || words[1] }
  }
  const tag = /(^|\s)#([A-Za-z0-9][\w.-]*)/.exec(plain)
  if (!tag) {
    return { stage: '', item: null, rest: plain || title }
  }
  const head = plain.slice(0, tag.index).trim()
  const rest = plain.slice(tag.index + tag[0].length).replace(/^\s*[—–-]?\s*/, '').trim()
  return { stage: head.length <= 16 ? head : '', item: `#${tag[2]}`, rest: rest || plain }
}

/** 게이트 질문의 작업 항목. 어댑터 직렬화 `<kind> <item> <stage> …` 의 둘째 낱말, 아니면 `#<키>` 꼬리표. */
export function gateItemOf(question: string): string | null {
  const words = question.replace(TAIL, '').trim().split(/\s+/)
  if (words.length >= 3 && STAGE_WORD.test(words[0]) && ITEM_WORD.test(words[1]) && STAGE_WORD.test(words[2])) {
    return words[1]
  }
  const tag = /(^|\s)#([A-Za-z0-9][\w.-]*)/.exec(question)
  return tag ? `#${tag[2]}` : null
}

/** worker-show 는 liveness 를 "verdict (detail)" 로 보낸다. 앞 낱말만 쓴다. */
export function verdictOf(liveness: string): string {
  return liveness.split(/\s+/)[0] ?? ''
}

export function healthOf(input: {
  liveness: string
  state: string | null
  activity: string | null
  attention: readonly string[]
  waitingOnHuman: string | null
}): Health {
  const verdict = verdictOf(input.liveness)
  if (input.state === 'failed' || input.attention.some((a) => FAILED_ATTENTION.has(a))) {
    return 'failed'
  }
  if (
    input.attention.some((a) => NEEDS_ATTENTION.has(a)) ||
    (input.waitingOnHuman !== null && input.waitingOnHuman !== 'unknown')
  ) {
    return 'needs'
  }
  if (verdict === 'exited' || verdict === 'missing') {
    return 'dead'
  }
  if (verdict !== 'live' || input.attention.includes('unverifiable')) {
    return 'unknown'
  }
  return input.activity !== null && input.activity !== 'idle' ? 'working' : 'idle'
}

function parseOptions(v: unknown): string[] {
  if (Array.isArray(v)) {
    return strings(v)
  }
  if (typeof v === 'string' && v.startsWith('[')) {
    try {
      return strings(JSON.parse(v))
    } catch {
      return []
    }
  }
  return []
}

function toGate(g: Rec): GateRow {
  return {
    id: str(g.id) ?? '',
    taskId: str(g.task_id),
    item: gateItemOf(str(g.question) ?? ''),
    question: str(g.question) ?? '',
    options: parseOptions(g.options),
    createdAt: parseTime(g.created_at)
  }
}

function taskTitle(t: Rec): string {
  return str(t.task_title) ?? str(t.display_name) ?? str(t.title) ?? str(t.id) ?? ''
}

/** `terminal read --json` 결과의 마지막 줄들. 끝의 빈 줄은 버리고 줄마다 길이를 자른다. */
export function tailOf(result: unknown, maxLines: number): string[] {
  const terminal = isRec(result) && isRec(result.terminal) ? result.terminal : null
  const lines = terminal ? strings(terminal.tail) : []
  let end = lines.length
  while (end > 0 && lines[end - 1].trim() === '') {
    end -= 1
  }
  return lines
    .slice(Math.max(0, end - maxLines), end)
    .map((line) => clip(line.replace(/\s+$/, ''), LINE_MAX))
}

/**
 * 지정한 Run 은 대상 프로젝트에 속해야 한다. 자동 선택 순서는 다음과 같다.
 * 1. 목표의 첫 낱말이 `aw:<project>` 인 첫 Run
 * 2. 목표의 첫 낱말이 `<project>` 인 첫 Run(어댑터를 쓰지 않고 손으로 만든 Run)
 */
export function pickRun(runs: readonly RunOption[], requested: string | undefined, project = ''): string | null {
  if (!project) {
    return null
  }
  if (requested && requested !== 'auto' && RUN_ID.test(requested)) {
    return runs.some((r) => r.id === requested && matchesProject(r.objective, project)) ? requested : null
  }
  const own = runs.find((r) => ownsObjective(r.objective, project))
  return (own ?? runs.find((r) => objectivePrefix(r.objective) === project))?.id ?? null
}

/** agent-workflow orca 어댑터가 Run 목표의 첫 낱말에 붙이는 머리. 첫 낱말은 `aw:<project.name>` 이다. */
export const RUN_PREFIX = 'aw:'

function objectivePrefix(objective: string): string {
  return objective.trim().split(/\s+/, 1)[0]
}

/** 이 프로젝트의 agent-workflow Run 인가. */
export function ownsObjective(objective: string, project: string): boolean {
  return project !== '' && objectivePrefix(objective) === `${RUN_PREFIX}${project}`
}

function matchesProject(objective: string, project: string): boolean {
  return ownsObjective(objective, project) || objectivePrefix(objective) === project
}

/** Run·워커 목록을 끝까지 읽어야 누락과 실제 종료를 구분할 수 있다. */
async function readPages(exec: Exec, command: string, key: string, scope: string[]): Promise<Rec[]> {
  const args = ['orchestration', command, ...scope, '--limit', '100', '--json']
  const result: Rec[] = []
  const seen = new Set<string>()
  let next = args
  for (let page = 0; page < 50; page++) {
    const raw = await exec(next)
    const entries = isRec(raw) ? raw[key] : raw
    if (!Array.isArray(entries) || !entries.every(isRec)) {
      throw new Error(`${command} 목록 형식을 확인하세요`)
    }
    result.push(...entries)
    const cursor = isRec(raw) ? raw.nextCursor : null
    if (cursor == null || cursor === '') return result
    if (typeof cursor !== 'string' || /^-|[\r\n\0]/.test(cursor) || seen.has(cursor)) {
      throw new Error(`${command} 다음 쪽을 식별할 수 없어요`)
    }
    seen.add(cursor)
    next = [...args, '--cursor', cursor]
  }
  throw new Error(`${command} 목록이 50쪽을 넘었어요`)
}

export function readRuns(exec: Exec): Promise<Rec[]> {
  return readPages(exec, 'run-list', 'runs', [])
}

async function listRuns(exec: Exec, project: string): Promise<RunOption[]> {
  if (!project) {
    return []
  }
  // run-list 가 실패하면 보드가 보여 줄 것이 없으므로 그대로 던진다.
  return (await readRuns(exec))
    .filter((r) => !r.legacy)
    .map((r) => ({ id: str(r.id) ?? '', objective: str(r.objective) ?? '' }))
    .filter((r) => RUN_ID.test(r.id) && matchesProject(r.objective, project))
}

function countOf(workers: readonly { health: Health }[], gates: number, queue: number): BoardCounts {
  const of = (h: Health) => workers.filter((w) => w.health === h).length
  return {
    workers: workers.length,
    gates,
    queue,
    needs: of('needs'),
    failed: of('failed'),
    dead: of('dead'),
    unknown: of('unknown')
  }
}

function isQueued(t: Rec): boolean {
  const status = str(t.status) ?? ''
  return status !== 'dispatched' && !CLOSED_TASK.has(status)
}

function byCreated(a: Rec, b: Rec): number {
  return (parseTime(a.created_at) ?? 0) - (parseTime(b.created_at) ?? 0)
}

export function taskListArgs(runId: string): string[] {
  return ['orchestration', 'task-list', '--run', runId, '--json', '--full']
}

function pendingGateArgs(runId: string): string[] {
  return ['orchestration', 'gate-list', '--run', runId, '--status', 'pending', '--json', '--full']
}

export function readWorkers(exec: Exec, runId: string): Promise<Rec[]> {
  return readPages(exec, 'worker-list', 'workers', ['--run', runId])
}

interface WorkerAssessment {
  task: Rec
  taskId: string
  title: string
  dispatchId: string | null
  row: Rec
  detail: Rec
  liveness: string
  state: string | null
  activity: string | null
  attention: string[]
  waitingOnHuman: string | null
  health: Health
}

type Safe = (label: string, run: () => Promise<unknown>) => Promise<unknown>

/**
 * dispatched Task 마다 worker-list 행과 worker-show 결과로 상태를 정한다.
 * 상태 표시줄(buildSummary)과 보드(buildSnapshot)가 같은 판정을 쓰도록 한 곳에 둔다.
 * waitingOnHuman·activity 는 worker-show 에만 있어서 둘 다 worker-show 를 부른다.
 */
async function assessWorkers(
  exec: Exec,
  tasks: readonly Rec[],
  workersRaw: unknown,
  safe: Safe
): Promise<WorkerAssessment[]> {
  const rowsByDispatch = new Map(rows(workersRaw, 'workers').map((w) => [str(w.dispatchId), w]))
  const workerListFailed = workersRaw === null
  const dispatched = tasks.filter((t) => t.status === 'dispatched').sort(byCreated)
  return Promise.all(
    dispatched.map(async (t): Promise<WorkerAssessment> => {
      const rawDispatch = str(t.dispatch_id)
      const dispatchId = rawDispatch && SAFE_ID.test(rawDispatch) ? rawDispatch : null
      const row = (dispatchId ? rowsByDispatch.get(dispatchId) : undefined) ?? {}
      const detailRaw = dispatchId
        ? await safe(`worker-show ${dispatchId}`, () =>
            exec(['orchestration', 'worker-show', '--dispatch', dispatchId, '--json'])
          )
        : null
      const detail = isRec(detailRaw) ? detailRaw : {}
      const noWorkerRecord = !isRec(detailRaw) && Object.keys(row).length === 0
      const liveness =
        str(detail.liveness) ?? str(row.liveness) ?? (noWorkerRecord && !workerListFailed ? 'missing' : 'unknown')
      const state = str(detail.state) ?? str(row.state)
      const activity = str(detail.activity)
      const attention = strings(detail.attention ?? row.attention)
      const waitingOnHuman = str(detail.waitingOnHuman)
      return {
        task: t,
        taskId: str(t.id) ?? '',
        title: taskTitle(t),
        dispatchId,
        row,
        detail,
        liveness,
        state,
        activity,
        attention,
        waitingOnHuman,
        health: healthOf({ liveness, state, activity, attention, waitingOnHuman })
      }
    })
  )
}

/** 상태 표시줄용 요약. 보드와 같은 판정을 쓰되 터미널은 읽지 않는다. */
export async function buildSummary(exec: Exec, run: string | undefined, project = ''): Promise<BoardSummary> {
  const runs = await listRuns(exec, project)
  const runId = pickRun(runs, run, project)
  const objective = runs.find((r) => r.id === runId)?.objective ?? ''
  if (!runId) {
    return { runId: null, objective, counts: countOf([], 0, 0) }
  }
  const [tasksRaw, gatesRaw, workersRaw] = await Promise.all([
    exec(taskListArgs(runId)),
    exec(pendingGateArgs(runId)),
    readWorkers(exec, runId)
  ])
  const tasks = rows(tasksRaw, 'tasks')
  const quiet: Safe = async (_label, run) => run().catch(() => null)
  const workers = await assessWorkers(exec, tasks, workersRaw, quiet)
  const gates = rows(gatesRaw, 'gates').filter((g) => g.status === 'pending').length
  return { runId, objective, counts: countOf(workers, gates, tasks.filter(isQueued).length) }
}

export interface ReceiptInfo {
  sessionId: string
  name: string | null
  launchedAt: string | null
  model: string | null
  effort: string | null
}

/** runtime/v1 영수증 이름. 앞의 것을 먼저 찾는다. 둘째는 옛 이름이다. */
export const RECEIPT_NAMES = ['launch-receipt.json', 'handoff-launch.json'] as const

export function receiptFrom(text: string | null, runId: string): ReceiptInfo | null {
  if (!text) {
    return null
  }
  let data: unknown
  try {
    data = JSON.parse(text)
  } catch {
    return null
  }
  if (!isRec(data)) {
    return null
  }
  const session = str(data.new_session)
  const run = str(data.run) ?? str(data.run_id)
  if (run !== runId || !session || !SAFE_ID.test(session)) {
    return null
  }
  return {
    sessionId: session,
    name: str(data.new_session_name),
    launchedAt: str(data.launched_at),
    model: str(data.model),
    effort: str(data.effort)
  }
}

async function readReceipt(readText: ReadText, dir: string, runId: string): Promise<ReceiptInfo | null> {
  for (const name of RECEIPT_NAMES) {
    const info = receiptFrom(await readText(`${dir.replace(/\/+$/, '')}/${runId}/${name}`), runId)
    if (info) {
      return info
    }
  }
  return null
}

export function worktreeIdOf(value: unknown): string | null {
  const id = str(value)
  return id !== null && WORKTREE_ID.test(id) ? id : null
}

function supervisorFrom(place: Rec, sessionId: string, receipt: ReceiptInfo | null): SupervisorCard {
  return {
    sessionId,
    title: str(place.title) ?? receipt?.name ?? sessionId,
    state: str(place.state) ?? 'unknown',
    lastMessage: clip(str(place.lastAssistantMessage) ?? '', MESSAGE_MAX),
    updatedAt: num(place.updatedAt),
    launchedAt: receipt?.launchedAt ?? null,
    model: receipt?.model ?? null,
    effort: receipt?.effort ?? null,
    source: receipt ? 'receipt' : 'title',
    worktreeId: worktreeIdOf(place.worktreeId)
  }
}

async function findSupervisor(
  exec: Exec,
  readText: ReadText,
  opts: SnapshotOptions,
  runId: string,
  objective: string,
  errors: string[]
): Promise<{ card: SupervisorCard | null; note: string | null }> {
  const receipt = await readReceipt(readText, opts.receiptsDir, runId).catch(() => null)
  if (receipt) {
    try {
      const shown = await exec(['agent', 'show', receipt.sessionId, '--json'])
      const place = rows(shown, 'places')[0]
      if (place) {
        return { card: supervisorFrom(place, receipt.sessionId, receipt), note: null }
      }
    } catch (e) {
      errors.push(`agent show: ${errorText(e)}`)
    }
  }
  // 영수증이 없으면(첫 인계 전) 제목에 Run 목표가 든 가장 최근 채팅을 감독으로 본다.
  if (objective !== '') {
    try {
      const listed = await exec(['agent', 'list', '--json'])
      const match = rows(listed, 'agents')
        .filter((a) => a.kind === 'chat' && (str(a.title) ?? '').includes(objective))
        .sort((a, b) => (num(b.updatedAt) ?? 0) - (num(a.updatedAt) ?? 0))[0]
      const id = match ? str(match.orcaSessionId) : null
      if (match && id) {
        return { card: supervisorFrom(match, id, null), note: '인계 영수증이 없어 채팅 제목으로 찾았어요' }
      }
    } catch (e) {
      errors.push(`agent list: ${errorText(e)}`)
    }
  }
  return { card: null, note: '감독 세션을 찾지 못했어요' }
}

export async function buildSnapshot(
  exec: Exec,
  readText: ReadText,
  opts: SnapshotOptions
): Promise<BoardSnapshot> {
  const errors: string[] = []
  const unavailable: string[] = []
  const safe = async (label: string, run: () => Promise<unknown>, source?: string): Promise<unknown> => {
    try {
      return await run()
    } catch (e) {
      errors.push(`${label}: ${errorText(e)}`)
      if (source) {
        unavailable.push(source)
      }
      return null
    }
  }

  const runs = opts.inline ? [] : await listRuns(exec, opts.project)
  const runId = pickRun(runs, opts.run, opts.project)
  if (!opts.inline && opts.project && opts.run && opts.run !== 'auto' && !RUN_ID.test(opts.run)) {
    errors.push('Run ID 형식을 확인하세요. 자동 선택을 적용했어요')
  }
  const objective = runs.find((r) => r.id === runId)?.objective ?? ''
  if (!runId) {
    let note = PROJECT_REQUIRED
    if (opts.project && opts.inline) {
      note = '이 프로젝트는 inline을 사용해요. 계층별 현황에서 로컬 작업과 게이트를 확인하세요.'
    } else if (opts.project) {
      note = runs.length > 0
        ? '이 프로젝트에서 지정한 Run 을 찾지 못했어요. 위 목록에서 Run 을 고르세요'
        : `${opts.project} 프로젝트에 표시할 Run 이 없어요`
    }
    return {
      project: opts.project,
      generatedAt: opts.now,
      runId: null,
      objective,
      generation: null,
      runs,
      supervisor: null,
      supervisorNote: note,
      workers: [],
      hiddenWorkers: 0,
      queue: [],
      recent: [],
      counts: countOf([], 0, 0),
      unavailable,
      errors
    }
  }

  // task-list 는 보드의 뼈대다. 실패하면 던져서, 보드가 빈 화면 대신 이전 화면과 오류를 보이게 한다.
  const [tasksRaw, shown, gatesRaw, workersRaw, supervisor] = await Promise.all([
    exec(taskListArgs(runId)),
    safe('run-show', () => exec(['orchestration', 'run-show', '--id', runId, '--json', '--full'])),
    safe('gate-list', () => exec(pendingGateArgs(runId)), 'gate-list'),
    safe('worker-list', () => readWorkers(exec, runId), 'worker-list'),
    findSupervisor(exec, readText, opts, runId, objective, errors)
  ])

  const run = isRec(shown) && isRec(shown.run) ? shown.run : {}
  const tasks = rows(tasksRaw, 'tasks')
  const pending = rows(gatesRaw, 'gates')
    .filter((g) => g.status === 'pending')
    .map(toGate)
  const maxWorkers = opts.maxWorkers ?? 12
  const byDispatch = new Map(rows(workersRaw, 'workers').map((w) => [str(w.dispatchId), w]))
  const drawnTasks = tasks
    .filter((t) => t.status === 'dispatched')
    .sort(byCreated)
    .slice(0, maxWorkers)

  // 터미널 꼬리는 카드로 그리는 워커만 읽는다. 풀린(released) 터미널만 건너뛴다.
  // reclaimable 처럼 아직 남은 터미널은 실패한 워커를 볼 때 쓸모 있다.
  const tailTargets = drawnTasks.map((t) => {
    const dispatchId = str(t.dispatch_id)
    const row = (dispatchId ? byDispatch.get(dispatchId) : undefined) ?? {}
    const terminal = str(row.terminal)
    const ok = terminal !== null && SAFE_ID.test(terminal) && str(row.terminalState) !== 'released' && opts.tailLines > 0
    return ok ? terminal : null
  })
  const [assessed, tails] = await Promise.all([
    assessWorkers(exec, tasks, workersRaw, safe),
    Promise.all(
      tailTargets.map((terminal) =>
        terminal
          ? safe(`terminal read ${terminal}`, () =>
              exec(['terminal', 'read', '--terminal', terminal, '--limit', String(opts.tailLines), '--json'])
            )
          : Promise.resolve(null)
      )
    )
  ])

  const workers: WorkerCard[] = assessed.slice(0, maxWorkers).map((a, i) => {
    const readTail = tailTargets[i] !== null
    const tailRaw = tails[i] ?? null
    const terminal = str(a.detail.terminal) ?? str(a.row.terminal)
    const terminalState = str(a.detail.terminalState) ?? str(a.row.terminalState)
    const workspace = str(a.detail.workspace) ?? str(a.row.workspace)
    const parts = parseTitle(a.title)
    const issue = parts.item
    let tailNote: string | null = null
    if (opts.tailLines > 0 && !readTail) {
      tailNote = terminal ? `터미널 ${terminalState ?? '상태 모름'}` : '터미널 없음'
    } else if (readTail && tailRaw === null) {
      tailNote = '터미널 출력을 읽지 못했어요'
    }
    return {
      taskId: a.taskId,
      dispatchId: a.dispatchId,
      title: a.title,
      issue,
      stage: parts.stage,
      rest: parts.rest,
      agent: str(a.row.agent),
      state: a.state,
      liveness: a.liveness,
      activity: a.activity,
      lastActivity: str(a.detail.lastActivity),
      attention: a.attention,
      waitingOnHuman: a.waitingOnHuman,
      terminal: terminal && SAFE_ID.test(terminal) ? terminal : null,
      terminalState,
      workspacePath: workspace && workspace.includes('::') ? workspace.split('::').slice(1).join('::') : workspace,
      createdAt: parseTime(a.task.created_at),
      health: a.health,
      gates: pending.filter((g) => g.taskId === a.taskId || (issue !== null && g.item === issue)),
      tail: tailRaw === null ? [] : tailOf(tailRaw, opts.tailLines),
      tailNote
    }
  })

  const queue: QueueRow[] = tasks
    .filter(isQueued)
    .sort(byCreated)
    .map((t) => {
      const taskId = str(t.id) ?? ''
      const title = taskTitle(t)
      const parts = parseTitle(title)
      return {
        taskId,
        title,
        status: str(t.status) ?? '',
        issue: parts.item,
        stage: parts.stage,
        createdAt: parseTime(t.created_at),
        gates: pending.filter((g) => g.taskId === taskId)
      }
    })

  const recent: RecentRow[] = tasks
    .filter((t) => CLOSED_TASK.has(str(t.status) ?? ''))
    .map((t) => ({
      taskId: str(t.id) ?? '',
      title: taskTitle(t),
      status: str(t.status) ?? '',
      completedAt: parseTime(t.completed_at)
    }))
    .sort((a, b) => (b.completedAt ?? 0) - (a.completedAt ?? 0))
    .slice(0, opts.maxRecent ?? 8)

  return {
    project: opts.project,
    generatedAt: opts.now,
    runId,
    objective: str(run.objective) ?? objective,
    generation: num(run.consumer_generation),
    runs,
    supervisor: supervisor.card,
    supervisorNote: supervisor.note,
    workers,
    hiddenWorkers: assessed.length - workers.length,
    queue,
    recent,
    // 숫자 칩은 카드로 그리지 않은 워커까지 센다(상태 표시줄과 같은 수).
    counts: countOf(assessed, pending.length, queue.length),
    unavailable,
    errors
  }
}
