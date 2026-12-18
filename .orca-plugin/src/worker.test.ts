// 워커를 가짜 호스트 위에서 띄워 CLI 를 실제로 부르지 않는 경로만 확인한다(없는 orca 경로를 준다).
import { assert, mockHost, mountWorker, test } from 'orca/testing'
import { mkdir, mkdtemp, readdir, readFile, rm, stat, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { boardPluginKey, cliLoad, isAllowed, makeExec, MAX_CONCURRENT } from './cli'
import * as main from './worker'

type StatusParams = { id: string; text?: string; tone?: string; visible?: boolean }
type Host = ReturnType<typeof mockHost>

function statusUpdates(host: Host): StatusParams[] {
  return host.calls.filter((c) => c.method === 'statusBar.update').map((c) => c.params as StatusParams)
}

/** activate 가 띄운 첫 상태 표시줄 갱신은 요청과 따로 돈다. 그 호출이 올 때까지 기다린다. */
async function firstStatus(host: Host): Promise<StatusParams | undefined> {
  for (let i = 0; i < 100 && statusUpdates(host).length === 0; i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 20))
  }
  return statusUpdates(host)[0]
}

test('refuses a malformed terminal handle without calling the CLI', async () => {
  const host = mockHost({ settings: { statusBarSeconds: 0, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const result = await worker.request('board.focus', { terminal: 'bad handle; rm -rf /' })
    assert.deepEqual(result, { ok: false, message: '터미널 핸들이 올바르지 않아요' })
    assert.deepEqual(await firstStatus(host), { id: 'run', visible: false })
    assert.deepEqual(worker.refusals, [])
  } finally {
    await worker.deactivate()
  }
})

test('refuses a malformed supervisor workspace id without calling the CLI', async () => {
  const host = mockHost({ settings: { statusBarSeconds: 0, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const result = await worker.request('board.openSupervisor', { worktree: '--help' })
    assert.deepEqual(result, { ok: false, message: '워크스페이스 id 가 올바르지 않아요' })
    const failed = await worker.request('board.openSupervisor', { worktree: 'repo::/work/todo-app' })
    assert.equal(failed.ok, false)
    assert.match(failed.message ?? '', /^orca worktree activate: /)
  } finally {
    await worker.deactivate()
  }
})

test('reports a CLI failure as a status bar error instead of throwing', async () => {
  const host = mockHost({ settings: { project: 'todo-app', statusBarSeconds: 3600, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const update = await firstStatus(host)
    assert.equal(update?.text, '보드 오류')
    assert.equal(update?.tone, 'danger')
    assert.match(worker.logs[0] ?? '', /^status bar: orca orchestration run-list: /)
  } finally {
    await worker.deactivate()
  }
})

test('allows only read and view commands', () => {
  assert.equal(isAllowed(['orchestration', 'task-list', '--run', 'r', '--json']), true)
  assert.equal(isAllowed(['terminal', 'switch', '--terminal', 't']), true)
  assert.equal(isAllowed(['worktree', 'activate', '--worktree', 'id:r::/p']), true)
  assert.equal(isAllowed(['worktree', 'remove', '--worktree', 'id:r::/p']), false)
  assert.equal(isAllowed(['orchestration', 'gate-resolve', '--id', 'g']), false)
  assert.equal(isAllowed(['orchestration', 'send', '--to', 'x']), false)
  assert.equal(isAllowed(['terminal', 'send', '--terminal', 't']), false)
  assert.equal(isAllowed(['terminal', 'read', '--terminal', 'a\nb']), false)
  assert.equal(isAllowed(['plugin', 'list', '--json']), true)
  assert.equal(isAllowed(['plugin', 'install', './plugin']), false)
})

test('keeps the board empty until a project is configured', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-'))
  await mkdir(join(dir, 'items'), { recursive: true })
  await writeFile(join(dir, 'items', 'W-0001.json'), JSON.stringify({ key: 'W-0001', route: 'standard', stage: 'implement' }), { encoding: 'utf8' })
  const host = mockHost({ settings: { stateDir: dir, statusBarSeconds: 3600, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const [run, layers] = await Promise.all([
      worker.request('board.snapshot', { run: 'run_other' }),
      worker.request('board.layers', {})
    ])
    assert.deepEqual(run.runs, [])
    assert.equal(run.runId, null)
    assert.deepEqual(layers.open, [])
    assert.deepEqual(layers.sources, [])
    assert.equal((await firstStatus(host))?.text, '프로젝트 설정')
    assert.deepEqual(worker.logs, [])
  } finally {
    await worker.deactivate()
  }
})

test('finds the active board regardless of publisher and rejects an ambiguous install', () => {
  const local = { pluginKey: 'local.agent-workflow-board', status: 'running' }
  const git = { pluginKey: 'example-team.agent-workflow-board', status: 'idle' }
  assert.equal(boardPluginKey({ plugins: [local] }), local.pluginKey)
  assert.equal(boardPluginKey({ plugins: [{ ...local, status: 'disabled' }, git] }), git.pluginKey)
  assert.throws(() => boardPluginKey({ plugins: [local, git] }), /여러 개/)
  assert.throws(() => boardPluginKey({ plugins: [] }), /활성화하세요/)
})

test('opens a board with the Git publisher key and preserves an existing board file', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-'))
  const orcaPath = join(dir, 'orca')
  const boardFile = join(dir, 'board.awboard')
  const script = [
    '#!/bin/sh',
    'case "$1 $2" in',
    '  "plugin list") echo \'{"ok":true,"result":{"plugins":[{"pluginKey":"example-team.agent-workflow-board","status":"running"}]}}\' ;;',
    '  "plugin open") printf "%s\\n" "$@" > "${0%/*}/opened"; echo \'{"ok":true,"result":{}}\' ;;',
    '  *) exit 2 ;;',
    'esac',
    ''
  ].join('\n')
  await writeFile(orcaPath, script, { encoding: 'utf8', mode: 0o755 })
  const host = mockHost({ settings: { statusBarSeconds: 0, boardFile, orcaPath } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    assert.equal(await worker.command('board.open'), '보드를 열었어요')
    assert.deepEqual(JSON.parse(await readFile(boardFile, 'utf8')), { view: 'layers', run: 'auto' })
    const custom = '{"run":"auto","refreshSeconds":10}'
    await writeFile(boardFile, custom, { encoding: 'utf8' })
    await worker.command('board.open')
    assert.equal(await readFile(boardFile, 'utf8'), custom)
    const opened = await readFile(join(dir, 'opened'), 'utf8')
    assert.deepEqual(opened.trimEnd().split('\n'), ['plugin', 'open', 'example-team.agent-workflow-board', '--editor', boardFile, '--json'])
  } finally {
    await worker.deactivate()
  }
})

test('status text and tone follow the counts', () => {
  const base = {
    runId: 'r',
    objective: 'todo-app x',
    counts: { workers: 2, gates: 0, queue: 0, needs: 0, failed: 0, dead: 0, unknown: 0 }
  }
  assert.equal(main.statusOf(base).tone, 'accent')
  assert.equal(main.statusOf({ ...base, counts: { ...base.counts, gates: 3 } }).tone, 'warning')
  assert.equal(main.statusOf({ ...base, counts: { ...base.counts, dead: 1 } }).tone, 'danger')
  assert.equal(main.statusOf({ ...base, counts: { ...base.counts, failed: 1 } }).tone, 'danger')
  assert.equal(main.statusOf({ ...base, counts: { ...base.counts, unknown: 1 } }).tone, 'accent')
  assert.equal(main.statusOf({ ...base, runId: null }).text, 'Run 없음')
  assert.equal(main.statusOf(base).text, '워커 2 · 게이트 0')
})

/** 0.3초 뒤 빈 결과를 내는 가짜 orca. */
async function slowOrca(): Promise<string> {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-'))
  const path = join(dir, 'orca')
  await writeFile(path, '#!/bin/sh\nsleep 0.3\necho \'{"ok":true,"result":{"args":"done"}}\'\n', {
    encoding: 'utf8',
    mode: 0o755
  })
  return path
}

test('runs at most MAX_CONCURRENT CLI processes and queues the rest', async () => {
  const exec = makeExec(await slowOrca())
  const calls = Array.from({ length: MAX_CONCURRENT + 2 }, () => exec(['orchestration', 'run-list', '--json']))
  await new Promise((resolve) => setTimeout(resolve, 50))
  assert.deepEqual(cliLoad(), { running: MAX_CONCURRENT, waiting: 2 })
  const results = await Promise.all(calls)
  assert.equal(results.length, MAX_CONCURRENT + 2)
  assert.deepEqual(cliLoad(), { running: 0, waiting: 0 })
})

test('an aborted signal drops queued calls and stops running ones', async () => {
  const controller = new AbortController()
  const exec = makeExec(await slowOrca(), { signal: controller.signal })
  const calls = Array.from({ length: MAX_CONCURRENT + 2 }, () =>
    exec(['orchestration', 'run-list', '--json']).then(
      () => 'ok',
      () => 'rejected'
    )
  )
  await new Promise((resolve) => setTimeout(resolve, 50))
  controller.abort()
  assert.deepEqual(await Promise.all(calls), Array(MAX_CONCURRENT + 2).fill('rejected'))
  assert.deepEqual(cliLoad(), { running: 0, waiting: 0 })
})

test('refuses a disallowed command before starting a process', async () => {
  const exec = makeExec('/nonexistent/orca')
  await assert.rejects(exec(['orchestration', 'gate-resolve', '--id', 'g', '--json']), /허용하지 않은 명령/)
})

test('two board requests at once share one snapshot build', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-'))
  const log = join(dir, 'calls.log')
  const path = join(dir, 'orca')
  await writeFile(path, `#!/bin/sh\necho "$1 $2" >> '${log}'\nsleep 0.2\necho '{"ok":true,"result":{"runs":[]}}'\n`, {
    encoding: 'utf8',
    mode: 0o755
  })
  const host = mockHost({ settings: { project: 'todo-app', statusBarSeconds: 0, orcaPath: path } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const [a, b] = await Promise.all([worker.request('board.snapshot', {}), worker.request('board.snapshot', {})])
    assert.equal(a.runId, null)
    assert.deepEqual(b, a)
    const lines = (await readFile(log, 'utf8')).trim().split('\n')
    assert.deepEqual(lines, ['orchestration run-list'])
  } finally {
    await worker.deactivate()
  }
})

test('a layers request reads the profile named by the board file', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-'))
  const state = join(dir, 'state')
  const knowledge = join(dir, 'knowledge')
  await mkdir(join(state, 'items'), { recursive: true })
  await mkdir(join(knowledge, 'specs'), { recursive: true })
  await writeFile(
    join(dir, 'profile.toml'),
    `version = 1\n[project]\nname = "todo-app"\n[paths]\nstate_dir = "${state}"\nknowledge_dir = "${knowledge}"\n[orchestrator]\nkind = "inline"\n`,
    { encoding: 'utf8' }
  )
  await writeFile(
    join(state, 'items', 'W-0001.json'),
    JSON.stringify({ version: 1, key: 'W-0001', route: 'standard', stage: 'implement', status: 'active', item_title: '완료 버튼 문구' }),
    { encoding: 'utf8' }
  )
  const host = mockHost({ settings: { statusBarSeconds: 0, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const snap = await worker.request('board.layers', { target: { profile: join(dir, 'profile.toml') } })
    assert.equal(snap.project, 'todo-app')
    assert.deepEqual(snap.open.map((r) => [r.key, r.current, r.title]), [['W-0001', 'L3a', '완료 버튼 문구']])
    assert.equal(snap.counts.L3a, 1)
    // inline 만 쓰므로 orca CLI 는 부르지 않는다(없는 경로라 불렀다면 오류가 남는다).
    assert.deepEqual(snap.errors, [])
  } finally {
    await worker.deactivate()
  }
})

test('a configured inline project never polls the Orca backend even from the Run view or status bar', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-'))
  const profile = join(dir, 'profile.toml')
  await writeFile(profile, '[project]\nname = "todo-app"\n[orchestrator]\nkind = "inline"\n', { encoding: 'utf8' })
  const host = mockHost({ settings: { profile, orchestrator: 'auto', statusBarSeconds: 3600, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const snap = await worker.request('board.snapshot', {})
    assert.equal(snap.project, 'todo-app')
    assert.equal(snap.runId, null)
    assert.match(snap.supervisorNote ?? '', /inline/)
    assert.equal((await firstStatus(host))?.text, '계층별 현황')
    assert.deepEqual(worker.logs, [])
  } finally {
    await worker.deactivate()
  }
})

test('the supervision view of an inline project reads files only and reuses a build in flight', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-'))
  const run = join(dir, 'runs', 'run-20300102-0900')
  await mkdir(join(run, 'tasks'), { recursive: true })
  await mkdir(join(dir, 'items'), { recursive: true })
  await writeFile(join(run, 'run.json'), JSON.stringify({ id: 'run-20300102-0900', objective: 'todo-app 문구 개선', generation: 1, coordinator: { session: 'sess-1', since: '2030-01-02T00:00:00Z' } }), { encoding: 'utf8' })
  await writeFile(join(run, 'tasks', 'task-0001.json'), JSON.stringify({ id: 'task-0001', item: 'W-0001', stage: 'run', title: '완료 버튼 문구', status: 'dispatched', created_at: '2030-01-02T00:05:00Z' }), { encoding: 'utf8' })
  await writeFile(join(dir, 'items', 'W-0001.json'), JSON.stringify({ key: 'W-0001', route: 'standard', stage: 'implement', status: 'active' }), { encoding: 'utf8' })
  const host = mockHost({ settings: { statusBarSeconds: 0, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const target = { project: 'todo-app', orchestrator: 'inline', stateDir: dir }
    const [a, b] = await Promise.all([worker.request('board.supervision', { target }), worker.request('board.supervision', { target })])
    assert.deepEqual(b, a)
    assert.equal(a.backend, 'inline')
    assert.equal(a.supervisor?.sessionId, 'sess-1')
    assert.deepEqual(a.runners.map((r) => [r.item, r.work?.stage, r.ledger.total]), [['W-0001', 'implement', 0]])
    assert.match(a.runners[0].ledger.note ?? '', /^원본 없음/)
    // 없는 orca 경로를 불렀다면 오류가 남는다.
    assert.deepEqual(a.errors, [])
    assert.deepEqual(worker.logs, [])
  } finally {
    await worker.deactivate()
    await rm(dir, { recursive: true, force: true })
  }
})

test('a model change rewrites one cell of the personal profile and keeps the team profile', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-models-'))
  const codex = join(dir, 'codex-home')
  await mkdir(codex, { recursive: true })
  await writeFile(join(codex, 'models_cache.json'), JSON.stringify({ models: [
    { slug: 'cx-mid', visibility: 'list', priority: 1, supported_reasoning_levels: [{ effort: 'medium' }, { effort: 'high' }] }
  ] }), { encoding: 'utf8' })
  const profile = join(dir, 'profile.toml')
  const team = '[project]\nname = "todo-app"\n[runtime]\ntargets = ["codex"]\n[models]\nrunner = { codex = "cx-mid" }\n'
  await writeFile(profile, team, { encoding: 'utf8' })
  const localPath = join(dir, 'profile.local.toml')
  await writeFile(localPath, '# 개인 값\n[efforts]\nrunner = { codex = "medium" }\n', { encoding: 'utf8', mode: 0o600 })
  const previous = process.env.CODEX_HOME
  process.env.CODEX_HOME = codex
  const host = mockHost({ settings: { statusBarSeconds: 0, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const target = { profile }
    const before = await worker.request('board.models', { target })
    assert.equal(before.file, localPath)
    assert.deepEqual(before.runtimes, ['codex'])
    assert.deepEqual(before.slots.find((s) => s.section === 'models' && s.key === 'runner'),
      { section: 'models', key: 'runner', runtime: 'codex', team: 'cx-mid', local: '' })

    const after = await worker.request('board.setModel',
      { target, section: 'efforts', key: 'runner', runtime: 'codex', value: 'high', expected: 'medium' })
    assert.equal(after.slots.find((s) => s.section === 'efforts' && s.key === 'runner')?.local, 'high')
    assert.equal(await readFile(localPath, 'utf8'), '# 개인 값\n[efforts]\nrunner = { codex = "high" }\n')
    assert.equal((await stat(localPath)).mode & 0o777, 0o600)
    assert.equal(await readFile(profile, 'utf8'), team)
    assert.deepEqual((await readdir(dir)).sort(), ['codex-home', 'profile.local.toml', 'profile.toml'])

    // 화면이 본 값과 파일이 다르면 쓰지 않는다.
    await assert.rejects(worker.request('board.setModel',
      { target, section: 'efforts', key: 'runner', runtime: 'codex', value: 'medium', expected: 'medium' }), /바뀌었어요/)
    await assert.rejects(worker.request('board.setModel',
      { target, section: 'guard', key: 'runner', runtime: 'codex', value: 'x', expected: '' } as never), /읽을 수 없어요/)
    const locked = await worker.request('board.models', { target: { project: 'todo-app' } })
    assert.match(locked.locked, /profile 경로/)
  } finally {
    if (previous === undefined) delete process.env.CODEX_HOME
    else process.env.CODEX_HOME = previous
    await worker.deactivate()
    await rm(dir, { recursive: true, force: true })
  }
})

test('saving a layer runtime through the worker keeps both models and the team profile intact', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-runtime-'))
  const profile = join(dir, 'profile.toml')
  const local = join(dir, 'profile.local.toml')
  const target = { profile }
  const team = 'version = 1\n[runtime]\ntargets = ["codex", "claude-code"]\n'
  const models = '[models]\nrunner = { codex = "cx-mid", claude-code = "sonnet" }\n'
  await writeFile(profile, team, { encoding: 'utf8' })
  await writeFile(local, models, { encoding: 'utf8' })
  const host = mockHost({ settings: { statusBarSeconds: 0, orcaPath: '/nonexistent/orca' } })
  const worker = await mountWorker(main, { host, commands: ['board.open'] })
  try {
    const change = { target, section: 'runtime' as const, layer: 'L3' as const, value: 'claude-code', expected: '' }
    const saved = await worker.request('board.setModel', change)
    assert.deepEqual(saved.layers.L3, { local: 'claude-code', team: '' })
    assert.deepEqual(saved.layers.L3a, { local: '', team: '' })
    assert.deepEqual((await worker.request('board.models', { target })).layers, saved.layers)
    await assert.rejects(worker.request('board.setModel', change), /바뀌었어요/)
    assert.equal(await readFile(local, 'utf8'), models + '\n[runtime.layers]\nrunner = "claude-code"\n')
    const reset = await worker.request('board.setModel', { ...change, value: '', expected: 'claude-code' })
    assert.equal(reset.layers.L3.local, '')
    assert.equal(await readFile(profile, 'utf8'), team)
    assert.equal((await stat(local)).mode & 0o777, 0o600)
  } finally {
    await worker.deactivate()
    await rm(dir, { recursive: true, force: true })
  }
})
