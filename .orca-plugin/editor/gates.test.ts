import { plugin } from 'orca'
import { assert, mockHost, mount, test } from 'orca/testing'
import { gateDecisionInput } from './gates'

test('Orca accepts YES without a reason field and NO with the entered reason', async () => {
  const received: unknown[] = []
  const host = mockHost({ requests: {
    'board.gateDecision': (input) => {
      received.push(input)
      return { status: 'queued' }
    }
  } })
  const panel = await mount(() => null, { host })
  try {
    const run = 'run_test'
    const gate = 'gate_test'
    const target = { project: 'todo-app' }
    const reason = '다음 점검까지 보류해 주세요.'
    await plugin.request('board.gateDecision', { ...gateDecisionInput(run, gate, 'yes'), target })
    await plugin.request('board.gateDecision', { ...gateDecisionInput(run, gate, 'no', reason), target })
    assert.deepEqual(received, [
      { run, gate, answer: 'yes', target },
      { run, gate, answer: 'no', reason, target }
    ])
  } finally {
    await panel.unmount()
  }
})
