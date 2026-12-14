import { plugin } from 'orca'
import { assert, mockHost, mount, test } from 'orca/testing'
import { gateDecisionInput } from './gates'

test('Orca accepts YES without a reason, NO with a reason and OTHERS with a direct answer', async () => {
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
    await plugin.request('board.gateDecision', { ...gateDecisionInput(run, gate, 'others', '화면에 안내를 추가해 주세요.'), target })
    assert.deepEqual(received, [
      { run, gate, answer: 'yes', target },
      { run, gate, answer: 'no', reason, target },
      { run, gate, answer: 'others', reason: '화면에 안내를 추가해 주세요.', target }
    ])
  } finally {
    await panel.unmount()
  }
})
