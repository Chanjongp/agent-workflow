import { assert, test } from 'orca/testing'
import { buildSettings } from '../src/model-settings'
import { effortWithoutModel, modelSummary, rowsOf } from './models'

const team = '[runtime]\ntargets = ["codex", "claude-code"]\n'
const local = `[models]
deep = { codex = "cx-large" }
runner = { codex = "cx-mid", claude-code = "sonnet" }
[efforts]
runner = { codex = "medium" }
supervisor = { claude-code = "high" }
`

test('cards show the first runtime and L3a lists both role tiers', () => {
  const settings = buildSettings({ file: '/p/profile.local.toml', team, local, codexCache: null })
  assert.equal(modelSummary(settings, 'L3'), 'cx-mid · medium')
  assert.equal(modelSummary(settings, 'L1'), '기본 모델')
  assert.equal(modelSummary(settings, 'L3a'), 'cx-large / 기본')
  assert.equal(modelSummary(null, 'L3'), '')
  assert.equal(modelSummary(buildSettings({ file: '', team: '[runtime]\ntargets = ["codex"]',
    local: local + '[runtime.layers]\nrunner = "claude-code"', codexCache: null }), 'L3'), '')
  assert.deepEqual(rowsOf('L3a').map((r) => `${r.section}.${r.key}`), [
    'models.deep', 'models.standard', 'models.change-review',
    'efforts.analyze', 'efforts.implement', 'efforts.review', 'efforts.ship', 'efforts.verify', 'efforts.change-review'
  ])
  assert.deepEqual(rowsOf('L4').map((r) => r.label), ['모델', 'effort'])
})

test('an effort without a model is pointed out for session layers only', () => {
  const settings = buildSettings({ file: '/p/profile.local.toml', team, local, codexCache: null })
  assert.deepEqual(effortWithoutModel(settings, 'L4'), ['claude-code'])
  assert.deepEqual(effortWithoutModel(settings, 'L3'), [])
  assert.deepEqual(effortWithoutModel(settings, 'L3a'), [])
})

test('cards follow the selected runtime for both sessions and roles', () => {
  const settings = buildSettings({ file: '/p/profile.local.toml', team: team + '[runtime.layers]\nrole = "claude-code"\n',
    local: local + '[runtime.layers]\nrunner = "claude-code"\n[models.standard]\nclaude-code = "opus"\n', codexCache: null })
  assert.equal(modelSummary(settings, 'L3'), 'sonnet')
  assert.equal(modelSummary(settings, 'L3a'), '기본 / opus')
  assert.equal(modelSummary(settings, 'L4'), '기본 모델')
})
