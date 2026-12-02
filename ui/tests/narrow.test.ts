/**
 * Narrow-window layout (#13): below 1100px the folder panel and the quick
 * view open as overlay drawers (Sheet: modal dialog, Escape closes, focus
 * trapped) and Quick view, Select, Refresh and Tools move into one toolbar
 * overflow menu; wide windows keep the docked panels and separate buttons.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { defineComponent, h, type PropType } from 'vue'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import { clearBrowseView } from '@/utils/browse'
import PanelOverlay from '@/components/PanelOverlay.vue'

const GridStub = defineComponent({
  props: { items: { type: Array as PropType<unknown[]>, required: true } },
  setup(props, { expose, slots }) {
    expose({
      scrollToTop: () => undefined,
      scrollToIndex: () => undefined,
      scrollTo: () => undefined,
      scrollOffset: () => 0,
      anchor: () => ({ index: 0, offset: 0 }),
      scrollToAnchor: () => undefined,
    })
    return () => h('div', props.items.map((entry, index) => slots.default?.({ item: entry, index })))
  },
})

const ITEM: ModelItem = { model_name: 'Model A', file_name: 'model-a', file_path: 'D:/loras/model-a.safetensors', folder: '', preview_url: '', base_model: 'SDXL 1.0' }

function installBackend(): void {
  setFetch(async (input) => {
    const url = String(input)
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    if (url.includes('/init-status')) return json({ status: 'complete' })
    if (/\/loras\/list/.test(url)) return json({ items: [ITEM], total: 1, page: 1, total_pages: 1 })
    if (url.includes('unified-folder-tree')) return json({ tree: { styles: {} } })
    if (url.includes('base-models')) return json({ base_models: [] })
    if (url.includes('top-tags')) return json({ tags: [] })
    if (url.includes('/settings')) return json({ success: true, settings: {} })
    return json({ success: true })
  })
}

/** jsdom has no matchMedia: `narrow` answers the 1100px queries; the 1280px quick-view query matches only when wide. */
function mockMedia(narrow: boolean): void {
  window.matchMedia = ((query: string) => ({
    matches: query.includes('1100px') ? narrow : query.includes('1280px') ? !narrow : false,
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  })) as typeof window.matchMedia
}

async function mountPage() {
  const LibraryPage = (await import('@/pages/LibraryPage.vue')).default
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/loras', component: LibraryPage, props: { prefix: 'loras' } }] })
  await router.push('/loras')
  const wrapper = mount(RouterView, {
    global: { plugins: [router], stubs: { VirtualGrid: GridStub, ModelDrawer: { template: '<div data-testid="drawer" />' } } },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

const body = () => new DOMWrapper(document.body)

async function escape(): Promise<void> {
  document.activeElement?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
  await flushPromises()
}

async function openMenu(label: string): Promise<string[]> {
  await body().get(`button[aria-label="${label}"]`).trigger('keydown', { key: 'Enter' })
  await flushPromises()
  return [...document.body.querySelectorAll('[role^="menuitem"]')].map((item) => item.textContent?.trim() ?? '')
}

async function chooseItem(text: string): Promise<void> {
  ;[...document.body.querySelectorAll<HTMLElement>('[role^="menuitem"]')].find((item) => item.textContent?.trim() === text)!.click()
  await flushPromises()
}

describe('PanelOverlay', () => {
  afterEach(() => (document.body.innerHTML = ''))

  it('renders the panel in place while docked', () => {
    const wrapper = mount(PanelOverlay, { props: { overlay: false, open: true, side: 'left', label: 'Folders' }, slots: { default: '<aside data-testid="panel" />' } })
    expect(wrapper.find('[data-testid="panel"]').exists()).toBe(true)
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
  })

  it('opens the panel as a labelled modal drawer that Escape closes', async () => {
    const wrapper = mount(PanelOverlay, {
      props: { overlay: true, open: true, side: 'left', label: 'Folders' },
      slots: { default: '<aside data-testid="panel"><button>inside</button></aside>' },
      attachTo: document.body,
    })
    await flushPromises()
    const dialog = body().get('[role="dialog"]')
    expect(dialog.attributes('aria-modal')).toBe('true')
    expect(dialog.text()).toContain('Folders')
    expect(dialog.find('[data-testid="panel"]').exists()).toBe(true)
    await escape()
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('renders nothing while closed as an overlay', () => {
    mount(PanelOverlay, { props: { overlay: true, open: false, side: 'right', label: 'Quick view' }, slots: { default: '<aside data-testid="panel" />' }, attachTo: document.body })
    expect(document.body.querySelector('[data-testid="panel"]')).toBeNull()
  })
})

describe('LibraryPage in a narrow window', () => {
  const originalMatchMedia = window.matchMedia
  beforeEach(() => localStorage.clear())
  afterEach(() => {
    window.matchMedia = originalMatchMedia
    setFetch(null)
    clearBrowseView()
    document.body.innerHTML = ''
  })

  it('opens the folder panel as an overlay drawer and closes it on Escape and after picking a folder', async () => {
    mockMedia(true)
    installBackend()
    const wrapper = await mountPage()
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    await body().get('button[aria-label="Folders"][aria-controls="folders-loras"]').trigger('click')
    await flushPromises()
    const dialog = body().get('[role="dialog"]')
    expect(dialog.find('#folders-loras').exists()).toBe(true)
    await escape()
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    await body().get('button[aria-label="Folders"][aria-controls="folders-loras"]').trigger('click')
    await flushPromises()
    await body().get('[role="dialog"] [data-folder-path="styles"] [data-folder-select]').trigger('click')
    await flushPromises()
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    // Narrow-window toggling is not remembered.
    expect(localStorage.getItem('lm-ui.library.loras.folders')).toBeNull()
    wrapper.unmount()
  })

  it('collects Quick view, Select, Refresh and Tools in one overflow menu; Quick view opens as an overlay', async () => {
    mockMedia(true)
    installBackend()
    const wrapper = await mountPage()
    expect(body().find('button[aria-label="Tools"]').exists()).toBe(false)
    expect(body().find('button[aria-label="Quick view"]').exists()).toBe(false)
    const items = await openMenu('More actions')
    expect(items.slice(0, 3)).toEqual(['Quick view', 'Select', 'Refresh'])
    // ...followed by the nine Tools entries (organize, duplicates, excluded, recently deleted, fetch all, missing previews, metadata refresh,
    // missing licences, rebuild).
    expect(items).toHaveLength(12)
    expect(items.slice(8, 10)).toEqual(['Fetch missing previews', 'Refresh metadata from Civitai'])
    expect(items).toContain('Recently deleted…')
    await chooseItem('Quick view')
    const dialog = body().get('[role="dialog"]')
    expect(dialog.find('[data-testid="inspector"]').exists()).toBe(true)
    // Hiding the overlay does not switch the docked quick view off.
    await dialog.get('button[aria-label="Hide quick view"]').trigger('click')
    await flushPromises()
    expect(document.body.querySelector('[data-testid="inspector"]')).toBeNull()
    expect(localStorage.getItem('lm-ui.inspector')).toBeNull()

    await openMenu('More actions')
    await chooseItem('Select')
    expect(body().find('[data-testid="selection-bar"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('keeps the docked panels and the separate buttons in a wide window', async () => {
    mockMedia(false)
    installBackend()
    const wrapper = await mountPage()
    expect(body().find('button[aria-label="More actions"]').exists()).toBe(false)
    expect(body().find('button[aria-label="Tools"]').exists()).toBe(true)
    expect(body().find('[data-testid="inspector"]').exists()).toBe(true)
    await body().get('button[aria-label="Folders"][aria-controls="folders-loras"]').trigger('click')
    await flushPromises()
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    expect(body().get('#folders-loras').isVisible()).toBe(true)
    wrapper.unmount()
  })
})
