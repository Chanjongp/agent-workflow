import { assert, test } from 'orca/testing'
import { parseConfig, refreshSeconds } from './config'
import { LAYERS } from '../src/layers/schema'

test('old board files still open the same Run and a view switch uses its own interval', () => {
  const { config } = parseConfig('{"run":"run_a","project":"todo-app"}')
  assert.equal(config.view, 'run')
  assert.equal(config.run, 'run_a')
  assert.equal(config.layer, null)
  assert.equal(refreshSeconds(config, 'run'), 10)
  assert.equal(refreshSeconds(config, 'layers'), 30)
  assert.equal(refreshSeconds(parseConfig('{"refreshSeconds":3}').config, 'layers'), 5)
})

test('each layer can open directly and does not change the project', () => {
  for (const layer of LAYERS) {
    const { config } = parseConfig(JSON.stringify({ profile: '/p/profile.toml', layer }))
    assert.deepEqual(config.target, { profile: '/p/profile.toml' })
    assert.equal(config.layer, layer)
    assert.equal(config.view, 'layers')
  }
  assert.equal(parseConfig('{"view":"layers","layer":"L9"}').config.layer, null)
  assert.equal(parseConfig('{"view":"run","layer":"L3a"}').config.view, 'run')
})
