// 보드 파일은 처음 열 보기만 정한다. 화면에서 바꾼 보기는 파일에 쓰지 않는다.
import { LAYERS, type Layer } from '../src/layers/schema'
import { parseTargetFields, type TargetFields } from '../src/target'

export type View = 'layers' | 'run' | 'supervision'
/** 감독 현황의 배치. sections = 한 페이지에 모든 러너, tabs = 러너마다 탭 하나. */
export type SupervisionLayout = 'sections' | 'tabs'

export interface BoardConfig {
  /** run = Run 하나의 감독 · 워커 보드, layers = 작업 항목별 agent-workflow 층 보기, supervision = 감독 세션과 러너별 현황. */
  view: View
  /** 감독 현황을 처음 열 때의 배치. 화면에서 바꿔도 파일은 그대로다. */
  supervisionLayout: SupervisionLayout
  layer: Layer | null
  run: string
  refreshSeconds: number | null
  /** 층 보기에서 손으로 적은 항목. 워커가 검사한다. */
  manual: unknown
  /** 이 보드가 볼 프로젝트(profile · project · stateDir · specsDir · repo · orchestrator). 플러그인 설정 위에 겹친다. */
  target: TargetFields
}

export const DEFAULT_CONFIG: BoardConfig = { view: 'run', supervisionLayout: 'sections', layer: null, run: 'auto', refreshSeconds: null, manual: [], target: {} }
export function parseConfig(text: string): { config: BoardConfig; note: string | null } {
  if (text.trim() === '') {
    return { config: DEFAULT_CONFIG, note: null }
  }
  try {
    const raw: unknown = JSON.parse(text)
    const rec = typeof raw === 'object' && raw !== null ? (raw as Record<string, unknown>) : {}
    const run = typeof rec.run === 'string' && rec.run.trim() !== '' ? rec.run.trim() : DEFAULT_CONFIG.run
    const layer = LAYERS.find((key) => key === rec.layer) ?? null
    const view: View = rec.view === 'supervision' ? 'supervision' : rec.view === 'layers' || (layer && rec.view === undefined) ? 'layers' : 'run'
    const supervisionLayout: SupervisionLayout = rec.supervisionLayout === 'tabs' ? 'tabs' : 'sections'
    const sec = typeof rec.refreshSeconds === 'number' ? Math.min(600, Math.max(5, Math.trunc(rec.refreshSeconds))) : null
    return { config: { view, supervisionLayout, layer, run, refreshSeconds: sec, manual: rec.manual ?? [], target: parseTargetFields(rec) }, note: null }
  } catch {
    return { config: DEFAULT_CONFIG, note: '보드 파일이 JSON 이 아니라 기본 설정으로 보여요' }
  }
}

export function refreshSeconds(config: BoardConfig, view: View): number {
  return config.refreshSeconds ?? (view === 'layers' ? 30 : view === 'supervision' ? 15 : 10)
}
