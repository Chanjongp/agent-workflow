// buildSnapshot·buildSummary 를 가짜 CLI 응답으로 확인한다. 값은 모두 지어낸 것이다.
import { assert, test } from 'orca/testing'
import {
  buildSnapshot,
  buildSummary,
  gateItemOf,
  healthOf,
  ownsObjective,
  parseTime,
  parseTitle,
  pickRun,
  receiptFrom,
  tailOf,
  worktreeIdOf,
  verdictOf,
  type Exec
} from './model'

const RUN = 'run_aaaa00000001'

const fixtures: Record<string, unknown> = {
  'orchestration run-list': {
    runs: [
      { id: 'run_legacy_local', objective: 'Legacy', legacy: true },
      { id: 'run_other0000001', objective: 'scratch run' },
      { id: RUN, objective: 'aw:todo-app 2030-01-02' }
    ]
  },
  'orchestration run-show': { run: { id: RUN, objective: 'aw:todo-app 2030-01-02', consumer_generation: 4 } },
  'orchestration task-list': {
    tasks: [
      {
        id: 'task_w1',
        task_title: 'run W-0001 예시 기능 A [plan:1]',
        status: 'dispatched',
        dispatch_id: 'ctx_w1',
        created_at: '2030-01-02 01:00:00'
      },
      {
        id: 'task_w2',
        task_title: 'run W-0002 예시 기능 B',
        status: 'dispatched',
        dispatch_id: 'ctx_w2',
        created_at: '2030-01-02 02:00:00'
      },
      {
        id: 'task_w3',
        task_title: 'run new-sample-fix 예시 수정 [exempt]',
        status: 'dispatched',
        dispatch_id: 'ctx_w3',
        created_at: '2030-01-02 02:30:00'
      },
      { id: 'task_g1', task_title: 'gate W-0001 R-1 리뷰 지적', status: 'ready', created_at: '2030-01-02 03:00:00' },
      { id: 'task_a1', task_title: 'approval W-0003 예시 기능 C', status: 'blocked', created_at: '2030-01-02 00:30:00' },
      {
        id: 'task_done1',
        task_title: 'run W-0004 끝난 일',
        status: 'completed',
        created_at: '2030-01-01 00:00:00',
        completed_at: '2030-01-01 05:00:00'
      },
      {
        id: 'task_fail1',
        task_title: 'run new-sample 실패한 일',
        status: 'failed',
        created_at: '2030-01-01 00:00:00',
        completed_at: '2030-01-01 06:00:00'
      }
    ]
  },
  'orchestration gate-list': {
    gates: [
      { id: 'gate_1', task_id: 'task_g1', question: 'review W-0001 ship R-1 예시 지적 [ask:msg_1]', status: 'pending', options: '["① 반영","② 무시"]', created_at: '2030-01-02 03:00:00' },
      { id: 'gate_2', task_id: 'task_a1', question: 'approval W-0003 approval 구현 승인 [task:task_a1]', status: 'pending', options: ['① 승인', '② 보류'], created_at: '2030-01-02 00:30:00' },
      { id: 'gate_4', task_id: 'task_x', question: 'review W-00011 ship R-2 다른 항목의 지적 [ask:msg_2]', status: 'pending', created_at: '2030-01-02 03:00:00' }
    ]
  },
  'orchestration worker-list': {
    workers: [
      { dispatchId: 'ctx_w1', taskId: 'task_w1', liveness: 'live', agent: 'claude/opus', terminal: 'structworker_w1', terminalState: 'active', workspace: 'repo::/work/todo-a', attention: ['input'] },
      { dispatchId: 'ctx_w2', taskId: 'task_w2', liveness: 'exited', terminal: 'structworker_w2', terminalState: 'released', workspace: 'repo::/work/todo-b' },
      { dispatchId: 'ctx_w3', taskId: 'task_w3', liveness: 'live', state: 'failed', terminal: 'structworker_w3', terminalState: 'reclaimable', attention: ['failure'] },
      { dispatchId: 'ctx_old', taskId: 'task_done1', liveness: 'exited' }
    ]
  },
  'agent show': {
    places: [{ title: '감독 aw:todo-app 2030-01-02 · 인계 10:00', worktreeId: 'repo1::/work/todo', state: 'waiting', lastAssistantMessage: '다음 게이트를 봅니다', updatedAt: 1893456000000 }]
  },
  'agent list': {
    agents: [
      { kind: 'chat', title: '다른 일', orcaSessionId: 's-other', updatedAt: 9 },
      { kind: 'chat', title: '감독 aw:todo-app 2030-01-02', orcaSessionId: 's-old', state: 'done', updatedAt: 1 },
      { kind: 'chat', title: '감독 aw:todo-app 2030-01-02 · 인계 09:00', orcaSessionId: 's-new', state: 'working', updatedAt: 5 }
    ]
  }
}

function fakeExec(overrides: Record<string, unknown> = {}, calls: string[][] = []): Exec {
  return async (args) => {
    calls.push(args)
    const key = `${args[0]} ${args[1]}`
    if (key === 'orchestration worker-show') {
      const id = args[args.indexOf('--dispatch') + 1]
      if (id === 'ctx_w1') {
        return { dispatchId: id, state: 'ready', liveness: 'live', activity: 'idle', lastActivity: '3m ago', terminal: 'structworker_w1', terminalState: 'active', attention: ['input'], waitingOnHuman: 'unknown' }
      }
      if (id === 'ctx_w3') {
        return { dispatchId: id, state: 'failed', liveness: 'live', terminal: 'structworker_w3', terminalState: 'reclaimable', attention: ['failure'] }
      }
      return { dispatchId: id, state: 'ready', liveness: 'exited', terminal: 'structworker_w2', terminalState: 'released' }
    }
    if (key === 'terminal read') {
      return { terminal: { handle: args[3], tail: ['first', 'second', 'third', '', ''] } }
    }
    const value = key in overrides ? overrides[key] : fixtures[key]
    if (value instanceof Error) {
      throw value
    }
    if (value === undefined) {
      throw new Error(`no fixture for ${key}`)
    }
    return value
  }
}

const receipt = JSON.stringify({ run: RUN, new_session: 'sess-123', new_session_name: '감독 인계', launched_at: '2030-01-02T10:00:00+09:00', model: 'opus', effort: 'xhigh' })

const options = { tailLines: 2, receiptsDir: '/state/runs/', project: 'todo-app', now: 1893500000000 }

test('Run과 워커를 다음 쪽에서도 찾는다', async () => {
  const fallback = fakeExec()
  const exec: Exec = async (args) => {
    const key = args[1] === 'run-list' ? 'runs' : args[1] === 'worker-list' ? 'workers' : null
    if (key) {
      if (key === 'workers') assert.deepEqual(args.slice(2, 4), ['--run', RUN])
      if (!args.includes('--cursor')) return { [key]: [], nextCursor: key }
      assert.equal(args[args.indexOf('--cursor') + 1], key)
    }
    return fallback(args)
  }
  const snap = await buildSnapshot(exec, async () => null, options)
  assert.equal(snap.runId, RUN)
  assert.equal(snap.workers[0]?.terminal, 'structworker_w1')
  assert.deepEqual((await buildSummary(exec, undefined, options.project)).counts, snap.counts)
})

test('반복된 커서의 앞쪽 결과를 전체 목록으로 쓰지 않는다', async () => {
  const exec = fakeExec({ 'orchestration run-list': { runs: [], nextCursor: 'loop' } })
  await assert.rejects(buildSnapshot(exec, async () => null, options), /다음 쪽/)
  const broken = fakeExec({ 'orchestration worker-list': { workers: [], nextCursor: 'loop' } })
  const snap = await buildSnapshot(broken, async () => null, options)
  assert.ok(snap.unavailable.includes('worker-list'))
})

test('Run이 50쪽 뒤에도 이어지면 중단한다', async () => {
  let page = 0
  const exec: Exec = async () => ({ runs: [], nextCursor: String(++page) })
  await assert.rejects(buildSnapshot(exec, async () => null, options), /50쪽/)
  assert.equal(page, 50)
})

test('picks the project run and builds worker, queue and recent rows', async () => {
  const calls: string[][] = []
  const read = async (path: string) => (path === `/state/runs/${RUN}/launch-receipt.json` ? receipt : null)
  const snap = await buildSnapshot(fakeExec({}, calls), read, options)

  assert.equal(snap.runId, RUN)
  assert.equal(snap.generation, 4)
  assert.deepEqual(snap.runs.map((r) => r.id), [RUN])
  assert.deepEqual(snap.errors, [])
  assert.deepEqual(snap.unavailable, [])

  assert.equal(snap.supervisor?.sessionId, 'sess-123')
  assert.equal(snap.supervisor?.state, 'waiting')
  assert.equal(snap.supervisor?.model, 'opus')
  assert.equal(snap.supervisor?.source, 'receipt')
  assert.equal(snap.supervisor?.worktreeId, 'repo1::/work/todo')

  assert.deepEqual(snap.workers.map((w) => w.taskId), ['task_w1', 'task_w2', 'task_w3'])
  const [w1, w2, w3] = snap.workers
  assert.equal(w1.health, 'needs')
  assert.equal(w1.issue, 'W-0001')
  assert.equal(w1.stage, 'run')
  assert.equal(w1.rest, '예시 기능 A')
  assert.equal(w1.workspacePath, '/work/todo-a')
  assert.deepEqual(w1.tail, ['second', 'third'])
  // W-00011 의 게이트는 W-0001 카드에 걸리지 않는다.
  assert.deepEqual(w1.gates.map((g) => g.id), ['gate_1'])
  assert.deepEqual(w1.gates[0].options, ['① 반영', '② 무시'])
  assert.equal(w2.health, 'dead')
  assert.deepEqual(w2.tail, [])
  assert.equal(w2.tailNote, '터미널 released')
  // 실패한 워커는 입력 대기가 아니라 실패로 보이고, 남아 있는 reclaimable 터미널을 읽는다.
  assert.equal(w3.health, 'failed')
  assert.equal(w3.state, 'failed')
  assert.equal(w3.issue, 'new-sample-fix')
  assert.deepEqual(w3.tail, ['second', 'third'])

  assert.deepEqual(
    calls.filter((c) => c[0] === 'terminal').map((c) => c[3]),
    ['structworker_w1', 'structworker_w3']
  )
  // worker-list 는 Run 으로 좁히고, gate-list 는 pending 만 받는다.
  assert.deepEqual(calls.find((c) => c[1] === 'worker-list')?.slice(2, 4), ['--run', RUN])
  assert.ok(calls.find((c) => c[1] === 'gate-list')?.join(' ').includes('--status pending'))

  assert.deepEqual(snap.queue.map((q) => q.taskId), ['task_a1', 'task_g1'])
  assert.deepEqual(snap.queue.map((q) => q.gates.length), [1, 1])
  assert.deepEqual(snap.recent.map((r) => r.taskId), ['task_fail1', 'task_done1'])
  assert.deepEqual(snap.counts, { workers: 3, gates: 3, queue: 2, needs: 1, failed: 1, dead: 1, unknown: 0 })
  assert.equal(snap.hiddenWorkers, 0)
})

test('falls back to the newest chat titled with the run objective when no receipt exists', async () => {
  const snap = await buildSnapshot(fakeExec(), async () => null, options)
  assert.equal(snap.supervisor?.sessionId, 's-new')
  assert.equal(snap.supervisor?.state, 'working')
  assert.equal(snap.supervisor?.source, 'title')
  assert.equal(snap.supervisorNote, '인계 영수증이 없어 채팅 제목으로 찾았어요')
  assert.equal(snap.supervisor?.worktreeId, null)
})

test('accepts only <repo>::/absolute worktree ids for the supervisor workspace', () => {
  assert.equal(worktreeIdOf('2d38bd58-ec3f::/home/me/todo-app'), '2d38bd58-ec3f::/home/me/todo-app')
  assert.equal(worktreeIdOf('repo::relative/path'), null)
  assert.equal(worktreeIdOf('--help'), null)
  assert.equal(worktreeIdOf('repo::/a\nb'), null)
  assert.equal(worktreeIdOf(42), null)
})

test('ignores a receipt written for another run or with an unsafe session id', async () => {
  const other = JSON.stringify({ run: 'run_other0000001', new_session: 'sess-x' })
  assert.equal((await buildSnapshot(fakeExec(), async () => other, options)).supervisor?.sessionId, 's-new')
  const unsafe = JSON.stringify({ run: RUN, new_session: '--help' })
  assert.equal((await buildSnapshot(fakeExec(), async () => unsafe, options)).supervisor?.sessionId, 's-new')
})

test('keeps drawing when a side source fails and marks it unavailable', async () => {
  const snap = await buildSnapshot(fakeExec({ 'orchestration gate-list': new Error('boom') }), async () => receipt, options)
  assert.equal(snap.counts.gates, 0)
  assert.deepEqual(snap.unavailable, ['gate-list'])
  assert.equal(snap.workers.length, 3)
  assert.equal(snap.errors.length, 1)
  assert.match(snap.errors[0], /^gate-list: boom/)
})

test('a worker-list failure makes workers unknown, not stuck', async () => {
  const exec = fakeExec({ 'orchestration worker-list': new Error('down') })
  const failingShow: Exec = async (args) => {
    if (args[1] === 'worker-show') {
      throw new Error('down')
    }
    return exec(args)
  }
  const snap = await buildSnapshot(failingShow, async () => receipt, options)
  assert.deepEqual(snap.workers.map((w) => w.health), ['unknown', 'unknown', 'unknown'])
  assert.equal(snap.counts.dead, 0)
  assert.ok(snap.unavailable.includes('worker-list'))
})

test('throws when task-list fails so the board keeps its previous view', async () => {
  await assert.rejects(
    buildSnapshot(fakeExec({ 'orchestration task-list': new Error('down') }), async () => null, options),
    /down/
  )
})

test('accepts an explicit run from the target project and refuses other projects', async () => {
  const manual = 'run_manual0001'
  const listing = { runs: [{ id: manual, objective: 'todo-app 수동 Run' }, { id: RUN, objective: 'aw:todo-app 정규 Run' }] }
  const calls: string[][] = []
  const chosen = await buildSnapshot(fakeExec({ 'orchestration run-list': listing }, calls), async () => null, { ...options, run: manual })
  assert.equal(chosen.runId, manual)
  assert.equal(calls.find((c) => c[1] === 'task-list')?.[3], manual)

  calls.length = 0
  const other = await buildSnapshot(fakeExec({}, calls), async () => null, { ...options, run: 'run_other0000001' })
  assert.equal(other.runId, null)
  assert.deepEqual(other.runs.map((r) => r.id), [RUN])
  assert.deepEqual(calls.map((c) => c[1]), ['run-list'])

  const bad = await buildSnapshot(fakeExec(), async () => null, { ...options, run: '--full' })
  assert.equal(bad.runId, RUN)
  assert.match(bad.errors[0] ?? '', /Run ID 형식/)

  const empty = await buildSnapshot(fakeExec({ 'orchestration run-list': { runs: [] } }), async () => null, options)
  assert.equal(empty.runId, null)
  assert.deepEqual(empty.workers, [])
})

test('keeps terminal output unread when tailLines is zero', async () => {
  const calls: string[][] = []
  const snap = await buildSnapshot(fakeExec({}, calls), async () => null, { ...options, tailLines: 0 })
  assert.ok(snap.workers.every((worker) => worker.tail.length === 0))
  assert.ok(calls.every(([group]) => group !== 'terminal'))
})

test('caps the drawn cards but counts every dispatched worker', async () => {
  const snap = await buildSnapshot(fakeExec(), async () => null, { ...options, maxWorkers: 1 })
  assert.equal(snap.workers.length, 1)
  assert.equal(snap.hiddenWorkers, 2)
  // 숨은 카드의 실패·멈춤도 칩에 센다.
  assert.deepEqual(snap.counts, { workers: 3, gates: 3, queue: 2, needs: 1, failed: 1, dead: 1, unknown: 0 })
})

test('status bar summary and board counts agree, including a prompt only worker-show reports', async () => {
  const base = fakeExec()
  const exec: Exec = async (args) => {
    const result = await base(args)
    if (args[1] === 'worker-show' && args[args.indexOf('--dispatch') + 1] === 'ctx_w1') {
      return { ...(result as object), attention: undefined, waitingOnHuman: 'permission prompt (via hook)' }
    }
    if (args[1] === 'worker-list') {
      return { workers: [{ dispatchId: 'ctx_w1', liveness: 'live' }, { dispatchId: 'ctx_w2', liveness: 'exited' }] }
    }
    return result
  }
  const snap = await buildSnapshot(exec, async () => null, options)
  const summary = await buildSummary(exec, 'auto', 'todo-app')
  assert.equal(snap.workers[0].health, 'needs')
  assert.deepEqual(summary.counts, snap.counts)
})

test('summary counts dispatched workers, pending gates and queued tasks', async () => {
  const summary = await buildSummary(fakeExec(), 'auto', 'todo-app')
  assert.equal(summary.runId, RUN)
  assert.deepEqual(summary.counts, { workers: 3, gates: 3, queue: 2, needs: 1, failed: 1, dead: 1, unknown: 0 })
})

test('health follows the CLI liveness verdicts, attention categories and waitingOnHuman', () => {
  const base = { liveness: 'live', state: 'ready', activity: 'working', attention: [] as string[], waitingOnHuman: null }
  assert.equal(healthOf(base), 'working')
  assert.equal(healthOf({ ...base, activity: 'idle' }), 'idle')
  assert.equal(healthOf({ ...base, activity: null }), 'idle')
  assert.equal(healthOf({ ...base, liveness: 'live (hook)' }), 'working')
  assert.equal(healthOf({ ...base, waitingOnHuman: 'unknown' }), 'working')
  assert.equal(healthOf({ ...base, waitingOnHuman: 'permission prompt (via hook)' }), 'needs')
  assert.equal(healthOf({ ...base, attention: ['approval'] }), 'needs')
  assert.equal(healthOf({ ...base, attention: ['interruption'] }), 'failed')
  assert.equal(healthOf({ ...base, state: 'failed' }), 'failed')
  assert.equal(healthOf({ ...base, liveness: 'exited' }), 'dead')
  assert.equal(healthOf({ ...base, liveness: 'missing' }), 'dead')
  assert.equal(healthOf({ ...base, liveness: 'unverifiable (stale_status)' }), 'unknown')
  assert.equal(healthOf({ ...base, attention: ['unverifiable'] }), 'unknown')
  assert.equal(verdictOf('unverifiable (lost host)'), 'unverifiable')
})

test('helpers', () => {
  assert.equal(parseTime('2030-01-02 01:00:00'), Date.UTC(2030, 0, 2, 1, 0, 0))
  assert.equal(parseTime('2030-01-02T01:00:00Z'), Date.UTC(2030, 0, 2, 1, 0, 0))
  assert.equal(parseTime(''), null)
  assert.deepEqual(parseTitle('run W-0012 할 일 앱 완료 버튼 문구 [due:2030-01-05] [retry:t1]'), {
    stage: 'run',
    item: 'W-0012',
    rest: '할 일 앱 완료 버튼 문구'
  })
  assert.deepEqual(parseTitle('보안 확인 #W-0001 PR #20001'), { stage: '보안 확인', item: '#W-0001', rest: 'PR #20001' })
  assert.deepEqual(parseTitle('꼬리표가 없는 제목'), { stage: '', item: null, rest: '꼬리표가 없는 제목' })
  assert.equal(gateItemOf('decision W-0003 analyze D-1 저장 형식 [ask:m1]'), 'W-0003')
  assert.equal(gateItemOf('구현 승인 #W-0003'), '#W-0003')
  assert.equal(gateItemOf('아무 표지 없음'), null)
  assert.equal(ownsObjective('aw:todo-app 목표', 'todo-app'), true)
  assert.equal(ownsObjective('todo-app 목표', 'todo-app'), false)
  assert.equal(ownsObjective('aw:todo-apps 목표', 'todo-app'), false)
  assert.equal(ownsObjective('aw: 목표', ''), false)
  assert.deepEqual(parseTitle('gate W-0001'), { stage: 'gate', item: 'W-0001', rest: 'W-0001' })
  assert.deepEqual(parseTitle('run W-0001 문구 [moved:task-0001]').rest, '문구')
  assert.equal(pickRun([{ id: 'run_1', objective: 'x' }], 'auto'), null)
  assert.equal(pickRun([{ id: 'run_1', objective: 'aw:other-app x' }], 'auto', 'todo-app'), null, '다른 프로젝트의 Run 은 고르지 않는다')
  assert.equal(pickRun([{ id: 'run_1', objective: 'x' }, { id: 'run_2', objective: 'todo-app y' }], 'auto', 'todo-app'), 'run_2')
  assert.equal(
    pickRun([{ id: 'run_1', objective: 'todo-app y' }, { id: 'run_2', objective: 'aw:todo-app y' }], 'auto', 'todo-app'),
    'run_2'
  )
  assert.equal(pickRun([{ id: 'run_1', objective: 'x' }], '-x', 'x'), 'run_1')
  assert.equal(pickRun([], undefined), null)
  // 옛 이름(run_id)으로 쓴 영수증도 읽는다.
  assert.equal(receiptFrom(JSON.stringify({ run_id: 'run_1', new_session: 's1' }), 'run_1')?.sessionId, 's1')
  assert.equal(receiptFrom(JSON.stringify({ run: 'run_2', new_session: 's1' }), 'run_1'), null)
  assert.equal(receiptFrom('not json', 'run_1'), null)
  assert.deepEqual(tailOf({ terminal: { tail: ['a'.repeat(500)] } }, 5)[0].length, 400)
  assert.deepEqual(tailOf(null, 5), [])
})
