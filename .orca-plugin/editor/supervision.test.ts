import { assert, test } from 'orca/testing'
import type { MessageRow, RunnerSection } from '../src/supervision'
import { parseConfig, refreshSeconds } from './config'
import type { GateRow } from '../src/model'
import { messageHead, openMessages, runnerName, selectedRunner, waitingCount } from './supervision'

function message(over: Partial<MessageRow> = {}): MessageRow {
  return { id: 'msg-0001', direction: 'up', type: 'question', subject: null, body: '', createdAt: null, outcome: null, flag: null, ...over }
}

function runner(over: Partial<RunnerSection> = {}): RunnerSection {
  return {
    taskId: 'task-0001', item: 'W-0001', title: '완료 버튼 문구', taskStage: 'run', work: null, workNote: null,
    health: 'working', agent: null, liveness: 'live', terminal: null, terminalNote: null,
    ledger: { rows: [], total: 0, note: null }, messages: { rows: [], total: 0, note: null }, gates: [], gatesNote: null,
    ...over
  }
}

test('the board file opens the supervision view in sections unless it asks for tabs', () => {
  const sections = parseConfig('{"view":"supervision","project":"todo-app"}').config
  assert.equal(sections.view, 'supervision')
  assert.equal(sections.supervisionLayout, 'sections')
  assert.equal(refreshSeconds(sections, 'supervision'), 15)
  assert.equal(parseConfig('{"view":"supervision","supervisionLayout":"tabs"}').config.supervisionLayout, 'tabs')
  assert.equal(parseConfig('{"view":"supervision","supervisionLayout":"grid"}').config.supervisionLayout, 'sections')
  // 기존 파일의 시작 보기는 그대로다.
  assert.equal(parseConfig('{"view":"layers"}').config.view, 'layers')
  assert.equal(parseConfig('{"run":"run_a"}').config.view, 'run')
})

test('the tab view keeps the chosen runner and returns to the first one when it is gone', () => {
  const runners = [runner(), runner({ taskId: 'task-0002', item: null })]
  assert.equal(selectedRunner(runners, 'task-0002'), runners[1])
  assert.equal(selectedRunner(runners, 'task-0009'), runners[0])
  assert.equal(selectedRunner(runners, null), runners[0])
  assert.equal(selectedRunner([], 'task-0001'), null)
  assert.equal(runnerName(runners[0]), 'W-0001')
  assert.equal(runnerName(runners[1]), 'task-0002')
})

test('a message head names its direction and kind, and open messages are counted for the tab', () => {
  assert.equal(messageHead(message()), '러너 → 감독 · 질문')
  assert.equal(messageHead(message({ type: 'done', outcome: 'succeeded' })), '러너 → 감독 · 완료 보고 · succeeded')
  assert.equal(messageHead(message({ direction: 'down', type: 'reply' })), '감독 → 러너 · 답')
  assert.equal(messageHead(message({ direction: 'down', type: 'message', subject: 'COMMENTS' })), '감독 → 러너 · 후속 메시지 (COMMENTS)')
  const rows = [message({ flag: 'waiting' }), message({ flag: 'answered' }), message({ type: 'done', flag: 'unhandled' }), message({ direction: 'down', type: 'reply' })]
  assert.equal(openMessages(runner({ messages: { rows, total: 4, note: null } })), 2)
  // 워커 질문은 게이트와 메시지에 함께 있으므로 탭의 대기 수는 둘을 더하지 않는다.
  const gate: GateRow = { id: 'gate-0001', taskId: 'task-0001', item: 'W-0001', question: 'decision W-0001 D-1 문구', options: [], createdAt: null }
  assert.equal(waitingCount(runner({ gates: [gate], messages: { rows, total: 4, note: null } })), 1)
  assert.equal(waitingCount(runner({ messages: { rows, total: 4, note: null } })), 2)
  assert.equal(waitingCount(runner()), 0)
})
