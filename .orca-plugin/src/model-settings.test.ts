import { assert, test } from 'orca/testing'
import {
  buildSettings, changeError, choices, codexCatalog, layerRuntime, parseChange, readTargets, readValues,
  runtimeChoices, setLayerRuntime, setValue
} from './model-settings'
import { LAYERS } from './layers/schema'

// 연결 절차가 만드는 개인 파일 꼴(profile-draft.md): 한 줄 표에 런타임별 값.
const LOCAL = `[models]
design = { codex = "cx-large" }
runner = { codex = "cx-mid" }

[efforts]
design = { codex = "xhigh" } # 설계는 깊게
runner = { codex = "medium" }
`

const CACHE = JSON.stringify({
  models: [
    { slug: 'cx-mid', visibility: 'list', priority: 2, supported_reasoning_levels: [{ effort: 'low' }, { effort: 'medium' }, { effort: 'ultra' }] },
    { slug: 'cx-large', visibility: 'list', priority: 1, supported_reasoning_levels: [{ effort: 'medium' }, { effort: 'max' }] },
    { slug: 'cx-hidden', visibility: 'hide', priority: 0, supported_reasoning_levels: [{ effort: 'low' }] },
    { slug: 'bad name', visibility: 'list', priority: 3 }
  ]
})

test('reads every table form and skips multi-line strings and arrays', () => {
  const team = [
    'version = 1',
    '[runtime]',
    'targets = ["codex", "claude-code"]',
    '[commands]',
    "worktree_create = '''",
    '[models]',
    'design = { codex = "inside-a-string" }',
    "'''",
    '[routes.risk_paths]',
    'schema = [',
    '  "[models]",',
    ']',
    '[models.deep]',
    '"claude-code" = "opus"',
    '[models]',
    'record.codex = \'cx-mid\'',
    '[[checks]]',
    'design = { codex = "in-an-array-table" }'
  ].join('\n')
  assert.deepEqual(readValues(team), { 'models.deep.claude-code': 'opus', 'models.record.codex': 'cx-mid' })
  assert.deepEqual(readTargets(team), ['codex', 'claude-code'])
  assert.deepEqual(readValues(LOCAL)['efforts.design.codex'], 'xhigh')
  assert.equal(readTargets(LOCAL), null)
})

test('changes one runtime in a one-line table and keeps comments and other lines', () => {
  const raised = setValue(LOCAL, 'efforts', 'design', 'codex', 'max')
  assert.equal(raised, LOCAL.replace('design = { codex = "xhigh" } # 설계는 깊게', 'design = { codex = "max" } # 설계는 깊게'))

  const both = setValue(LOCAL, 'models', 'runner', 'claude-code', 'sonnet')
  assert.match(both, /^runner = \{ codex = "cx-mid", claude-code = "sonnet" \}$/m)
  assert.deepEqual(readValues(setValue(both, 'models', 'runner', 'codex', '')), {
    'models.design.codex': 'cx-large',
    'models.runner.claude-code': 'sonnet',
    'efforts.design.codex': 'xhigh',
    'efforts.runner.codex': 'medium'
  })

  // 마지막 런타임을 지우면 줄을 지운다. 없는 값을 지우면 원문 그대로다.
  const removed = setValue(LOCAL, 'models', 'design', 'codex', '')
  assert.equal(removed.includes('design = { codex = "cx-large" }'), false)
  assert.equal(removed.startsWith('[models]\nrunner = '), true)
  assert.equal(setValue(LOCAL, 'models', 'plan', 'codex', ''), LOCAL)
})

test('adds a key under its table, a new table at the end, or a line in a sub-table', () => {
  const plan = setValue(LOCAL, 'models', 'plan', 'codex', 'cx-large')
  assert.equal(plan, LOCAL.replace('runner = { codex = "cx-mid" }\n', 'runner = { codex = "cx-mid" }\nplan = { codex = "cx-large" }\n'))

  assert.equal(setValue('', 'efforts', 'ship', 'claude-code', 'low'), '[efforts]\nship = { claude-code = "low" }\n')
  assert.equal(setValue('[limits]\nsplit_files = 8\n', 'models', 'deep', 'claude-code', 'opus'),
    '[limits]\nsplit_files = 8\n\n[models]\ndeep = { claude-code = "opus" }\n')

  const sub = '[models.deep]\ncodex = "cx-mid"\n\n# 다음 표\n[limits]\nsplit_files = 8\n'
  assert.equal(setValue(sub, 'models', 'deep', 'claude-code', 'opus'),
    '[models.deep]\ncodex = "cx-mid"\nclaude-code = "opus"\n\n# 다음 표\n[limits]\nsplit_files = 8\n')
  assert.equal(setValue(sub, 'models', 'deep', 'codex', 'cx-large'), sub.replace('cx-mid', 'cx-large'))

  const crlf = LOCAL.replace(/\n/g, '\r\n')
  assert.equal(setValue(crlf, 'efforts', 'runner', 'codex', 'high'), crlf.replace('codex = "medium"', 'codex = "high"'))
})

test('refuses forms it cannot change safely', () => {
  for (const text of [
    'models.design.codex = "cx-mid"\n',
    '[models]\ndesign = 3\n',
    '[models]\ndesign = { codex = "a" }\ndesign.claude-code = "opus"\n',
    '[models]\ndesign = """\nx\n"""\n'
  ]) {
    assert.throws(() => setValue(text, 'models', 'design', 'codex', 'cx-mid'), /직접 고치세요/)
  }
  assert.throws(() => setValue(LOCAL, 'models', 'design', 'codex', 'a" = 1'), /이름 꼴/)
})

test('lists Codex models from its cache in priority order with their own efforts', () => {
  const catalog = codexCatalog(CACHE)
  assert.deepEqual(catalog.models, [
    { value: 'cx-large', efforts: ['medium', 'max'] },
    { value: 'cx-mid', efforts: ['low', 'medium', 'ultra'] }
  ])
  assert.deepEqual(catalog.efforts, ['medium', 'max', 'low', 'ultra'])
  assert.equal(catalog.note, '')
  assert.match(codexCatalog(null).note, /models_cache/)
  assert.match(codexCatalog('not json').note, /models_cache/)
})

test('the first choice falls back to the team value and efforts follow the chosen model', () => {
  const team = '[runtime]\ntargets = ["codex", "claude-code"]\n[models]\nrecord = { codex = "cx-mid" }\n'
  const local = LOCAL.replace('runner = { codex = "cx-mid" }', 'runner = { codex = "cx-mid" }\nplan = { codex = "retired-model" }')
  const settings = buildSettings({ file: '/p/profile.local.toml', team, local, codexCache: CACHE })
  assert.deepEqual(settings.runtimes, ['codex', 'claude-code'])
  assert.equal(settings.locked, '')

  assert.deepEqual(choices(settings, 'models', 'record', 'codex').map((c) => c.label),
    ['팀 설정 · cx-mid', 'cx-large', 'cx-mid'])
  assert.deepEqual(choices(settings, 'models', 'plan', 'codex').map((c) => c.label),
    ['codex 기본값', 'cx-large', 'cx-mid', 'retired-model (목록 밖)'])
  assert.deepEqual(choices(settings, 'models', 'design', 'claude-code').map((c) => c.value),
    ['', 'opus', 'sonnet', 'haiku', 'fable', 'opusplan'])
  // design 모델이 cx-large 이므로 그 모델이 받는 effort 만 보이고, 지금 값(xhigh)은 목록 밖으로 남는다.
  assert.deepEqual(choices(settings, 'efforts', 'design', 'codex').map((c) => c.label),
    ['codex 기본값', 'medium', 'max', 'xhigh (목록 밖)'])
  assert.deepEqual(choices(settings, 'efforts', 'plan', 'codex').map((c) => c.value),
    ['', 'medium', 'max', 'low', 'ultra'])
  assert.deepEqual(choices(settings, 'efforts', 'analyze', 'claude-code').map((c) => c.value),
    ['', 'low', 'medium', 'high', 'xhigh', 'max'])
})

test('a change must match what the board saw and what the lists offer', () => {
  const settings = buildSettings({ file: '/p/profile.local.toml', team: '[runtime]\ntargets = ["codex"]\n', local: LOCAL, codexCache: CACHE })
  const change = { section: 'efforts' as const, key: 'runner', runtime: 'codex' as const, value: 'ultra', expected: 'medium' }
  assert.equal(changeError(settings, change), null)
  assert.equal(changeError(settings, { ...change, value: '' }), null)
  assert.match(changeError(settings, { ...change, expected: 'low' }) ?? '', /바뀌었어요/)
  assert.match(changeError(settings, { ...change, value: 'max' }) ?? '', /목록에 없는/)
  assert.match(changeError(settings, { ...change, runtime: 'claude-code' }) ?? '', /runtime\.targets/)
  assert.match(changeError({ ...settings, locked: 'profile 경로' }, change) ?? '', /profile 경로/)

  assert.deepEqual(parseChange({ ...change, target: { profile: '/p' } }), change)
  assert.equal(parseChange({ ...change, key: 'guard' }), null)
  assert.equal(parseChange({ ...change, section: 'limits' }), null)
  assert.equal(parseChange({ ...change, runtime: 'other' }), null)
  assert.equal(parseChange({ ...change, expected: undefined }), null)
})

test('a missing team profile locks the choices', () => {
  const settings = buildSettings({ file: '/p/profile.local.toml', team: null, local: null, codexCache: null })
  assert.match(settings.locked, /\/p\/profile\.toml/)
  assert.deepEqual(settings.runtimes, ['claude-code'])
})

test('all six layer runtimes inherit independently, with a reset to the team or first target', () => {
  const team = '[runtime]\ntargets = ["codex", "claude-code"]\n[runtime.layers]\nrunner = "claude-code"\n'
  const settings = (local: string) => buildSettings({ file: '/p/profile.local.toml', team, local, codexCache: CACHE })
  let local = LOCAL
  const keys = ['design', 'plan', 'runner', 'role', 'supervisor', 'record']
  for (const [index, layer] of LAYERS.entries()) {
    const expected = layer === 'L3' ? 'claude-code' : 'codex'
    const next = layer === 'L3' ? 'codex' : 'claude-code'
    assert.equal(layerRuntime(settings(local), layer), expected)
    local = setLayerRuntime(local, layer, next)
    assert.equal(readValues(local)[`runtime.layers.${keys[index]}`], next)
    assert.equal(layerRuntime(settings(local), layer), next)
    assert.equal(layerRuntime(settings(setLayerRuntime(local, layer, '')), layer), expected)
  }
  assert.equal(local.startsWith(LOCAL), true)
  assert.deepEqual(LAYERS.map((l) => layerRuntime(settings(local), l)),
    ['claude-code', 'claude-code', 'codex', 'claude-code', 'claude-code', 'claude-code'])
  assert.deepEqual(runtimeChoices(settings(local), 'L1').map((c) => c.value), ['', 'codex', 'claude-code'])
})

test('reads multi-line targets with comments and keeps the target order when saving', () => {
  const local = '[runtime]\ntargets = [ # 설치 순서\n  "codex",\n  "claude-code", # 둘째\n]\n'
  assert.deepEqual(readTargets(local), ['codex', 'claude-code'])
  assert.equal(setLayerRuntime(local, 'L1', 'claude-code'), local + 'layers = { design = "claude-code" }\n')
  const settings = buildSettings({ file: '', team: '[runtime]\ntargets = []', local: null, codexCache: null })
  assert.match(settings.locked, /runtime.targets/)
  assert.equal(layerRuntime(settings, 'L1'), undefined)
})

test('runtime changes keep targets, comments, other keys and reject stale or unavailable choices', () => {
  const team = '[runtime]\ntargets = ["codex", "claude-code"]\n'
  const local = '[runtime]\ntargets = ["codex"]\nlayers = { plan = "codex", runner = "codex" } # 설정\n'
  const settings = buildSettings({ file: '/p/profile.local.toml', team, local, codexCache: null })
  const input = { section: 'runtime' as const, layer: 'L3' as const, expected: 'codex', value: '' }
  assert.deepEqual(parseChange(input), input)
  assert.equal(parseChange({ ...input, layer: 'targets' }), null)
  assert.equal(changeError(settings, input), null)
  assert.match(changeError(settings, { ...input, expected: '' }) ?? '', /바뀌었어요/)
  assert.match(changeError(settings, { ...input, value: 'claude-code' }) ?? '', /runtime.targets/)
  assert.equal(setLayerRuntime(local, 'L3', ''), local.replace(', runner = "codex"', ''))
  assert.equal(setLayerRuntime('[runtime]\nlayers.plan = "codex"\n', 'L3', 'claude-code'),
    '[runtime]\nlayers.plan = "codex"\nlayers.runner = "claude-code"\n')
  assert.throws(() => setLayerRuntime(local, 'L2', 'bogus'), /지원하지 않는/)
  assert.throws(() => setLayerRuntime('[runtime]\nlayers = 1\n', 'L3', 'codex'), /직접 고치세요/)
})
