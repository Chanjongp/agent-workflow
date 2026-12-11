// 대상 프로젝트 해석을 확인한다. 값은 모두 지어낸 것이다.
import { assert, test } from 'orca/testing'
import { parseTargetFields, parseToml, projectFolderOf, resolveTarget } from './target'

const HOME = '/home/me'

const TEAM = `
# 팀 profile
version = 1

[project]
name = "todo-app"   # 이름

[paths]
knowledge_dir = "~/notes/{project}"
state_dir = '~/.local/state/{tool}/{project}'

[tracker]
kind = "github"
repo = "example/todo-app"

[[checks]]
name = "unit"
run = "python3 -m unittest"

[orchestrator]
kind = "orca"
`

test('reads only string keys of plain tables', () => {
  const t = parseToml(TEAM)
  assert.equal(t.project.name, 'todo-app')
  assert.equal(t.paths.state_dir, '~/.local/state/{tool}/{project}')
  assert.equal(t.orchestrator.kind, 'orca')
  assert.equal(t[''].version, undefined, '숫자 값은 읽지 않는다')
  assert.equal(Object.values(t).some((sec) => sec.run !== undefined), false, '배열 표는 건너뛴다')
})

test('a profile fills project, paths, repo and orchestrator', () => {
  const target = resolveTarget({ profile: '/p/profile.toml' }, {}, { settings: { path: '/p/profile.toml', team: parseToml(TEAM), local: null }, board: null }, HOME)
  assert.equal(target.project, 'todo-app')
  assert.equal(target.stateDir, '/home/me/.local/state/agent-workflow/todo-app')
  assert.equal(target.specsDir, '/home/me/notes/todo-app/specs')
  assert.equal(target.repo, 'example/todo-app')
  assert.equal(target.orchestrator, 'orca')
  assert.deepEqual(target.profiles, ['/p/profile.toml'])
  assert.deepEqual(target.notes, [])
})

test('profile.local.toml may change paths and orchestrator but not the project or tracker', () => {
  const local = parseToml('[paths]\nstate_dir = "/fast/{project}"\n[orchestrator]\nkind = "inline"\n[project]\nname = "other"\n[tracker]\nkind = "github"\nrepo = "x/y"\n')
  const target = resolveTarget({}, {}, { settings: { path: '/p/profile.toml', team: parseToml(TEAM), local }, board: null }, HOME)
  assert.equal(target.stateDir, '/fast/todo-app')
  assert.equal(target.orchestrator, 'inline')
  assert.equal(target.project, 'todo-app')
  assert.equal(target.repo, 'example/todo-app')
})

test('board values win over settings values for the same project', () => {
  const target = resolveTarget(
    { profile: '/p/profile.toml', stateDir: '/settings/state', repo: 'example/from-settings' },
    { specsDir: '~/board/specs', orchestrator: 'inline' },
    { settings: { path: '/p/profile.toml', team: parseToml(TEAM), local: null }, board: null },
    HOME
  )
  assert.equal(target.project, 'todo-app')
  assert.equal(target.stateDir, '/settings/state')
  assert.equal(target.specsDir, '/home/me/board/specs')
  assert.equal(target.repo, 'example/from-settings')
  assert.equal(target.orchestrator, 'inline')
})

test('a board naming another project does not inherit the settings project values', () => {
  const other = parseToml('[project]\nname = "notes-app"\n')
  const viaProfile = resolveTarget(
    { profile: '/p/profile.toml', stateDir: '/settings/state' },
    { profile: '/q/profile.toml' },
    { settings: { path: '/p/profile.toml', team: parseToml(TEAM), local: null }, board: { path: '/q/profile.toml', team: other, local: null } },
    HOME
  )
  assert.equal(viaProfile.project, 'notes-app')
  assert.equal(viaProfile.stateDir, '/home/me/.local/state/agent-workflow/notes-app')
  assert.equal(viaProfile.specsDir, '/home/me/notes/notes-app/specs')
  assert.equal(viaProfile.repo, '')
  assert.equal(viaProfile.orchestrator, 'auto')
  assert.deepEqual(viaProfile.profiles, ['/q/profile.toml'])

  const viaName = resolveTarget({ profile: '/p/profile.toml' }, { project: 'notes-app' }, { settings: { path: '/p/profile.toml', team: parseToml(TEAM), local: null }, board: null }, HOME)
  assert.equal(viaName.stateDir, '/home/me/.local/state/agent-workflow/notes-app')
  assert.equal(viaName.repo, '')
})

test('project.name defaults to the project folder of the profile', () => {
  const target = resolveTarget({}, {}, { settings: { path: '/work/todo-app/.agent-workflow/profile.toml', team: parseToml('version = 1\n'), local: null }, board: null }, HOME)
  assert.equal(target.project, 'todo-app')
  assert.equal(target.stateDir, '/home/me/.local/state/agent-workflow/todo-app')
  assert.equal(projectFolderOf('/x/profile.toml'), '')
})

test('defaults follow profile/v1 and bad values are dropped with a note', () => {
  const plain = resolveTarget({ project: 'todo-app' }, {}, { settings: null, board: null }, HOME)
  assert.equal(plain.stateDir, '/home/me/.local/state/agent-workflow/todo-app')
  assert.equal(plain.specsDir, '/home/me/notes/todo-app/specs')
  assert.equal(plain.repo, '')
  assert.equal(plain.orchestrator, 'auto')

  const bad = resolveTarget({ project: 'Bad Name', repo: 'not-a-repo', orchestrator: 'x' }, {}, { settings: null, board: null }, HOME)
  assert.equal(bad.project, '')
  assert.equal(bad.repo, '')
  assert.equal(bad.orchestrator, 'auto')
  assert.equal(bad.notes.length, 2)

  const missing = resolveTarget({}, {}, { settings: { path: '/nope.toml', team: null, local: null }, board: null }, HOME)
  assert.ok(missing.notes[0].includes('/nope.toml'))
})

test('board fields keep only short single line strings', () => {
  assert.deepEqual(parseTargetFields({ project: ' todo-app ', stateDir: 'a\nb', repo: 3, view: 'layers' }), { project: 'todo-app' })
  assert.deepEqual(parseTargetFields(null), {})
})
