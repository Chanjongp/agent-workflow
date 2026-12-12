// 화면과 워커가 공유하는 계층 목록. 각 행의 현재 위치와 참고 자료를 구분한다.
export const LAYER_INFO = [
  { k: 'L1', name: '설계', skill: 'design-intake' },
  { k: 'L2', name: '계획', skill: 'plan-decompose' },
  { k: 'L3', name: '실행 러너', skill: 'run-item' },
  { k: 'L3a', name: '단계 역할', skill: 'stage-*' },
  { k: 'L4', name: '감독', skill: 'supervise' },
  { k: 'L5', name: '기록', skill: 'record-*' }
] as const

export type Layer = typeof LAYER_INFO[number]['k']
export const LAYERS = LAYER_INFO.map((l) => l.k)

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
  specs: SpecSummary[]
  pending: AwGate[]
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
  step?: string
  review_round?: number
  verify_run?: number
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
  run?: string
  options?: string[]
  decisionPending?: boolean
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
  records?: string[]
  unreadable?: boolean
  codeSync: string
  /**
   * 분해 중 표지. 잠금 파일(`locks/decompose-<id>.lock`)은 분해가 끝나도 지우지 않으므로(fsutil.file_lock),
   * 잠금 파일이 있고 명세 `items` 가 아직 비어 있을 때만 값을 둔다. 값은 잠금 파일의 수정 시각(ms)이다.
   */
  lockSince: number | null
}

/** 계층 상세에 필요한 명세 정보. 원문과 원본 경로는 넘기지 않는다. */
export interface SpecSummary {
  id: string
  title: string
  status: string
  items: string[]
  finished: number
  unreadable: boolean
  codeSync: string
  records: string[]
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

export function emptyCells(): Record<Layer, LayerCell> {
  return { L1: { s: 'none' }, L2: { s: 'none' }, L3: { s: 'none' }, L3a: { s: 'none' }, L4: { s: 'none' }, L5: { s: 'none' } }
}

export function short(text: string, max: number): string {
  const one = text.replace(/\s+/g, ' ').trim()
  return one.length > max ? `${one.slice(0, max - 1)}…` : one
}
