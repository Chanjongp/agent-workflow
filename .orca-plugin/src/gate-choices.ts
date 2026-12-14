/** 보드에서 YES, NO 를 뜻하는 gate/v1 선택지. */
const CHOICES: Record<string, { yes: string; no: string; yesLabel: string; noLabel: string }> = {
  continuation: { yes: 'proceed', no: 'defer', yesLabel: '다음 작업 진행', noLabel: '보류' },
  approval: { yes: 'approve', no: 'revise-plan', yesLabel: '구현 착수 승인', noLabel: '계획 수정' },
  security: { yes: 'ok', no: 'needs-fix', yesLabel: '보안 확인', noLabel: '보안 수정' },
  merge: { yes: 'merged', no: 'hold', yesLabel: '이미 머지됨을 확인', noLabel: '머지 보류' }
}

const WORKER_KINDS = new Set([
  'decision', 'input', 'review', 'design', 'verify-skip', 'rollback-limit', 'align-conflict', 'handoff-limit'
])

export const BOARD_DECISION_SUBJECT = 'aw:board-gate-decision'
export const BOARD_DECISION_NOTICE = 'Orca 보드에서 판정 요청을 저장했습니다. aw gates requests로 확인하고 해당 판정 절차를 이으세요.'
export const BOARD_DECISION_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/
export const BOARD_REASON_MAX = 500

export function gateChoices(kind: string, options: readonly string[]) {
  if (options.length < 2 || options.length > 4 || options.some((s) => !s.trim())) return null
  const binary = Object.hasOwn(CHOICES, kind) ? CHOICES[kind] : null
  if (binary && options.includes(binary.yes) && options.includes(binary.no)) return { binary, worker: false }
  const worker = WORKER_KINDS.has(kind)
  return worker || kind === 'environment' || kind === 'stall' ? { binary: null, worker } : null
}

export function gateOptions(value: unknown): string[] {
  if (typeof value === 'string') {
    try {
      value = JSON.parse(value)
    } catch {
      return []
    }
  }
  return Array.isArray(value) && value.every((v) => typeof v === 'string') ? value : []
}
