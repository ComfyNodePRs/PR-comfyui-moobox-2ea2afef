/**
 * Appearance sync: a newer server copy wins and goes through the validated
 * readers, invalid server values are ignored, local changes are sent debounced
 * as the whole object, and with sync off nothing is sent.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

const api = vi.hoisted(() => ({ get: vi.fn(), update: vi.fn() }))
vi.mock('@/api/endpoints', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/endpoints')>()),
  settingsApi: api,
  themesApi: { list: vi.fn().mockRejectedValue(new Error('no themes')) },
}))

const VIEW = { name: 'Favs', filters: { baseModels: [], tags: [], tagLogic: 'any', modelTypes: [], creditRequired: null, allowSelling: null, favoritesOnly: true, updatesOnly: false }, folder: '', search: '', sort: null, view: null }
const serverState = (patch: Record<string, unknown> = {}) => ({
  v: 1,
  updated_at: 5000,
  appearance: { theme: 'default-light', highlight: '#ff8800', scale: 'l', density: 'compact' },
  libraries: { loras: { sort: 'name:asc', cardSize: 220, view: 'list' } },
  views: { loras: [VIEW] },
  ...patch,
})

async function boot(settings: Record<string, unknown>) {
  vi.resetModules()
  api.get.mockResolvedValue(settings)
  api.update.mockResolvedValue({ success: true })
  const sync = (await import('@/composables/useAppearanceSync')).useAppearanceSync()
  const appearance = (await import('@/composables/useAppearance')).useAppearance()
  const theme = (await import('@/composables/useTheme')).useTheme()
  sync.start()
  await vi.advanceTimersByTimeAsync(0)
  return { sync, appearance, theme }
}

const sent = () => api.update.mock.calls.map(([body]) => body as Record<string, any>)

// Every boot() loads a fresh module instance that listens on window; drop the listeners of earlier ones.
let listeners: [string, EventListenerOrEventListenerObject][] = []
beforeEach(() => {
  localStorage.clear()
  vi.useFakeTimers()
  api.update.mockReset()
  const add = window.addEventListener.bind(window)
  vi.spyOn(window, 'addEventListener').mockImplementation((type: string, listener: any, options?: any) => {
    listeners.push([type, listener])
    add(type, listener, options)
  })
})
afterEach(() => {
  for (const [type, listener] of listeners) window.removeEventListener(type, listener)
  listeners = []
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('appearance sync: server to browser', () => {
  it('applies a newer server copy through the validated readers', async () => {
    localStorage.setItem('lm-ui.sync.updated_at', '1000')
    const { appearance, theme } = await boot({ ui_sync: true, ui_state: serverState() })
    expect(theme.choice.value).toBe('default-light')
    expect(theme.density.value).toBe('compact')
    expect(appearance.scale.value).toBe('l')
    expect(appearance.highlight.value).toBe('#ff8800')
    expect(JSON.parse(localStorage.getItem('lm-ui.library.loras')!)).toEqual({ sort: 'name:asc', cardSize: 220, view: 'list' })
    expect(JSON.parse(localStorage.getItem('lm-ui.views.loras')!)).toHaveLength(1)
    expect(localStorage.getItem('lm-ui.sync.updated_at')).toBe('5000')
    await vi.advanceTimersByTimeAsync(5000)
    expect(api.update).not.toHaveBeenCalled()
  })

  it('keeps a local copy that is newer', async () => {
    localStorage.setItem('lm-ui.sync.updated_at', '9000')
    const { appearance } = await boot({ ui_sync: true, ui_state: serverState() })
    expect(appearance.scale.value).toBe('m')
    expect(localStorage.getItem('lm-ui.library.loras')).toBeNull()
    await vi.advanceTimersByTimeAsync(2000)
    expect(sent()).toHaveLength(1)
    expect(sent()[0].ui_state.updated_at).toBe(9000)
  })

  it('ignores invalid server values one by one', async () => {
    const bad = serverState({
      appearance: { theme: '../evil', highlight: 'javascript:1', scale: 'huge', density: 'compact' },
      libraries: { loras: { cardSize: 'big', view: 'cloud', recursive: false }, 'bad/prefix': { view: 'list' } },
      views: { loras: [{ name: '', filters: {} }, 'nope', VIEW], 'x y': [VIEW] },
    })
    const { appearance, theme } = await boot({ ui_sync: true, ui_state: bad })
    expect(theme.choice.value).toBe('system')
    expect(appearance.highlight.value).toBe('mono')
    expect(appearance.scale.value).toBe('m')
    expect(theme.density.value).toBe('compact')
    expect(JSON.parse(localStorage.getItem('lm-ui.library.loras')!)).toEqual({ recursive: false })
    expect(localStorage.getItem('lm-ui.library.bad/prefix')).toBeNull()
    expect(JSON.parse(localStorage.getItem('lm-ui.views.loras')!)).toHaveLength(1)
    expect(localStorage.getItem('lm-ui.views.x y')).toBeNull()
  })

  it.each([['a string', 'x'], ['an array', []], ['no version', { updated_at: 5000 }], ['no timestamp', { v: 1 }]])('ignores a malformed copy (%s)', async (_name, value) => {
    const { appearance } = await boot({ ui_sync: true, ui_state: value })
    expect(appearance.scale.value).toBe('m')
  })

  it('does nothing with sync off', async () => {
    localStorage.setItem('lm-ui.sync.updated_at', '1000')
    const { appearance } = await boot({ ui_sync: false, ui_state: serverState() })
    expect(appearance.scale.value).toBe('m')
    expect(localStorage.getItem('lm-ui.library.loras')).toBeNull()
  })
})

describe('appearance sync: browser to server', () => {
  it('sends the whole object once, 2 s after the last change', async () => {
    const { appearance, theme } = await boot({ ui_sync: true, ui_state: {} })
    localStorage.setItem('lm-ui.library.loras', JSON.stringify({ sort: 'size:desc', cardSize: 200 }))
    appearance.setScale('xl')
    await nextTick()
    await vi.advanceTimersByTimeAsync(1500)
    theme.setDensity('compact')
    await nextTick()
    await vi.advanceTimersByTimeAsync(1999)
    expect(api.update).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(sent()).toHaveLength(1)
    const state = sent()[0].ui_state
    expect(state.v).toBe(1)
    expect(state.updated_at).toBeGreaterThan(0)
    expect(state.appearance).toMatchObject({ scale: 'xl', density: 'compact' })
    expect(state.libraries.loras).toEqual({ sort: 'size:desc', cardSize: 200 })
  })

  it('sends nothing with sync off, but still stamps the change', async () => {
    const { appearance } = await boot({ ui_sync: false })
    appearance.setScale('l')
    await nextTick()
    await vi.advanceTimersByTimeAsync(10000)
    expect(api.update).not.toHaveBeenCalled()
    expect(Number(localStorage.getItem('lm-ui.sync.updated_at'))).toBeGreaterThan(0)
  })

  it('switching sync on saves the flag and sends this browser`s state', async () => {
    const { sync } = await boot({ ui_sync: false })
    await sync.setEnabled(true)
    expect(sent()[0]).toEqual({ ui_sync: true })
    await vi.advanceTimersByTimeAsync(2000)
    expect(sent()[1].ui_state.appearance).toMatchObject({ theme: 'system', scale: 'm' })
  })

  it('switching sync off cancels a pending write', async () => {
    const { sync, appearance } = await boot({ ui_sync: true })
    appearance.setScale('s')
    await nextTick()
    await sync.setEnabled(false)
    await vi.advanceTimersByTimeAsync(5000)
    expect(sent().filter((body) => 'ui_state' in body)).toHaveLength(0)
  })
})

describe('library pages follow an applied copy', () => {
  it('a mounted useLibraryFilters re-reads its storage and tells the sync about its own writes', async () => {
    const { useLibraryFilters, UI_STATE_APPLIED, UI_STATE_CHANGED } = await import('@/composables/useLibraryFilters')
    const filters = useLibraryFilters({ prefix: 'loras', sortOptions: [{ value: 'name:asc', label: 'Name' }, { value: 'size:desc', label: 'Size' }] as never, defaultSort: 'name:asc' })
    const changed = vi.fn()
    window.addEventListener(UI_STATE_CHANGED, changed)
    localStorage.setItem('lm-ui.library.loras', JSON.stringify({ sort: 'size:desc', cardSize: 260, view: 'list' }))
    localStorage.setItem('lm-ui.views.loras', JSON.stringify([VIEW]))
    window.dispatchEvent(new Event(UI_STATE_APPLIED))
    expect(filters.sort.value).toBe('size:desc')
    expect(filters.cardSize.value).toBe(260)
    expect(filters.view.value).toBe('list')
    expect(filters.views.value).toHaveLength(1)
    await nextTick()
    expect(changed).toHaveBeenCalled()
  })
})
