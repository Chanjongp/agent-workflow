import { BOARD_REASON_MAX, gateChoices } from '../src/gate-choices'
import type { GateDecisionInput, GateDecisionResult } from '../src/gate-decisions'
import type { AwGate } from '../src/layers/schema'
import { h } from './ui'

type Answer = GateDecisionInput['answer']

export function gateDecisionInput(run: string, gate: string, answer: Answer, reason?: string): GateDecisionInput {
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
  const options = h('ol', { class: 'gate-options' })
  const hint = h('p', { class: 'muted' })
  const field = h('label', { for: 'gate-reason' })
  const reason = h('textarea', {
    id: 'gate-reason', required: '', rows: '3', maxlength: String(BOARD_REASON_MAX)
  }) as HTMLTextAreaElement
  const feedback = h('p', { role: 'alert', class: 'bad-text gate-feedback' })
  const cancel = h('button', { type: 'button' }, '취소') as HTMLButtonElement
  const confirm = h('button', { type: 'submit', class: 'gate-no' }, 'NO 전달') as HTMLButtonElement
  const form = h('form', {}, title, question, options, hint, field, reason, feedback,
    h('div', { class: 'gate-buttons' }, cancel, confirm))
  const dialog = h('dialog', { class: 'gate-dialog', 'aria-labelledby': title.id }, form) as HTMLDialogElement
  let editing: { gate: AwGate; answer: 'no' | 'others' } | null = null
  const keyOf = (g: AwGate) => `${g.run}:${g.id}`

  async function send(gate: AwGate, answer: Answer, text?: string): Promise<boolean> {
    if (!gate.run) return false
    const key = keyOf(gate)
    if (sending.has(key)) return false
    sending.add(key)
    errors.delete(key)
    rerender()
    try {
      const input = gateDecisionInput(gate.run, gate.id, answer, text)
      if (answer === 'others' && gate.options) input.options = gate.options
      const result = await submit(input)
      await refresh()
      if (result.status === 'already-queued') {
        errors.set(key, '먼저 보낸 판정이 있어요. 이번 답변은 저장하지 않았어요.')
        return false
      }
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
    const key = editing && `${keyOf(editing.gate)}:${editing.answer}`
    editing = null
    reason.value = ''
    Array.from(document.querySelectorAll<HTMLButtonElement>('[data-focus]'))
      .find((button) => button.dataset.focus === key)?.focus({ preventScroll: true })
  })
  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    const draft = editing
    if (!draft) return
    const { gate, answer } = draft
    const text = reason.value.trim()
    if (!text) {
      feedback.textContent = answer === 'no' ? '사유를 적어 주세요.' : '답변을 적어 주세요.'
      reason.focus()
      return
    }
    feedback.textContent = ''
    confirm.disabled = true
    const sent = await send(gate, answer, text)
    confirm.disabled = false
    if (editing !== draft) return
    if (sent) dialog.close()
    else feedback.textContent = errors.get(keyOf(gate)) ?? '판정을 전달하지 못했어요.'
  })

  function cell(gate: AwGate): HTMLElement {
    const label = h('span', {}, gate.question)
    const choices = gateChoices(gate.kind, gate.options ?? [])
    if (!choices || !gate.run) return label

    const key = keyOf(gate)
    const disabled = sending.has(key) || !!gate.decisionPending
    const button = (answer: Answer, action: string) => {
      const name = answer.toUpperCase()
      const b = h('button', { type: 'button', class: `gate-${answer}`, title: action,
        'aria-label': `${name} · ${gate.item} ${action}`, 'data-focus': `${key}:${answer}` }, name) as HTMLButtonElement
      b.disabled = disabled
      b.addEventListener('click', () => {
        if (answer === 'yes') return void send(gate, answer)
        const other = answer === 'others'
        editing = { gate, answer }
        title.textContent = other ? '직접 답변' : `${action} 사유`
        question.textContent = gate.question
        options.replaceChildren(...(other && choices.worker ? gate.options ?? [] : []).map((text) => h('li', {}, text)))
        hint.textContent = !other ? '' : choices.worker
          ? '선택지 번호나 직접 쓴 답변을 감독에게 전달해요.'
          : '감독에게 답변을 전달해요. 승인이나 보류로 자동 처리하지 않아요.'
        field.textContent = `${other ? '답변' : '사유'} (최대 ${BOARD_REASON_MAX}자)`
        confirm.textContent = other ? '답변 전달' : 'NO 전달'
        confirm.className = `gate-${answer}`
        confirm.disabled = false
        feedback.textContent = ''
        reason.value = ''
        dialog.showModal()
        reason.focus()
      })
      return b
    }
    const binary = choices.binary
    const error = errors.get(key)
    const status = sending.has(key) ? '전달 중…' : gate.decisionPending ? '감독 처리 대기' : ''
    return h('div', { class: 'gate-question' }, label, h('div', { class: 'gate-buttons' },
      binary && button('yes', binary.yesLabel), binary && button('no', binary.noLabel), button('others', '직접 답변')),
      status && h('span', { class: 'muted gate-feedback', role: 'status' }, status),
      error && h('span', { class: 'bad-text gate-feedback', role: 'alert' }, error))
  }

  return { cell, dialog, close: () => { if (dialog.open) dialog.close() } }
}
