// 층 보기 계산을 확인한다. 값은 모두 지어낸 것이다(가상의 할 일 앱).
import { assert, test } from 'orca/testing'
import { isGhAllowed } from './cli'
import {
  assembleLayers,
  gatherLayers,
  layerOfStage,
  parseManual,
  parseSpecIndex,
  yamlList,
  passedLayers,
  prNumberOf,
  routeOf,
  specLine,
  type AwItem,
  type LayersInput,
  type SpecInfo
} from './layers'

function input(over: Partial<LayersInput> = {}): LayersInput {
  return {
    now: Date.parse('2030-01-02T07:00:00Z'),
    project: 'todo-app',
    awItems: [],
    awTasks: [],
    awGates: [],
    specs: [],
    prs: new Map(),
    manual: [],
    errors: [],
    sources: [],
    ...over
  }
}

function item(over: Partial<AwItem> = {}): AwItem {
  return { key: 'W-0001', route: 'standard', stage: 'implement', status: 'active', item_title: '완료 버튼 문구', ...over }
}

function spec(over: Partial<SpecInfo> = {}): SpecInfo {
  return { id: 'SPEC-0001', title: '할 일 완료 흐름', status: 'approved', items: ['W-0001'], followups: [], codeSync: '', lockSince: null, ...over }
}

test('stage maps to its layer', () => {
  assert.equal(layerOfStage('intake'), 'L4')
  assert.equal(layerOfStage('analyze'), 'L3a')
  assert.equal(layerOfStage('workspace'), 'L3')
  assert.equal(layerOfStage('checks'), 'L3')
  assert.equal(layerOfStage('approval'), 'L4')
  assert.equal(layerOfStage('merge'), 'L4')
  assert.equal(layerOfStage('unknown'), null)
  assert.equal(routeOf('direct'), 'direct')
  assert.equal(routeOf('ui-design'), 'unknown')
})

test('an item in implement sits on L3a with its spec layers behind it', () => {
  const snap = assembleLayers(
    input({
      awItems: [item({ spec_ref: 'SPEC-0001', change_ref: '57', rollbacks: { checks: 1, review: 0 } })],
      awTasks: [{ id: 'task-0003', title: 'run W-0001 완료 버튼 문구', item: 'W-0001', stage: 'run', status: 'dispatched', created_at: '2030-01-02T06:00:00Z' }],
      awGates: [{ id: 'gate-0002', kind: 'decision', item: 'W-0001', stage: 'implement', status: 'pending', question: 'decision W-0001 implement D-1 저장 형식' }],
      specs: [spec()],
      prs: new Map([[57, { number: 57, state: 'OPEN', mergedAt: null }]])
    })
  )
  assert.equal(snap.open.length, 1)
  const row = snap.open[0]
  assert.equal(row.current, 'L3a')
  assert.equal(row.cells.L3a.s, 'now')
  assert.equal(row.cells.L3.s, 'done')
  assert.equal(row.cells.L1.s, 'done')
  assert.equal(row.cells.L2.s, 'done')
  assert.equal(row.cells.L4.s, 'next')
  assert.equal(row.cells.L4.label, '게이트 1')
  assert.equal(row.cells.L5.s, 'next')
  assert.deepEqual(row.tags, ['W-0001', 'PR #57 OPEN', 'SPEC-0001', 'standard'])
  assert.ok(row.details.some((d) => d.startsWith('게이트 gate-0002 decision')))
  assert.ok(row.details.includes('되돌림 checks 1'))
  assert.equal(snap.counts.L3a, 1)
})

test('a failed item is marked bad and a non numeric change ref is shown as is', () => {
  const snap = assembleLayers(input({ awItems: [item({ status: 'failed', change_ref: 'patch-3' })] }))
  assert.equal(snap.open[0].bad, true)
  assert.ok(snap.open[0].tags.includes('change patch-3'))
})

test('open tasks without item state sit on the L4 queue once per item', () => {
  const snap = assembleLayers(
    input({
      awItems: [item()],
      awTasks: [
        { id: 'task-0001', title: 'run W-0001 완료 버튼 문구', item: 'W-0001', stage: 'run', status: 'pending' },
        { id: 'task-0002', title: 'run W-0002 목록 정렬', item: 'W-0002', stage: 'run', status: 'pending', spec: 'ROUTE: direct\nTITLE: 목록 정렬 고치기\n', exempt: true },
        { id: 'task-0003', title: 'run W-0002 목록 정렬 [retry:task-0002]', item: 'W-0002', stage: 'run', status: 'pending' },
        { id: 'task-0004', title: 'run W-0003 끝난 일', item: 'W-0003', stage: 'run', status: 'completed' }
      ]
    })
  )
  const queue = snap.open.filter((r) => r.source === 'queue')
  assert.deepEqual(queue.map((r) => [r.key, r.title, r.current]), [['W-0002', '목록 정렬 고치기', 'L4']])
  assert.ok(queue[0].tags.includes('direct'))
  assert.ok(queue[0].tags.includes('판단 슬롯 예외'))
  assert.equal(queue[0].cells.L3.label, 'run-item')
})

test('a spec with a decompose lock sits on L2, a synced spec is not shown', () => {
  const now = Date.parse('2030-01-02T07:00:00Z')
  const snap = assembleLayers(
    input({
      specs: [spec({ lockSince: now - 5 * 60000 }), spec({ id: 'SPEC-0002', codeSync: 'synced' }), spec({ id: 'SPEC-0003', status: 'draft' })]
    })
  )
  assert.deepEqual(snap.open.map((r) => [r.key, r.current, r.cells.L2.note]), [['SPEC-0001', 'L2', '작업 항목 없음 · 잠금 5분 전']])
})

test('a spec without runners waits on L4, one whose items are all done waits for drift on L5', () => {
  const waiting = assembleLayers(input({ specs: [spec({ items: ['W-0005'] })] }))
  assert.deepEqual(waiting.open.map((r) => [r.key, r.current]), [['SPEC-0001', 'L4']])

  const drift = assembleLayers(
    input({ awItems: [item({ status: 'done', stage: 'done', finished_at: '2030-01-02T05:00:00Z' })], specs: [spec()] })
  )
  assert.deepEqual(drift.open.map((r) => [r.key, r.current]), [['SPEC-0001', 'L5']])

  const running = assembleLayers(input({ awItems: [item()], specs: [spec()] }))
  assert.deepEqual(running.open.map((r) => r.source), ['item'])
})

test('finished items carry route, change state and the layers they passed', () => {
  const snap = assembleLayers(
    input({
      awItems: [
        item({ key: 'W-0001', status: 'done', stage: 'done', spec_ref: 'SPEC-0001', change_ref: '57', finished_at: '2030-01-01T05:00:00Z' }),
        item({ key: 'new-fix-typo', item_id: null, route: 'direct', status: 'closed', stage: 'done', finished_at: '2030-01-02T05:00:00Z' })
      ],
      specs: [spec({ codeSync: 'synced' })],
      prs: new Map([[57, { number: 57, state: 'MERGED', mergedAt: '2030-01-01T06:00:00Z' }]])
    })
  )
  assert.equal(snap.open.length, 0)
  assert.deepEqual(
    snap.done.map((d) => [d.key, d.route, d.change, d.changeState, d.finishedAt, d.layers.join(',')]),
    [
      ['new-fix-typo', 'direct', null, null, '2030-01-02T05:00:00Z', 'L3,L3a,L4'],
      ['W-0001', 'standard', '57', 'MERGED', '2030-01-01T06:00:00Z', 'L1,L2,L3,L3a,L4,L5']
    ]
  )
  assert.deepEqual(passedLayers(item({ route: 'design' }), []), ['L1', 'L3', 'L3a', 'L4'])
})

test('manual entries are checked and placed on their layer', () => {
  const manual = parseManual([{ title: '자료 대기', layer: 'L4', label: '대기', tags: ['메모'] }, { title: 'x', layer: 'L9' }, 'bad'])
  assert.equal(manual.length, 1)
  const snap = assembleLayers(input({ manual }))
  assert.deepEqual(snap.open.map((r) => [r.title, r.current, r.source]), [['자료 대기', 'L4', 'board']])
  assert.equal(snap.counts.L4, 1)
})

test('helpers', () => {
  assert.deepEqual(parseSpecIndex('| ID | 제목 | 상태 | 도메인 | 승인일 | 파일 |\n| --- |\n| SPEC-0001 | 할 일 | approved | todo | 2030-01-01 | todo/SPEC-0001.md |\n'), [
    { id: 'SPEC-0001', title: '할 일', status: 'approved', file: 'todo/SPEC-0001.md' }
  ])
  assert.equal(specLine('ROUTE: standard\nTITLE: 문구 고치기\n', 'TITLE'), '문구 고치기')
  assert.deepEqual(yamlList('id: SPEC-0001\nitems: [W-0001, "W-0002"]\n', 'items'), ['W-0001', 'W-0002'])
  assert.deepEqual(yamlList('items:\n  - W-0012\n  - W-0013\nfollowups: []\n', 'items'), ['W-0012', 'W-0013'])
  assert.deepEqual(yamlList('items:\n  - W-0012\nfollowups: []\n', 'followups'), [])
  assert.deepEqual(yamlList('title: x\n', 'items'), [])
  assert.equal(prNumberOf('#57'), 57)
  assert.equal(prNumberOf('57'), 57)
  assert.equal(prNumberOf('patch-3'), null)
})

test('gh is limited to pr view with json output', () => {
  assert.equal(isGhAllowed(['pr', 'view', '57', '-R', 'o/r', '--json', 'state']), true)
  assert.equal(isGhAllowed(['pr', 'view', '57']), false)
  assert.equal(isGhAllowed(['pr', 'view', '--web', '--json', 'x']), false)
  assert.equal(isGhAllowed(['pr', 'merge', '57', '--json', 'x']), false)
  assert.equal(isGhAllowed(['api', 'repos', '--json']), false)
})

test('gatherLayers reads items, inline runs, orca runs of the project, specs and gh', async () => {
  const files: Record<string, string> = {
    '/s/board-decisions/run_a/g1.json': '{}',
    '/s/items/W-0001.json': JSON.stringify({ key: 'W-0001', route: 'standard', stage: 'ship', status: 'active', change_ref: '57', spec_ref: 'SPEC-0001' }),
    '/s/items/W-0002.json': JSON.stringify({ key: 'W-0002', route: 'direct', stage: 'done', status: 'done', change_ref: '58' }),
    '/s/runs/run-20300101-0900/run.json': '{}',
    '/s/runs/run-20300101-0900/tasks/task-0001.json': JSON.stringify({ id: 'task-0001', title: 'run W-0003 정렬', item: 'W-0003', stage: 'run', status: 'pending' }),
    '/k/specs/_index.md': '| SPEC-0001 | 할 일 | approved | todo | 2030-01-01 | todo/SPEC-0001.md |\n| SPEC-0002 | 검색 | approved | todo | 2030-01-01 | todo/SPEC-0002.md |\n| SPEC-0003 | 정렬 | approved | todo | 2030-01-01 | todo/SPEC-0003.md |\n',
    '/k/specs/todo/SPEC-0001.md': '---\nid: SPEC-0001\nstatus: approved\nitems:\n  - W-0001\ncode_sync: \n---\n본문\n',
    '/k/specs/todo/SPEC-0002.md': '---\nid: SPEC-0002\nstatus: approved\nitems: []\n---\n',
    '/k/specs/todo/SPEC-0003.md': '---\nid: SPEC-0003\nstatus: approved\nitems: [W-0009]\n---\n'
  }
  const dirs: Record<string, string[]> = {
    '/s/items': ['W-0001.json', 'W-0002.json', 'W-0001.json.lock'],
    '/s/runs': ['.seq', 'run-20300101-0900'],
    '/s/runs/run-20300101-0900/tasks': ['task-0001.json'],
    '/s/locks': ['decompose-SPEC-0001.lock', 'decompose-SPEC-0002.lock']
  }
  const orcaCalls: string[][] = []
  const ghCalls: string[][] = []
  const got = await gatherLayers(
    {
      readText: async (p) => files[p] ?? null,
      listDir: async (p) => dirs[p] ?? null,
      mtimeOf: async () => null,
      orca: async (args) => {
        orcaCalls.push(args)
        if (args[1] === 'run-list') {
          return {
            runs: [
              { id: 'run_a', objective: 'aw:todo-app 2030-01-01' },
              { id: 'run_b', objective: 'todo-app 손으로 만든 Run' },
              { id: 'run_c', objective: 'aw:todo-app', legacy: true }
            ]
          }
        }
        if (args[1] === 'task-list') {
          return { tasks: [{ id: 't1', task_title: 'run W-0004 검색 [exempt]', status: 'pending', spec: 'ROUTE: standard\n' }] }
        }
        return { gates: [{ id: 'g1', question: 'input W-0001 analyze Q-1 문구 [ask:t9] [rec:1]', status: 'pending',
          options: '["긴 문구","짧은 문구"]' }] }
      },
      gh: async (args) => {
        ghCalls.push(args)
        return { number: Number(args[2]), state: args[2] === '57' ? 'OPEN' : 'MERGED', mergedAt: args[2] === '57' ? '' : '2030-01-01T09:00:00Z' }
      }
    },
    { now: 0, project: 'todo-app', stateDir: '/s', specsDir: '/k/specs', repo: 'o/todo-app', orchestrator: 'auto', manual: [] }
  )
  assert.deepEqual(got.awItems.map((i) => i.key), ['W-0001', 'W-0002'])
  assert.deepEqual(got.awTasks.map((t) => [t.id, t.item, t.exempt]), [['task-0001', 'W-0003', false], ['t1', 'W-0004', true]])
  assert.deepEqual(got.awGates.map((g) => [g.kind, g.item, g.stage, g.decisionPending]), [['input', 'W-0001', 'analyze', true]])
  assert.equal(assembleLayers(got).pending[0].question, 'Q-1 문구')
  assert.deepEqual(orcaCalls.filter((c) => c[1] !== 'run-list').map((c) => c[3]), ['run_a', 'run_a'], '이 프로젝트의 Run 만 읽는다')
  // 잠금 파일은 분해가 끝나도 남는다. items 가 비어 있을 때만 분해 중으로 본다.
  assert.deepEqual(
    got.specs.map((s) => [s.id, s.items.join(','), s.lockSince !== null]),
    [
      ['SPEC-0001', 'W-0001', false],
      ['SPEC-0002', '', true],
      ['SPEC-0003', 'W-0009', false]
    ]
  )
  assert.deepEqual([...got.prs.keys()].sort(), [57, 58])
  assert.ok(ghCalls.every((c) => isGhAllowed(c)))
  assert.deepEqual(got.errors, [])

  const snap = assembleLayers(got)
  assert.deepEqual(snap.open.map((r) => [r.key, r.current]), [
    ['W-0001', 'L3a'],
    ['W-0003', 'L4'],
    ['W-0004', 'L4'],
    ['SPEC-0002', 'L2'],
    ['SPEC-0003', 'L4']
  ])
  assert.deepEqual(snap.done.map((d) => [d.key, d.changeState]), [['W-0002', 'MERGED']])
})

test('gatherLayers with orchestrator inline never calls orca and reports a missing state folder', async () => {
  let called = false
  const got = await gatherLayers(
    {
      readText: async () => null,
      listDir: async () => null,
      mtimeOf: async () => null,
      orca: async () => {
        called = true
        return {}
      },
      gh: async () => ({})
    },
    { now: 0, project: 'todo-app', stateDir: '/missing', specsDir: '/k/specs', repo: '', orchestrator: 'inline', manual: [] }
  )
  assert.equal(called, false)
  assert.ok(got.errors.some((e) => e.includes('/missing/items')))
  assert.ok(got.sources.some((e) => e.startsWith('inline Run 없음')))
})

test('six layers count each request once, independent of title and tracker id', () => {
  const snap = assembleLayers(input({
    awItems: [
      item({ key: '17', stage: 'checks', route: 'direct', item_title: 'L4 감독', change_ref: '31' }),
      item({ key: 'new-copy', item_id: 'X-3', stage: 'verify', item_title: 'L3', verify_run: 2 }),
      item({ key: 'W-0002', stage: 'approval', status: 'waiting' }),
      item({ key: 'W-0001', stage: 'done', status: 'done', spec_ref: 'SPEC-0001' })
    ],
    specs: [spec({ records: ['ADR-0001', 'CIR-0002'] }), spec({ id: 'SPEC-0002', items: [], lockSince: 0 })],
    manual: [{ title: '문구 초안', layer: 'L1' }]
  }))
  assert.deepEqual(snap.counts, { L1: 1, L2: 1, L3: 1, L3a: 1, L4: 1, L5: 1 })
  assert.ok(snap.open.every((row) => Object.values(row.cells).filter((c) => c.s === 'now').length === 1))
  assert.equal(snap.open[0].cells.L4.note, 'intake ✓')
  assert.ok(snap.open[0].tags.includes('change 31'))
  assert.ok(snap.open[1].details.includes('검증 2회차'))
  assert.equal(snap.specs[0].finished, 1)
  assert.deepEqual(snap.specs[0].records, ['ADR-0001', 'CIR-0002'])
})

test('the L4 inbox retains standalone gates without inventing a queue entry or moving a role', () => {
  const g = { id: 'g1', item: 'X-3', kind: 'decision', stage: 'verify', status: 'pending', question: 'decision X-3 verify D-1 문구' }
  const snap = assembleLayers(input({
    awItems: [item({ key: 'new-copy', item_id: 'X-3', stage: 'verify' })],
    awTasks: [{ id: 'task-1', status: 'blocked', stage: 'gate', item: 'X-4', title: '승인' }],
    awGates: [
      g, { ...g, id: 'g2', item: 'X-4', question: 'decision X-4 D-2 색상' },
      { ...g, id: 'g3', status: 'resolved' }
    ]
  }))
  assert.deepEqual(snap.pending.map((gate) => [gate.id, gate.question]), [['g1', 'D-1 문구'], ['g2', 'D-2 색상']])
  assert.equal(snap.open.length, 1)
  assert.equal(snap.open[0].current, 'L3a')
  assert.equal(snap.open[0].cells.L4.label, '게이트 1')
  assert.equal(snap.counts.L4, 0)
})

test('a partially finished spec stays visible and an unknown stage is not supervision', () => {
  const snap = assembleLayers(input({
    awItems: [item({ stage: 'done', status: 'done' }), item({ key: 'W-0009', stage: 'other' })],
    specs: [spec({ items: ['W-0001', 'W-0002'] })]
  }))
  assert.deepEqual(snap.open.map((r) => [r.key, r.current]), [['SPEC-0001', 'L4']])
  assert.equal(snap.specs[0].finished, 1)
  assert.ok(snap.errors[0].includes('W-0009'))
})

test('inline reads only matching Runs and spec files within the configured index', async () => {
  const files: Record<string, string> = {
    '/s/runs/run-1/run.json': '{"objective":"demo 항목"}',
    '/s/runs/run-2/run.json': '{"objective":"demo-extra 항목"}',
    '/s/runs/run-1/gates/g.json': '{"id":"g","item":"A1","status":"pending","question":"결정"}',
    '/k/_index.md': [
      '| SPEC-0001 | 목록 | approved | - | - | list.md |',
      '| SPEC-0002 | 검색 | approved | - | - | ../other.md |',
      '| SPEC-0003 | 제목 | approved | - | - | missing.md |'
    ].join('\n'),
    '/k/list.md': '---\nid: SPEC-0001\nadr: [ADR-0001]\ncir:\n  - CIR-0002\ncode_sync: synced\n---\n'
  }
  const reads: string[] = []
  const dirs: Record<string, string[]> = { '/s/runs': ['run-1', 'run-2'], '/s/runs/run-1/gates': ['g.json'] }
  const unexpected = async () => { throw new Error('unexpected CLI') }
  const result = assembleLayers(await gatherLayers({
    readText: async (p) => { reads.push(p); return files[p] ?? null },
    listDir: async (p) => { reads.push(p); return dirs[p] ?? [] },
    mtimeOf: async () => null, orca: unexpected, gh: unexpected
  }, { project: 'demo', orchestrator: 'inline', stateDir: '/s', specsDir: '/k', repo: '', now: 0, manual: [] }))
  assert.ok(!reads.some((p) => p.includes('run-2/gates') || p.includes('run-2/tasks') || p.includes('other.md')))
  assert.deepEqual(result.pending.map((g) => g.run), ['run-1'])
  assert.deepEqual(result.specs[0].records, ['ADR-0001', 'CIR-0002'])
  assert.equal(result.errors.length, 2)
  assert.equal(result.open.length, 0)
})
