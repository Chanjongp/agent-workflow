// 계층별 모델 · effort 선택. 계층 카드에는 지금 값을, 계층 상세에는 선택 상자를 그린다.
// 고르면 바로 개인 파일(profile.local.toml)에 저장한다. 이미 돌고 있는 세션은 바뀌지 않는다.
import { LAYER_INFO, type Layer } from '../src/layers/schema'
import {
  choices, effective, LAYER_SLOTS, slotOf,
  type ModelChange, type ModelSettings, type Runtime, type Section
} from '../src/model-settings'
import { dataTable, h } from './ui'

/** 저장한 값이 언제 쓰이는지. 지금 돌고 있는 세션은 어느 계층이든 그대로다. */
const APPLIES: Record<Layer, string> = {
  L1: '새 설계 세션부터 적용돼요.',
  L2: '새 계획 세션부터 적용돼요.',
  L3: '다음에 띄우는 러너 워커부터 적용돼요. inline 러너는 감독 세션의 모델을 함께 써요.',
  L3a: '단계 역할 정의를 다시 만들어야 적용돼요. 대상 프로젝트에서 aw agents gen 을 실행하세요. change-review 는 다음 전달물 리뷰부터 바로 적용돼요.',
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

/** 계층 카드에 보일 첫 런타임의 값. L3a 는 deep / standard 모델만 보인다(전달물 리뷰는 상세에서). */
export function modelSummary(settings: ModelSettings | null, layer: Layer): string {
  if (!settings) return ''
  const runtime = settings.runtimes[0]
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

  async function change(layer: Layer, row: Row, input: ModelChange): Promise<void> {
    busy = true
    notes.set(layer, { text: '저장 중…', bad: false })
    rerender()
    try {
      saved(await save(input))
      notes.set(layer, {
        text: `저장했어요: ${row.label} · ${input.runtime} → ${input.value || '기본값'}. ${APPLIES[layer]}`,
        bad: false
      })
    } catch (e) {
      notes.set(layer, { text: e instanceof Error ? e.message : String(e), bad: true })
    } finally {
      busy = false
      rerender()
    }
  }

  function picker(settings: ModelSettings, layer: Layer, row: Row, runtime: Runtime): HTMLElement {
    const local = slotOf(settings, row.section, row.key, runtime)?.local ?? ''
    const select = h('select', {
      'aria-label': `${layer} ${row.label} · ${runtime}`,
      'data-focus': `model:${row.section}.${row.key}.${runtime}`
    }, ...choices(settings, row.section, row.key, runtime).map((c) => h('option', { value: c.value }, c.label))) as HTMLSelectElement
    select.value = local
    select.disabled = settings.locked !== ''
    select.addEventListener('change', () => {
      // 저장하는 동안 고른 값은 받지 않는다. 같은 파일을 두 번 겹쳐 쓰지 않기 위해서다.
      if (busy) {
        select.value = local
        return
      }
      void change(layer, row, { section: row.section, key: row.key, runtime, value: select.value, expected: local })
    })
    return select
  }

  function panel(layer: Layer): HTMLElement {
    const { settings, error } = current()
    const name = LAYER_INFO.find(({ k }) => k === layer)?.name ?? layer
    const head = h('div', { class: 'lbar' }, h('h3', {}, '모델 · effort'),
      h('span', { class: 'muted' }, '고르면 개인 설정에 바로 저장해요. 지금 돌고 있는 세션은 그대로예요.'))
    if (!settings) {
      return h('section', { class: 'models', 'aria-label': `${name} 모델 · effort` }, head,
        h('p', { class: error ? 'bad-text' : 'muted' }, error ? `모델 설정을 읽지 못했어요. ${error}` : '불러오는 중…'))
    }
    const columns = ['항목', ...settings.runtimes.map((rt, i) => settings.runtimes.length > 1 && i === 0 ? `${rt} · 기본 런타임` : rt)]
    const rows = rowsOf(layer).map((row) => [
      h('span', { class: 'mrow' }, row.label, row.hint ? h('small', {}, row.hint) : null),
      ...settings.runtimes.map((rt) => picker(settings, layer, row, rt))
    ])
    const table = dataTable(`${name} 모델 · effort`, columns, rows)
    table.setAttribute('aria-busy', String(busy))
    const note = notes.get(layer)
    const catalogNotes = settings.runtimes.map((rt) => settings.catalogs[rt].note).filter(Boolean)
    const warn = effortWithoutModel(settings, layer)
    return h('section', { class: 'models', 'aria-label': `${name} 모델 · effort` }, head,
      settings.locked ? h('p', { class: 'warning' }, settings.locked) : null,
      table,
      h('ul', { class: 'mnotes' },
        note ? h('li', { class: note.bad ? 'bad-text' : 'saved', role: note.bad ? 'alert' : 'status' }, note.text) : null,
        ...warn.map((rt) => h('li', { class: 'warning' },
          `${rt}: effort 만 정했어요. Orca 에서 새 세션이나 워커를 띄우려면 모델도 고르세요.`)),
        ...catalogNotes.map((text) => h('li', {}, text)),
        note && !note.bad ? null : h('li', {}, APPLIES[layer]),
        settings.file ? h('li', {}, '개인 설정 파일 ', h('span', { class: 'mono' }, settings.file)) : null))
  }

  return { panel, summary: (layer: Layer) => modelSummary(current().settings, layer) }
}

export type ModelControls = ReturnType<typeof modelControls>
