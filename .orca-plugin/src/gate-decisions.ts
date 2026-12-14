import { link, mkdir, unlink, writeFile } from 'node:fs/promises'
import { isAbsolute, join } from 'node:path'
import { BOARD_DECISION_ID, BOARD_DECISION_NOTICE, BOARD_DECISION_SUBJECT, BOARD_REASON_MAX, gateChoices, gateOptions } from './gate-choices'
import type { Exec } from './model'
import type { Target } from './target'

export interface GateDecisionInput {
  run: string
  gate: string
  answer: 'yes' | 'no' | 'others'
  reason?: string
  options?: string[]
}

export interface GateDecisionResult {
  status: 'queued' | 'notified' | 'already-queued'
}

function record(v: unknown): Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v) ? v as Record<string, unknown> : {}
}

export async function submitGateDecision(exec: Exec, target: Target, input: GateDecisionInput): Promise<GateDecisionResult> {
  const { run, gate, answer } = record(input)
  const reason = typeof input?.reason === 'string' ? input.reason.trim() : ''
  if (!target.project || target.orchestrator === 'inline' || !isAbsolute(target.stateDir)) {
    throw new Error('Orca 프로젝트와 실행 상태 폴더를 확인하세요.')
  }
  if (typeof run !== 'string' || !BOARD_DECISION_ID.test(run) ||
      typeof gate !== 'string' || !BOARD_DECISION_ID.test(gate) ||
      (answer !== 'yes' && answer !== 'no' && answer !== 'others')) {
    throw new Error('판정 요청의 Run, 게이트 또는 선택을 읽을 수 없어요.')
  }
  if (answer === 'no' && !reason) throw new Error('NO를 선택한 사유를 적어 주세요.')
  if (answer === 'others' && !reason) throw new Error('답변을 적어 주세요.')
  if (reason.length > BOARD_REASON_MAX || /\0/.test(reason)) throw new Error('사유나 답변을 500자 이내로 적어 주세요.')

  const localJson = ['--environment', 'local', '--json']
  const shown = record(await exec(['orchestration', 'run-show', '--id', run, '--full', ...localJson]))
  const source = record(shown.run)
  if (source.id !== run || source.legacy === true ||
      typeof source.objective !== 'string' || source.objective.trim().split(/\s+/, 1)[0] !== `aw:${target.project}`) {
    throw new Error('현재 보드 프로젝트의 Run에서만 판정할 수 있어요.')
  }
  const found = record(await exec(['orchestration', 'gate-list', '--run', run, '--status', 'pending', '--full', ...localJson]))
  const live = (Array.isArray(found.gates) ? found.gates : []).map(record).find((g) => g.id === gate && g.run_id === run && g.status === 'pending')
  if (!live) throw new Error('이미 처리됐거나 이동한 게이트예요. 보드를 새로고침하세요.')
  const kind = typeof live.question === 'string' ? live.question.trim().split(/\s+/, 1)[0] : ''
  const options = gateOptions(live.options)
  const choices = gateChoices(kind, options)
  const choice = answer === 'others' ? 'others' : choices?.binary?.[answer]
  if (!choices || !choice) throw new Error('이 게이트의 선택지는 감독의 gates에서 고르세요.')
  if (input.options && JSON.stringify(input.options) !== JSON.stringify(options)) {
    throw new Error('게이트 선택지가 바뀌었어요. 보드를 새로고침하세요.')
  }

  const directory = join(target.stateDir, 'board-decisions', run)
  await mkdir(directory, { recursive: true, mode: 0o700 })
  const id = crypto.randomUUID()
  const temporary = join(directory, `.${id}.tmp`)
  const destination = join(directory, `${gate}.json`)
  const receipt = { version: 1, id, project: target.project, run, gate, kind, choice, reason,
    ...(choice === 'others' ? { options } : {}), created_at: new Date().toISOString() }
  await writeFile(temporary, JSON.stringify(receipt) + '\n', { encoding: 'utf8', flag: 'wx', mode: 0o600 })
  try {
    // 같은 행을 두 탭에서 눌러도 먼저 완성한 요청 하나를 보존한다.
    await link(temporary, destination)
  } catch (error) {
    if (record(error).code === 'EEXIST') return { status: 'already-queued' }
    throw error
  } finally {
    await unlink(temporary)
  }

  try {
    await exec(['orchestration', 'send', '--to', `run:${run}`, '--type', 'handoff',
      '--subject', BOARD_DECISION_SUBJECT, '--body', BOARD_DECISION_NOTICE, ...localJson])
    return { status: 'notified' }
  } catch {
    // 감독을 바로 깨우지 못해도 다음 gates 호출에서 같은 요청을 읽는다.
    return { status: 'queued' }
  }
}
