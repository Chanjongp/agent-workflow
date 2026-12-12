// 보드가 볼 프로젝트(대상)를 정한다. 순수 함수만 둔다: 파일 읽기는 워커가 한다.
// 값은 아래 순서로 겹친다. 뒤쪽이 앞쪽을 이긴다.
//   기본값 → 플러그인 설정의 profile → 플러그인 설정의 직접 값 → 보드 파일의 profile → 보드 파일의 직접 값
// 단, 보드 파일이 profile 이나 project 를 정하면 다른 프로젝트를 보는 보드다. 그때는 플러그인 설정 쪽 값을 버린다.
// 버리지 않으면 설정 프로젝트의 state_dir · repo 가 보드 프로젝트 이름 아래로 새어 든다.

export type OrchestratorKind = 'auto' | 'inline' | 'orca'

/** 플러그인 설정과 보드 파일이 쓰는 대상 키. 빈 문자열은 쓰지 않은 것으로 본다. */
export interface TargetFields {
  profile?: string
  project?: string
  stateDir?: string
  specsDir?: string
  repo?: string
  orchestrator?: string
}

export interface Target {
  /** profile `project.name`. 비어 있으면 보드 데이터를 읽지 않는다. */
  project: string
  /** profile `paths.state_dir` 를 펼친 절대 경로. */
  stateDir: string
  /** profile `paths.specs_dir` 를 펼친 절대 경로. 그 안의 `_index.md` 를 읽는다. */
  specsDir: string
  /** `owner/name`. 비면 전달물(PR) 상태를 읽지 않는다. */
  repo: string
  orchestrator: OrchestratorKind
  /** 읽은 profile 파일들. */
  profiles: string[]
  notes: string[]
}

/** 대상 문자열에 쓰는 프로젝트 이름. profile/v1 `project.name` 규칙과 같다. */
export const PROJECT_NAME = /^[a-z0-9][a-z0-9._-]{0,63}$/
export const REPO_NAME = /^[A-Za-z0-9_.-]{1,100}\/[A-Za-z0-9_.-]{1,100}$/
export const PROJECT_REQUIRED = '설정 또는 보드 파일에 볼 프로젝트의 profile 또는 project 를 지정하세요'

const TOOL = 'agent-workflow'
const DEFAULT_STATE_DIR = '~/.local/state/{tool}/{project}'
const DEFAULT_KNOWLEDGE_DIR = '~/notes/{project}'
const DEFAULT_SPECS_DIR = '{knowledge_dir}/specs'
/** 개인 덮어쓰기 파일(profile.local.toml)에서 보드가 받는 표. profile/v1 이 개인 파일에 허용하는 표 가운데 보드가 쓰는 것만. */
const LOCAL_SECTIONS = new Set(['paths', 'orchestrator'])

export type Toml = Record<string, Record<string, string>>

/**
 * profile.toml 에서 `[표]` 아래의 `키 = "문자열"` 만 읽는다. 배열 표(`[[checks]]`)와 문자열이 아닌 값은 건너뛴다.
 * 보드는 경로 · 이름 몇 개만 쓰므로 TOML 전체를 해석하지 않는다.
 */
export function parseToml(text: string): Toml {
  const out: Toml = { '': {} }
  let section: string | null = ''
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim()
    if (line === '' || line.startsWith('#')) {
      continue
    }
    if (line.startsWith('[[')) {
      section = null
      continue
    }
    const head = /^\[\s*([A-Za-z0-9_.-]+)\s*\]\s*(#.*)?$/.exec(line)
    if (head) {
      section = head[1]
      out[section] ??= {}
      continue
    }
    if (section === null) {
      continue
    }
    const kv = /^([A-Za-z0-9_-]+)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)')\s*(#.*)?$/.exec(line)
    if (kv) {
      const value = kv[2] !== undefined ? kv[2].replace(/\\(["\\])/g, '$1') : kv[3]
      out[section][kv[1]] = value
    }
  }
  return out
}

function clean(v: unknown): string {
  return typeof v === 'string' ? v.trim() : ''
}

export function expandHome(path: string, home: string): string {
  return path === '~' || path.startsWith('~/') ? `${home}${path.slice(1)}` : path
}

function fill(template: string, vars: Record<string, string>, home: string): string {
  return expandHome(template.replace(/\{(project|tool|knowledge_dir)\}/g, (_, k: string) => vars[k] ?? ''), home)
}

function orchestratorOf(v: string): OrchestratorKind | null {
  return v === 'auto' || v === 'inline' || v === 'orca' ? v : null
}

/** 겹쳐 쌓는 중간 값. 경로는 아직 자리표시자를 품은 원문이다. */
interface Layer {
  project?: string
  stateDir?: string
  knowledgeDir?: string
  specsDir?: string
  repo?: string
  orchestrator?: OrchestratorKind
}

/** `<프로젝트 루트>/.agent-workflow/profile.toml` 에서 프로젝트 폴더 이름. profile/v1 `project.name` 의 기본값이다. */
export function projectFolderOf(profilePath: string): string {
  const parts = profilePath.split('/').filter(Boolean)
  return parts.length >= 3 && parts[parts.length - 2] === '.agent-workflow' ? parts[parts.length - 3] : ''
}

/** profile 하나(팀 파일 + 개인 파일)를 중간 값으로 바꾼다. path 는 project.name 이 없을 때 폴더 이름을 얻는 데 쓴다. */
export function layerFromProfile(team: Toml, local: Toml | null, path = ''): Layer {
  const merged: Toml = {}
  for (const [k, v] of Object.entries(team)) {
    merged[k] = { ...v }
  }
  for (const [k, v] of Object.entries(local ?? {})) {
    if (LOCAL_SECTIONS.has(k)) {
      merged[k] = { ...(merged[k] ?? {}), ...v }
    }
  }
  const layer: Layer = {}
  const name = clean(merged.project?.name) || projectFolderOf(path)
  if (name) {
    layer.project = name
  }
  const paths = merged.paths ?? {}
  if (clean(paths.state_dir)) {
    layer.stateDir = clean(paths.state_dir)
  }
  if (clean(paths.knowledge_dir)) {
    layer.knowledgeDir = clean(paths.knowledge_dir)
  }
  if (clean(paths.specs_dir)) {
    layer.specsDir = clean(paths.specs_dir)
  }
  if (clean(merged.tracker?.kind) === 'github' && clean(merged.tracker?.repo)) {
    layer.repo = clean(merged.tracker?.repo)
  }
  const orch = orchestratorOf(clean(merged.orchestrator?.kind))
  if (orch) {
    layer.orchestrator = orch
  }
  return layer
}

function layerFromFields(f: TargetFields): Layer {
  const layer: Layer = {}
  if (clean(f.project)) {
    layer.project = clean(f.project)
  }
  if (clean(f.stateDir)) {
    layer.stateDir = clean(f.stateDir)
  }
  if (clean(f.specsDir)) {
    layer.specsDir = clean(f.specsDir)
  }
  if (clean(f.repo)) {
    layer.repo = clean(f.repo)
  }
  const orch = orchestratorOf(clean(f.orchestrator))
  if (orch) {
    layer.orchestrator = orch
  }
  return layer
}

export interface ProfileRead {
  path: string
  team: Toml | null
  local: Toml | null
}

/**
 * 설정과 보드 파일의 값으로 대상을 정한다.
 * profiles 는 워커가 settings.profile · board.profile 을 읽은 결과다(없으면 null).
 */
export function resolveTarget(
  settings: TargetFields,
  board: TargetFields,
  profiles: { settings: ProfileRead | null; board: ProfileRead | null },
  home: string
): Target {
  const notes: string[] = []
  const read: string[] = []
  const layers: Layer[] = []
  const boardOwnsProject = Boolean(clean(board.profile) || clean(board.project))
  const sources = boardOwnsProject
    ? ([[profiles.board, board]] as const)
    : ([
        [profiles.settings, settings],
        [profiles.board, board]
      ] as const)
  for (const [p, fields] of sources) {
    if (p) {
      if (p.team) {
        layers.push(layerFromProfile(p.team, p.local, p.path))
        read.push(p.path)
      } else {
        notes.push(`profile 을 읽지 못했어요: ${p.path}`)
      }
    }
    const direct = layerFromFields(fields)
    // 설정 화면이 보낸 기본값 auto가 profile의 명시적인 backend를 지우지 않게 한다.
    if (fields === settings && direct.orchestrator === 'auto') delete direct.orchestrator
    layers.push(direct)
  }
  const v: Layer = Object.assign({}, ...layers)

  let project = v.project ?? ''
  if (project !== '' && !PROJECT_NAME.test(project)) {
    notes.push(`프로젝트 이름 꼴이 아니어서 쓰지 않아요: ${project.slice(0, 64)}`)
    project = ''
  }
  let repo = v.repo ?? ''
  if (repo !== '' && !REPO_NAME.test(repo)) {
    notes.push(`저장소는 owner/name 꼴이어야 해요: ${repo.slice(0, 100)}`)
    repo = ''
  }
  const vars = { project, tool: TOOL, knowledge_dir: '' }
  vars.knowledge_dir = fill(v.knowledgeDir ?? DEFAULT_KNOWLEDGE_DIR, vars, home)
  const stateDir = fill(v.stateDir ?? DEFAULT_STATE_DIR, vars, home).replace(/\/+$/, '')
  const specsDir = fill(v.specsDir ?? DEFAULT_SPECS_DIR, vars, home).replace(/\/+$/, '')
  return {
    project,
    stateDir,
    specsDir,
    repo,
    orchestrator: v.orchestrator ?? 'auto',
    profiles: read,
    notes
  }
}

/** 보드 파일 · 요청에서 받은 대상 키를 검사한다. 문자열이 아니거나 너무 긴 값은 버린다. */
export function parseTargetFields(raw: unknown): TargetFields {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) {
    return {}
  }
  const rec = raw as Record<string, unknown>
  const out: TargetFields = {}
  for (const key of ['profile', 'project', 'stateDir', 'specsDir', 'repo', 'orchestrator'] as const) {
    const v = rec[key]
    if (typeof v === 'string' && v.trim() !== '' && v.length <= 1000 && !/[\0\r\n]/.test(v)) {
      out[key] = v.trim()
    }
  }
  return out
}
