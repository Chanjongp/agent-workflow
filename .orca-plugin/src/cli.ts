// 워커가 orca CLI 를 부르는 유일한 통로. 보드의 읽기, 화면 이동, 판정 알림을 허용한다.
import { execFile } from 'node:child_process'
import { BOARD_DECISION_ID, BOARD_DECISION_NOTICE, BOARD_DECISION_SUBJECT } from './gate-choices'
import type { Exec } from './model'

/** 허용하는 `orca <group> <command>` 쌍. 상태를 바꾸는 오케스트레이션 명령은 없다. */
const ALLOWED: readonly (readonly [string, string])[] = [
  ['orchestration', 'run-list'],
  ['orchestration', 'run-show'],
  ['orchestration', 'task-list'],
  ['orchestration', 'gate-list'],
  ['orchestration', 'worker-list'],
  ['orchestration', 'worker-show'],
  // 감독 현황의 메시지. inbox 는 메일을 처리됨으로 바꾸지 않는다(소비형 읽기는 check 다).
  ['orchestration', 'inbox'],
  ['terminal', 'read'],
  ['terminal', 'switch'],
  ['agent', 'show'],
  ['agent', 'list'],
  ['worktree', 'activate'],
  ['plugin', 'list'],
  ['plugin', 'open']
]

/** CLI 프로세스 하나가 Electron(약 75MB)이라, 동시에 띄우는 수를 제한한다. 보드·상태 표시줄이 함께 쓴다. */
export const MAX_CONCURRENT = 4

export function isAllowed(args: readonly string[]): boolean {
  if (args[0] === 'orchestration' && args[1] === 'send') {
    return args.length === 13 && args[2] === '--to' &&
      args[3].startsWith('run:') && BOARD_DECISION_ID.test(args[3].slice(4)) &&
      args[4] === '--type' && args[5] === 'handoff' &&
      args[6] === '--subject' && args[7] === BOARD_DECISION_SUBJECT &&
      args[8] === '--body' && args[9] === BOARD_DECISION_NOTICE &&
      args[10] === '--environment' && args[11] === 'local' && args[12] === '--json'
  }
  return (
    ALLOWED.some(([group, command]) => args[0] === group && args[1] === command) &&
    args.every((arg) => typeof arg === 'string' && !/[\r\n\0]/.test(arg))
  )
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

/** 폴더 설치와 Git 설치의 publisher 가 다르므로 Orca 가 등록한 식별자를 쓴다. */
export function boardPluginKey(result: unknown): string {
  const plugins = isRecord(result) && Array.isArray(result.plugins) ? result.plugins : []
  const keys = plugins.filter(isRecord).flatMap(({ pluginKey, status }) =>
    typeof pluginKey === 'string' && /^[a-z0-9_-]+\.agent-workflow-board$/.test(pluginKey) &&
      (status === 'running' || status === 'idle') ? [pluginKey] : []
  )
  if (keys.length === 0) {
    throw new Error('Orca 설정의 Plugins 에서 Agent Workflow Board 를 활성화하세요')
  }
  if (keys.length > 1) {
    throw new Error('활성화된 Agent Workflow Board 가 여러 개 있어요. Orca 설정에서 하나만 활성화하세요')
  }
  return keys[0]
}

let running = 0
const waiting: (() => void)[] = []

async function acquire(signal?: AbortSignal): Promise<void> {
  if (running < MAX_CONCURRENT) {
    running += 1
    return
  }
  await new Promise<void>((resolve, reject) => {
    const grant = () => {
      signal?.removeEventListener('abort', onAbort)
      running += 1
      resolve()
    }
    const onAbort = () => {
      const i = waiting.indexOf(grant)
      if (i >= 0) {
        waiting.splice(i, 1)
      }
      reject(new Error('cancelled'))
    }
    waiting.push(grant)
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

function release(): void {
  running -= 1
  waiting.shift()?.()
}

/** 지금 실행 중인 CLI 수와 기다리는 수. 테스트에서 쓴다. */
export function cliLoad(): { running: number; waiting: number } {
  return { running, waiting: waiting.length }
}

export interface ExecOptions {
  timeoutMs?: number
  /** abort 되면 기다리는 호출을 버리고 실행 중인 CLI 를 끝낸다. 워커는 워커가 멈출 때 abort 되는 signal 을 넘긴다. */
  signal?: AbortSignal
}

/** `orca … --json` 을 실행하고 `{ ok: true, result }` 의 result 를 돌려준다. */
export function makeExec(orcaPath: string, options: ExecOptions = {}): Exec {
  const { timeoutMs = 20_000, signal } = options
  return async (args) => {
    const label = `orca ${args.slice(0, 2).join(' ')}`
    if (!isAllowed(args)) {
      throw new Error(`${label}: 허용하지 않은 명령`)
    }
    if (signal?.aborted) {
      throw new Error(`${label}: cancelled`)
    }
    await acquire(signal)
    try {
      return await new Promise<unknown>((resolve, reject) => {
        const env = { ...process.env, PATH: `${process.env.PATH ?? ''}:/usr/bin:/bin:/usr/sbin:/sbin` }
        execFile(
          orcaPath,
          [...args],
          { timeout: timeoutMs, maxBuffer: 64 * 1024 * 1024, env, signal },
          (error, stdout, stderr) => {
            let data: unknown
            try {
              data = JSON.parse(String(stdout))
            } catch {
              const reason = String(stderr || '') || error?.message || String(stdout)
              reject(new Error(`${label}: ${reason.trim().slice(0, 300)}`))
              return
            }
            if (isRecord(data) && data.ok === true) {
              resolve(data.result)
              return
            }
            const detail = isRecord(data) ? JSON.stringify(data.error ?? data) : String(data)
            reject(new Error(`${label}: ${detail.slice(0, 300)}`))
          }
        )
      })
    } finally {
      release()
    }
  }
}

/** gh 는 `pr view <번호> --json …` 읽기만 허용한다. 층 보기가 작업 항목 전달물(PR)의 상태를 읽는 데 쓴다. */
export function isGhAllowed(args: readonly string[]): boolean {
  return (
    args[0] === 'pr' &&
    args[1] === 'view' &&
    /^\d{1,9}$/.test(args[2] ?? '') &&
    args.includes('--json') &&
    args.every((arg) => typeof arg === 'string' && !/[\r\n\0]/.test(arg))
  )
}

/** `gh … --json` 을 실행하고 JSON 을 그대로 돌려준다. orca CLI 와 같은 동시 실행 제한을 쓴다. */
export function makeGhExec(ghPath: string, options: ExecOptions = {}): Exec {
  const { timeoutMs = 30_000, signal } = options
  return async (args) => {
    const label = `gh ${args.slice(0, 3).join(' ')}`
    if (!isGhAllowed(args)) {
      throw new Error(`${label}: 허용하지 않은 명령`)
    }
    if (signal?.aborted) {
      throw new Error(`${label}: cancelled`)
    }
    await acquire(signal)
    try {
      return await new Promise<unknown>((resolve, reject) => {
        const env = { ...process.env, PATH: `${process.env.PATH ?? ''}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin` }
        execFile(ghPath, [...args], { timeout: timeoutMs, maxBuffer: 16 * 1024 * 1024, env, signal }, (error, stdout, stderr) => {
          if (error) {
            reject(new Error(`${label}: ${(String(stderr || '') || error.message).trim().slice(0, 300)}`))
            return
          }
          try {
            resolve(JSON.parse(String(stdout)))
          } catch {
            reject(new Error(`${label}: JSON 이 아닌 출력`))
          }
        })
      })
    } finally {
      release()
    }
  }
}
