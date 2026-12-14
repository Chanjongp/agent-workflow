// 계층별 모델과 effort 의 파일 읽기 · 쓰기. 쓰는 곳은 profile.toml 옆의 개인 파일(profile.local.toml) 하나다.
// 팀 profile.toml 은 읽기만 한다.
import { readFile, realpath, rename, unlink, writeFile } from 'node:fs/promises'
import { dirname, isAbsolute, join } from 'node:path'
import { buildSettings, changeError, NO_PROFILE, setLayerRuntime, setValue, type ModelChange, type ModelSettings } from './model-settings'

const LOCAL_NAME = 'profile.local.toml'

async function readText(path: string): Promise<string | null> {
  try {
    return await readFile(path, 'utf8')
  } catch {
    return null
  }
}

interface Loaded {
  settings: ModelSettings
  file: string
  local: string | null
}

async function load(profile: string, codexHome: string): Promise<Loaded> {
  const codexCache = await readText(join(codexHome, 'models_cache.json'))
  if (!profile || !isAbsolute(profile)) {
    return { settings: buildSettings({ file: '', team: null, local: null, codexCache, locked: NO_PROFILE }), file: '', local: null }
  }
  const file = join(dirname(profile), LOCAL_NAME)
  const [team, local] = await Promise.all([readText(profile), readText(file)])
  return { settings: buildSettings({ file, team, local, codexCache }), file, local }
}

/** profile 경로(절대 경로)의 계층별 모델 · effort 와 고를 수 있는 값. codexHome 의 models_cache.json 을 목록으로 쓴다. */
export async function loadModelSettings(profile: string, codexHome: string): Promise<ModelSettings> {
  return (await load(profile, codexHome)).settings
}

/**
 * 개인 파일의 한 칸을 바꾸고 새 설정을 돌려준다. 임시 파일에 쓴 뒤 이름을 바꿔, 중간에 멈춰도 반쯤 쓴 파일이 남지 않는다.
 * 읽은 뒤 파일이 바뀌었으면 쓰지 않는다.
 */
export async function saveModelChange(profile: string, codexHome: string, change: ModelChange): Promise<ModelSettings> {
  const { settings, file, local } = await load(profile, codexHome)
  const error = changeError(settings, change)
  if (error) throw new Error(error)
  const next = change.section === 'runtime'
    ? setLayerRuntime(local ?? '', change.layer, change.value)
    : setValue(local ?? '', change.section, change.key, change.runtime, change.value)
  if (next === (local ?? '')) return settings

  // 개인 파일이 다른 곳을 가리키는 링크면 링크를 남기고 가리키는 파일을 고친다.
  const real = local === null ? file : await realpath(file).catch(() => file)
  const temporary = join(dirname(real), `.${LOCAL_NAME}.${crypto.randomUUID()}.tmp`)
  await writeFile(temporary, next, { encoding: 'utf8', flag: 'wx', mode: 0o600 })
  try {
    if ((await readText(real)) !== local) {
      throw new Error('그 사이 profile.local.toml 이 바뀌었어요. 새로 읽은 값을 확인하고 다시 고르세요.')
    }
    await rename(temporary, real)
  } catch (e) {
    await unlink(temporary).catch(() => undefined)
    throw e
  }
  return loadModelSettings(profile, codexHome)
}
