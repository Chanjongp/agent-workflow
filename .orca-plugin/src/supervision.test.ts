// 감독 현황 스냅샷을 가짜 CLI 응답과 가짜 파일로 확인한다. 값은 모두 지어낸 것이다(가상의 할 일 앱).
import { assert, test } from 'orca/testing'
import { isAllowed } from './cli'
import type { Exec } from './model'
import {
  assignMail,
  buildSupervision,
  inlineMail,
  mailSenders,
  recordedCoordinator,
  ledgerPathOf,
  orcaMail,
  parseLedger,
  type SupervisionIo
} from './supervision'

const RUN = 'run_aaaa00000001'
const NOW = Date.parse('2030-01-02T07:00:00Z')

const LEDGER = `# ledger — W-0001 완료 버튼 문구

- item: W-0001

| time | stage | status | summary | writes | next |
| --- | --- | --- | --- | --- | --- |
| 2030-01-02 10:00 | analyze | done | 문구 후보 \\| 2개 정리 | W-0001 · body · local:items/W-0001.md | approval 게이트 |
| 2030-01-02 11:00 | workspace | done | 작업 공간 준비 | - | implement |
| 2030-01-02 11:30 | implement | start | 버튼 문구 상수 바꾸기 | - | checks |
`

function files(map: Record<string, string>): Pick<SupervisionIo, 'readText' | 'listDir'> {
  return {
    readText: async (path) => map[path] ?? null,
    listDir: async (dir) => {
      const prefix = `${dir.replace(/\/+$/, '')}/`
      const names = new Set(Object.keys(map).filter((p) => p.startsWith(prefix)).map((p) => p.slice(prefix.length).split('/')[0]))
      return names.size > 0 ? [...names] : null
    }
  }
}

const orcaFixtures: Record<string, unknown> = {
  'orchestration run-list': { runs: [{ id: RUN, objective: 'aw:todo-app 2030-01-02' }, { id: 'run_other0000001', objective: 'scratch' }] },
  'orchestration run-show': { run: { id: RUN, objective: 'aw:todo-app 2030-01-02', consumer_generation: 2 } },
  'orchestration task-list': {
    tasks: [
      { id: 'task_w1', task_title: 'run W-0001 완료 버튼 문구', status: 'dispatched', dispatch_id: 'ctx_w1', created_at: '2030-01-02 01:00:00' },
      { id: 'task_w2', task_title: 'direct new-empty-hint 빈 목록 안내', status: 'dispatched', dispatch_id: 'ctx_w2', created_at: '2030-01-02 02:00:00' },
      { id: 'task_a0', task_title: 'analyze W-0001 완료 버튼 문구', status: 'completed', dispatch_id: 'ctx_a0', created_at: '2030-01-01 23:00:00' },
      { id: 'task_old', task_title: 'run W-0009 끝난 일', status: 'completed', dispatch_id: 'ctx_old', created_at: '2030-01-01 00:00:00' },
      { id: 'task_g1', task_title: 'gate W-0001 D-1 문구 선택', status: 'ready', created_at: '2030-01-02 03:00:00' }
    ]
  },
  'orchestration gate-list': {
    gates: [
      { id: 'gate_1', task_id: 'task_g1', question: 'decision W-0001 implement D-1 완료 문구를 고를까 [ask:msg_q2]', status: 'pending', options: '["끝내기","완료"]', created_at: '2030-01-02 03:00:00' }
    ]
  },
  'orchestration worker-list': {
    workers: [
      { dispatchId: 'ctx_w1', taskId: 'task_w1', liveness: 'live', agent: 'claude/opus', terminal: 'structworker_w1', terminalState: 'active' },
      { dispatchId: 'ctx_w2', taskId: 'task_w2', liveness: 'live', agent: 'claude/opus', terminalState: 'released' }
    ]
  },
  'orchestration worker-show': { state: 'ready', liveness: 'live', activity: 'working' },
  'agent show': { places: [{ title: '감독 aw:todo-app', worktreeId: 'repo1::/work/todo', state: 'waiting', updatedAt: NOW - 60_000 }] },
  'orchestration inbox': {
    count: 8,
    messages: [
      { id: 'msg_s1', type: 'status', from_handle: 'structworker_w1', to_handle: `run:${RUN}`, body: '진행 중', payload: '{"lastSeen":"1m"}', created_at: '2030-01-02T03:30:00Z' },
      { id: 'msg_f1', type: 'status', from_handle: 'orca_session_id:sess-chat-9', to_handle: 'dispatch:ctx_w1', subject: 'comments', body: 'COMMENTS 리뷰 코멘트 2건', payload: null, thread_id: null, created_at: '2030-01-02T03:20:00Z' },
      { id: 'msg_r2', type: 'status', from_handle: `run:${RUN}`, to_handle: 'dispatch:ctx_w1', body: 'D-1 = 2', thread_id: 'msg_q2x', created_at: '2030-01-02T03:10:00Z' },
      { id: 'msg_q2', type: 'question', from_handle: 'dispatch:ctx_w1', to_handle: `run:${RUN}`, body: 'D-1 완료 문구를 고를까', thread_id: 'msg_q2', payload: '{"taskId":"task_w1","dispatchId":"ctx_w1"}', created_at: '2030-01-02T03:00:00Z' },
      { id: 'msg_r1', type: 'status', from_handle: `run:${RUN}`, to_handle: 'dispatch:ctx_a0', body: 'D-0 = 1', thread_id: 'msg_q1', created_at: '2030-01-02T00:10:00Z' },
      { id: 'msg_d0', type: 'worker_done', from_handle: 'structworker_a0', to_handle: `run:${RUN}`, body: 'DONE 분석 끝', payload: { taskId: 'task_a0', dispatchId: 'ctx_a0', outcome: 'succeeded' }, created_at: '2030-01-02T00:30:00Z' },
      { id: 'msg_q1', type: 'question', from_handle: 'dispatch:ctx_a0', to_handle: `run:${RUN}`, body: 'D-0 범위를 정할까', thread_id: 'msg_q1', payload: '{"taskId":"task_a0","dispatchId":"ctx_a0"}', created_at: '2030-01-02T00:00:00Z' },
      { id: 'msg_x1', type: 'worker_done', from_handle: 'structworker_old', to_handle: `run:${RUN}`, body: 'DONE', payload: '{"taskId":"task_old","dispatchId":"ctx_old","outcome":"succeeded"}', created_at: '2030-01-01T05:00:00Z' },
      { id: 'esc_1', type: 'escalation', from_handle: 'structworker_w2', to_handle: `run:${RUN}`, body: '워커 종료', payload: '{"dispatchId":"ctx_w2","stopReason":"exit"}', created_at: '2030-01-02T02:30:00Z' }
    ]
  }
}

function fakeExec(overrides: Record<string, unknown> = {}, calls: string[][] = []): Exec {
  return async (args) => {
    calls.push(args)
    const key = `${args[0]} ${args[1]}`
    const value = key in overrides ? overrides[key] : orcaFixtures[key]
    if (value instanceof Error) {
      throw value
    }
    if (value === undefined) {
      throw new Error(`no fixture for ${key}`)
    }
    return value
  }
}

const orcaFiles = {
  '/state/items/W-0001.json': JSON.stringify({
    key: 'W-0001', item_title: '할 일 완료 버튼 문구 바꾸기', route: 'standard', stage: 'implement', status: 'active', step: 'S1',
    updated_at: '2030-01-02T06:30:00Z', work_dir: '/work/todo/w-0001'
  }),
  '/work/todo/w-0001/ledger.md': LEDGER,
  [`/state/runs/${RUN}/launch-receipt.json`]: JSON.stringify({ run: RUN, new_session: 'sess-123', new_session_name: '감독 인계', launched_at: '2030-01-02T10:00:00+09:00' }),
  '/state/orca-ledger.json': JSON.stringify({
    handled: { msg_d0: '2030-01-02T00:31:00Z' }, answered: {}, ops: {}, started: {},
    dispatches: { ctx_a0: { task: 'task_a0', run: RUN }, ctx_w1: { task: 'task_w1', run: RUN } }
  })
}

const orcaOptions = { project: 'todo-app', stateDir: '/state', orchestrator: 'orca' as const, now: NOW }

test('reads the stage ledger table by ASCII keys, by column order for display headers, and skips other tables', () => {
  const rows = parseLedger(LEDGER)
  assert.deepEqual(rows.map((r) => [r.time, r.stage, r.status]), [
    ['2030-01-02 10:00', 'analyze', 'done'],
    ['2030-01-02 11:00', 'workspace', 'done'],
    ['2030-01-02 11:30', 'implement', 'start']
  ])
  assert.equal(rows[0].summary, '문구 후보 | 2개 정리')
  assert.equal(rows[0].next, 'approval 게이트')
  assert.equal('writes' in rows[0], false)

  const display = parseLedger('| 시각 | 단계 | 상태 | 요약 | 쓴 것 | 다음 |\n| --- | --- | --- | --- | --- | --- |\n| 01-02 14:00 | checks | failed | 검사 실패 | - | implement |\n')
  assert.deepEqual(display, [{ time: '01-02 14:00', stage: 'checks', status: 'failed', summary: '검사 실패', next: 'implement' }])

  const drift = '| doc | decision | verdict | rationale | trace | action | recorded |\n| --- | --- | --- | --- | --- | --- | --- |\n| ADR-0005 | 결정 2 | synced | none | none | 없음 | auto |\n'
  assert.deepEqual(parseLedger(drift), [])
  assert.deepEqual(parseLedger('표가 없는 글'), [])
})

test('takes the ledger path from the state file and refuses relative or non-markdown paths', () => {
  assert.equal(ledgerPathOf({ ledger: '/work/a/ledger.md', work_dir: '/work/b' }), '/work/a/ledger.md')
  assert.equal(ledgerPathOf({ work_dir: '/work/b/' }), '/work/b/ledger.md')
  assert.equal(ledgerPathOf({ ledger: 'ledger.md' }), null)
  assert.equal(ledgerPathOf({ ledger: '/work/a/notes.txt' }), null)
  assert.equal(ledgerPathOf({}), null)
})

test('classifies Orca mail the way the adapter does', () => {
  const mails = orcaMail(orcaFixtures['orchestration inbox'], new Map([['structworker_w1', 'ctx_w1']]))
  const byId = new Map(mails.map((m) => [m.id, m]))
  assert.deepEqual([byId.get('msg_q2')?.type, byId.get('msg_q2')?.from, byId.get('msg_q2')?.to], ['question', 'ctx_w1', 'coordinator'])
  assert.deepEqual([byId.get('msg_r1')?.type, byId.get('msg_r1')?.thread], ['reply', 'msg_q1'])
  // 감독이 채팅에서 보낸 후속 메시지: 보낸 쪽이 세션 핸들이고 thread 가 없다.
  assert.deepEqual([byId.get('msg_f1')?.type, byId.get('msg_f1')?.from, byId.get('msg_f1')?.to], ['message', 'coordinator', 'ctx_w1'])
  // 완료 보고의 보낸 쪽은 터미널 핸들이다. payload 의 dispatchId 로 워커를 찾는다.
  assert.deepEqual([byId.get('msg_d0')?.type, byId.get('msg_d0')?.from, byId.get('msg_d0')?.outcome], ['done', 'ctx_a0', 'succeeded'])
  assert.equal(byId.get('msg_s1')?.type, 'notice')
  assert.equal(byId.get('esc_1')?.type, 'notice')
})

test('an Orca run shows the supervisor and one section per runner with stage, ledger, messages and gates', async () => {
  const calls: string[][] = []
  const snap = await buildSupervision({ exec: fakeExec({}, calls), ...files(orcaFiles) }, { ...orcaOptions, maxLedgerRows: 2 })
  assert.equal(snap.backend, 'orca')
  assert.equal(snap.runId, RUN)
  assert.equal(snap.generation, 2)
  assert.equal(snap.supervisor?.title, '감독 aw:todo-app')
  assert.equal(snap.supervisor?.worktreeId, 'repo1::/work/todo')
  assert.deepEqual(snap.runners.map((r) => [r.item, r.taskStage, r.terminal]), [
    ['W-0001', 'run', 'structworker_w1'],
    ['new-empty-hint', 'direct', null]
  ])

  const first = snap.runners[0]
  assert.equal(first.title, '할 일 완료 버튼 문구 바꾸기')
  assert.deepEqual(first.work, { stage: 'implement', status: 'active', step: 'S1', title: '할 일 완료 버튼 문구 바꾸기', updatedAt: Date.parse('2030-01-02T06:30:00Z') })
  assert.equal(first.ledger.total, 3)
  assert.deepEqual(first.ledger.rows.map((r) => r.stage), ['workspace', 'implement'])
  // 같은 작업 항목의 앞선 Task(analyze)가 주고받은 메시지도 이 섹션에 시간 순서로 들어온다. 자동 안내는 뺀다.
  assert.deepEqual(first.messages.rows.map((m) => [m.id, m.direction, m.type, m.flag]), [
    ['msg_q1', 'up', 'question', 'answered'],
    ['msg_r1', 'down', 'reply', null],
    ['msg_d0', 'up', 'done', 'handled'],
    ['msg_q2', 'up', 'question', 'waiting'],
    ['msg_r2', 'down', 'reply', null],
    ['msg_f1', 'down', 'message', null]
  ])
  assert.deepEqual(first.gates.map((g) => g.id), ['gate_1'])
  assert.equal(first.terminalNote, null)

  // 상태 파일이 없는 러너는 지어내지 않고 원본 없음을 알린다.
  const second = snap.runners[1]
  assert.equal(second.work, null)
  assert.match(second.workNote ?? '', /^원본 없음/)
  assert.match(second.ledger.note ?? '', /^원본 없음/)
  assert.match(second.terminalNote ?? '', /^원본 없음/)
  assert.deepEqual(second.messages.rows, [])
  // 끝난 다른 작업 항목의 완료 보고 하나는 어느 섹션에도 붙지 않는다.
  assert.equal(snap.otherMessages, 1)
  assert.deepEqual(snap.errors, [])

  // Run 보기 조립과 함께 쓰는 task-list · worker-list 는 한 번만 부르고, 모든 호출이 허용 목록 안에 있다.
  const count = (name: string) => calls.filter((c) => c[1] === name).length
  assert.equal(count('task-list'), 1)
  assert.equal(count('worker-list'), 1)
  assert.equal(count('inbox'), 1)
  assert.equal(calls.every((c) => isAllowed(c)), true)
  assert.deepEqual(calls.find((c) => c[1] === 'inbox'), ['orchestration', 'inbox', '--run', RUN, '--limit', '300', '--full', '--json'])
})

test('a failed inbox keeps the sections and says the messages are unread', async () => {
  const snap = await buildSupervision(
    { exec: fakeExec({ 'orchestration inbox': new Error('orca orchestration inbox: boom') }), ...files(orcaFiles) },
    orcaOptions
  )
  assert.equal(snap.runners.length, 2)
  assert.equal(snap.runners[0].messages.note, '메시지를 읽지 못했어요')
  assert.deepEqual(snap.runners[0].messages.rows, [])
  assert.deepEqual(snap.errors, ['inbox: orca orchestration inbox: boom'])
  // 메시지를 못 읽어도 ledger 와 게이트는 그대로다.
  assert.equal(snap.runners[0].ledger.total, 3)
  assert.equal(snap.runners[0].gates.length, 1)
})

test('without the adapter record a done report is neither handled nor unhandled', async () => {
  const { '/state/orca-ledger.json': _dropped, ...rest } = orcaFiles
  const snap = await buildSupervision({ exec: fakeExec(), ...files(rest) }, orcaOptions)
  const done = snap.runners[0].messages.rows.find((m) => m.id === 'msg_d0')
  // 기록 파일이 없어도 질문 · 완료 보고의 payload 로 앞선 워커와 작업 항목을 잇는다. 처리 여부는 모른다.
  assert.equal(done?.flag, null)
  assert.equal(snap.runners[0].messages.rows.find((m) => m.id === 'msg_r1')?.type, 'reply')
})

test('finds the supervisor chat from its mail to a runner when the receipt session is gone or older', async () => {
  const inbox = orcaFixtures['orchestration inbox']
  assert.deepEqual(mailSenders(inbox), [{ sessionId: 'sess-chat-9', at: Date.parse('2030-01-02T03:20:00Z') }])
  assert.deepEqual(mailSenders({ messages: [{ id: 'm', from_handle: 'orca_session_id:--help', to_handle: 'dispatch:ctx_w1', created_at: '2030-01-02T03:20:00Z' }] }), [])

  const places: Record<string, unknown[]> = {
    'sess-chat-9': [{ title: '감독 다시 열기', worktreeId: 'repo1::/work/todo', state: 'working', updatedAt: NOW }],
    'sess-123': []
  }
  const shown: string[] = []
  const exec: Exec = async (args) => {
    if (args[0] === 'agent' && args[1] === 'show') {
      shown.push(args[2])
      return { places: places[args[2]] ?? [] }
    }
    return fakeExec({ 'agent list': { agents: [] } })(args)
  }
  // 영수증의 세션이 닫혔고 제목으로도 못 찾는다.
  const gone = await buildSupervision({ exec, ...files(orcaFiles) }, orcaOptions)
  assert.deepEqual([gone.supervisor?.sessionId, gone.supervisor?.source, gone.supervisor?.title], ['sess-chat-9', 'mail', '감독 다시 열기'])
  assert.match(gone.supervisorNote ?? '', /메시지를 보낸 채팅/)
  assert.deepEqual(shown, ['sess-123', 'sess-chat-9'])

  // 영수증의 세션이 살아 있어도, 인계(01:00Z) 뒤에 다른 채팅이 러너에게 보냈으면 그 채팅이 감독이다.
  places['sess-123'] = [{ title: '감독 인계', state: 'done', updatedAt: 1 }]
  const newer = await buildSupervision({ exec, ...files(orcaFiles) }, orcaOptions)
  assert.equal(newer.supervisor?.sessionId, 'sess-chat-9')

  // 셋 다 없으면 지어내지 않고 원본 없음을 알린다.
  const quiet: Exec = async (args) => (args[0] === 'agent' ? (args[1] === 'show' ? { places: [] } : { agents: [] }) : fakeExec()(args))
  const none = await buildSupervision({ exec: quiet, ...files(orcaFiles) }, orcaOptions)
  assert.equal(none.supervisor, null)
  assert.match(none.supervisorNote ?? '', /^원본 없음/)
  assert.equal(none.runners.length, 2)

  // 인계가 그 메일보다 나중이면 영수증의 세션을 그대로 쓴다.
  const late = { ...orcaFiles, [`/state/runs/${RUN}/launch-receipt.json`]: JSON.stringify({ run: RUN, new_session: 'sess-123', launched_at: '2030-01-02T04:00:00Z' }) }
  const kept = await buildSupervision({ exec, ...files(late) }, orcaOptions)
  assert.deepEqual([kept.supervisor?.sessionId, kept.supervisor?.source, kept.supervisorNote], ['sess-123', 'receipt', null])
})

test('says there is no run when the project has none', async () => {
  const snap = await buildSupervision({ exec: fakeExec({ 'orchestration run-list': { runs: [] } }), ...files({}) }, orcaOptions)
  assert.equal(snap.runId, null)
  assert.equal(snap.backend, null)
  assert.match(snap.supervisorNote ?? '', /todo-app/)
  const none = await buildSupervision({ exec: fakeExec(), ...files({}) }, { ...orcaOptions, project: '' })
  assert.match(none.supervisorNote ?? '', /profile/)
})

const INLINE_RUN = '/state/runs/run-20300102-0900'
const inlineFiles = {
  [`${INLINE_RUN}/run.json`]: JSON.stringify({
    version: 1, id: 'run-20300102-0900', objective: 'todo-app 문구 개선', generation: 1,
    coordinator: { session: 'sess-supervisor-1', since: '2030-01-02T00:00:00Z' }
  }),
  '/state/runs/run-20300101-0900/run.json': JSON.stringify({ id: 'run-20300101-0900', objective: 'other-app 옛 Run' }),
  '/state/runs/run_orca0000001/launch-receipt.json': '{}',
  [`${INLINE_RUN}/tasks/task-0001.json`]: JSON.stringify({ id: 'task-0001', run: 'run-20300102-0900', item: 'W-0001', stage: 'run', title: '완료 버튼 문구', status: 'dispatched', created_at: '2030-01-02T00:05:00Z' }),
  [`${INLINE_RUN}/tasks/task-0002.json`]: JSON.stringify({ id: 'task-0002', item: 'W-0002', stage: 'run', title: '빈 목록 안내', status: 'completed', created_at: '2030-01-02T00:01:00Z' }),
  [`${INLINE_RUN}/workers/wrk-0001.json`]: JSON.stringify({ id: 'wrk-0001', task: 'task-0001', session: 'sess-supervisor-1', generation_at_start: 1, started_at: '2030-01-02T00:06:00Z', state: 'running' }),
  [`${INLINE_RUN}/workers/wrk-0002.json`]: JSON.stringify({ id: 'wrk-0002', task: 'task-0002', session: 'sess-supervisor-1', generation_at_start: 1, started_at: '2030-01-02T00:02:00Z', state: 'done' }),
  [`${INLINE_RUN}/messages/ask-0001.json`]: JSON.stringify({ id: 'ask-0001', type: 'question', from: 'wrk-0001', to: 'coordinator', thread: 'ask-0001', task: 'task-0001', item: 'W-0001', created_at: '2030-01-02T00:10:00Z', handled: true, auto: false, body: 'D-1 완료 문구를 고를까' }),
  [`${INLINE_RUN}/messages/msg-0001.json`]: JSON.stringify({ id: 'msg-0001', type: 'reply', from: 'coordinator', to: 'wrk-0001', thread: 'ask-0001', task: 'task-0001', created_at: '2030-01-02T00:20:00Z', handled: false, auto: false, body: 'D-1 = 2' }),
  [`${INLINE_RUN}/messages/msg-0002.json`]: JSON.stringify({ id: 'msg-0002', type: 'done', from: 'wrk-0002', to: 'coordinator', task: 'task-0002', created_at: '2030-01-02T00:04:00Z', handled: false, auto: false, outcome: 'succeeded', body: 'DONE' }),
  [`${INLINE_RUN}/messages/msg-0003.json`]: JSON.stringify({ id: 'msg-0003', type: 'message', from: 'coordinator', to: 'wrk-0001', subject: 'COMMENTS', task: 'task-0001', created_at: '2030-01-02T00:40:00Z', handled: false, auto: false, body: 'COMMENTS 리뷰 코멘트 1건' }),
  [`${INLINE_RUN}/gates/gate-0001.json`]: JSON.stringify({ id: 'gate-0001', kind: 'decision', item: 'W-0001', stage: 'implement', task: 'task-0001', question: 'decision W-0001 D-2 버튼 색도 바꿀까', options: ['그대로', '바꾼다'], status: 'pending', created_at: '2030-01-02T00:50:00Z' }),
  [`${INLINE_RUN}/gates/gate-0002.json`]: JSON.stringify({ id: 'gate-0002', kind: 'approval', item: 'W-0001', status: 'resolved', question: 'approval W-0001 승인' }),
  '/state/items/W-0001.json': orcaFiles['/state/items/W-0001.json'],
  '/work/todo/w-0001/ledger.md': LEDGER
}

test('an inline run is read from files only and marks what has no source', async () => {
  const calls: string[][] = []
  const snap = await buildSupervision(
    { exec: fakeExec({}, calls), ...files(inlineFiles) },
    { project: 'todo-app', stateDir: '/state', orchestrator: 'inline', now: NOW }
  )
  assert.deepEqual(calls, [])
  assert.equal(snap.backend, 'inline')
  assert.equal(snap.runId, 'run-20300102-0900')
  assert.equal(snap.supervisor?.sessionId, 'sess-supervisor-1')
  assert.equal(snap.supervisor?.source, 'run')
  assert.equal(snap.supervisor?.worktreeId, null)
  assert.match(snap.supervisorNote ?? '', /^원본 없음/)
  assert.equal(snap.runners.length, 1)
  const runner = snap.runners[0]
  assert.deepEqual([runner.item, runner.health, runner.liveness, runner.terminal], ['W-0001', 'working', 'alive', null])
  assert.match(runner.terminalNote ?? '', /^원본 없음/)
  assert.equal(runner.work?.stage, 'implement')
  assert.equal(runner.ledger.total, 3)
  assert.deepEqual(runner.messages.rows.map((m) => [m.id, m.direction, m.type, m.flag]), [
    ['ask-0001', 'up', 'question', 'answered'],
    ['msg-0001', 'down', 'reply', null],
    ['msg-0003', 'down', 'message', null]
  ])
  assert.deepEqual(runner.gates.map((g) => g.id), ['gate-0001'])
  assert.equal(snap.otherMessages, 1)
})

test('an inline runner whose supervisor session changed is shown as stopped', async () => {
  const changed = { ...inlineFiles, [`${INLINE_RUN}/run.json`]: JSON.stringify({ id: 'run-20300102-0900', objective: 'todo-app 문구 개선', generation: 2, coordinator: { session: 'sess-supervisor-2', since: '2030-01-02T05:00:00Z' } }) }
  const snap = await buildSupervision({ exec: fakeExec(), ...files(changed) }, { project: 'todo-app', stateDir: '/state', orchestrator: 'inline', now: NOW })
  assert.deepEqual([snap.runners[0].health, snap.runners[0].liveness], ['dead', 'exited'])
})

test('auto reads the Orca run first and falls back to the inline run', async () => {
  const io = { exec: fakeExec({ 'orchestration run-list': { runs: [] } }), ...files(inlineFiles) }
  const fallback = await buildSupervision(io, { project: 'todo-app', stateDir: '/state', orchestrator: 'auto', now: NOW })
  assert.equal(fallback.backend, 'inline')
  assert.deepEqual(fallback.errors, [])

  const broken = { exec: fakeExec({ 'orchestration run-list': new Error('orca orchestration run-list: down') }), ...files(inlineFiles) }
  const withError = await buildSupervision(broken, { project: 'todo-app', stateDir: '/state', orchestrator: 'auto', now: NOW })
  assert.equal(withError.backend, 'inline')
  assert.deepEqual(withError.errors, ['orca: orca orchestration run-list: down'])
  await assert.rejects(
    buildSupervision({ exec: broken.exec, ...files({}) }, { project: 'todo-app', stateDir: '/state', orchestrator: 'auto', now: NOW }),
    /run-list: down/
  )

  const orca = await buildSupervision({ exec: fakeExec(), ...files({ ...inlineFiles, ...orcaFiles }) }, { project: 'todo-app', stateDir: '/state', orchestrator: 'auto', now: NOW })
  assert.equal(orca.backend, 'orca')
})

test('mail between a runner and the supervisor lands on the section of its work item', () => {
  const mails = inlineMail([
    { id: 'msg-0009', type: 'message', from: 'coordinator', to: 'wrk-0009', body: '다른 러너', created_at: '2030-01-02T00:00:00Z' },
    { id: 'msg-0010', type: 'notice', from: 'wrk-0001', to: 'coordinator', auto: true, body: '자동 안내' },
    { id: 'msg-0011', type: 'done', from: 'wrk-0001', to: 'coordinator', handled: false, body: 'x'.repeat(900), created_at: '2030-01-02T00:01:00Z' }
  ])
  const out = assignMail(mails, [{ taskId: 'task-0001', item: 'W-0001' }], {
    workerTask: new Map([['wrk-0001', 'task-0001']]), taskItem: new Map([['task-0001', 'W-0001']]), handled: null, answered: new Set()
  })
  assert.equal(out.other, 1)
  assert.deepEqual(out.bySection[0].map((m) => [m.id, m.flag, m.body.length]), [['msg-0011', 'unhandled', 600]])
})

test('the board may read the inbox but may not consume or send mail', () => {
  assert.equal(isAllowed(['orchestration', 'inbox', '--run', RUN, '--limit', '300', '--full', '--json']), true)
  assert.equal(isAllowed(['orchestration', 'check', '--terminal', `run:${RUN}`, '--json']), false)
  assert.equal(isAllowed(['orchestration', 'reply', '--id', 'msg_q1', '--body-file', '/tmp/x', '--json']), false)
  assert.equal(isAllowed(['orchestration', 'ask', '--question', 'x', '--json']), false)
})

test('the session that opened or took over the Run is the supervisor while it is open', async () => {
  const ledger = JSON.parse(orcaFiles['/state/orca-ledger.json'])
  const recorded = { ...ledger, coordinators: { [RUN]: { session: 'sess-coord-1', since: '2030-01-02T05:00:00Z' } } }
  assert.deepEqual(recordedCoordinator(recorded, RUN), { sessionId: 'sess-coord-1', since: '2030-01-02T05:00:00Z' })
  assert.equal(recordedCoordinator(recorded, 'run_other'), null)
  assert.equal(recordedCoordinator({ coordinators: { [RUN]: { session: '--help' } } }, RUN), null)
  assert.equal(recordedCoordinator(null, RUN), null)

  const withRecord = { ...orcaFiles, '/state/orca-ledger.json': JSON.stringify(recorded) }
  const places: Record<string, unknown[]> = {
    'sess-coord-1': [{ title: '감독', worktreeId: 'repo1::/work/todo', state: 'working', updatedAt: NOW }],
    'sess-chat-9': [{ title: '감독 다시 열기', state: 'working', updatedAt: NOW }]
  }
  const exec: Exec = async (args) =>
    args[0] === 'agent' && args[1] === 'show' ? { places: places[args[2]] ?? [] } : fakeExec({ 'agent list': { agents: [] } })(args)
  const open = await buildSupervision({ exec, ...files(withRecord) }, orcaOptions)
  assert.deepEqual(
    [open.supervisor?.sessionId, open.supervisor?.source, open.supervisor?.title, open.supervisor?.worktreeId, open.supervisorNote],
    ['sess-coord-1', 'run', '감독', 'repo1::/work/todo', null]
  )

  // 기록된 세션이 닫혔으면 기존 순서(영수증 · 제목 · 메일)로 찾는다.
  places['sess-coord-1'] = []
  const closed = await buildSupervision({ exec, ...files(withRecord) }, orcaOptions)
  assert.deepEqual([closed.supervisor?.sessionId, closed.supervisor?.source], ['sess-chat-9', 'mail'])
})

test('ledger path must be an absolute ledger.md without parent segments', () => {
  assert.equal(ledgerPathOf({ ledger: '/work/todo/w-0001/ledger.md' }), '/work/todo/w-0001/ledger.md')
  assert.equal(ledgerPathOf({ work_dir: '/work/todo/w-0001/' }), '/work/todo/w-0001/ledger.md')
  assert.equal(ledgerPathOf({ ledger: '/etc/../home/notes.md' }), null)
  assert.equal(ledgerPathOf({ ledger: '/work/../other/ledger.md' }), null)
  assert.equal(ledgerPathOf({ ledger: 'work/ledger.md' }), null)
  assert.equal(ledgerPathOf({}), null)
})

test('two runners on one work item each get the mail of their own task', () => {
  const mails = inlineMail([
    { id: 'msg-0021', type: 'done', from: 'wrk-0001', to: 'coordinator', body: '첫 러너', created_at: '2030-01-02T00:00:00Z' },
    { id: 'msg-0022', type: 'done', from: 'wrk-0002', to: 'coordinator', body: '둘째 러너', created_at: '2030-01-02T00:01:00Z' },
    { id: 'msg-0023', type: 'done', from: 'wrk-0003', to: 'coordinator', body: '앞선 워커', created_at: '2030-01-02T00:02:00Z' }
  ])
  const out = assignMail(mails, [{ taskId: 'task-0001', item: 'W-0001' }, { taskId: 'task-0002', item: 'W-0001' }], {
    workerTask: new Map([['wrk-0001', 'task-0001'], ['wrk-0002', 'task-0002'], ['wrk-0003', 'task-0000']]),
    taskItem: new Map([['task-0000', 'W-0001'], ['task-0001', 'W-0001'], ['task-0002', 'W-0001']]),
    handled: null, answered: new Set()
  })
  // 섹션이 없는 앞선 Task 의 메일은 같은 작업 항목의 첫 섹션에 붙는다.
  assert.deepEqual(out.bySection.map((rows) => rows.map((m) => m.id)), [['msg-0021', 'msg-0023'], ['msg-0022']])
})
