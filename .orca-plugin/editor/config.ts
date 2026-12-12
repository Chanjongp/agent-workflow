// 보드 파일은 처음 열 보기만 정한다. 화면에서 바꾼 보기는 파일에 쓰지 않는다.
import { LAYERS, type Layer } from '../src/layers/schema'
import { parseTargetFields, type TargetFields } from '../src/target'

export type View = 'layers' | 'run'

export interface BoardConfig {
  /** run = Run 하나의 감독 · 워커 보드, layers = 작업 항목별 agent-workflow 층 보기. */
  view: View
  layer: Layer | null
  run: string
  refreshSeconds: number | null
  /** 층 보기에서 손으로 적은 항목. 워커가 검사한다. */
  manual: unknown
  /** 이 보드가 볼 프로젝트(profile · project · stateDir · specsDir · repo · orchestrator). 플러그인 설정 위에 겹친다. */
  target: TargetFields
}

export const DEFAULT_CONFIG: BoardConfig = { view: 'run', layer: null, run: 'auto', refreshSeconds: null, manual: [], target: {} }
export function parseConfig(text: string): { config: BoardConfig; note: string | null } {
  if (text.trim() === '') {
    return { config: DEFAULT_CONFIG, note: null }
  }
  try {
    const raw: unknown = JSON.parse(text)
    const rec = typeof raw === 'object' && raw !== null ? (raw as Record<string, unknown>) : {}
    const run = typeof rec.run === 'string' && rec.run.trim() !== '' ? rec.run.trim() : DEFAULT_CONFIG.run
    const layer = LAYERS.find((key) => key === rec.layer) ?? null
    const view = rec.view === 'layers' || (layer && rec.view === undefined) ? 'layers' : 'run'
    const sec = typeof rec.refreshSeconds === 'number' ? Math.min(600, Math.max(5, Math.trunc(rec.refreshSeconds))) : null
    return { config: { view, layer, run, refreshSeconds: sec, manual: rec.manual ?? [], target: parseTargetFields(rec) }, note: null }
  } catch {
    return { config: DEFAULT_CONFIG, note: '보드 파일이 JSON 이 아니라 기본 설정으로 보여요' }
  }
}

export function refreshSeconds(config: BoardConfig, view: View): number {
  return config.refreshSeconds ?? (view === 'layers' ? 30 : 10)
}
