// 파일과 백엔드 응답을 읽어 계층 판정에 쓸 값으로 바꾼다.
import { BOARD_DECISION_ID, gateChoices, gateOptions } from '../gate-choices'
import { gateItemOf, ownsObjective, parseTitle } from '../model'
import type { OrchestratorKind } from '../target'
import { prNumberOf } from './items'
import type { AwItem, AwGate, AwTask, LayersInput, ManualEntry, PrState, SpecInfo } from './schema'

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
    step: str(v.step),
    review_round: typeof v.review_round === 'number' ? v.review_round : undefined,
    verify_run: typeof v.verify_run === 'number' ? v.verify_run : undefined,
    spec_ref: str(v.spec_ref) || null,
    change_ref: str(v.change_ref) || (typeof v.change_ref === 'number' ? String(v.change_ref) : '') || null,
    rollbacks: isRecord(v.rollbacks) ? (v.rollbacks as Record<string, number>) : {},
    updated_at: str(v.updated_at),
    finished_at: str(v.finished_at) || null
  }
}

/** inline 백엔드: `<state_dir>/runs/<run>/{tasks,gates}/*.json`. 최근 Run 몇 개만 읽는다. */
async function readInline(io: LayersIo, stateDir: string, project: string, maxRuns: number): Promise<{ runs: string[]; tasks: AwTask[]; gates: AwGate[] }> {
  const names = ((await io.listDir(`${stateDir}/runs`)) ?? []).filter((n) => !n.startsWith('.')).sort()
  const runs: string[] = []
  for (const name of names.reverse()) {
    if (runs.length >= maxRuns) {
      break
    }
    const meta = await readJson(io, `${stateDir}/runs/${name}/run.json`)
    // inline의 목표 첫 낱말은 project다. 예전 파일에는 목표가 없을 수 있다.
    const owner = str(meta?.objective).trim().split(/\s+/, 1)[0]
    if (meta && (!owner || owner === project)) {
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
      gates.push({ run, id: str(v.id), kind: str(v.kind), item: str(v.item), stage: str(v.stage), status: str(v.status), question: str(v.question) })
    }
  }
  return { runs, tasks, gates }
}

/** orca 백엔드: 목표의 첫 낱말이 aw:<project>인 Run의 Task · 게이트. 구조화 필드는 제목 · 질문 직렬화에서 다시 읽는다. */
async function readOrca(io: LayersIo, project: string, stateDir: string): Promise<{ runs: number; tasks: AwTask[]; gates: AwGate[]; errors: string[] }> {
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
          title: parts.rest,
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
        const gateId = str(g.id)
        const options = gateOptions(g.options)
        const decisionPending = BOARD_DECISION_ID.test(id) && BOARD_DECISION_ID.test(gateId) &&
          !!gateChoices(words[0] ?? '', options) &&
          (await io.readText(`${stateDir}/board-decisions/${id}/${gateId}.json`)) !== null
        gates.push({
          run: id,
          id: gateId,
          kind: words[0] ?? '',
          item: gateItemOf(question) ?? '',
          stage: words[2] ?? '',
          status: str(g.status),
          question,
          options,
          decisionPending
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
    const inline = await readInline(io, state, opts.project, opts.maxRuns ?? 5)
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
      const orca = await readOrca(io, opts.project, state)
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
      const relative = row.file.endsWith('.md') && !row.file.split('/').some((part) => part === '..' || !part)
      const text = relative ? await io.readText(`${opts.specsDir}/${row.file}`) : null
      const front = /^---\r?\n([\s\S]*?)\r?\n---/.exec(text ?? '')?.[1] ?? ''
      const unreadable = !front || yamlValue(front, 'id') !== row.id
      if (unreadable) {
        errors.push(`${row.id} 명세를 읽지 못했어요. 색인의 파일 경로와 명세 ID를 확인하세요.`)
        specs.push({ ...row, items: [], followups: [], codeSync: '', lockSince: null, unreadable })
        continue
      }
      const lockName = [`decompose-${row.id}.lock`, `decompose-${row.id}`].find((n) => locks.has(n))
      const items = yamlList(front, 'items')
      specs.push({
        id: row.id,
        title: row.title,
        status: yamlValue(front, 'status') || row.status,
        items,
        followups: yamlList(front, 'followups'),
        records: [...yamlList(front, 'adr'), ...yamlList(front, 'cir')].filter((id) => /^(ADR|CIR)-\d{4}$/.test(id)),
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
