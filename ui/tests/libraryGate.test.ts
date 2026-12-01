/**
 * Library groundwork (Phase 10 step 5): the capability flags of config/libraries.ts,
 * the gate of opt-in libraries (disabled / no folder / ready), the rail entry that
 * only exists while the feature is on, and the Other models page (sub-type badge,
 * no download, no template tools).
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { defineComponent, h, type PropType } from 'vue'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import AppRail from '@/components/AppRail.vue'
import LibraryGate from '@/components/LibraryGate.vue'
import { useAppSettings } from '@/composables/useAppSettings'
import { isLibraryEnabled, LIBRARIES, MODEL_PREFIXES } from '@/config/libraries'
import { enabledFeatureTabs } from '@/config/navigation'
import { routes } from '@/router'
import { clearBrowseView } from '@/utils/browse'
import { t } from '@/i18n'

interface Backend {
  settings: Record<string, unknown>
  roots: Record<string, string[]>
  posted: unknown[]
  urls: string[]
}

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

const VAE: ModelItem = {
  model_name: 'My VAE',
  file_name: 'my-vae',
  file_path: 'D:/vae/my-vae.safetensors',
  folder: '',
  preview_url: '',
  base_model: '',
  sub_type: 'vae',
  tags: [],
}

function installBackend(initial: Partial<Backend> = {}): Backend {
  const backend: Backend = { settings: {}, roots: { vae: ['D:/vae'] }, posted: [], urls: [], ...initial }
  setFetch(async (input, init) => {
    const url = String(input)
    backend.urls.push(url)
    if (url.includes('/settings') && init?.method === 'POST') {
      const changes = JSON.parse(String(init.body)) as Record<string, unknown>
      backend.posted.push(changes)
      backend.settings = { ...backend.settings, ...changes }
      return json({ success: true })
    }
    if (url.includes('/settings')) return json({ success: true, settings: backend.settings })
    if (url.includes('/other/roots_by_subtype')) return json({ success: true, roots_by_subtype: backend.roots })
    if (url.includes('/other/list')) return json({ items: [VAE], total: 1, page: 1, total_pages: 1 })
    if (url.includes('/init-status')) return json({ status: 'complete' })
    if (url.includes('unified-folder-tree')) return json({ tree: {} })
    if (url.includes('base-models')) return json({ base_models: [] })
    if (url.includes('top-tags')) return json({ tags: [] })
    if (url.includes('model-types')) return json({ model_types: [{ type: 'vae', count: 1 }] })
    return json({ success: true, queue: [], groups: [], totals: {} })
  })
  return backend
}

beforeEach(() => {
  useAppSettings().settings.value = null
  localStorage.clear()
})

afterEach(() => {
  setFetch(null)
  clearBrowseView()
  document.body.innerHTML = ''
})

describe('library config', () => {
  it('Other models is an opt-in library without download, templates, send and update checks', () => {
    expect(LIBRARIES.other).toMatchObject({
      feature: 'enable_other_models',
      rootsBySubType: true,
      templates: null,
      download: false,
      sendToComfy: false,
      supportsUpdates: false,
      subTypeBadge: true,
    })
    for (const prefix of MODEL_PREFIXES) expect(LIBRARIES[prefix]).toMatchObject({ download: true, subTypeBadge: false })
    expect(MODEL_PREFIXES.some((prefix) => LIBRARIES[prefix].feature)).toBe(false)
  })

  it('reads the default root per library: a key for the model types, the item sub-type for Other models', () => {
    expect(LIBRARIES.loras.defaultRoot({ default_lora_root: 'D:/loras' })).toBe('D:/loras')
    expect(LIBRARIES.checkpoints.defaultRoot({ default_checkpoint_root: 'D:/ckpt' })).toBe('D:/ckpt')
    expect(LIBRARIES.embeddings.defaultRoot(null)).toBe('')
    const settings = { default_other_roots: { vae: 'D:/vae', upscaler: 'D:/up' } }
    expect(LIBRARIES.other.defaultRoot(settings, VAE)).toBe('D:/vae')
    expect(LIBRARIES.other.defaultRoot(settings, { ...VAE, sub_type: 'upscaler' })).toBe('D:/up')
    expect(LIBRARIES.other.defaultRoot(settings)).toBe('')
  })

  it('isLibraryEnabled: always on without a feature, otherwise only for true', () => {
    expect(isLibraryEnabled(LIBRARIES.loras, null)).toBe(true)
    expect(isLibraryEnabled(LIBRARIES.other, null)).toBe(false)
    expect(isLibraryEnabled(LIBRARIES.other, { enable_other_models: false })).toBe(false)
    expect(isLibraryEnabled(LIBRARIES.other, { enable_other_models: true })).toBe(true)
    expect(enabledFeatureTabs({ enable_other_models: true }).map((tab) => tab.to)).toEqual(['/other'])
    expect(enabledFeatureTabs({})).toEqual([])
  })

  it('routes every library through the gate wrapper as a grid page', () => {
    for (const name of ['loras', 'checkpoints', 'embeddings', 'other']) {
      const route = routes.find((entry) => entry.name === name)!
      expect(route.path).toBe(`/${name}`)
      expect(route.props).toEqual({ prefix: name })
      expect(route.meta?.layout).toBe('grid')
    }
  })
})

describe('LibraryGate', () => {
  const mountGate = async (prefix: 'loras' | 'other') => {
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }] })
    await router.push('/')
    const wrapper = mount(LibraryGate, {
      props: { prefix },
      slots: { default: '<p data-testid="page">page</p>' },
      global: { plugins: [router] },
      attachTo: document.body,
    })
    await flushPromises()
    return wrapper
  }

  it('shows the disabled state; the button posts the feature setting, then the page shows', async () => {
    const backend = installBackend({ settings: { enable_other_models: false } })
    const wrapper = await mountGate('other')
    expect(wrapper.find('[data-testid="page"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="library-gate-disabled"]').text()).toContain('Other models is turned off')
    await wrapper.get('[data-testid="library-gate-enable"]').trigger('click')
    await flushPromises()
    expect(backend.posted).toEqual([{ enable_other_models: true }])
    expect(wrapper.find('[data-testid="page"]').exists()).toBe(true)
    expect(useAppSettings().settings.value?.enable_other_models).toBe(true)
  })

  it('shows the no-folder state with a link to the library settings while no sub-type has a folder', async () => {
    installBackend({ settings: { enable_other_models: true }, roots: { vae: [], upscaler: [] } })
    const wrapper = await mountGate('other')
    expect(wrapper.find('[data-testid="page"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="library-gate-no-folder"]').get('a').attributes('href')).toBe('/settings/library')
  })

  it('renders the page when enabled and a folder exists', async () => {
    installBackend({ settings: { enable_other_models: true } })
    const wrapper = await mountGate('other')
    expect(wrapper.find('[data-testid="page"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid^="library-gate"]').exists()).toBe(false)
  })

  it('shows an error when the settings cannot be read', async () => {
    setFetch(async () => new Response('boom', { status: 500 }))
    const wrapper = await mountGate('other')
    expect(wrapper.find('[role="alert"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="page"]').exists()).toBe(false)
  })

  it('lets an always-on library through without reading anything', async () => {
    const backend = installBackend()
    const wrapper = await mountGate('loras')
    expect(wrapper.find('[data-testid="page"]').exists()).toBe(true)
    expect(backend.urls).toEqual([])
  })
})

describe('rail entry', () => {
  async function mountRail(settings: Record<string, unknown>) {
    installBackend({ settings })
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push('/loras')
    const wrapper = mount(AppRail, { global: { plugins: [router] }, attachTo: document.body })
    await flushPromises()
    return { wrapper, hrefs: wrapper.get('nav[aria-label="Main navigation"]').findAll('a').map((link) => link.attributes('href')) }
  }

  it('has no Other models entry while the feature is off', async () => {
    const { wrapper, hrefs } = await mountRail({ enable_other_models: false })
    expect(hrefs).not.toContain('/other')
    wrapper.unmount()
  })

  it('lists Other models after Embeddings, before Recipes, once the feature is on', async () => {
    const { wrapper, hrefs } = await mountRail({ enable_other_models: true })
    expect(hrefs.slice(0, 6)).toEqual(['/loras', '/loras', '/checkpoints', '/embeddings', '/other', '/recipes'])
    expect(wrapper.find('a[href="/other"]').attributes('aria-label')).toBe(t('nav.other'))
    wrapper.unmount()
  })
})

describe('Other models page', () => {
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

  const originalMatchMedia = window.matchMedia
  afterEach(() => {
    window.matchMedia = originalMatchMedia
  })

  async function mountOther() {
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
    await router.push('/other')
    const wrapper = mount(RouterView, {
      global: { plugins: [router], stubs: { VirtualGrid: GridStub, ModelDrawer: { template: '<div />' } } },
      attachTo: document.body,
    })
    await flushPromises()
    return wrapper
  }

  it('lists the files with a sub-type badge and offers no download', async () => {
    const backend = installBackend({ settings: { enable_other_models: true } })
    const wrapper = await mountOther()
    const body = new DOMWrapper(document.body)
    expect(body.get('[data-testid="sub-type"]').text()).toBe('vae')
    expect(body.text()).not.toContain(t('download.open'))
    expect(backend.urls.some((url) => url.includes('/other/list'))).toBe(true)
    wrapper.unmount()
  })

  it('shows the disabled gate instead of the page and loads no list', async () => {
    const backend = installBackend({ settings: {} })
    const wrapper = await mountOther()
    expect(new DOMWrapper(document.body).find('[data-testid="library-gate-disabled"]').exists()).toBe(true)
    expect(backend.urls.some((url) => url.includes('/other/list'))).toBe(false)
    wrapper.unmount()
  })
})
