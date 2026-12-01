/**
 * Metadata storage card (Phase 10 item 4): save then dry-run then confirm, "Later" keeps the files, the real run
 * (force, progress polling, activity job), relocation from the previous resolved folder, results with problems,
 * refusals, the panel states and the result dialog. Mocked fetch only.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { watch } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { setFetch } from '@/api/http'
import type { SidecarMigrationResult } from '@/api/maintenance'
import SidecarMigrationDialog from '@/components/SidecarMigrationDialog.vue'
import SidecarStoragePanel from '@/components/settings/SidecarStoragePanel.vue'
import { useActivity } from '@/composables/useActivity'
import { useConfirm, useToasts } from '@/composables/useFeedback'
import { sidecarInfo, useSidecarStorage } from '@/composables/useSidecarStorage'
import { SETTINGS_TABS } from '@/config/settingsTabs'
import { setBasePathsForTesting } from '@/utils/basePath'
import { t } from '@/i18n'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const SETTINGS = {
  sidecar_storage_mode: 'alongside',
  sidecar_storage_path: '',
  sidecar_storage_root: 'D:/plugin/sidecars',
  sidecar_storage_root_is_default: true,
  sidecar_storage_root_in_repo: false,
}
const RESULT: SidecarMigrationResult = { success: true, direction: 'to_centralized', models_total: 4, models_moved: 4, moved: 7, skipped: 1, conflicts: 2, errors: [], error_count: 0, sidecar_root: 'D:/central' }
const PLAN = { ...RESULT, dry_run: true, moved: 5, conflicts: 2, models_total: 4 }

let settings: Record<string, unknown>
let migrateGate: Promise<void> | null
const fetchMock = vi.fn()
const mounted: VueWrapper[] = []

function call(url: string, init?: RequestInit) {
  const path = new URL(String(url), 'http://x').pathname.replace('/api/lm/', '')
  const body = init?.body ? JSON.parse(String(init.body)) : undefined
  return { path, method: init?.method ?? 'GET', body }
}
const calls = () => fetchMock.mock.calls.map(([url, init]) => call(url, init as RequestInit))
const migrations = () => calls().filter((c) => c.path === 'sidecars/migrate').map((c) => c.body)

function setupBackend(opts: { real?: () => Response; plan?: () => Response } = {}) {
  fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
    const c = call(url, init)
    if (c.path === 'settings' && c.method === 'GET') return json({ success: true, settings })
    if (c.path === 'settings') {
      settings = { ...settings, ...c.body }
      if (c.body.sidecar_storage_mode === 'centralized') settings = { ...settings, sidecar_storage_root: c.body.sidecar_storage_path || 'D:/plugin/sidecars' }
      return json({ success: true })
    }
    if (c.path === 'sidecars/migrate/status') return json({ success: true, running: true, progress: { status: 'processing', total: 4, processed: 2 } })
    if (c.path === 'sidecars/migrate') {
      if (c.body.dry_run) return (opts.plan ?? (() => json(PLAN)))()
      if (migrateGate) await migrateGate
      return (opts.real ?? (() => json(RESULT)))()
    }
    if (c.path === 'sidecars/open-location') return json({ success: true, mode: 'clipboard', path: 'D:/central' })
    return json({ success: true })
  })
}

function autoConfirm(answer: boolean) {
  const { confirmState } = useConfirm()
  const seen: { title: string; message: string; confirmLabel: string; cancelLabel?: string }[] = []
  const stop = watch(confirmState, (state) => {
    if (!state) return
    seen.push({ title: state.title, message: state.message, confirmLabel: state.confirmLabel, cancelLabel: state.cancelLabel })
    state.resolve(answer)
  })
  return { seen, stop }
}

async function loaded() {
  const store = useSidecarStorage()
  await store.load()
  return store
}

beforeEach(() => {
  setBasePathsForTesting({ appBase: 'http://host/lm-ui/', appPath: '/lm-ui/', mountPrefix: '' })
  settings = { ...SETTINGS }
  migrateGate = null
  fetchMock.mockReset()
  setFetch(fetchMock)
})
afterEach(() => {
  while (mounted.length) mounted.pop()!.unmount()
  vi.useRealTimers()
  setFetch(null)
  setBasePathsForTesting(null)
})

describe('settings card placement', () => {
  it('lives in the Library tab as a panel without schema fields', () => {
    const card = SETTINGS_TABS.find((tab) => tab.id === 'library')!.cards.find((c) => c.id === 'sidecar')!
    expect(card.fields).toEqual([])
    expect(card.panels).toEqual(['sidecarStorage'])
  })

  it('reads the derived fields', () => {
    expect(sidecarInfo({ ...SETTINGS, sidecar_storage_mode: 'centralized', sidecar_storage_root_in_repo: true })).toEqual({ mode: 'centralized', path: '', root: 'D:/plugin/sidecars', isDefault: true, inRepo: true })
    expect(sidecarInfo({}).mode).toBe('alongside')
  })
})

describe('mode change', () => {
  it('saves first, checks with a dry run, then asks with the direction and counts', async () => {
    setupBackend()
    const { seen, stop } = autoConfirm(false)
    const store = await loaded()
    store.mode.value = 'centralized'
    await store.apply()
    stop()
    expect(calls().map((c) => `${c.method} ${c.path}`)).toEqual(['GET settings', 'POST settings', 'GET settings', 'POST sidecars/migrate'])
    expect(calls()[1].body).toEqual({ sidecar_storage_mode: 'centralized' })
    expect(migrations()).toEqual([{ direction: 'to_centralized', force: true, dry_run: true }])
    expect(seen).toHaveLength(1)
    expect(seen[0].message).toContain(t('sidecar.confirm.to_centralized'))
    expect(seen[0].message).toContain(t('sidecar.confirmCounts', { files: 7, conflicts: 2 }))
    expect(seen[0].confirmLabel).toBe(t('sidecar.moveNow'))
    expect(seen[0].cancelLabel).toBe(t('sidecar.later'))
  })

  it('Later keeps the files: no real migration and a deferred note', async () => {
    setupBackend()
    const { stop } = autoConfirm(false)
    const store = await loaded()
    store.mode.value = 'centralized'
    await store.apply()
    stop()
    expect(migrations().filter((m) => !m.dry_run)).toEqual([])
    expect(store.deferred.value).toBe(true)
    expect(store.info.value?.mode).toBe('centralized')
  })

  it('Move now runs the migration with force and shows the result', async () => {
    setupBackend()
    const { stop } = autoConfirm(true)
    const store = await loaded()
    store.mode.value = 'centralized'
    await store.apply()
    stop()
    expect(migrations()[1]).toEqual({ direction: 'to_centralized', force: true })
    expect(store.result.value?.moved).toBe(7)
    expect(store.deferred.value).toBe(false)
    const entry = useActivity().entries.value.find((e) => e.label === t('sidecar.job'))
    expect(entry?.status).toBe('done')
    expect(entry?.detail).toBe(t('sidecar.jobDone', { moved: 7, errors: 0 }))
  })

  it('switching back goes to_alongside', async () => {
    settings = { ...SETTINGS, sidecar_storage_mode: 'centralized' }
    setupBackend({ plan: () => json({ ...PLAN, direction: 'to_alongside' }) })
    const { stop } = autoConfirm(false)
    const store = await loaded()
    store.mode.value = 'alongside'
    await store.apply()
    stop()
    expect(migrations()).toEqual([{ direction: 'to_alongside', force: true, dry_run: true }])
  })

  it('an empty plan says there is nothing to move and does not ask', async () => {
    setupBackend({ plan: () => json({ ...PLAN, moved: 0, conflicts: 0, models_total: 0 }) })
    const { seen, stop } = autoConfirm(true)
    const store = await loaded()
    store.mode.value = 'centralized'
    await store.apply()
    stop()
    expect(seen).toEqual([])
    expect(useToasts().history.value[0].message).toBe(t('sidecar.nothing'))
  })

  it('a failed save stops before any migration call', async () => {
    setupBackend()
    const base = fetchMock.getMockImplementation()!
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => (call(url, init).path === 'settings' && init?.method === 'POST' ? json({ success: false, error: 'read-only' }, 400) : base(url, init)))
    const store = await loaded()
    store.mode.value = 'centralized'
    await store.apply()
    expect(migrations()).toEqual([])
    expect(useToasts().history.value[0].message).toBe(t('sidecar.saveFailed', { error: 'read-only' }))
  })
})

describe('folder change while centralized', () => {
  it('saves the folder and relocates from the previously resolved folder', async () => {
    settings = { ...SETTINGS, sidecar_storage_mode: 'centralized', sidecar_storage_path: 'D:/old', sidecar_storage_root: 'D:/old' }
    setupBackend({ plan: () => json({ ...PLAN, direction: 'relocate_root' }) })
    const { stop } = autoConfirm(true)
    const store = await loaded()
    store.path.value = ' D:/new '
    await store.apply()
    stop()
    expect(calls().find((c) => c.method === 'POST' && c.path === 'settings')?.body).toEqual({ sidecar_storage_path: 'D:/new' })
    expect(migrations()).toEqual([
      { direction: 'relocate_root', force: true, old_root: 'D:/old', dry_run: true },
      { direction: 'relocate_root', force: true, old_root: 'D:/old' },
    ])
  })

  it('an edited folder in alongside mode is not a change', async () => {
    setupBackend()
    const store = await loaded()
    store.path.value = 'D:/anything'
    expect(store.dirty.value).toBe(false)
  })
})

describe('the run', () => {
  it('shows the polled counts while migrating', async () => {
    vi.useFakeTimers()
    setupBackend()
    let release!: () => void
    migrateGate = new Promise<void>((resolve) => (release = resolve))
    const { stop } = autoConfirm(true)
    const store = await loaded()
    const run = store.migrateNow()
    await vi.advanceTimersByTimeAsync(0)
    await vi.advanceTimersByTimeAsync(1100)
    expect(store.busy.value).toBe('migrating')
    expect(store.progress.value).toMatchObject({ processed: 2, total: 4 })
    expect(calls().some((c) => c.path === 'sidecars/migrate/status')).toBe(true)
    release()
    await run
    stop()
    expect(store.busy.value).toBeNull()
    expect(store.progress.value).toBeNull()
  })

  it('a run with problems (HTTP 400, full result) is a result, not a failure', async () => {
    const withErrors = { ...RESULT, success: false, errors: [{ model: 'a.safetensors', error: 'Permission denied' }], error_count: 1 }
    setupBackend({ real: () => json(withErrors, 400) })
    const { stop } = autoConfirm(true)
    const store = await loaded()
    await store.migrateNow()
    stop()
    expect(store.result.value?.errors).toHaveLength(1)
    const entry = useActivity().entries.value.find((e) => e.label === t('sidecar.job'))
    expect(entry?.status).toBe('failed')
    expect(entry?.detail).toBe(t('sidecar.jobErrors', { moved: 7, errors: 1 }))
  })

  it('a refusal (HTTP 400 with an error text) is a toast and no result', async () => {
    setupBackend({ real: () => json({ success: false, error: 'cannot resolve the centralized sidecar root', direction: 'to_centralized', models_total: 0, errors: [] }, 400) })
    const { stop } = autoConfirm(true)
    const store = await loaded()
    await store.migrateNow()
    stop()
    expect(store.result.value).toBeNull()
    expect(useToasts().history.value[0].message).toBe(t('sidecar.migrateFailed', { error: 'cannot resolve the centralized sidecar root' }))
  })

  it('a failing dry run reports it and does not ask', async () => {
    setupBackend({ plan: () => json({ success: false, error: 'old_root is required' }, 400) })
    const { seen, stop } = autoConfirm(true)
    const store = await loaded()
    await store.migrateNow()
    stop()
    expect(seen).toEqual([])
    expect(useToasts().history.value[0].message).toBe(t('sidecar.planFailed', { error: 'old_root is required' }))
  })

  it('Open folder copies the path when the server cannot open a file manager', async () => {
    setupBackend()
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const store = await loaded()
    await store.openFolder()
    expect(writeText).toHaveBeenCalledWith('D:/central')
    expect(useToasts().history.value[0].message).toBe(t('sidecar.result.pathCopied'))
  })
})

describe('panel', () => {
  async function mountPanel() {
    const wrapper = mount(SidecarStoragePanel, { attachTo: document.body })
    mounted.push(wrapper as VueWrapper)
    await flushPromises()
    return wrapper
  }

  it('alongside: no folder field, the folder in use with a Default badge, Move existing files now', async () => {
    setupBackend()
    const wrapper = await mountPanel()
    expect(wrapper.find('#field-sidecar_storage_path').exists()).toBe(false)
    expect(wrapper.get('[data-testid="sidecar-root"]').text()).toContain('D:/plugin/sidecars')
    expect(wrapper.get('[data-testid="sidecar-root"]').text()).toContain(t('sidecar.default'))
    expect(wrapper.find('[data-testid="sidecar-migrate"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="sidecar-in-repo"]').exists()).toBe(false)
  })

  it('choosing centralized shows the folder field and the Save button instead of Move', async () => {
    setupBackend()
    const wrapper = await mountPanel()
    await wrapper.findAll('input[type="radio"]')[1].setValue(true)
    expect(wrapper.find('input[id*="sidecar_storage_path"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="sidecar-save"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="sidecar-migrate"]').exists()).toBe(false)
  })

  it('warns when the folder is inside the plugin folder', async () => {
    settings = { ...SETTINGS, sidecar_storage_root_in_repo: true }
    setupBackend()
    const wrapper = await mountPanel()
    expect(wrapper.get('[data-testid="sidecar-in-repo"]').text()).toContain(t('sidecar.inRepo'))
  })

  it('Later leaves the deferred note on the card', async () => {
    setupBackend()
    const { stop } = autoConfirm(false)
    const wrapper = await mountPanel()
    await wrapper.get('[data-testid="sidecar-migrate"]').trigger('click')
    await flushPromises()
    stop()
    expect(wrapper.get('[data-testid="sidecar-deferred"]').text()).toBe(t('sidecar.deferred'))
  })

  it('opens the result dialog after a run and closes it again', async () => {
    setupBackend()
    const { stop } = autoConfirm(true)
    const wrapper = await mountPanel()
    await wrapper.get('[data-testid="sidecar-migrate"]').trigger('click')
    await flushPromises()
    stop()
    const dialog = document.body.querySelector('[data-testid="sidecar-result"]')
    expect(dialog).not.toBeNull()
    expect(dialog!.textContent).toContain('D:/central')
    ;(Array.from(dialog!.querySelectorAll('button')).find((b) => b.textContent === t('sidecar.result.close')) as HTMLButtonElement).click()
    await flushPromises()
    expect(document.body.querySelector('[data-testid="sidecar-result"]')).toBeNull()
  })
})

describe('result dialog', () => {
  function mountDialog(result: SidecarMigrationResult) {
    const openFolder = vi.fn().mockResolvedValue(undefined)
    const wrapper = mount(SidecarMigrationDialog, { props: { result, openFolder }, attachTo: document.body })
    mounted.push(wrapper as VueWrapper)
    return { wrapper, openFolder }
  }
  const text = () => document.body.querySelector('[data-testid="sidecar-result"]')!.textContent ?? ''

  it('clean run: four tiles, no problem list', async () => {
    mountDialog(RESULT)
    await flushPromises()
    for (const key of ['moved', 'models', 'skipped', 'conflicts']) expect(document.body.querySelector(`[data-tile="${key}"]`)).not.toBeNull()
    expect(document.body.querySelector('[data-tile="moved"]')!.textContent).toContain('7')
    expect(document.body.querySelector('[data-testid="sidecar-errors"]')).toBeNull()
    expect(document.body.textContent).toContain(t('sidecar.result.title'))
  })

  it('with problems: the per-model list and the other title', async () => {
    mountDialog({ ...RESULT, errors: [{ model: 'a.safetensors', error: 'Permission denied' }], error_count: 1 })
    await flushPromises()
    expect(document.body.querySelector('[data-testid="sidecar-errors"]')!.textContent).toContain('Permission denied')
    expect(document.body.textContent).toContain(t('sidecar.result.titleErrors'))
    expect(text()).toContain(t('sidecar.result.skippedHint'))
  })

  it('Open folder calls the opener', async () => {
    const { openFolder } = mountDialog(RESULT)
    await flushPromises()
    ;(Array.from(document.body.querySelectorAll('[data-testid="sidecar-result"] button')).find((b) => b.textContent === t('sidecar.openFolder')) as HTMLButtonElement).click()
    expect(openFolder).toHaveBeenCalled()
  })
})
