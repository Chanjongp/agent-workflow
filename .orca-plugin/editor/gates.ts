import { BOARD_REASON_MAX, gateChoices } from '../src/gate-choices'
import type { GateDecisionInput, GateDecisionResult } from '../src/gate-decisions'
import type { AwGate } from '../src/layers/schema'
import { h } from './ui'

export function gateDecisionInput(run: string, gate: string, answer: 'yes' | 'no', reason?: string): GateDecisionInput {
  // Orca는 값이 undefined인 필드가 있으면 워커에 요청을 보내기 전에 거부한다.
  return reason === undefined ? { run, gate, answer } : { run, gate, answer, reason }
}

export function gateControls(
  submit: (input: GateDecisionInput) => Promise<GateDecisionResult>,
  rerender: () => void,
  refresh: () => Promise<void>
) {
  const sending = new Set<string>()
  const errors = new Map<string, string>()
  const title = h('h2', { id: 'gate-reason-title' })
  const question = h('p', { class: 'muted' })
  const reason = h('textarea', {
    id: 'gate-reason', required: '', rows: '3', maxlength: String(BOARD_REASON_MAX)
  }) as HTMLTextAreaElement
  const feedback = h('p', { role: 'alert', class: 'bad-text gate-feedback' })
  const cancel = h('button', { type: 'button' }, '취소') as HTMLButtonElement
  const confirm = h('button', { type: 'submit', class: 'gate-no' }, 'NO 전달') as HTMLButtonElement
  const form = h('form', {}, title, question, h('label', { for: 'gate-reason' }, '사유'), reason, feedback,
    h('div', { class: 'gate-buttons' }, cancel, confirm))
  const dialog = h('dialog', { class: 'gate-dialog', 'aria-labelledby': title.id }, form) as HTMLDialogElement
  let editing: AwGate | null = null
  const keyOf = (g: AwGate) => `${g.run}:${g.id}`

  async function send(gate: AwGate, answer: 'yes' | 'no', text?: string): Promise<boolean> {
    if (!gate.run) return false
    const key = keyOf(gate)
    if (sending.has(key)) return false
    sending.add(key)
    errors.delete(key)
    rerender()
    try {
      await submit(gateDecisionInput(gate.run, gate.id, answer, text))
      await refresh()
      return true
    } catch (error) {
      errors.set(key, error instanceof Error ? error.message : String(error))
      return false
    } finally {
      sending.delete(key)
      rerender()
    }
  }

  cancel.addEventListener('click', () => dialog.close())
  dialog.addEventListener('close', () => {
    const key = editing && `${keyOf(editing)}:no`
    editing = null
    reason.value = ''
    Array.from(document.querySelectorAll<HTMLButtonElement>('[data-focus]'))
      .find((button) => button.dataset.focus === key)?.focus({ preventScroll: true })
  })
  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    const gate = editing
    const text = reason.value.trim()
    if (!gate || !text) {
      feedback.textContent = '사유를 적어 주세요.'
      reason.focus()
      return
    }
    feedback.textContent = ''
    confirm.disabled = true
    const sent = await send(gate, 'no', text)
    confirm.disabled = false
    if (editing !== gate) return
    if (sent) dialog.close()
    else feedback.textContent = errors.get(keyOf(gate)) ?? '판정을 전달하지 못했어요.'
  })

  function cell(gate: AwGate): HTMLElement {
    const label = h('span', {}, gate.question)
    const choices = gateChoices(gate.kind, gate.options ?? [])
    if (!choices || !gate.run) return label

    const key = keyOf(gate)
    const disabled = sending.has(key) || !!gate.decisionPending
    const yes = h('button', { type: 'button', class: 'gate-yes', title: choices.yesLabel,
      'aria-label': `YES · ${gate.item} ${choices.yesLabel}`, 'data-focus': `${key}:yes` }, 'YES') as HTMLButtonElement
    const no = h('button', { type: 'button', class: 'gate-no', title: choices.noLabel,
      'aria-label': `NO · ${gate.item} ${choices.noLabel}`, 'data-focus': `${key}:no` }, 'NO') as HTMLButtonElement
    yes.disabled = no.disabled = disabled
    yes.addEventListener('click', () => void send(gate, 'yes'))
    no.addEventListener('click', () => {
      editing = gate
      title.textContent = `${choices.noLabel} 사유`
      question.textContent = gate.question
      feedback.textContent = ''
      reason.value = ''
      dialog.showModal()
      reason.focus()
    })
    const error = errors.get(key)
    const status = sending.has(key) ? '전달 중…' : gate.decisionPending ? '감독 처리 대기' : ''
    return h('div', { class: 'gate-question' }, label, h('div', { class: 'gate-buttons' }, yes, no),
      status && h('span', { class: 'muted gate-feedback', role: 'status' }, status),
      error && h('span', { class: 'bad-text gate-feedback', role: 'alert' }, error))
  }

  return { cell, dialog, close: () => { if (dialog.open) dialog.close() } }
}
