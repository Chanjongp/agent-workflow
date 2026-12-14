import { assert, test } from 'orca/testing'
import { mkdtemp, readFile, rm, stat } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { isAllowed } from './cli'
import { gateChoices } from './gate-choices'
import { submitGateDecision } from './gate-decisions'
import type { Exec } from './model'
import type { Target } from './target'

const run = 'run_test'
const gate = 'gate_test'

function fixture(directory: string, sent: string[][], objective = 'aw:todo-app 작업', status = 'pending') {
  const target: Target = { project: 'todo-app', stateDir: directory, specsDir: directory, repo: '',
    orchestrator: 'orca', profiles: [], notes: [] }
  const exec: Exec = async (args) => {
    assert.equal(isAllowed(args), true)
    if (args[1] === 'run-show') return { run: { id: run, objective, legacy: 0 } }
    if (args[1] === 'gate-list') return { gates: [{ id: gate, run_id: run, status,
      question: 'approval 12 approval 계획을 승인할까요?', options: '["approve","revise-plan","hold"]' }] }
    sent.push([...args])
    return {}
  }
  return { target, exec }
}

test('records NO with its reason once and only wakes the selected Run', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-decisions-'))
  try {
    const sent: string[][] = []
    const { exec, target } = fixture(dir, sent)
    const draft = { run, gate, answer: 'no' as const, reason: '  빈 목록 정책을 명시해 주세요.  ' }
    assert.deepEqual(await submitGateDecision(exec, target, draft), { status: 'notified' })
    assert.deepEqual(await submitGateDecision(exec, target, { run, gate, answer: 'yes' }), { status: 'already-queued' })
    assert.equal(sent.length, 1)
    assert.equal(sent[0]?.includes(`run:${run}`), true)
    assert.equal(sent[0]?.some((arg) => arg.includes('빈 목록')), false)
    const path = join(dir, 'board-decisions', run, `${gate}.json`)
    const receipt = JSON.parse(await readFile(path, 'utf8'))
    assert.equal(receipt.choice, 'revise-plan')
    assert.equal(receipt.reason, '빈 목록 정책을 명시해 주세요.')
    const info = await stat(path)
    assert.equal('mode' in info && typeof info.mode === 'number' ? info.mode & 0o777 : null, 0o600)
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('refuses another project, a closed gate and NO without a reason', async () => {
  const sent: string[][] = []
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-decisions-'))
  try {
    const yes = { run, gate, answer: 'yes' as const }
    const other = fixture(dir, sent, 'aw:other 작업')
    await assert.rejects(submitGateDecision(other.exec, other.target, yes), /보드 프로젝트/)
    const closed = fixture(dir, sent, 'aw:todo-app 작업', 'resolved')
    await assert.rejects(submitGateDecision(closed.exec, closed.target, yes), /이미 처리/)
    await assert.rejects(submitGateDecision(closed.exec, closed.target, { ...yes, answer: 'no' }), /사유/)
    assert.deepEqual(sent, [])
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('keeps YES available to gates if waking the supervisor fails', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-decisions-'))
  try {
    const { exec, target } = fixture(dir, [])
    const failed: Exec = async (args) => {
      if (args[1] === 'send') throw new Error('supervisor unavailable')
      return exec(args)
    }
    assert.deepEqual(await submitGateDecision(failed, target, { run, gate, answer: 'yes' }), { status: 'queued' })
    const receipt = JSON.parse(await readFile(join(dir, 'board-decisions', run, `${gate}.json`), 'utf8'))
    assert.equal(receipt.choice, 'approve')
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('OTHERS stores the direct answer separately from NO and never sends the text in the notice', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-decisions-'))
  try {
    const sent: string[][] = []
    const { exec, target } = fixture(dir, sent)
    const other = { run, gate, answer: 'others' as const }
    for (const reason of [undefined, '  ', 'x'.repeat(501), 'x\0']) {
      await assert.rejects(submitGateDecision(exec, target, { ...other, reason }), /답변/)
    }
    const reason = '  전달 전에 문구를 보여 주세요.  '
    await assert.rejects(submitGateDecision(exec, target, { ...other, reason, options: ['a', 'b'] }), /바뀌었어요/)
    assert.deepEqual(await submitGateDecision(exec, target, { ...other, reason }), { status: 'notified' })
    const path = join(dir, 'board-decisions', run, `${gate}.json`)
    const receipt = JSON.parse(await readFile(path, 'utf8'))
    assert.equal(receipt.choice, 'others')
    assert.equal(receipt.reason, reason.trim())
    assert.deepEqual(receipt.options, ['approve', 'revise-plan', 'hold'])
    assert.equal(sent.length, 1)
    assert.equal(sent[0].some((arg) => arg.includes(reason.trim())), false)
    assert.deepEqual(await submitGateDecision(exec, target, { ...other, reason: '새 답변' }), { status: 'already-queued' })
    assert.equal(JSON.parse(await readFile(path, 'utf8')).reason, reason.trim())
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

test('worker questions offer only OTHERS and reject unsupported actions or unknown gate kinds', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'aw-board-decisions-'))
  try {
    const options = ['짧은 안내', '상세 안내']
    const { exec, target } = fixture(dir, [])
    let kind = 'unknown'
    const ask: Exec = async (args) => args[1] === 'gate-list'
      ? { gates: [{ id: gate, run_id: run, status: 'pending', question: `${kind} W-1 analyze Q-1 문구`, options }] }
      : exec(args)
    const input = { run, gate, answer: 'others' as const, reason: '목록 아래에 한 줄만 표시', options }
    await assert.rejects(submitGateDecision(ask, target, input), /선택지/)
    for (kind of ['decision', 'review', 'design', 'input']) {
      assert.deepEqual(gateChoices(kind, options), { binary: null, worker: true })
      await assert.rejects(submitGateDecision(ask, target, { ...input, answer: 'yes' }), /선택지/)
    }
    assert.equal(gateChoices('input', []), null)
    assert.deepEqual(await submitGateDecision(ask, target, input), { status: 'notified' })
    const receipt = JSON.parse(await readFile(join(dir, 'board-decisions', run, `${gate}.json`), 'utf8'))
    assert.equal(receipt.kind, 'input')
    assert.equal(receipt.choice, 'others')
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})
