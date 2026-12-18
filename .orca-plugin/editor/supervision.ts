// 감독 현황. 맨 위에 감독 세션 한 줄, 그 아래에 러너(작업 항목마다 하나)별 섹션을 그린다.
// 섹션 보기는 모든 러너를 한 페이지에, 탭 보기는 고른 러너 하나를 보인다. 터미널 · 워크스페이스 이동은 보드에서 받는다.
import type { GateRow } from '../src/model'
import type { LedgerRow, MessageRow, RunnerSection, SupervisionSnapshot } from '../src/supervision'
import type { SupervisionLayout } from './config'
import { AGENT_STATE_LABEL, HEALTH_LABEL } from './run'
import { ago, dataTable, empty, h, icon, type Child } from './ui'

export interface SupervisionViewState {
  layout: SupervisionLayout
  /** 탭 보기에서 고른 러너의 Task ID. null 이거나 사라진 러너면 첫 러너를 보인다. */
  tab: string | null
}

export interface SupervisionActions {
  rerender: () => void
  focusTerminal: (runner: { taskId: string; terminal: string | null }) => void
  openSupervisor: () => void
  focusNote: ReadonlyMap<string, string>
  supervisorNote: string | null
}

const TYPE_LABEL: Record<MessageRow['type'], string> = {
  question: '질문',
  done: '완료 보고',
  reply: '답',
  message: '메시지'
}

const FLAG_LABEL: Record<NonNullable<MessageRow['flag']>, string> = {
  answered: '답함',
  waiting: '답 대기',
  handled: '감독 처리함',
  unhandled: '감독 미처리'
}

/** 탭 보기에서 보일 러너. 고른 러너가 사라졌으면 첫 러너로 돌아간다. */
export function selectedRunner(runners: readonly RunnerSection[], tab: string | null): RunnerSection | null {
  return runners.find((r) => r.taskId === tab) ?? runners[0] ?? null
}

/** 러너가 보낸 것 중 감독이 아직 답하지 않았거나 처리하지 않은 메시지 수. 화면에 보이는 최근 메시지에서 센다. */
export function openMessages(runner: RunnerSection): number {
  return runner.messages.rows.filter((m) => m.flag === 'waiting' || m.flag === 'unhandled').length
}

/** 탭에 보일 대기 수. 게이트가 있으면 게이트 수, 없으면 답하거나 처리하지 않은 메시지 수다(워커 질문은 게이트와 메시지에 함께 있다). */
export function waitingCount(runner: RunnerSection): number {
  return runner.gates.length || openMessages(runner)
}

/** 탭과 섹션 머리에 쓰는 이름. 작업 항목 ID 가 없으면 Task ID 를 쓴다. */
export function runnerName(runner: RunnerSection): string {
  return runner.item ?? runner.taskId
}

/** 메시지 한 줄의 머리: 방향 · 종류 · 결과. */
export function messageHead(row: MessageRow): string {
  const way = row.direction === 'up' ? '러너 → 감독' : '감독 → 러너'
  const kind = row.direction === 'down' && row.type === 'message' ? '후속 메시지' : TYPE_LABEL[row.type]
  const subject = row.type === 'message' && row.subject ? ` (${row.subject})` : ''
  const outcome = row.type === 'done' && row.outcome ? ` · ${row.outcome}` : ''
  return `${way} · ${kind}${subject}${outcome}`
}

function note(text: string | null): HTMLElement | null {
  return text ? h('p', { class: 'muted source-note' }, text) : null
}

function block(title: string, count: number | null, ...children: Child[]): HTMLElement {
  return h('div', { class: 'sup-block' },
    h('h3', {}, title, count === null ? null : h('span', { class: 'count' }, String(count))),
    ...children)
}

function ledgerBlock(runner: RunnerSection): HTMLElement {
  const { rows, total, note: why } = runner.ledger
  const hidden = total - rows.length
  return block('최근 ledger', total,
    rows.length
      ? dataTable(`${runnerName(runner)} ledger`, ['시각', '단계', '상태', '요약', '다음'],
        rows.map((r: LedgerRow) => [r.time, r.stage, r.status, r.summary, r.next]))
      : null,
    hidden > 0 ? h('p', { class: 'muted' }, `앞선 ${hidden}줄은 ledger 파일에 있어요`) : null,
    note(why))
}

function messageItem(row: MessageRow, now: number): HTMLElement {
  return h('li', { class: `msg msg-${row.direction}${row.flag === 'waiting' || row.flag === 'unhandled' ? ' msg-open' : ''}` },
    h('div', { class: 'msg-head' },
      h('span', { class: 'msg-way' }, messageHead(row)),
      row.flag ? h('span', { class: 'tag' }, FLAG_LABEL[row.flag]) : null,
      h('span', { class: 'muted' }, ago(row.createdAt, now))),
    row.body ? h('p', { class: 'msg-body' }, row.body) : null)
}

function messagesBlock(runner: RunnerSection, now: number): HTMLElement {
  const { rows, total, note: why } = runner.messages
  const hidden = total - rows.length
  return block('감독과 주고받은 메시지', total,
    rows.length ? h('ul', { class: 'msgs' }, ...rows.map((r) => messageItem(r, now))) : null,
    rows.length === 0 && !why ? h('p', { class: 'muted' }, '주고받은 메시지가 없어요') : null,
    hidden > 0 ? h('p', { class: 'muted' }, `앞선 ${hidden}개는 보이지 않아요`) : null,
    note(why))
}

function gatesBlock(runner: RunnerSection): HTMLElement {
  const gates: readonly GateRow[] = runner.gates
  return block('대기 중인 게이트', runner.gatesNote ? null : gates.length,
    gates.length
      ? h('ul', { class: 'sup-gates' }, ...gates.map((g) => h('li', {}, g.question)))
      : runner.gatesNote ? null : h('p', { class: 'muted' }, '대기 중인 게이트가 없어요'),
    note(runner.gatesNote))
}

function runnerSection(runner: RunnerSection, now: number, actions: SupervisionActions, panel: boolean): HTMLElement {
  const work = runner.work
  let button: HTMLElement | null = null
  if (runner.terminal) {
    button = h('button', { type: 'button', 'data-focus': `sup-terminal:${runner.taskId}` }, icon('terminal'), '러너 터미널 열기')
    button.addEventListener('click', () => actions.focusTerminal(runner))
  }
  const moved = actions.focusNote.get(runner.taskId)
  const attrs: Record<string, string> = { class: `card runner h-${runner.health}`, 'aria-label': `러너 ${runnerName(runner)}` }
  if (panel) {
    attrs.role = 'tabpanel'
  }
  return h('section', attrs,
    h('div', { class: 'card-head' },
      h('span', { class: 'tag mono' }, runnerName(runner)),
      h('span', { class: 'title' }, runner.title),
      h('span', { class: 'badge' }, HEALTH_LABEL[runner.health])),
    h('div', { class: 'meta' },
      work
        ? h('span', { class: 'sup-stage' }, `단계 ${work.stage || '-'} · ${work.status || '-'}${work.step ? ` · ${work.step}` : ''}`)
        : null,
      work?.updatedAt ? h('span', {}, `상태 갱신 ${ago(work.updatedAt, now)}`) : null,
      runner.taskStage ? h('span', {}, `Task ${runner.taskStage}`) : null,
      runner.agent ? h('span', {}, runner.agent) : null,
      h('span', {}, runner.liveness),
      h('span', { class: 'mono' }, runner.taskId)),
    note(runner.workNote),
    h('div', { class: 'sup-grid' }, ledgerBlock(runner), messagesBlock(runner, now), gatesBlock(runner)),
    h('div', { class: 'foot' },
      button,
      moved || runner.terminalNote ? h('span', { class: 'note muted', role: 'status' }, moved ?? runner.terminalNote ?? '') : null,
      h('span', { class: 'spacer' })))
}

function supervisorRow(snap: SupervisionSnapshot, now: number, actions: SupervisionActions): HTMLElement {
  const sup = snap.supervisor
  if (!sup) {
    return h('section', { class: 'card supervisor h-unknown', 'aria-label': '감독 세션' },
      h('div', { class: 'card-head' }, h('span', { class: 'supervisor-mark' }, icon('L4', 18), '감독'),
        h('span', { class: 'title' }, '감독 세션을 찾지 못했어요')),
      note(snap.supervisorNote))
  }
  const health = sup.state === 'working' ? 'working' : sup.state === 'waiting' || sup.state === 'blocked' ? 'needs' : sup.state === 'unknown' ? 'unknown' : 'idle'
  const button = h('button', { type: 'button', 'data-focus': 'sup-supervisor' }, icon('open'), '감독 세션으로 이동') as HTMLButtonElement
  button.disabled = sup.worktreeId === null
  button.title = sup.worktreeId
    ? '감독 채팅이 열린 워크스페이스를 띄워요. 채팅 탭이 안 보이면 그 워크스페이스에서 탭을 고르세요.'
    : '감독 채팅이 열린 워크스페이스를 찾지 못했어요'
  button.addEventListener('click', () => actions.openSupervisor())
  return h('section', { class: `card supervisor sup-row h-${health}`, 'aria-label': '감독 세션' },
    h('div', { class: 'card-head' },
      h('span', { class: 'supervisor-mark' }, icon('L4', 18), '감독'),
      h('span', { class: 'title' }, sup.title),
      h('span', { class: 'badge' }, AGENT_STATE_LABEL[sup.state] ?? sup.state)),
    h('div', { class: 'meta' },
      h('span', {}, `마지막 활동 ${ago(sup.updatedAt, now)}`),
      sup.model ? h('span', {}, `${sup.model}${sup.effort ? ` · ${sup.effort}` : ''}`) : null,
      h('span', { class: 'mono' }, sup.sessionId.slice(0, 8)),
      snap.runId ? h('span', { class: 'mono' }, snap.runId) : null),
    sup.lastMessage ? h('p', { class: 'lastmsg' }, sup.lastMessage) : null,
    note(snap.supervisorNote),
    h('div', { class: 'foot' },
      button,
      actions.supervisorNote ? h('span', { class: 'note muted', role: 'status' }, actions.supervisorNote) : null,
      h('span', { class: 'spacer' })))
}

function layoutSwitch(view: SupervisionViewState, rerender: () => void): HTMLElement {
  const options: [SupervisionLayout, string][] = [['sections', '섹션 보기'], ['tabs', '탭 보기']]
  return h('div', { class: 'filters', role: 'group', 'aria-label': '러너 배치' },
    ...options.map(([layout, label]) => {
      const b = h('button', { type: 'button', 'aria-pressed': String(view.layout === layout), 'data-focus': `sup-layout:${layout}` }, label)
      b.addEventListener('click', () => {
        view.layout = layout
        rerender()
      })
      return b
    }))
}

function tabList(runners: readonly RunnerSection[], current: RunnerSection, view: SupervisionViewState, rerender: () => void): HTMLElement {
  return h('div', { class: 'sup-tabs', role: 'tablist', 'aria-label': '러너' },
    ...runners.map((r) => {
      const waiting = waitingCount(r)
      const b = h('button',
        { type: 'button', role: 'tab', class: `h-${r.health}`, 'aria-selected': String(r === current), 'data-focus': `sup-tab:${r.taskId}`, title: r.title },
        h('span', { class: 'badge' }, HEALTH_LABEL[r.health]),
        h('span', { class: 'mono' }, runnerName(r)),
        waiting > 0 ? h('span', { class: 'count warn-count', title: '대기 중인 게이트 또는 답하지 않은 메시지' }, String(waiting)) : null)
      b.addEventListener('click', () => {
        view.tab = r.taskId
        rerender()
      })
      return b
    }))
}

export function renderSupervision(
  snap: SupervisionSnapshot | null,
  now: number,
  loading: boolean,
  view: SupervisionViewState,
  actions: SupervisionActions
): Child[] {
  const parts: Child[] = []
  if (snap && snap.errors.length > 0) {
    parts.push(h('div', { class: 'errors', role: 'alert' },
      h('div', {}, '일부 정보를 읽지 못했어요'),
      h('ul', {}, ...snap.errors.map((e) => h('li', { class: 'mono' }, e)))))
  }
  if (!snap) {
    parts.push(empty(loading ? '불러오는 중…' : '아직 데이터가 없어요', 'L4'))
    return parts
  }
  if (!snap.runId) {
    parts.push(empty(snap.supervisorNote ?? '표시할 Run 이 없어요.', 'L4'))
    return parts
  }
  const gates = snap.runners.reduce((n, r) => n + r.gates.length, 0)
  parts.push(h('div', { class: 'lbar sup-bar' },
    h('h2', {}, '감독 현황', h('span', { class: 'count' }, `러너 ${snap.runners.length + snap.hiddenRunners}`)),
    h('span', { class: 'muted' }, `${snap.backend === 'inline' ? 'inline Run' : 'Orca Run'} · 대기 중인 게이트 ${gates}`),
    layoutSwitch(view, actions.rerender)))
  parts.push(supervisorRow(snap, now, actions))
  if (snap.runners.length === 0) {
    parts.push(empty('실행 중인 러너가 없어요.', 'terminal'))
  } else if (view.layout === 'tabs') {
    const current = selectedRunner(snap.runners, view.tab) as RunnerSection
    parts.push(tabList(snap.runners, current, view, actions.rerender), runnerSection(current, now, actions, true))
  } else {
    parts.push(...snap.runners.map((r) => runnerSection(r, now, actions, false)))
  }
  if (snap.hiddenRunners > 0) {
    parts.push(h('p', { class: 'more muted' }, `섹션으로 그리지 않은 러너 ${snap.hiddenRunners}개가 더 있어요`))
  }
  if (snap.otherMessages > 0) {
    parts.push(h('p', { class: 'more muted' }, `위 러너에 속하지 않는 메시지 ${snap.otherMessages}개는 보이지 않아요(끝난 러너의 메시지 등)`))
  }
  return parts
}
