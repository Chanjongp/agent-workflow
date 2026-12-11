// 층 보기(보드 파일의 view: "layers") 스냅샷을 만든다.
// 작업 항목마다 agent-workflow 의 어느 층(L1 설계 · L2 계획 · L3 러너 · L3a 단계 역할 · L4 감독 · L5 기록)에 있는지 계산한다.
// 파일 · CLI 읽기는 밖에서 받는다(LayersIo). assembleLayers 는 읽은 값만으로 계산하는 순수 함수다.
import { gateItemOf, ownsObjective, parseTitle } from './model'
import type { OrchestratorKind } from './target'

export type Layer = 'L1' | 'L2' | 'L3' | 'L3a' | 'L4' | 'L5'
export const LAYERS: readonly Layer[] = ['L1', 'L2', 'L3', 'L3a', 'L4', 'L5']

/** done = 지나온 층, now = 지금 층, next = 다음에 갈 층, none = 거치지 않음. */
export type CellState = 'done' | 'now' | 'next' | 'none'

export interface LayerCell {
  s: CellState
  label?: string
  note?: string
  bad?: boolean
}

export interface OpenRow {
  key: string
  title: string
  tags: string[]
  cells: Record<Layer, LayerCell>
  /** 지금 있는 층. 층 띠의 진행 중 수를 이 값으로 센다. */
  current: Layer
  details: string[]
  bad: boolean
  source: 'item' | 'queue' | 'spec' | 'board'
}

/** state/v1 `route`. 그 밖의 값은 unknown 으로 접는다. */
export type Route = 'standard' | 'direct' | 'design' | 'unknown'

export interface DoneRow {
  key: string
  title: string
  status: string
  finishedAt: string | null
  route: Route
  layers: Layer[]
  /** 전달물 참조(state/v1 `change_ref`). */
  change: string | null
  /** gh 로 읽은 PR 상태(MERGED · CLOSED · OPEN). 읽지 않았으면 null. */
  changeState: string | null
}

export interface LayersSnapshot {
  generatedAt: number
  project: string
  counts: Record<Layer, number>
  open: OpenRow[]
  done: DoneRow[]
  /** 읽은 출처 한 줄 요약. */
  sources: string[]
  errors: string[]
}

// ---- 입력 ----

export interface AwItem {
  key: string
  route: string
  stage: string
  status: string
  item_id?: string | null
  item_title?: string
  spec_ref?: string | null
  change_ref?: string | null
  rollbacks?: Record<string, number>
  updated_at?: string
  finished_at?: string | null
}

/** backend/v1 Task. inline 은 파일에서, orca 는 Task 제목 직렬화에서 다시 만든다. */
export interface AwTask {
  id: string
  title: string
  item: string
  stage: string
  status: string
  exempt?: boolean
  spec?: string
  result?: unknown
  created_at?: string
}

export interface AwGate {
  id: string
  kind: string
  item: string
  stage: string
  status: string
  question: string
}

export interface PrState {
  number: number
  state: string
  mergedAt: string | null
}

export interface SpecInfo {
  id: string
  title: string
  status: string
  items: string[]
  followups: string[]
  codeSync: string
  /**
   * 분해 중 표지. 잠금 파일(`locks/decompose-<id>.lock`)은 분해가 끝나도 지우지 않으므로(fsutil.file_lock),
   * 잠금 파일이 있고 명세 `items` 가 아직 비어 있을 때만 값을 둔다. 값은 잠금 파일의 수정 시각(ms)이다.
   */
  lockSince: number | null
}

export interface ManualEntry {
  title: string
  layer: Layer
  label?: string
  note?: string
  tags?: string[]
}

export interface LayersInput {
  now: number
  project: string
  awItems: AwItem[]
  awTasks: AwTask[]
  awGates: AwGate[]
  specs: SpecInfo[]
  /** 전달물 번호 → PR 상태. repo 를 정하지 않았으면 빈 맵. */
  prs: Map<number, PrState>
  manual: ManualEntry[]
  errors: string[]
  sources: string[]
}

// ---- 층 규칙 ----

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

function emptyCells(): Record<Layer, LayerCell> {
  return { L1: { s: 'none' }, L2: { s: 'none' }, L3: { s: 'none' }, L3a: { s: 'none' }, L4: { s: 'none' }, L5: { s: 'none' } }
}

function short(text: string, max: number): string {
  const one = text.replace(/\s+/g, ' ').trim()
  return one.length > max ? `${one.slice(0, max - 1)}…` : one
}

/** dispatch/v1 기동 명세의 `KEY: value` 줄. */
export function specLine(spec: string | undefined, name: string): string | null {
  const m = new RegExp(`^${name}:\\s*(.+)$`, 'm').exec(spec ?? '')
  return m ? m[1].trim() : null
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
  return `PR #${n}${pr ? ` ${pr.state}` : ''}`
}

// ---- 진행 중: 작업 항목(state/v1) ----

function itemRow(item: AwItem, input: LayersInput): OpenRow {
  const cells = emptyCells()
  const index = STAGES.findIndex(([s]) => s === item.stage)
  const current: Layer = index >= 0 ? STAGES[index][1] : 'L4'
  const bad = item.status === 'failed' || item.status === 'blocked'
  const passed = new Map<Layer, string[]>()
  const ahead = new Map<Layer, string[]>()
  STAGES.forEach(([stage, layer], i) => {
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
    cells.L2 = { s: 'done', label: '✓', note: spec ? `명세 항목 ${spec.items.length}개` : undefined }
    cells.L5 = { s: 'next', label: 'drift', note: spec?.codeSync ? `code_sync ${spec.codeSync}` : 'code_sync 비어 있음' }
  } else if (item.route === 'design') {
    cells.L1 = { s: 'next', label: '설계' }
  }
  const ids = new Set([item.key, item.item_id ?? ''].filter(Boolean))
  const gates = input.awGates.filter((g) => ids.has(g.item) && g.status === 'pending')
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
    details.push(`게이트 ${g.id} ${g.kind}: ${short(g.question, 160)}`)
  }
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
  }
  tags.push(item.route)
  return {
    key: item.key,
    title: item.item_title || (latest ? parseTitle(latest.title).rest : '') || item.key,
    tags,
    cells,
    current,
    details,
    bad,
    source: 'item'
  }
}

// ---- 진행 중: 감독 대기열(작업 항목 상태가 아직 없는 Task) ----

function queueRow(task: AwTask, position: number): OpenRow {
  const cells = emptyCells()
  const title = specLine(task.spec, 'TITLE') ?? parseTitle(task.title).rest
  const route = (specLine(task.spec, 'ROUTE') ?? '').split(/\s/)[0]
  cells.L4 = { s: 'now', label: '대기열', note: `${task.id} ${task.status}` }
  if (route === 'design') {
    cells.L1 = { s: 'next', label: '설계' }
  } else if (route === 'direct') {
    cells.L3 = { s: 'next', label: 'run-item' }
    cells.L3a = { s: 'next', label: 'analyze~' }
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
    details: [`감독 대기 작업 ${position}순위. 판단 슬롯이 비면 감독이 러너를 띄운다.`],
    bad: false,
    source: 'queue'
  }
}

// ---- 진행 중: 명세(L1 · L2 · L5) ----

function specRow(spec: SpecInfo, now: number): OpenRow {
  const cells = emptyCells()
  cells.L1 = { s: 'done', label: '✓', note: spec.status }
  const tags = [spec.id, ...spec.items]
  if (spec.lockSince !== null) {
    const minutes = Math.max(0, Math.round((now - spec.lockSince) / 60000))
    cells.L2 = { s: 'now', label: '분해', note: `작업 항목 없음 · 잠금 ${minutes}분 전` }
    cells.L3 = { s: 'next', label: 'run-item' }
    cells.L3a = { s: 'next', label: 'analyze' }
    cells.L4 = { s: 'next' }
    return {
      key: spec.id,
      title: spec.title,
      tags,
      cells,
      current: 'L2',
      details: [`분해 잠금 파일은 있는데 명세 items 가 비어 있다. 분해 중이거나 분해가 끝나지 않고 멈췄다. 오래 이대로면 plan-decompose 를 다시 확인한다.`],
      bad: false,
      source: 'spec'
    }
  }
  cells.L2 = { s: 'done', label: '✓' }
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
    details: ['명세의 작업 항목에 러너 상태가 없다. 감독이 착수할 차례다.'],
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
  cells.L4 = { s: 'done', label: '머지' }
  cells.L5 = { s: 'now', label: 'drift', note: spec.codeSync ? `code_sync ${spec.codeSync}` : 'code_sync 비어 있음' }
  return {
    key: spec.id,
    title: spec.title,
    tags: [spec.id, ...spec.items],
    cells,
    current: 'L5',
    details: ['명세의 작업 항목이 모두 끝났다. 명세와 코드의 어긋남(drift)을 아직 기록하지 않았다.'],
    bad: false,
    source: 'spec'
  }
}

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

// ---- 끝난 작업 항목 ----

const CLOSED_ITEM = new Set(['done', 'closed'])

function isClosedItem(item: AwItem): boolean {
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

function doneRows(input: LayersInput, max: number): DoneRow[] {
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

// ---- 조립 ----

const OPEN_TASK = new Set(['pending', 'dispatched', 'ready', 'blocked'])

export function assembleLayers(input: LayersInput, maxDone = 50): LayersSnapshot {
  const open: OpenRow[] = []
  /** 진행 중이거나 끝난 작업 항목의 키 · 작업 항목 ID. */
  const known = new Set<string>()
  const finished = new Set<string>()

  for (const item of input.awItems) {
    const ids = [item.key, item.item_id ?? ''].filter(Boolean)
    ids.forEach((k) => known.add(k))
    if (isClosedItem(item)) {
      ids.forEach((k) => finished.add(k))
      continue
    }
    open.push(itemRow(item, input))
  }

  const queued = input.awTasks
    .filter((t) => OPEN_TASK.has(t.status) && t.item !== '' && !known.has(t.item))
    .sort((a, b) => (a.created_at ?? a.id).localeCompare(b.created_at ?? b.id))
  const queuedKeys = new Set<string>()
  for (const t of queued) {
    if (queuedKeys.has(t.item)) {
      continue
    }
    queuedKeys.add(t.item)
    open.push(queueRow(t, queuedKeys.size))
  }

  for (const spec of input.specs) {
    if (spec.status !== 'approved' || spec.codeSync === 'synced') {
      continue
    }
    const running = spec.items.some((i) => (known.has(i) && !finished.has(i)) || queuedKeys.has(i))
    if (running) {
      continue
    }
    if (spec.lockSince === null && spec.items.length > 0 && spec.items.every((i) => finished.has(i))) {
      open.push(specDriftRow(spec))
    } else if (spec.lockSince !== null || !spec.items.some((i) => finished.has(i))) {
      open.push(specRow(spec, input.now))
    }
  }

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
    done: doneRows(input, maxDone),
    sources: input.sources,
    errors: input.errors
  }
}

// ---- 읽기 ----

export interface LayersIo {
  readText: (path: string) => Promise<string | null>
  listDir: (path: string) => Promise<string[] | null>
  mtimeOf: (path: string) => Promise<number | null>
  orca: (args: string[]) => Promise<unknown>
  gh: (args: string[]) => Promise<unknown>
}

export interface LayersOptions {
  now: number
  project: string
  stateDir: string
  specsDir: string
  repo: string
  orchestrator: OrchestratorKind
  manual: ManualEntry[]
  /** 끝난 PR 상태는 바뀌지 않으므로 워커가 들고 있다가 다시 쓴다. */
  prCache?: Map<string, PrState>
  /** inline Run 을 최근 몇 개까지 읽을지. */
  maxRuns?: number
  /** gh 로 PR 상태를 읽을 작업 항목 수 상한. */
  maxPrLookups?: number
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function str(v: unknown): string {
  return typeof v === 'string' ? v : ''
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

async function readJson(io: LayersIo, path: string): Promise<Record<string, unknown> | null> {
  const text = await io.readText(path)
  if (text === null) {
    return null
  }
  try {
    const v: unknown = JSON.parse(text)
    return isRecord(v) ? v : null
  } catch {
    return null
  }
}

async function readJsonDir(io: LayersIo, dir: string): Promise<Record<string, unknown>[]> {
  const names = (await io.listDir(dir)) ?? []
  const out: Record<string, unknown>[] = []
  for (const name of names.filter((n) => n.endsWith('.json')).sort()) {
    const v = await readJson(io, `${dir}/${name}`)
    if (v) {
      out.push(v)
    }
  }
  return out
}

function unquote(v: string): string {
  return v.trim().replace(/^["']|["']$/g, '')
}

/** frontmatter 목록. 한 줄 꼴(`key: [a, b]`)과 블록 꼴(`key:` 다음 줄마다 `  - a`, frontmatter.dump 가 쓰는 꼴)을 읽는다. */
export function yamlList(front: string, key: string): string[] {
  const inline = new RegExp(`^${key}:[ \\t]*\\[([^\\]]*)\\]`, 'm').exec(front)
  if (inline) {
    return inline[1].split(',').map(unquote).filter(Boolean)
  }
  const lines = front.split(/\r?\n/)
  const start = lines.findIndex((l) => new RegExp(`^${key}:[ \\t]*$`).test(l))
  if (start < 0) {
    return []
  }
  const out: string[] = []
  for (const line of lines.slice(start + 1)) {
    const m = /^\s+-\s+(.*)$/.exec(line)
    if (!m) {
      break
    }
    out.push(unquote(m[1]))
  }
  return out.filter(Boolean)
}

function yamlValue(front: string, key: string): string {
  const m = new RegExp(`^${key}:[ \\t]*(.*)$`, 'm').exec(front)
  return m ? m[1].trim().replace(/^["']|["']$/g, '') : ''
}

/** spec/v1 색인(`<specs_dir>/_index.md`) 표의 행: | ID | 제목 | 상태 | 도메인 | 승인일 | 파일 | */
export function parseSpecIndex(text: string): { id: string; title: string; status: string; file: string }[] {
  const rows: { id: string; title: string; status: string; file: string }[] = []
  for (const line of text.split('\n')) {
    const cells = line.split('|').map((c) => c.trim())
    if (cells.length >= 8 && /^SPEC-\d{4}$/.test(cells[1])) {
      rows.push({ id: cells[1], title: cells[2], status: cells[3], file: cells[6] })
    }
  }
  return rows
}

function toItem(v: Record<string, unknown>): AwItem {
  return {
    key: str(v.key),
    route: str(v.route),
    stage: str(v.stage),
    status: str(v.status),
    item_id: str(v.item_id) || null,
    item_title: str(v.item_title),
    spec_ref: str(v.spec_ref) || null,
    change_ref: str(v.change_ref) || (typeof v.change_ref === 'number' ? String(v.change_ref) : '') || null,
    rollbacks: isRecord(v.rollbacks) ? (v.rollbacks as Record<string, number>) : {},
    updated_at: str(v.updated_at),
    finished_at: str(v.finished_at) || null
  }
}

/** inline 백엔드: `<state_dir>/runs/<run>/{tasks,gates}/*.json`. 최근 Run 몇 개만 읽는다. */
async function readInline(io: LayersIo, stateDir: string, maxRuns: number): Promise<{ runs: string[]; tasks: AwTask[]; gates: AwGate[] }> {
  const names = ((await io.listDir(`${stateDir}/runs`)) ?? []).filter((n) => !n.startsWith('.')).sort()
  const runs: string[] = []
  for (const name of names.reverse()) {
    if (runs.length >= maxRuns) {
      break
    }
    if ((await io.readText(`${stateDir}/runs/${name}/run.json`)) !== null) {
      runs.push(name)
    }
  }
  const tasks: AwTask[] = []
  const gates: AwGate[] = []
  for (const run of runs) {
    for (const v of await readJsonDir(io, `${stateDir}/runs/${run}/tasks`)) {
      tasks.push({
        id: str(v.id),
        title: str(v.title),
        item: str(v.item),
        stage: str(v.stage),
        status: str(v.status),
        exempt: v.exempt === true,
        spec: str(v.spec),
        result: v.result,
        created_at: str(v.created_at)
      })
    }
    for (const v of await readJsonDir(io, `${stateDir}/runs/${run}/gates`)) {
      gates.push({ id: str(v.id), kind: str(v.kind), item: str(v.item), stage: str(v.stage), status: str(v.status), question: str(v.question) })
    }
  }
  return { runs, tasks, gates }
}

/** orca 백엔드: 목표의 첫 낱말이 project 인 Run 의 Task · 게이트. 구조화 필드는 제목 · 질문 직렬화에서 다시 읽는다. */
async function readOrca(io: LayersIo, project: string): Promise<{ runs: number; tasks: AwTask[]; gates: AwGate[]; errors: string[] }> {
  const errors: string[] = []
  const list = await io.orca(['orchestration', 'run-list', '--json'])
  const runs = (isRecord(list) && Array.isArray(list.runs) ? list.runs.filter(isRecord) : []).filter(
    (r) => r.legacy !== true && ownsObjective(str(r.objective), project)
  )
  const tasks: AwTask[] = []
  const gates: AwGate[] = []
  for (const r of runs) {
    const id = str(r.id)
    try {
      const res = await io.orca(['orchestration', 'task-list', '--run', id, '--json', '--full'])
      for (const t of isRecord(res) && Array.isArray(res.tasks) ? res.tasks.filter(isRecord) : []) {
        const title = str(t.task_title) || str(t.title) || str(t.display_name)
        const parts = parseTitle(title)
        tasks.push({
          id: str(t.id),
          title,
          item: parts.item ?? '',
          stage: parts.stage,
          status: str(t.status),
          exempt: /\[exempt\]/.test(title),
          spec: str(t.spec),
          result: t.result,
          created_at: str(t.created_at)
        })
      }
    } catch (e) {
      errors.push(message(e))
    }
    try {
      const res = await io.orca(['orchestration', 'gate-list', '--run', id, '--status', 'pending', '--json', '--full'])
      for (const g of isRecord(res) && Array.isArray(res.gates) ? res.gates.filter(isRecord) : []) {
        const question = str(g.question)
        const words = question.split(/\s+/)
        gates.push({
          id: str(g.id),
          kind: words[0] ?? '',
          item: gateItemOf(question) ?? '',
          stage: words[2] ?? '',
          status: str(g.status),
          question
        })
      }
    } catch (e) {
      errors.push(message(e))
    }
  }
  return { runs: runs.length, tasks, gates, errors }
}

async function readPrs(io: LayersIo, opts: LayersOptions, items: readonly AwItem[], errors: string[]): Promise<Map<number, PrState>> {
  const out = new Map<number, PrState>()
  if (opts.repo === '') {
    return out
  }
  const cache = opts.prCache ?? new Map<string, PrState>()
  const wanted = [...items]
    .sort((a, b) => (b.updated_at ?? '').localeCompare(a.updated_at ?? ''))
    .map((i) => prNumberOf(i.change_ref))
    .filter((n): n is number => n !== null)
  const unique = [...new Set(wanted)].slice(0, opts.maxPrLookups ?? 40)
  await Promise.all(
    unique.map(async (n) => {
      const hit = cache.get(`${opts.repo}#${n}`)
      if (hit) {
        out.set(n, hit)
        return
      }
      try {
        const res = await io.gh(['pr', 'view', String(n), '-R', opts.repo, '--json', 'number,state,mergedAt'])
        if (isRecord(res)) {
          const pr: PrState = { number: n, state: str(res.state) || '?', mergedAt: str(res.mergedAt) || null }
          out.set(n, pr)
          if (pr.state === 'MERGED' || pr.state === 'CLOSED') {
            cache.set(`${opts.repo}#${n}`, pr)
          }
        }
      } catch (e) {
        if (errors.length < 20) {
          errors.push(message(e))
        }
      }
    })
  )
  return out
}

export async function gatherLayers(io: LayersIo, opts: LayersOptions): Promise<LayersInput> {
  const errors: string[] = []
  const sources: string[] = []
  if (!opts.project) {
    return {
      now: opts.now, project: '', awItems: [], awTasks: [], awGates: [], specs: [], prs: new Map(),
      manual: [], errors, sources
    }
  }
  const state = opts.stateDir

  // 작업 항목 상태(state/v1)
  const itemNames = await io.listDir(`${state}/items`)
  if (itemNames === null) {
    errors.push(`작업 항목 상태 폴더를 읽지 못했어요: ${state}/items`)
  }
  const awItems = (await readJsonDir(io, `${state}/items`)).map(toItem).filter((i) => i.key !== '')

  // 백엔드 Task · 게이트
  const awTasks: AwTask[] = []
  const awGates: AwGate[] = []
  if (opts.orchestrator !== 'orca') {
    const inline = await readInline(io, state, opts.maxRuns ?? 5)
    awTasks.push(...inline.tasks)
    awGates.push(...inline.gates)
    if (inline.runs.length > 0) {
      sources.push(`inline Run ${inline.runs.length} · Task ${inline.tasks.length} · 게이트 ${inline.gates.length}`)
    } else if (opts.orchestrator === 'inline') {
      // 새 프로젝트는 Run 이 없다. 오류가 아니라 출처에 적는다.
      sources.push(`inline Run 없음(${state}/runs)`)
    }
  }
  if (opts.orchestrator !== 'inline') {
    try {
      const orca = await readOrca(io, opts.project)
      awTasks.push(...orca.tasks)
      awGates.push(...orca.gates)
      errors.push(...orca.errors)
      sources.push(`orca Run ${orca.runs} · Task ${orca.tasks.length} · 게이트 ${orca.gates.length}`)
    } catch (e) {
      errors.push(message(e))
    }
  }
  sources.unshift(`작업 항목 ${awItems.length}`)

  // 명세 색인과 분해 잠금
  const specs: SpecInfo[] = []
  const indexPath = `${opts.specsDir}/_index.md`
  const indexText = await io.readText(indexPath)
  if (indexText === null) {
    sources.push(`명세 색인 없음(${indexPath})`)
  } else {
    const locks = new Set((await io.listDir(`${state}/locks`)) ?? [])
    for (const row of parseSpecIndex(indexText)) {
      const text = (await io.readText(`${opts.specsDir}/${row.file}`)) ?? ''
      const front = /^---\r?\n([\s\S]*?)\r?\n---/.exec(text)?.[1] ?? ''
      const lockName = [`decompose-${row.id}.lock`, `decompose-${row.id}`].find((n) => locks.has(n))
      const items = yamlList(front, 'items')
      specs.push({
        id: row.id,
        title: row.title,
        status: yamlValue(front, 'status') || row.status,
        items,
        followups: yamlList(front, 'followups'),
        codeSync: yamlValue(front, 'code_sync'),
        lockSince: lockName && items.length === 0 ? ((await io.mtimeOf(`${state}/locks/${lockName}`)) ?? opts.now) : null
      })
    }
    sources.push(`명세 ${specs.length}`)
  }

  // 전달물(PR) 상태
  const prs = await readPrs(io, opts, awItems, errors)
  if (opts.repo !== '') {
    sources.push(`${opts.repo} PR ${prs.size}`)
  }

  return { now: opts.now, project: opts.project, awItems, awTasks, awGates, specs, prs, manual: opts.manual, errors, sources }
}

/** 보드 파일의 manual 칸을 검사한다. 맞지 않는 항목은 버린다. */
export function parseManual(raw: unknown): ManualEntry[] {
  if (!Array.isArray(raw)) {
    return []
  }
  const out: ManualEntry[] = []
  for (const v of raw.slice(0, 20)) {
    if (!isRecord(v) || typeof v.title !== 'string' || !LAYERS.includes(v.layer as Layer)) {
      continue
    }
    out.push({
      title: v.title.slice(0, 200),
      layer: v.layer as Layer,
      label: typeof v.label === 'string' ? v.label.slice(0, 40) : undefined,
      note: typeof v.note === 'string' ? v.note.slice(0, 400) : undefined,
      tags: Array.isArray(v.tags) ? v.tags.filter((t): t is string => typeof t === 'string').slice(0, 6) : undefined
    })
  }
  return out
}
