// 계층별 런타임 · 모델 · effort 선택. 계층 카드에는 지금 값을, 계층 상세에는 선택 상자를 그린다.
// 고르면 바로 개인 파일(profile.local.toml)에 저장한다. 이미 돌고 있는 세션은 바뀌지 않는다.
import { LAYER_INFO, type Layer } from '../src/layers/schema'
import {
  choices, effective, layerRuntime, LAYER_SLOTS, RUNTIME_NAMES, runtimeChoices, slotOf,
  type Choice, type ModelChange, type ModelSettings, type Runtime, type Section
} from '../src/model-settings'
import { dataTable, h } from './ui'

/** 저장한 값이 언제 쓰이는지. 지금 돌고 있는 세션은 어느 계층이든 그대로다. */
const APPLIES: Record<Layer, string> = {
  L1: '새 설계 세션부터 적용돼요.',
  L2: '새 계획 세션부터 적용돼요.',
  L3: '다음에 띄우는 러너 워커부터 적용돼요. inline 러너는 감독 세션의 모델을 함께 써요.',
  L3a: '새 단계 역할부터 적용돼요. 역할 모델이나 effort를 바꾸면 해당 런타임의 역할 정의를 다시 만드세요. 전달물 리뷰는 change_review.runtime을 따라요.',
  L4: '새 감독 세션이나 감독 인계부터 적용돼요.',
  L5: '새 기록 세션부터 적용돼요.'
}

const TIER_HINT: Record<string, string> = {
  deep: 'analyze · implement · 첫 리뷰',
  standard: 'ship · verify · 재리뷰',
  'change-review': 'PR 전달물 리뷰. 비우면 claude-opus-5-5 · medium'
}

interface Row {
  section: Section
  key: string
  label: string
  hint?: string
}

export function rowsOf(layer: Layer): Row[] {
  const { models, efforts } = LAYER_SLOTS[layer]
  if (layer !== 'L3a') {
    return [
      { section: 'models', key: models[0], label: '모델' },
      { section: 'efforts', key: efforts[0], label: 'effort' }
    ]
  }
  return [
    ...models.map((key): Row => ({ section: 'models', key, label: `모델 · ${key}`, hint: TIER_HINT[key] })),
    ...efforts.map((key): Row => ({ section: 'efforts', key, label: `effort · ${key}` }))
  ]
}

/** 계층 카드에 보일 기본 런타임의 값. L3a 는 deep / standard 모델만 보인다(전달물 리뷰는 상세에서). */
export function modelSummary(settings: ModelSettings | null, layer: Layer): string {
  if (!settings || settings.locked) return ''
  const runtime = layerRuntime(settings, layer)
  if (!runtime) return ''
  const { models, efforts } = LAYER_SLOTS[layer]
  if (layer === 'L3a') {
    return models.slice(0, 2).map((k) => effective(settings, 'models', k, runtime) || '기본').join(' / ')
  }
  const model = effective(settings, 'models', models[0], runtime) || '기본 모델'
  const effort = effective(settings, 'efforts', efforts[0], runtime)
  return effort ? `${model} · ${effort}` : model
}

/** Orca 는 모델 없이 effort 만으로 워커 · 세션을 띄우지 않는다. 그런 런타임을 알린다. */
export function effortWithoutModel(settings: ModelSettings, layer: Layer): Runtime[] {
  if (layer === 'L3a') return []
  const { models, efforts } = LAYER_SLOTS[layer]
  return settings.runtimes.filter((rt) =>
    effective(settings, 'efforts', efforts[0], rt) !== '' && effective(settings, 'models', models[0], rt) === '')
}

export function modelControls(
  save: (change: ModelChange) => Promise<ModelSettings>,
  current: () => { settings: ModelSettings | null; error: string | null },
  saved: (settings: ModelSettings) => void,
  rerender: () => void
) {
  let busy = false
  const notes = new Map<Layer, { text: string; bad: boolean }>()

  async function change(layer: Layer, input: ModelChange): Promise<void> {
    busy = true
    notes.set(layer, { text: '저장 중…', bad: false })
    rerender()
    try {
      const next = await save(input)
      saved(next)
      notes.set(layer, {
        text: `개인 설정을 저장했어요. ${APPLIES[layer]}`,
        bad: false
      })
    } catch (e) {
      notes.set(layer, { text: e instanceof Error ? e.message : String(e), bad: true })
    } finally {
      busy = false
      rerender()
    }
  }

  function picker(settings: ModelSettings, layer: Layer, label: string, options: Choice[], input: ModelChange): HTMLElement {
    const focus = input.section === 'runtime' ? `runtime:${layer}` : `model:${input.section}.${input.key}.${input.runtime}`
    const select = h('select', { 'aria-label': `${layer} ${label}`, 'data-focus': focus },
      ...options.map((c) => h('option', { value: c.value }, c.label))) as HTMLSelectElement
    select.value = input.expected
    select.disabled = settings.locked !== ''
    select.addEventListener('change', () => {
      // 저장하는 동안 고른 값은 받지 않는다. 같은 파일을 두 번 겹쳐 쓰지 않기 위해서다.
      if (busy) {
        select.value = input.expected
        return
      }
      void change(layer, { ...input, value: select.value })
    })
    return select
  }

  function panel(layer: Layer): HTMLElement {
    const { settings, error } = current()
    const name = LAYER_INFO.find(({ k }) => k === layer)?.name ?? layer
    const head = h('div', { class: 'lbar' }, h('h3', {}, '런타임 · 모델 · effort'),
      h('span', { class: 'muted' }, '고르면 개인 설정에 바로 저장해요. 지금 돌고 있는 세션은 그대로예요.'))
    if (!settings) {
      return h('section', { class: 'models', 'aria-label': `${name} 런타임 · 모델 · effort` }, head,
        h('p', { class: error ? 'bad-text' : 'muted' }, error ? `모델 설정을 읽지 못했어요. ${error}` : '불러오는 중…'))
    }
    const active = layerRuntime(settings, layer)
    const { local } = settings.layers[layer]
    const runtimePicker = picker(settings, layer, '기본 런타임', runtimeChoices(settings, layer),
      { section: 'runtime', layer, expected: local, value: '' })
    const columns = ['항목', ...settings.runtimes.map((rt) => RUNTIME_NAMES[rt] + (rt === active ? ' · 기본' : ''))]
    const rows = rowsOf(layer).map((row) => [
      h('span', { class: 'mrow' }, row.label, row.hint ? h('small', {}, row.hint) : null),
      ...settings.runtimes.map((runtime) => picker(settings, layer, `${row.label} · ${RUNTIME_NAMES[runtime]}`,
        choices(settings, row.section, row.key, runtime), { section: row.section, key: row.key, runtime,
          expected: slotOf(settings, row.section, row.key, runtime)?.local ?? '', value: '' }))
    ])
    const table = dataTable(`${name} 모델 · effort`, columns, rows)
    table.setAttribute('aria-busy', String(busy))
    const note = notes.get(layer)
    const catalogNotes = settings.runtimes.map((rt) => settings.catalogs[rt].note).filter(Boolean)
    const warn = effortWithoutModel(settings, layer)
    return h('section', { class: 'models', 'aria-label': `${name} 런타임 · 모델 · effort` }, head,
      settings.locked ? h('p', { class: 'warning' }, settings.locked) : null,
      h('label', { class: 'runtime-picker' }, '기본 런타임', runtimePicker),
      !active && !settings.locked ? h('p', { class: 'warning' }, '설치 목록에 없는 런타임이에요. 다시 선택하세요.') : null,
      !settings.locked && settings.runtimes.length === 1 ? h('p', { class: 'muted' },
        '두 런타임을 전환하려면 프로젝트의 runtime.targets에 claude-code와 codex를 모두 연결하세요.') : null,
      table,
      h('ul', { class: 'mnotes' },
        note ? h('li', { class: note.bad ? 'bad-text' : 'saved', role: note.bad ? 'alert' : 'status' }, note.text) : null,
        ...warn.map((rt) => h('li', { class: 'warning' },
          `${rt}: effort 만 정했어요. Orca 에서 새 세션이나 워커를 띄우려면 모델도 고르세요.`)),
        ...catalogNotes.map((text) => h('li', {}, text)),
        note && !note.bad ? null : h('li', {}, APPLIES[layer]),
        settings.file ? h('li', {}, '개인 설정 파일 ', h('span', { class: 'mono' }, settings.file)) : null))
  }

  function runtimeName(layer: Layer): string {
    const { settings } = current()
    if (!settings || settings.locked) return ''
    const rt = layerRuntime(settings, layer)
    return rt ? RUNTIME_NAMES[rt] : '런타임 확인 필요'
  }

  return { panel, runtimeName, summary: (layer: Layer) => modelSummary(current().settings, layer) }
}

export type ModelControls = ReturnType<typeof modelControls>
