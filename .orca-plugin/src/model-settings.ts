// 계층별 런타임 · 모델 · effort. 개인 파일(profile.local.toml)의 한 칸만 고친다.
// 순수 함수만 둔다. 파일 읽기와 쓰기는 src/model-files.ts 가 한다.
import { LAYERS, type Layer } from './layers/schema'

export const RUNTIMES = ['claude-code', 'codex'] as const
export type Runtime = typeof RUNTIMES[number]
export type Section = 'models' | 'efforts'
export const RUNTIME_NAMES: Record<Runtime, string> = { 'claude-code': 'Claude Code', codex: 'Codex' }
const RUNTIME_KEYS = {
  L1: 'design', L2: 'plan', L3: 'runner', L3a: 'role', L4: 'supervisor', L5: 'record'
} as const satisfies Record<Layer, string>

/** 계층 → profile 키. skills/setup-project 의 계층별 모델과 effort 선택 표와 같다. */
export const LAYER_SLOTS: Record<Layer, { models: readonly string[]; efforts: readonly string[] }> = {
  L1: { models: ['design'], efforts: ['design'] },
  L2: { models: ['plan'], efforts: ['plan'] },
  L3: { models: ['runner'], efforts: ['runner'] },
  L3a: { models: ['deep', 'standard', 'change-review'], efforts: ['analyze', 'implement', 'review', 'ship', 'verify', 'change-review'] },
  L4: { models: ['supervisor'], efforts: ['supervisor'] },
  L5: { models: ['record'], efforts: ['record'] }
}

/** 단계 역할의 effort 가 함께 쓰는 모델 등급. 재리뷰는 standard 지만 review effort 는 첫 리뷰(deep) 기준으로 고른다. */
const ROLE_TIER: Record<string, string> = {
  analyze: 'deep', implement: 'deep', review: 'deep', ship: 'standard', verify: 'standard'
}

export function modelKeyOf(effortKey: string): string {
  return ROLE_TIER[effortKey] ?? effortKey
}

/** 런타임 어댑터가 받는 모델 · effort 꼴(claude-code 의 [1m] 접미 포함). 따옴표 · 공백 · 줄바꿈이 들어가지 않는다. */
export const VALUE = /^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}(\[1m\])?$/

export interface ModelOption {
  value: string
  /** 이 모델이 받는 effort. 비면 런타임 목록을 쓴다. */
  efforts: string[]
}

export interface Catalog {
  models: ModelOption[]
  efforts: string[]
  /** 목록을 읽지 못했을 때 화면에 보일 말. */
  note: string
}

/** adapters/runtime/claude-code 의 세션 모델 별칭과 EFFORT_LEVELS. */
const CLAUDE_EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']
export const CLAUDE_CODE_CATALOG: Catalog = {
  models: ['opus', 'sonnet', 'haiku', 'fable', 'opusplan'].map((value) => ({ value, efforts: CLAUDE_EFFORTS })),
  efforts: CLAUDE_EFFORTS,
  note: ''
}
const CODEX_EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function levels(raw: unknown): string[] {
  const list = Array.isArray(raw) ? raw : []
  const out: string[] = []
  for (const item of list) {
    const v = isRecord(item) ? item.effort : item
    if (typeof v === 'string' && /^[a-z]{1,20}$/.test(v) && !out.includes(v)) out.push(v)
  }
  return out
}

/** Codex 가 받아 둔 모델 목록(models_cache.json)에서 목록에 보이는 모델과 모델별 effort 를 꺼낸다. */
export function codexCatalog(text: string | null): Catalog {
  const fallback: Catalog = {
    models: [], efforts: CODEX_EFFORTS,
    note: 'Codex 모델 목록(models_cache.json)을 읽지 못해 지금 값과 기본값만 고를 수 있어요'
  }
  if (text === null) return fallback
  let raw: unknown
  try {
    raw = JSON.parse(text)
  } catch {
    return fallback
  }
  const list = (isRecord(raw) && Array.isArray(raw.models) ? raw.models : []).filter(isRecord)
  const rank = (m: Record<string, unknown>) => typeof m.priority === 'number' ? m.priority : Number.MAX_SAFE_INTEGER
  const models: ModelOption[] = []
  for (const m of [...list].sort((a, b) => rank(a) - rank(b))) {
    if (m.visibility !== 'list' || typeof m.slug !== 'string' || !VALUE.test(m.slug)) continue
    if (models.some((o) => o.value === m.slug)) continue
    models.push({ value: m.slug, efforts: levels(m.supported_reasoning_levels) })
  }
  if (models.length === 0) return fallback
  const efforts = [...new Set(models.flatMap((m) => m.efforts))]
  return { models, efforts: efforts.length ? efforts : CODEX_EFFORTS, note: '' }
}

// ---------------------------------------------------------------- TOML 줄 읽기

type Value =
  | { t: 'str'; v: string }
  | { t: 'table'; entries: [string, string][] }
  | { t: 'list'; items: string[] }
  | { t: 'other' }

interface Line {
  /** cont = 여러 줄 문자열 · 배열의 이어지는 줄. skip = 빈 줄 · 주석. */
  kind: 'header' | 'array' | 'kv' | 'cont' | 'skip'
  /** 이 줄이 속한 표. header 는 그 줄이 여는 표. 배열 표 안이나 읽지 못한 머리 아래면 null. */
  table: string[] | null
  /** kv 의 키 경로(표 경로를 뺀 것). */
  key: string[]
  keyText: string
  value: Value
  indent: string
  comment: string
}

interface Cursor { s: string; i: number }

function ws(c: Cursor): void {
  while (c.s[c.i] === ' ' || c.s[c.i] === '\t') c.i += 1
}

const ESCAPES: Record<string, string> = { '"': '"', '\\': '\\', n: '\n', t: '\t', r: '\r', b: '\b', f: '\f' }

function basic(c: Cursor): string | null {
  let out = ''
  c.i += 1
  while (c.i < c.s.length) {
    const ch = c.s[c.i]
    if (ch === '"') {
      c.i += 1
      return out
    }
    if (ch === '\\') {
      const n = c.s[c.i + 1] ?? ''
      if (n in ESCAPES) {
        out += ESCAPES[n]
        c.i += 2
        continue
      }
      const len = n === 'u' ? 4 : n === 'U' ? 8 : 0
      const hex = c.s.slice(c.i + 2, c.i + 2 + len)
      if (!len || !/^[0-9A-Fa-f]+$/.test(hex) || hex.length !== len) return null
      out += String.fromCodePoint(parseInt(hex, 16))
      c.i += 2 + len
      continue
    }
    out += ch
    c.i += 1
  }
  return null
}

function literal(c: Cursor): string | null {
  const end = c.s.indexOf("'", c.i + 1)
  if (end < 0) return null
  const v = c.s.slice(c.i + 1, end)
  c.i = end + 1
  return v
}

function str(c: Cursor): string | null {
  if (c.s.startsWith('"""', c.i) || c.s.startsWith("'''", c.i)) return null
  if (c.s[c.i] === '"') return basic(c)
  if (c.s[c.i] === "'") return literal(c)
  return null
}

function key(c: Cursor): string[] | null {
  const path: string[] = []
  for (;;) {
    ws(c)
    let part: string | null
    if (c.s[c.i] === '"' || c.s[c.i] === "'") {
      part = str(c)
    } else {
      const m = /^[A-Za-z0-9_-]+/.exec(c.s.slice(c.i))
      part = m ? m[0] : null
      if (m) c.i += m[0].length
    }
    if (part === null) return null
    path.push(part)
    ws(c)
    if (c.s[c.i] !== '.') return path
    c.i += 1
  }
}

/** 줄 끝이 공백이나 주석뿐이면 그 주석을, 아니면 null. */
function rest(c: Cursor): string | null {
  ws(c)
  const tail = c.s.slice(c.i)
  return tail === '' || tail.startsWith('#') ? tail : null
}

/** 따옴표 밖의 대괄호 깊이 변화. 주석에서 멈춘다. */
function depth(s: string, from = 0): number {
  let d = 0
  for (let i = from; i < s.length; i += 1) {
    const ch = s[i]
    if (ch === '#') break
    if (ch === '"' || ch === "'") {
      const c = { s, i }
      if (str(c) === null) return d
      i = c.i - 1
      continue
    }
    if (ch === '[') d += 1
    else if (ch === ']') d -= 1
  }
  return d
}

type Mode = { close: string } | { depth: number } | null

function value(c: Cursor): { value: Value; comment: string; mode: Mode } {
  ws(c)
  const other = { value: { t: 'other' } as Value, comment: '', mode: null as Mode }
  for (const quote of ['"""', "'''"]) {
    if (c.s.startsWith(quote, c.i)) {
      const closed = c.s.indexOf(quote, c.i + 3) >= 0
      return { ...other, mode: closed ? null : { close: quote } }
    }
  }
  if (c.s[c.i] === '"' || c.s[c.i] === "'") {
    const v = str(c)
    const comment = v === null ? null : rest(c)
    return v === null || comment === null ? other : { value: { t: 'str', v }, comment, mode: null }
  }
  if (c.s[c.i] === '{') {
    c.i += 1
    const entries: [string, string][] = []
    for (;;) {
      ws(c)
      if (c.s[c.i] === '}' && entries.length === 0) break
      const k = key(c)
      ws(c)
      if (!k || k.length !== 1 || c.s[c.i] !== '=') return other
      c.i += 1
      ws(c)
      const v = str(c)
      if (v === null) return other
      entries.push([k[0], v])
      ws(c)
      if (c.s[c.i] === ',') {
        c.i += 1
        continue
      }
      if (c.s[c.i] === '}') break
      return other
    }
    c.i += 1
    const comment = rest(c)
    return comment === null ? other : { value: { t: 'table', entries }, comment, mode: null }
  }
  if (c.s[c.i] === '[') {
    const start = c.i
    c.i += 1
    const items: string[] = []
    for (;;) {
      ws(c)
      if (c.s[c.i] === ']') break
      const v = str(c)
      ws(c)
      if (v === null || (c.s[c.i] !== ',' && c.s[c.i] !== ']')) {
        const d = depth(c.s, start)
        return { ...other, mode: d > 0 ? { depth: d } : null }
      }
      items.push(v)
      if (c.s[c.i] === ',') c.i += 1
    }
    c.i += 1
    const comment = rest(c)
    return comment === null ? other : { value: { t: 'list', items }, comment, mode: null }
  }
  return other
}

function scan(lines: readonly string[]): Line[] {
  const out: Line[] = []
  let table: string[] | null = []
  let mode: Mode = null
  for (const raw of lines) {
    const indent = /^[ \t]*/.exec(raw)?.[0] ?? ''
    const base = { table, key: [] as string[], keyText: '', value: { t: 'other' } as Value, indent, comment: '' }
    if (mode) {
      if ('close' in mode) {
        if (raw.includes(mode.close)) mode = null
      } else {
        mode.depth += depth(raw)
        if (mode.depth <= 0) mode = null
      }
      out.push({ ...base, kind: 'cont' })
      continue
    }
    const trimmed = raw.trim()
    if (trimmed === '' || trimmed.startsWith('#')) {
      out.push({ ...base, kind: 'skip' })
      continue
    }
    if (trimmed.startsWith('[[')) {
      table = null
      out.push({ ...base, table, kind: 'array' })
      continue
    }
    const c: Cursor = { s: raw, i: indent.length }
    if (trimmed.startsWith('[')) {
      c.i += 1
      const path = key(c)
      let ok = path !== null && c.s[c.i] === ']'
      if (ok) {
        c.i += 1
        ok = rest(c) !== null
      }
      // 읽지 못한 머리 아래 줄은 어느 표에도 넣지 않는다.
      table = ok ? path : null
      out.push({ ...base, table, kind: 'header' })
      continue
    }
    const path = key(c)
    if (!path || c.s[c.i] !== '=') {
      out.push({ ...base, kind: 'cont' })
      continue
    }
    const keyText = raw.slice(indent.length, c.i).trim()
    c.i += 1
    const parsed = value(c)
    mode = parsed.mode
    out.push({ ...base, kind: 'kv', key: path, keyText, value: parsed.value, comment: parsed.comment })
  }
  return out
}

function splitLines(text: string): string[] {
  return text === '' ? [] : text.split(/\r?\n/)
}

/** 모델 · effort와 runtime.layers 값을 읽는다. 표 머리 · 점 키 · 한 줄 표를 모두 읽는다. */
export function readValues(text: string): Record<string, string> {
  const out: Record<string, string> = {}
  for (const line of scan(splitLines(text))) {
    if (line.kind !== 'kv' || line.table === null) continue
    const full = [...line.table, ...line.key]
    if (full[0] !== 'models' && full[0] !== 'efforts' && !startsWith(full, ['runtime', 'layers'])) continue
    if (full.length === 3 && line.value.t === 'str') out[full.join('.')] = line.value.v
    if (full.length === 2 && line.value.t === 'table') {
      for (const [rt, v] of line.value.entries) out[`${full[0]}.${full[1]}.${rt}`] = v
    }
  }
  return out
}

/** `runtime.targets`. 없으면 null. 모르는 런타임은 뺀다. */
export function readTargets(text: string): Runtime[] | null {
  const raw = splitLines(text)
  const lines = scan(raw)
  for (const [i, line] of lines.entries()) {
    if (line.kind !== 'kv' || line.table === null) continue
    const full = [...line.table, ...line.key]
    if (full.length !== 2 || full[0] !== 'runtime' || full[1] !== 'targets') continue
    let list = line.value
    if (list.t === 'other' && lines[i + 1]?.kind === 'cont') {
      // 런타임 이름에는 #이 없다. 배열을 여러 줄에 썼으면 각 줄의 주석을 빼고 다시 읽는다.
      let end = i + 1
      while (lines[end]?.kind === 'cont') end++
      const s = raw.slice(i, end).map((row) => row.split('#', 1)[0]).join(' ')
      list = value({ s, i: s.indexOf('=') + 1 }).value
    }
    return list.t === 'list' ? list.items.filter((v): v is Runtime => RUNTIMES.some((rt) => v === rt)) : []
  }
  return null
}

function startsWith(path: readonly string[], prefix: readonly string[]): boolean {
  return prefix.every((p, i) => path[i] === p)
}

/** JSON 문자열은 TOML 기본 문자열로도 같은 값으로 읽힌다. */
function quote(v: string): string {
  return JSON.stringify(v)
}

function bareKey(k: string): string {
  return /^[A-Za-z0-9_-]+$/.test(k) ? k : JSON.stringify(k)
}

function withComment(text: string, comment: string): string {
  return comment ? `${text} ${comment}` : text
}

/** 표 머리 아래에서 마지막 값 줄 뒤의 위치. 다음 표 위의 주석은 다음 표에 남긴다. */
function endOf(lines: readonly Line[], header: number): number {
  let at = header
  for (let i = header + 1; i < lines.length && lines[i].kind !== 'header' && lines[i].kind !== 'array'; i += 1) {
    if (lines[i].kind === 'kv' || lines[i].kind === 'cont') at = i
  }
  return at + 1
}

/**
 * 개인 파일 원문에서 `<표>.<키>.<런타임>` 한 칸을 바꾼 원문을 돌려준다. value 가 '' 이면 그 칸을 지운다.
 * 보드가 안전하게 고칠 수 없는 꼴이면 Error 를 던진다. 다른 줄과 주석은 그대로 둔다.
 */
export function setValue(text: string, section: Section, slotKey: string, runtime: Runtime, next: string): string {
  return setCell(text, section, slotKey, runtime, next)
}

export function setLayerRuntime(text: string, layer: Layer, next: string): string {
  if (next && !RUNTIMES.some((rt) => rt === next)) throw new Error('지원하지 않는 런타임이에요.')
  return setCell(text, 'runtime', 'layers', RUNTIME_KEYS[layer], next)
}

function setCell(text: string, section: Section | 'runtime', slotKey: string, field: string, next: string): string {
  if (next !== '' && !VALUE.test(next)) throw new Error('모델 · effort 이름 꼴이 아니에요.')
  const eol = text.includes('\r\n') ? '\r\n' : '\n'
  const raw = splitLines(text)
  const lines = scan(raw)
  const target = [section, slotKey]
  const refuse = () => new Error(`profile.local.toml 의 ${section}.${slotKey} 는 보드가 고칠 수 없는 꼴이에요. 파일에서 직접 고치세요.`)

  const headers: number[] = []
  const strings: number[] = []
  const inline: number[] = []
  const sectionHeaders: number[] = []
  lines.forEach((line, i) => {
    if (line.kind === 'header' && line.table && startsWith(line.table, [section])) {
      if (line.table.length === 1) sectionHeaders.push(i)
      else if (startsWith(line.table, target)) {
        if (line.table.length !== 2) throw refuse()
        headers.push(i)
      }
    }
    if (line.kind !== 'kv' || line.table === null) return
    const full = [...line.table, ...line.key]
    if (full[0] !== section) return
    // 표 머리 없이 맨 위에서 점 키로 만든 표는 [표] 머리를 더할 수 없다.
    if (line.table.length === 0) throw refuse()
    if (full.length === 1 || !startsWith(full, target)) return
    if (full.length === 2 && line.value.t === 'table') inline.push(i)
    else if (full.length === 3 && line.value.t === 'str') strings.push(i)
    else throw refuse()
  })
  if (headers.length > 1 || inline.length > 1 || sectionHeaders.length > 1 || (inline.length && (headers.length || strings.length))) {
    throw refuse()
  }

  const own = strings.filter((i) => lines[i].key[lines[i].key.length - 1] === field)
  if (own.length > 1) throw refuse()
  if (own.length === 1) {
    const i = own[0]
    const line = lines[i]
    if (next === '') raw.splice(i, 1)
    else raw[i] = withComment(`${line.indent}${line.keyText} = ${quote(next)}`, line.comment)
  } else if (inline.length === 1) {
    const i = inline[0]
    const line = lines[i]
    const entries = line.value.t === 'table' ? line.value.entries : []
    const has = entries.some(([key]) => key === field)
    if (next === '' && !has) return text
    const kept = next === '' ? entries.filter(([key]) => key !== field) : has
      ? entries.map(([key, v]): [string, string] => [key, key === field ? next : v])
      : [...entries, [field, next] as [string, string]]
    if (kept.length === 0) raw.splice(i, 1)
    else raw[i] = withComment(`${line.indent}${line.keyText} = { ${kept.map(([rt, v]) => `${bareKey(rt)} = ${quote(v)}`).join(', ')} }`, line.comment)
  } else if (next === '') {
    return text
  } else if (headers.length === 1) {
    raw.splice(endOf(lines, headers[0]), 0, `${field} = ${quote(next)}`)
  } else if (strings.length > 0) {
    const last = lines[strings[strings.length - 1]]
    const keyText = [...target, field].slice(last.table?.length ?? 0).join('.')
    raw.splice(strings[strings.length - 1] + 1, 0, `${last.indent}${keyText} = ${quote(next)}`)
  } else if (sectionHeaders.length === 1) {
    raw.splice(endOf(lines, sectionHeaders[0]), 0, `${slotKey} = { ${field} = ${quote(next)} }`)
  } else {
    while (raw.length && raw[raw.length - 1].trim() === '') raw.pop()
    if (raw.length) raw.push('')
    if (section === 'runtime') raw.push('[runtime.layers]', `${field} = ${quote(next)}`, '')
    else raw.push(`[${section}]`, `${slotKey} = { ${field} = ${quote(next)} }`, '')
  }
  const out = raw.join(eol)
  const result = out.endsWith(eol) || out === '' ? out : `${out}${eol}`

  // 고친 칸 말고는 읽히는 값이 같아야 한다. 다르면 쓰지 않는다.
  const before = readValues(text)
  const slot = `${section}.${slotKey}.${field}`
  if (next === '') delete before[slot]
  else before[slot] = next
  const after = readValues(result)
  const keys = new Set([...Object.keys(before), ...Object.keys(after)])
  if ([...keys].some((k) => before[k] !== after[k]) || JSON.stringify(readTargets(text)) !== JSON.stringify(readTargets(result))) {
    throw refuse()
  }
  return result
}

// ---------------------------------------------------------------- 보드에 보낼 설정

export interface Slot {
  section: Section
  key: string
  runtime: Runtime
  /** 팀 profile.toml 의 값. 개인 값을 지우면 이 값이 적용된다. */
  team: string
  /** profile.local.toml 의 값. */
  local: string
}

export interface ModelSettings {
  /** 개인 값을 쓰는 파일. */
  file: string
  /** profile `runtime.targets`. 계층 설정이 없으면 첫 값을 쓴다. */
  runtimes: Runtime[]
  layers: Record<Layer, { team: string; local: string }>
  slots: Slot[]
  catalogs: Record<Runtime, Catalog>
  /** 비어 있지 않으면 고를 수 없는 이유. */
  locked: string
}

export type ModelChange = (
  | { section: Section; key: string; runtime: Runtime }
  | { section: 'runtime'; layer: Layer }
) & {
  /** '' 이면 개인 값을 지운다. */
  value: string
  /** 화면이 본 개인 값. 그 사이 파일이 바뀌었으면 쓰지 않는다. */
  expected: string
}

export const NO_PROFILE = 'profile 경로를 정하면 계층별 런타임과 모델, effort를 고를 수 있어요.'

export function buildSettings(input: {
  file: string
  team: string | null
  local: string | null
  codexCache: string | null
  locked?: string
}): ModelSettings {
  const team = readValues(input.team ?? '')
  const local = readValues(input.local ?? '')
  const targets = readTargets(input.local ?? '') ?? readTargets(input.team ?? '') ?? ['claude-code']
  const runtimes = [...new Set(targets)]
  const layers = {} as ModelSettings['layers']
  for (const layer of LAYERS) {
    const id = `runtime.layers.${RUNTIME_KEYS[layer]}`
    layers[layer] = { team: team[id] ?? '', local: local[id] ?? '' }
  }
  const slots: Slot[] = []
  for (const section of ['models', 'efforts'] as const) {
    const keys = [...new Set(Object.values(LAYER_SLOTS).flatMap((s) => s[section]))]
    for (const key of keys) {
      for (const runtime of runtimes) {
        const id = `${section}.${key}.${runtime}`
        slots.push({ section, key, runtime, team: team[id] ?? '', local: local[id] ?? '' })
      }
    }
  }
  const locked = input.locked ?? (input.team === null ? `profile 을 읽지 못했어요: ${input.file.replace(/profile\.local\.toml$/, 'profile.toml')}`
    : runtimes.length === 0 ? 'profile 의 runtime.targets에서 지원하는 런타임을 찾지 못했어요.' : '')
  return {
    file: input.file,
    runtimes,
    layers,
    slots,
    catalogs: { 'claude-code': CLAUDE_CODE_CATALOG, codex: codexCatalog(input.codexCache) },
    locked
  }
}

export function layerRuntime(settings: ModelSettings, layer: Layer): Runtime | undefined {
  const { local, team } = settings.layers[layer]
  return local || team ? settings.runtimes.find((rt) => rt === (local || team)) : settings.runtimes[0]
}

export function runtimeChoices(settings: ModelSettings, layer: Layer): Choice[] {
  const { team, local } = settings.layers[layer]
  const parent = team ? settings.runtimes.find((rt) => rt === team) : settings.runtimes[0]
  const inherited = parent ? `${team ? '팀 설정' : '프로젝트 기본'} · ${RUNTIME_NAMES[parent]}` : '런타임 확인 필요'
  const out = [{ value: '', label: inherited },
    ...settings.runtimes.map((rt) => ({ value: rt, label: RUNTIME_NAMES[rt] }))]
  if (local && !settings.runtimes.some((rt) => rt === local)) out.push({ value: local, label: `${local} (목록 밖)` })
  return out
}

export function slotOf(settings: ModelSettings, section: Section, key: string, runtime: Runtime): Slot | undefined {
  return settings.slots.find((s) => s.section === section && s.key === key && s.runtime === runtime)
}

/** 적용되는 값(개인 값이 팀 값을 이긴다). 없으면 ''. */
export function effective(settings: ModelSettings, section: Section, key: string, runtime: Runtime): string {
  const slot = slotOf(settings, section, key, runtime)
  return slot ? slot.local || slot.team : ''
}

export interface Choice {
  value: string
  label: string
}

/** 선택 상자의 항목. 첫 항목('')은 개인 값을 지우고 팀 값이나 런타임 기본값을 따른다. */
export function choices(settings: ModelSettings, section: Section, key: string, runtime: Runtime): Choice[] {
  const slot = slotOf(settings, section, key, runtime)
  const catalog = settings.catalogs[runtime]
  let listed: string[]
  if (section === 'models') {
    listed = catalog.models.map((m) => m.value)
  } else {
    const model = effective(settings, 'models', modelKeyOf(key), runtime)
    const found = catalog.models.find((m) => m.value === model)
    listed = found && found.efforts.length ? found.efforts : catalog.efforts
  }
  const out: Choice[] = [{ value: '', label: slot?.team ? `팀 설정 · ${slot.team}` : `${runtime} 기본값` }]
  out.push(...listed.map((value) => ({ value, label: value })))
  if (slot?.local && !listed.includes(slot.local)) out.push({ value: slot.local, label: `${slot.local} (목록 밖)` })
  return out
}

const ALL_KEYS: Record<Section, Set<string>> = {
  models: new Set(Object.values(LAYER_SLOTS).flatMap((s) => s.models)),
  efforts: new Set(Object.values(LAYER_SLOTS).flatMap((s) => s.efforts))
}

/** 요청 본문을 검사한다. 맞지 않으면 null. */
export function parseChange(raw: unknown): ModelChange | null {
  if (!isRecord(raw)) return null
  const { section, layer, key, runtime, value, expected } = raw
  if (typeof value !== 'string' || typeof expected !== 'string' || value.length > 120 || expected.length > 120) return null
  if (section === 'runtime') {
    const known = LAYERS.find((k) => k === layer)
    return known ? { section, layer: known, value, expected } : null
  }
  if ((section !== 'models' && section !== 'efforts') || typeof key !== 'string' || !ALL_KEYS[section].has(key)) return null
  if (typeof runtime !== 'string' || !(RUNTIMES as readonly string[]).includes(runtime)) return null
  return { section, key, runtime: runtime as Runtime, value, expected }
}

/** 지금 설정에 비춰 바꿀 수 없으면 이유를, 바꿀 수 있으면 null 을 돌려준다. */
export function changeError(settings: ModelSettings, change: ModelChange): string | null {
  if (settings.locked) return settings.locked
  const slot = change.section === 'runtime' ? settings.layers[change.layer] : slotOf(settings, change.section, change.key, change.runtime)
  if (!slot) return 'profile 의 runtime.targets 에 없는 런타임이에요.'
  if (slot.local !== change.expected) return '그 사이 profile.local.toml 의 값이 바뀌었어요. 새로 읽은 값을 확인하고 다시 고르세요.'
  if (change.section === 'runtime') {
    const next = change.value || slot.team
    return !next || settings.runtimes.some((rt) => rt === next) ? null : 'profile 의 runtime.targets 에 없는 런타임이에요.'
  }
  if (change.value === '') return null
  if (!VALUE.test(change.value)) return '모델 · effort 이름 꼴이 아니에요.'
  const allowed = choices(settings, change.section, change.key, change.runtime).map((c) => c.value)
  return allowed.includes(change.value) ? null : '목록에 없는 값이에요. 보드를 새로고침한 뒤 다시 고르세요.'
}
