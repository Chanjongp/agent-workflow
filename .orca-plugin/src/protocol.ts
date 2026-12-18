// 보드(커스텀 에디터) <-> 워커 계약. src/worker.ts 와 editor/board.ts 가 함께 읽는다.
import type { LayersSnapshot } from './layers'
import type { BoardSnapshot } from './model'
import type { GateDecisionInput, GateDecisionResult } from './gate-decisions'
import type { ModelChange, ModelSettings } from './model-settings'
import type { SupervisionSnapshot } from './supervision'
import type { TargetFields } from './target'

export interface FocusResult {
  ok: boolean
  message?: string
}

declare module 'orca' {
  interface PluginRequests {
    /** 고른 Run(없으면 대상 프로젝트의 첫 Run)의 감독 · 워커 · 대기 Task 스냅샷. target 은 보드 파일의 대상 키다. */
    'board.snapshot': { input: { run?: string; target?: TargetFields }; output: BoardSnapshot }
    /** 감독 현황: 감독 세션과 러너별 단계 · ledger · 메시지 · 게이트. 읽기만 한다. */
    'board.supervision': { input: { run?: string; target?: TargetFields }; output: SupervisionSnapshot }
    /** 워커 터미널 탭을 Orca 화면에 띄운다. */
    'board.focus': { input: { terminal: string }; output: FocusResult }
    /** 감독 채팅이 열린 워크스페이스를 Orca 화면에 띄운다. 채팅 탭 자체를 고르는 API 는 없다. */
    'board.openSupervisor': { input: { worktree: string }; output: FocusResult }
    /** 층 보기: 작업 항목마다 agent-workflow 의 어느 층에 있는지. manual 은 보드 파일의 손으로 적은 항목이다. */
    'board.layers': { input: { manual?: unknown; target?: TargetFields }; output: LayersSnapshot }
    /** 현재 Run의 판정 대기 게이트에서 사용자가 고른 응답을 저장한다. */
    'board.gateDecision': { input: GateDecisionInput & { target?: TargetFields }; output: GateDecisionResult }
    /** 대상 profile 의 계층별 런타임 · 모델 · effort 와 고를 수 있는 값. */
    'board.models': { input: { target?: TargetFields }; output: ModelSettings }
    /** 개인 파일(profile.local.toml)의 런타임 · 모델 · effort 한 칸을 바꾸고 새 값을 돌려준다. */
    'board.setModel': { input: ModelChange & { target?: TargetFields }; output: ModelSettings }
  }
}
