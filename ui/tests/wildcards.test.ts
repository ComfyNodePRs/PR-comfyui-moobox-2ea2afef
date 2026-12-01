/**
 * Wildcards library (Phase 10 item 7a and 7b): config, gate, rail entry, the menu, the activation toggle (success,
 * rollback, key clash), saving the activation settings, the bulk results, the conflicts notice, the page (card,
 * deep links, bulk bar, focus re-read). Every backend call goes to a mocked fetch.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, type Component, type PropType } from 'vue'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import ModelCard from '@/components/ModelCard.vue'
import { useAppSettings } from '@/composables/useAppSettings'
import { useToasts } from '@/composables/useFeedback'
import { useWildcardLibrary } from '@/composables/useWildcardLibrary'
import { LIBRARIES } from '@/config/libraries'
import { enabledFeatureTabs } from '@/config/navigation'
import { routes } from '@/router'
import { clearBrowseView } from '@/utils/browse'
import { itemMenu, runItemMenuAction, type ItemMenuDeps } from '@/utils/menuItems'
import { wildcardWarning } from '@/utils/wildcards'
import { t } from '@/i18n'

const PACK: ModelItem = {
  model_name: 'Colors',
  file_name: 'colors',
  file_path: 'D:/wc/colors.zip',
  folder: '',
  preview_url: '',
  base_model: '',
  sub_type: 'wildcard',
  wildcard_format: 'txt',
  entry_count: 3,
  value_count: 40,
  active: false,
  tags: [],
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

interface Backend {
  calls: { url: string; method: string; body: unknown }[]
  /** Answers by URL part (first match wins); anything else gets the library defaults. */
  answers: Record<string, Response>
  items: ModelItem[]
}

function installBackend(answers: Backend['answers'] = {}, items: ModelItem[] = [PACK]): Backend {
  const backend: Backend = { calls: [], answers, items }
  setFetch(async (input, init) => {
    const url = String(input)
    backend.calls.push({ url, method: init?.method ?? 'GET', body: init?.body ? JSON.parse(String(init.body)) : undefined })
    for (const [part, answer] of Object.entries(backend.answers)) {
      if (url.includes(part)) return answer.clone()
    }
    if (url.includes('/settings')) return json({ success: true, settings: { enable_wildcards: true } })
    if (url.includes('/wildcards/roots')) return json({ success: true, roots: ['D:/wc'] })
    if (url.includes('/wildcards/list')) return json({ items: backend.items, total: backend.items.length, page: 1, total_pages: 1 })
    if (url.includes('/init-status')) return json({ status: 'complete' })
    if (url.includes('unified-folder-tree')) return json({ tree: {} })
    if (url.includes('base-models')) return json({ base_models: [] })
    if (url.includes('top-tags')) return json({ tags: [] })
    if (url.includes('model-types')) return json({ model_types: [] })
    return json({ success: true, queue: [], groups: [], totals: {} })
  })
  return backend
}

beforeEach(() => {
  useAppSettings().settings.value = null
  useToasts().toasts.value.length = 0
  localStorage.clear()
})

afterEach(() => {
  setFetch(null)
  clearBrowseView()
  document.body.innerHTML = ''
})

describe('library config', () => {
  it('has no download, templates or sends and sits behind enable_wildcards', () => {
    expect(LIBRARIES.wildcards).toMatchObject({ feature: 'enable_wildcards', templates: null, download: false, wildcard: true, sendToComfy: false, supportsUpdates: false })
    expect(LIBRARIES.wildcards.defaultRoot({ wildcard_path: 'D:/wc' })).toBe('D:/wc')
    expect(LIBRARIES.loras.wildcard).toBeUndefined()
  })

  it('shows in the rail only while enabled, last of the opt-in libraries, and has a route', () => {
    expect(enabledFeatureTabs({ enable_wildcards: false }).map((tab) => tab.to)).toEqual([])
    expect(enabledFeatureTabs({ enable_other_models: true, enable_workflows: true, enable_wildcards: true }).map((tab) => tab.to)).toEqual(['/other', '/workflows', '/wildcards'])
    const route = routes.find((entry) => entry.name === 'wildcards')!
    expect(route.path).toBe('/wildcards')
    expect(route.props).toEqual({ prefix: 'wildcards' })
  })
})

describe('wildcard item menu', () => {
  const menu = (item: ModelItem) => itemMenu(item, { canSend: false, isLora: false, civitaiHost: 'civitai.com', wildcard: true })

  it('has Activate or Deactivate, and no rename or path template', () => {
    expect(menu(PACK).map((entry) => entry.action)).toEqual(['open', 'toggleActive', 'activationSettings', 'favorite', 'move', 'preview', 'rating', 'refresh', 'relink', 'exclude', 'delete'])
    const label = (item: ModelItem) => menu(item).find((entry) => entry.action === 'toggleActive')!.label
    expect(label(PACK)).toBe(t('wildcards.activate'))
    expect(label({ ...PACK, active: true })).toBe(t('wildcards.deactivate'))
  })

  it('dispatches toggleActive and leaves the LoRA menu alone', () => {
    const toggleActive = vi.fn()
    const activationSettings = vi.fn()
    runItemMenuAction('toggleActive', PACK, { toggleActive } as unknown as ItemMenuDeps)
    runItemMenuAction('activationSettings', PACK, { activationSettings } as unknown as ItemMenuDeps)
    expect(toggleActive).toHaveBeenCalledWith(PACK)
    expect(activationSettings).toHaveBeenCalledWith(PACK)
    expect(itemMenu(PACK, { canSend: true, isLora: true, civitaiHost: 'civitai.com' }).map((entry) => entry.action)).not.toContain('toggleActive')
  })
})

describe('wildcardWarning', () => {
  it('reads the first error, then the unsupported files, else nothing', () => {
    expect(wildcardWarning({ ...PACK, errors: ['bad yaml', 'other'] })).toBe('bad yaml')
    expect(wildcardWarning({ ...PACK, unsupported_files: ['a.bin', 'b.bin'] })).toBe(t('wildcards.warning.unsupported', { count: 2 }))
    expect(wildcardWarning({ ...PACK, errors: [], unsupported_files: [] })).toBe('')
  })
})

describe('useWildcardLibrary', () => {
  const lastToast = () => useToasts().toasts.value.at(-1)
  const hooks = () => ({ setActive: vi.fn(), conflict: vi.fn(), replace: vi.fn() })

  it('activates with defaults, flipping the card before the answer', async () => {
    const backend = installBackend({ 'wildcards/activate': json({ success: true }) })
    const hook = hooks()
    await useWildcardLibrary(hook).toggle(PACK)
    expect(hook.setActive.mock.calls).toEqual([[[PACK.file_path], true]])
    expect(backend.calls[0]).toMatchObject({ method: 'POST', body: { file_path: PACK.file_path, namespace: '', aliases: {} } })
    expect(lastToast()).toMatchObject({ kind: 'success', message: t('wildcards.activate.done', { name: 'Colors' }) })
  })

  it('deactivates an active pack', async () => {
    const backend = installBackend({ 'wildcards/deactivate': json({ success: true }) })
    const hook = hooks()
    await useWildcardLibrary(hook).toggle({ ...PACK, active: true })
    expect(hook.setActive.mock.calls).toEqual([[[PACK.file_path], false]])
    expect(backend.calls[0]).toMatchObject({ body: { file_path: PACK.file_path } })
    expect(lastToast()?.message).toBe(t('wildcards.deactivate.done', { name: 'Colors' }))
  })

  it('rolls the card back on a failure', async () => {
    installBackend({ 'wildcards/activate': json({ success: false, error: 'boom' }, 500) })
    const hook = hooks()
    await useWildcardLibrary(hook).toggle(PACK)
    expect(hook.setActive.mock.calls).toEqual([[[PACK.file_path], true], [[PACK.file_path], false]])
    expect(hook.conflict).not.toHaveBeenCalled()
    expect(lastToast()).toMatchObject({ kind: 'error', message: t('wildcards.activate.failed', { message: 'boom' }) })
  })

  it('rolls back on a key clash (409) and hands the conflicts to the activation settings', async () => {
    const conflicts = [{ key: 'a', owners: [] }, { key: 'b', owners: [] }]
    installBackend({ 'wildcards/activate': json({ success: false, error: 'clash', conflicts }, 409) })
    const hook = hooks()
    await useWildcardLibrary(hook).toggle(PACK)
    expect(hook.setActive.mock.calls).toEqual([[[PACK.file_path], true], [[PACK.file_path], false]])
    expect(hook.conflict).toHaveBeenCalledWith(PACK, conflicts)
    expect(lastToast()?.message).toBe(t('wildcards.activate.conflict', { name: 'Colors', count: 2 }))
  })

  it('saves the activation settings and takes over the pack the backend reports', async () => {
    const saved = { ...PACK, active: true, activation_namespace: 'style' }
    const backend = installBackend({ 'wildcards/activate': json({ success: true, resource: saved }) })
    const hook = hooks()
    const result = await useWildcardLibrary(hook).saveSettings(PACK, { namespace: 'style', aliases: { colors: 'tones' } })
    expect(result).toBeNull()
    expect(backend.calls[0]).toMatchObject({ method: 'POST', body: { file_path: PACK.file_path, namespace: 'style', aliases: { colors: 'tones' } } })
    expect(hook.replace).toHaveBeenCalledWith(saved)
    expect(lastToast()?.message).toBe(t('wildcards.settings.saved', { name: 'Colors' }))
  })

  it('returns a clash or a failure of the settings save to the dialog, without a toast', async () => {
    const conflicts = [{ key: 'a', owners: [{ resource_id: 'manual', source: 'a' }] }]
    installBackend({ 'wildcards/activate': json({ success: false, error: 'clash', conflicts }, 409) })
    const hook = hooks()
    expect(await useWildcardLibrary(hook).saveSettings(PACK, { namespace: '', aliases: {} })).toEqual({ conflicts })
    installBackend({ 'wildcards/activate': json({ success: false, error: 'boom' }, 400) })
    expect(await useWildcardLibrary(hook).saveSettings(PACK, { namespace: '', aliases: {} })).toEqual({ error: 'boom' })
    expect(hook.replace).not.toHaveBeenCalled()
    expect(useToasts().toasts.value).toHaveLength(0)
  })

  it('reads the runtime conflicts from wildcards/active and keeps the last answer on a failure', async () => {
    const runtime = [{ key: 'a', owners: ['manual', 'managed'], kept: 'manual' }]
    installBackend({ 'wildcards/active': json({ success: true, resources: [], manual: { entries: [] }, runtime_conflicts: runtime }) })
    const lib = useWildcardLibrary(hooks())
    await lib.loadRuntimeConflicts()
    expect(lib.runtimeConflicts.value).toEqual(runtime)
    installBackend({ 'wildcards/active': json({ success: false, error: 'x' }, 500) })
    await lib.loadRuntimeConflicts()
    expect(lib.runtimeConflicts.value).toEqual(runtime)
  })

  it('applies a bulk answer per file and reports a partial failure with the first problem', async () => {
    const other = { ...PACK, file_path: 'D:/wc/b.zip' }
    const backend = installBackend({
      'wildcards/bulk-activate': json({
        success: true,
        total: 2,
        success_count: 1,
        failure_count: 1,
        results: [
          { file_path: PACK.file_path, success: true, active: true },
          { file_path: other.file_path, success: false, error: 'clash', conflicts: [{}] },
        ],
      }),
    })
    const hook = hooks()
    await useWildcardLibrary(hook).setMany([PACK, other], true)
    expect(backend.calls[0]).toMatchObject({ body: { file_paths: [PACK.file_path, other.file_path] } })
    expect(hook.setActive.mock.calls).toEqual([[[PACK.file_path], true]])
    expect(lastToast()).toMatchObject({ kind: 'error', message: t('wildcards.bulk.partial', { ok: 1, failed: 1, message: 'clash' }) })
  })

  it('reports a clean bulk deactivate with the count', async () => {
    installBackend({ 'wildcards/bulk-deactivate': json({ success: true, total: 1, success_count: 1, failure_count: 0, results: [{ file_path: PACK.file_path, success: true, active: false }] }) })
    await useWildcardLibrary(hooks()).setMany([PACK], false)
    expect(lastToast()).toMatchObject({ kind: 'success', message: t('wildcards.bulk.deactivated', { count: 1 }) })
  })
})

describe('Wildcards page', () => {
  const GridStub = defineComponent({
    props: {
      items: { type: Array as PropType<ModelItem[]>, required: true },
      itemKey: { type: Function as PropType<(item: ModelItem) => string>, required: true },
    },
    setup(props, { expose, slots }) {
      expose({ scrollToTop: () => undefined, scrollToIndex: () => undefined, scrollTo: () => undefined, scrollOffset: () => 0, anchor: () => ({ index: 0, offset: 0 }), scrollToAnchor: () => undefined })
      return () => h('div', props.items.map((entry, index) => h('div', { key: props.itemKey(entry) }, slots.default?.({ item: entry, index, tabbable: index === 0 }))))
    },
  })
  const DrawerStub = defineComponent({
    props: { item: { type: Object as PropType<ModelItem>, required: true }, wildcard: Boolean },
    setup: (props, { expose }) => {
      expose({ refresh: async () => undefined })
      return () => h('div', { 'data-testid': 'drawer', 'data-wildcard': String(props.wildcard) }, props.item.file_path)
    },
  })

  const originalMatchMedia = window.matchMedia
  afterEach(() => {
    window.matchMedia = originalMatchMedia
  })

  async function mountPage(path = '/wildcards', drawer: Component = DrawerStub) {
    window.matchMedia = ((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    })) as typeof window.matchMedia
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push(path)
    const wrapper = mount(RouterView, { global: { plugins: [router], stubs: { VirtualGrid: GridStub, ModelDrawer: drawer } }, attachTo: document.body })
    await flushPromises()
    return wrapper
  }

  it('shows keys, values and format, no download, and the toggle posts the activation', async () => {
    const backend = installBackend({ 'wildcards/activate': json({ success: true }) })
    const wrapper = await mountPage()
    const body = new DOMWrapper(document.body)
    expect(body.get('[data-testid="card-meta"]').text()).toContain(`${t('wildcards.counts', { keys: 3, values: 40 })} · txt`)
    expect(body.find('[data-testid="wildcard-active"]').exists()).toBe(false)
    expect(body.text()).not.toContain(t('download.open'))
    await body.get('[data-testid="toggle-active"]').trigger('click')
    await flushPromises()
    expect(backend.calls.find((call) => call.url.includes('wildcards/activate'))).toMatchObject({ method: 'POST', body: { file_path: PACK.file_path } })
    expect(body.get('[data-testid="wildcard-active"]').text()).toContain(t('wildcards.active'))
    expect(body.get('[data-testid="toggle-active"]').attributes('aria-pressed')).toBe('true')
    wrapper.unmount()
  })

  it('puts the card back and opens the activation settings with the clashing keys on a key clash', async () => {
    installBackend({ 'wildcards/activate': json({ success: false, error: 'clash', conflicts: [{ key: 'a', owners: [{ resource_id: 'D:/wc/other.zip', source: 'a' }] }] }, 409) })
    const wrapper = await mountPage()
    const body = new DOMWrapper(document.body)
    await body.get('[data-testid="toggle-active"]').trigger('click')
    await flushPromises()
    expect(body.find('[data-testid="wildcard-active"]').exists()).toBe(false)
    expect(body.get('[data-testid="activation-conflicts"]').text()).toContain('__a__')
    expect(body.get('[data-testid="activation-conflicts"]').text()).toContain('other.zip')
    wrapper.unmount()
  })

  it('shows the conflicts notice when keys run twice and hides it otherwise', async () => {
    installBackend({ 'wildcards/active': json({ success: true, resources: [], runtime_conflicts: [{ key: 'a', owners: ['D:/wc/x.zip', 'manual'], kept: 'manual' }] }) })
    const wrapper = await mountPage()
    expect(new DOMWrapper(document.body).get('[data-testid="wildcard-conflicts"]').text()).toContain(t('wildcards.runtime.title', { count: 1 }))
    wrapper.unmount()
    installBackend()
    const clean = await mountPage()
    expect(new DOMWrapper(document.body).find('[data-testid="wildcard-conflicts"]').exists()).toBe(false)
    clean.unmount()
  })

  it('passes ?keys=1 with ?open= to the drawer and takes it out of the address', async () => {
    installBackend()
    const KeysStub = defineComponent({
      props: { item: { type: Object as PropType<ModelItem>, required: true }, keysOpen: Boolean },
      setup: (props) => () => h('div', { 'data-testid': 'drawer', 'data-keys': String(props.keysOpen) }, props.item.file_path),
    })
    const wrapper = await mountPage(`/wildcards?open=${encodeURIComponent(PACK.file_path)}&keys=1`, KeysStub)
    expect(new DOMWrapper(document.body).get('[data-testid="drawer"]').attributes('data-keys')).toBe('true')
    wrapper.unmount()
  })

  it('shows an active pack and the warning badge of a pack with errors', async () => {
    installBackend({}, [{ ...PACK, active: true, errors: ['bad yaml'] }])
    const wrapper = await mountPage()
    const body = new DOMWrapper(document.body)
    expect(body.find('[data-testid="wildcard-active"]').exists()).toBe(true)
    expect(body.get('[data-testid="wildcard-warning"]').attributes('title')).toBe('bad yaml')
    wrapper.unmount()
  })

  it('opens the drawer for ?open=<file_path> as a wildcard drawer', async () => {
    installBackend()
    const wrapper = await mountPage(`/wildcards?open=${encodeURIComponent(PACK.file_path)}`)
    const drawer = new DOMWrapper(document.body).get('[data-testid="drawer"]')
    expect(drawer.text()).toBe(PACK.file_path)
    expect(drawer.attributes('data-wildcard')).toBe('true')
    wrapper.unmount()
  })

  it('reads the list again when the window gets the focus back', async () => {
    const backend = installBackend()
    const wrapper = await mountPage()
    const lists = () => backend.calls.filter((call) => call.url.includes('/wildcards/list')).length
    const before = lists()
    backend.items = [{ ...PACK, active: true }]
    window.dispatchEvent(new Event('focus'))
    await flushPromises()
    expect(lists()).toBeGreaterThan(before)
    expect(new DOMWrapper(document.body).find('[data-testid="wildcard-active"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('has Activate and Deactivate in the selection bar, sending the selected paths', async () => {
    const backend = installBackend({
      'wildcards/bulk-activate': json({ success: true, total: 1, success_count: 1, failure_count: 0, results: [{ file_path: PACK.file_path, success: true, active: true }] }),
    })
    const wrapper = await mountPage()
    const body = new DOMWrapper(document.body)
    body.get('button[data-grid-primary]').element.dispatchEvent(new MouseEvent('click', { bubbles: true, ctrlKey: true, detail: 1 }))
    await flushPromises()
    expect(body.find('[data-testid="bulk-deactivate"]').exists()).toBe(true)
    await body.get('[data-testid="bulk-activate"]').trigger('click')
    await flushPromises()
    expect(backend.calls.find((call) => call.url.includes('wildcards/bulk-activate'))).toMatchObject({ method: 'POST', body: { file_paths: [PACK.file_path] } })
    expect(body.find('[data-testid="wildcard-active"]').exists()).toBe(true)
    expect(useToasts().toasts.value.at(-1)?.message).toBe(t('wildcards.bulk.activated', { count: 1 }))
    wrapper.unmount()
  })

  it('shows the gate while the feature is off', async () => {
    installBackend({ '/settings': json({ success: true, settings: {} }) })
    const wrapper = await mountPage()
    expect(new DOMWrapper(document.body).find('[data-testid="library-gate-disabled"]').exists()).toBe(true)
    wrapper.unmount()
  })
})

describe('model card without the wildcard flag', () => {
  it('has no activation toggle', () => {
    const wrapper = mount(ModelCard, { props: { item: PACK, selectionMode: false, selected: false, blurMature: false } })
    expect(wrapper.find('[data-testid="toggle-active"]').exists()).toBe(false)
  })
})
