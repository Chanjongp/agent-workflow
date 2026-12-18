// 플러그인 워커. 보드 탭의 요청에 스냅샷을 답하고, 상태 표시줄 항목을 주기적으로 고친다.
// Orca 플러그인 API 에는 Run · Task · 게이트 조회가 없어 orca CLI(src/cli.ts)로 읽는다.
import type { OrcaWorkerApi } from 'orca/worker'
import { mkdir, readdir, readFile, stat, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { dirname, isAbsolute, join } from 'node:path'
import { boardPluginKey, makeExec, makeGhExec } from './cli'
import { submitGateDecision } from './gate-decisions'
import { assembleLayers, gatherLayers, parseManual, type LayersSnapshot, type PrState } from './layers'
import { buildSnapshot, buildSummary, SAFE_ID, worktreeIdOf, type BoardSnapshot, type BoardSummary, type ReadText } from './model'
import { loadModelSettings, saveModelChange } from './model-files'
import { parseChange } from './model-settings'
import { buildSupervision, type SupervisionSnapshot } from './supervision'
import { PROJECT_REQUIRED, expandHome as expandWith, parseTargetFields, parseToml, resolveTarget, type ProfileRead, type Target, type TargetFields } from './target'
import './protocol'

const STATUS_ITEM = 'run'
const BOARD_TEMPLATE = `${JSON.stringify({ view: 'layers', run: 'auto' }, null, 2)}\n`
/** 같은 Run 의 스냅샷 요청이 이 시간 안에 겹치면(탭 두 개, 이벤트 연타) 한 번만 만든다. */
const SNAPSHOT_REUSE_MS = 3000
/** 층 보기는 파일을 많이 읽고 gh 도 부른다. 이 시간 안의 같은 요청은 앞 결과를 돌려준다. */
const LAYERS_REUSE_MS = 20_000

interface Settings extends TargetFields {
  run: string
  orcaPath: string
  ghPath: string
  boardFile: string
  tailLines: number
  statusBarSeconds: number
}

const DEFAULTS: Settings = {
  run: 'auto',
  orcaPath: '/Applications/Orca.app/Contents/Resources/bin/orca',
  ghPath: 'gh',
  boardFile: '~/.config/agent-workflow/board/runs.awboard',
  tailLines: 0,
  statusBarSeconds: 30,
  profile: '',
  project: '',
  stateDir: '',
  specsDir: '',
  repo: '',
  orchestrator: 'auto'
}

let layersCache: { key: string; at: number | null; promise: Promise<LayersSnapshot> } | null = null
/** 끝난(MERGED · CLOSED) PR 상태. 바뀌지 않으므로 워커가 살아 있는 동안 다시 쓴다. */
const prCache = new Map<string, PrState>()

let timer: ReturnType<typeof setInterval> | null = null
/** 워커가 멈출 때 실행 중이거나 기다리는 CLI 호출을 모두 끝낸다. */
let lifetime = new AbortController()
/** 읽는 중이면 settledAt 은 null. 끝난 뒤 SNAPSHOT_REUSE_MS 동안 같은 결과를 돌려준다. */
const inflight = new Map<string, { settledAt: number | null; promise: Promise<BoardSnapshot> }>()
/** 감독 현황 스냅샷. Run 보기와 같은 규칙으로 겹친 요청을 한 번만 만든다. */
const supervisionInflight = new Map<string, { settledAt: number | null; promise: Promise<SupervisionSnapshot> }>()

export function expandHome(path: string): string {
  return expandWith(path, homedir())
}

function text(value: unknown, fallback: string): string {
  return typeof value === 'string' && value.trim() !== '' ? value.trim() : fallback
}

function integer(value: unknown, fallback: number, min: number, max: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? Math.min(max, Math.max(min, Math.trunc(value))) : fallback
}

async function readSettings(orca: OrcaWorkerApi): Promise<Settings> {
  const raw: Record<string, unknown> = await orca.settings.get().catch(() => ({}))
  return {
    ...parseTargetFields(raw),
    run: text(raw.run, DEFAULTS.run),
    orcaPath: text(raw.orcaPath, DEFAULTS.orcaPath),
    ghPath: text(raw.ghPath, DEFAULTS.ghPath),
    boardFile: text(raw.boardFile, DEFAULTS.boardFile),
    tailLines: integer(raw.tailLines, DEFAULTS.tailLines, 0, 40),
    statusBarSeconds: integer(raw.statusBarSeconds, DEFAULTS.statusBarSeconds, 0, 3600)
  }
}

const readText: ReadText = async (path) => {
  try {
    return await readFile(path, 'utf8')
  } catch {
    return null
  }
}

const listDir = async (path: string): Promise<string[] | null> => {
  try {
    return await readdir(path)
  } catch {
    return null
  }
}

const mtimeOf = async (path: string): Promise<number | null> => {
  try {
    return (await stat(path)).mtimeMs
  } catch {
    return null
  }
}

/** profile.toml 과 그 옆의 profile.local.toml 을 읽는다. 경로를 주지 않았으면 null. */
async function readProfile(path: string | undefined): Promise<ProfileRead | null> {
  if (!path) {
    return null
  }
  const full = expandHome(path)
  const team = await readText(full)
  const local = team === null ? null : await readText(`${dirname(full)}/profile.local.toml`)
  return { path: full, team: team === null ? null : parseToml(team), local: local === null ? null : parseToml(local) }
}

/** 모델 · effort 를 읽고 쓰는 profile. 보드 파일이 프로젝트를 정하면 보드 파일의 profile 만 쓴다(targetFor 와 같은 규칙). */
function modelProfileFor(s: Settings, board: TargetFields): string {
  const path = board.profile || board.project ? board.profile : s.profile
  return path ? expandHome(path) : ''
}

function codexHome(): string {
  return process.env.CODEX_HOME?.trim() || join(homedir(), '.codex')
}

export async function targetFor(s: Settings, board: TargetFields): Promise<Target> {
  const [fromSettings, fromBoard] = await Promise.all([
    board.profile || board.project ? null : readProfile(s.profile),
    readProfile(board.profile)
  ])
  return resolveTarget(s, board, { settings: fromSettings, board: fromBoard }, homedir())
}

export function layersFor(s: Settings, target: Target, manualRaw: unknown, now = Date.now()): Promise<LayersSnapshot> {
  const manual = parseManual(manualRaw)
  const key = JSON.stringify([target, manual])
  if (layersCache && layersCache.key === key && (layersCache.at === null || now - layersCache.at < LAYERS_REUSE_MS)) {
    return layersCache.promise
  }
  const promise = gatherLayers(
    {
      readText,
      listDir,
      mtimeOf,
      orca: makeExec(s.orcaPath, { signal: lifetime.signal }),
      gh: makeGhExec(s.ghPath, { signal: lifetime.signal })
    },
    {
      now,
      project: target.project,
      stateDir: target.stateDir,
      specsDir: target.specsDir,
      repo: target.repo,
      orchestrator: target.orchestrator,
      manual,
      prCache
    }
  )
    .then((input) => {
      input.errors.unshift(...target.notes)
      if (target.profiles.length > 0) {
        input.sources.unshift(`profile ${target.profiles.join(', ')}`)
      }
      return assembleLayers(input)
    })
    // 호스트는 undefined 칸이 든 값을 JSON 이 아니라고 거부한다. 한 번 직렬화해 undefined 를 없앤다.
    .then((snap) => JSON.parse(JSON.stringify(snap)) as LayersSnapshot)
  const entry: { key: string; at: number | null; promise: Promise<LayersSnapshot> } = { key, at: null, promise }
  layersCache = entry
  promise.then(
    () => {
      entry.at = Date.now()
    },
    () => {
      if (layersCache === entry) {
        layersCache = null
      }
    }
  )
  return promise
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function exec(s: Settings) {
  return makeExec(s.orcaPath, { signal: lifetime.signal })
}

export function statusOf(summary: BoardSummary): {
  text: string
  tone: 'neutral' | 'accent' | 'warning' | 'danger'
  tooltip: string
} {
  const c = summary.counts
  if (!summary.runId) {
    return { text: 'Run 없음', tone: 'neutral', tooltip: '오케스트레이션 Run 이 없어요. 누르면 보드를 열어요' }
  }
  const tone =
    c.dead > 0 || c.failed > 0 ? 'danger' : c.gates > 0 || c.needs > 0 ? 'warning' : c.workers > 0 ? 'accent' : 'neutral'
  return {
    text: `워커 ${c.workers} · 게이트 ${c.gates}`,
    tone,
    tooltip:
      `${summary.objective || summary.runId} · 판정 대기 게이트 ${c.gates} · 입력 대기 워커 ${c.needs}` +
      ` · 실패 ${c.failed} · 멈춤 의심 ${c.dead} · 확인 불가 ${c.unknown} · 대기 Task ${c.queue}. 누르면 보드를 열어요`
  }
}

async function ensureBoardFile(path: string): Promise<void> {
  await mkdir(dirname(path), { recursive: true })
  try {
    // flag 'wx': 이미 있으면 덮어쓰지 않는다.
    await writeFile(path, BOARD_TEMPLATE, { encoding: 'utf8', flag: 'wx' })
  } catch (e) {
    if ((e as { code?: unknown }).code !== 'EEXIST') {
      throw e
    }
  }
}

function snapshotFor(s: Settings, target: Target, run: string): Promise<BoardSnapshot> {
  const key = JSON.stringify([run, s.tailLines, s.orcaPath, target])
  // 끝난 지 오래된 항목은 지운다. Run · 대상을 바꿔 가며 보면 키가 계속 늘기 때문이다.
  for (const [k, v] of inflight) {
    if (v.settledAt !== null && Date.now() - v.settledAt >= SNAPSHOT_REUSE_MS) {
      inflight.delete(k)
    }
  }
  const hit = inflight.get(key)
  if (hit && (hit.settledAt === null || Date.now() - hit.settledAt < SNAPSHOT_REUSE_MS)) {
    return hit.promise
  }
  const promise = buildSnapshot(exec(s), readText, {
    run,
    tailLines: s.tailLines,
    receiptsDir: `${target.stateDir}/runs`,
    project: target.project,
    inline: target.orchestrator === 'inline',
    now: Date.now()
  }).then((snap) => ({ ...snap, errors: [...target.notes, ...snap.errors] }))
  const entry: { settledAt: number | null; promise: Promise<BoardSnapshot> } = { settledAt: null, promise }
  inflight.set(key, entry)
  promise.then(
    () => {
      entry.settledAt = Date.now()
    },
    () => {
      // 실패한 빌드는 바로 버려 다음 요청이 다시 만들게 한다.
      if (inflight.get(key) === entry) {
        inflight.delete(key)
      }
    }
  )
  return promise
}

function supervisionFor(s: Settings, target: Target, run: string): Promise<SupervisionSnapshot> {
  const key = JSON.stringify([run, s.orcaPath, target])
  for (const [k, v] of supervisionInflight) {
    if (v.settledAt !== null && Date.now() - v.settledAt >= SNAPSHOT_REUSE_MS) {
      supervisionInflight.delete(k)
    }
  }
  const hit = supervisionInflight.get(key)
  if (hit && (hit.settledAt === null || Date.now() - hit.settledAt < SNAPSHOT_REUSE_MS)) {
    return hit.promise
  }
  const promise = buildSupervision(
    { exec: exec(s), readText, listDir },
    { run, project: target.project, stateDir: target.stateDir, orchestrator: target.orchestrator, now: Date.now() }
  ).then((snap) => ({ ...snap, errors: [...target.notes, ...snap.errors] }))
  const entry: { settledAt: number | null; promise: Promise<SupervisionSnapshot> } = { settledAt: null, promise }
  supervisionInflight.set(key, entry)
  promise.then(
    () => {
      entry.settledAt = Date.now()
    },
    () => {
      if (supervisionInflight.get(key) === entry) {
        supervisionInflight.delete(key)
      }
    }
  )
  return promise
}

export default function activate(orca: OrcaWorkerApi): void {
  lifetime = new AbortController()

  orca.panels.handle('board.snapshot', async (input) => {
    const s = await readSettings(orca)
    const board = parseTargetFields(input?.target)
    const target = await targetFor(s, board)
    const requested = input?.run
    // 설정의 run 은 설정 프로젝트의 Run 이다. 보드 파일이 다른 프로젝트를 정하면 쓰지 않고 자동으로 고른다.
    const fallback = board.profile || board.project ? 'auto' : s.run
    return snapshotFor(s, target, requested && requested !== 'auto' ? requested : fallback)
  })

  orca.panels.handle('board.supervision', async (input) => {
    const s = await readSettings(orca)
    const board = parseTargetFields(input?.target)
    const target = await targetFor(s, board)
    const requested = input?.run
    const fallback = board.profile || board.project ? 'auto' : s.run
    return supervisionFor(s, target, requested && requested !== 'auto' ? requested : fallback)
  })

  orca.panels.handle('board.layers', async (input) => {
    const s = await readSettings(orca)
    const target = await targetFor(s, parseTargetFields(input?.target))
    return layersFor(s, target, input?.manual)
  })

  orca.panels.handle('board.gateDecision', async (input) => {
    const s = await readSettings(orca)
    const target = await targetFor(s, parseTargetFields(input?.target))
    const result = await submitGateDecision(exec(s), target, input)
    layersCache = null
    return result
  })

  orca.panels.handle('board.models', async (input) => {
    const s = await readSettings(orca)
    return loadModelSettings(modelProfileFor(s, parseTargetFields(input?.target)), codexHome())
  })

  orca.panels.handle('board.setModel', async (input) => {
    const change = parseChange(input)
    if (!change) {
      throw new Error('모델 변경 요청을 읽을 수 없어요.')
    }
    const s = await readSettings(orca)
    return saveModelChange(modelProfileFor(s, parseTargetFields(input?.target)), codexHome(), change)
  })

  orca.panels.handle('board.focus', async ({ terminal }) => {
    if (typeof terminal !== 'string' || !SAFE_ID.test(terminal)) {
      return { ok: false, message: '터미널 핸들이 올바르지 않아요' }
    }
    const s = await readSettings(orca)
    try {
      await exec(s)(['terminal', 'switch', '--terminal', terminal, '--json'])
      return { ok: true }
    } catch (e) {
      return { ok: false, message: message(e) }
    }
  })

  orca.panels.handle('board.openSupervisor', async ({ worktree }) => {
    const id = worktreeIdOf(worktree)
    if (!id) {
      return { ok: false, message: '워크스페이스 id 가 올바르지 않아요' }
    }
    const s = await readSettings(orca)
    try {
      await exec(s)(['worktree', 'activate', '--worktree', `id:${id}`, '--json'])
      return { ok: true }
    } catch (e) {
      return { ok: false, message: message(e) }
    }
  })

  orca.commands.register('board.open', async () => {
    const s = await readSettings(orca)
    const file = expandHome(s.boardFile)
    if (!isAbsolute(file)) {
      return '설정의 보드 파일에 절대 경로나 ~/ 로 시작하는 경로를 적으세요'
    }
    const call = exec(s)
    const pluginKey = boardPluginKey(await call(['plugin', 'list', '--json']))
    await ensureBoardFile(file)
    await call(['plugin', 'open', pluginKey, '--editor', file, '--json'])
    return '보드를 열었어요'
  })

  let busy = false
  /** tick 이 도는 동안 설정이 바뀌면(예: 간격 0 으로 숨김) 끝난 뒤 한 번 더 돈다. */
  let again = false
  const tick = async (): Promise<void> => {
    if (busy) {
      again = true
      return
    }
    busy = true
    try {
      const s = await readSettings(orca)
      if (s.statusBarSeconds === 0) {
        await orca.host.call('statusBar.update', { id: STATUS_ITEM, visible: false })
        return
      }
      const target = await targetFor(s, {})
      const status = !target.project
        ? { text: '프로젝트 설정', tone: 'neutral' as const, tooltip: PROJECT_REQUIRED }
        : target.orchestrator === 'inline'
          ? { text: '계층별 현황', tone: 'neutral' as const, tooltip: `${target.project} · 로컬 보드를 열어요` }
          : statusOf(await buildSummary(exec(s), s.run, target.project))
      await orca.host.call('statusBar.update', { id: STATUS_ITEM, ...status, visible: true })
    } catch (e) {
      if (lifetime.signal.aborted) {
        return
      }
      orca.log(`status bar: ${message(e)}`)
      await orca.host
        .call('statusBar.update', { id: STATUS_ITEM, text: '보드 오류', tone: 'danger', tooltip: message(e).slice(0, 300) })
        .catch(() => undefined)
    } finally {
      busy = false
      if (again && !lifetime.signal.aborted) {
        again = false
        void tick()
      }
    }
  }

  // 설정이 잇달아 바뀌어 schedule() 이 겹쳐도 마지막 호출만 타이머를 남긴다.
  let generation = 0
  const schedule = async (): Promise<void> => {
    generation += 1
    const mine = generation
    const s = await readSettings(orca)
    if (mine !== generation || lifetime.signal.aborted) {
      return
    }
    if (timer) {
      clearInterval(timer)
      timer = null
    }
    void tick()
    if (s.statusBarSeconds > 0) {
      timer = setInterval(() => void tick(), s.statusBarSeconds * 1000)
    }
  }

  void schedule()
  orca.settings.onDidChange(() => void schedule())
}

export function deactivate(): void {
  lifetime.abort()
  inflight.clear()
  supervisionInflight.clear()
  layersCache = null
  if (timer) {
    clearInterval(timer)
    timer = null
  }
}
