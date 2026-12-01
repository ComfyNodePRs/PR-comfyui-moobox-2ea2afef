/**
 * Statistics tiles that open a library view (#10, frontend part): the tiles
 * link to a library, to LoRAs in a sort the list endpoint already takes or to
 * LoRAs with a search token (`used:0`), and the library page applies a
 * `?sort=` deep link once.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, type PropType } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { setFetch } from '@/api/http'
import { clearBrowseView } from '@/utils/browse'

const json = (value: unknown) => new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } })

afterEach(() => {
  setFetch(null)
  clearBrowseView()
  localStorage.clear()
  document.body.innerHTML = ''
})

describe('Statistics tiles', () => {
  it('link the storage, usage, unused and library tiles to library views; the total stays plain', async () => {
    setFetch(async (input) => json({ success: true, data: String(input).includes('collection-overview') ? { unused_loras: 12 } : {} }))
    const StatsPage = (await import('@/pages/StatsPage.vue')).default
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/stats', component: StatsPage }, { path: '/:any(.*)', component: { render: () => null } }] })
    await router.push('/stats')
    const wrapper = mount(RouterView, { global: { plugins: [router] } })
    await flushPromises()
    const links = wrapper.findAll('[data-testid="stats-tile-link"]').map((link) => [link.find('span').text(), decodeURIComponent(link.attributes('href') ?? '')])
    expect(links).toEqual([
      ['Total storage', '/loras?sort=size:desc'],
      ['Generations', '/loras?sort=usage:desc'],
      ['Usage rate', '/loras?sort=usage:asc'],
      ['Unused LoRAs', '/loras?q=used:0'],
      ['LoRAs', '/loras'],
      ['Checkpoints', '/checkpoints'],
      ['Embeddings', '/embeddings'],
    ])
    expect(wrapper.findAll('ul[aria-label="Statistics"] > li')).toHaveLength(8)
    expect(wrapper.findAll('[data-testid="stats-tile-link"]')[3].text()).toContain('12')
  })
})

const GridStub = defineComponent({
  props: { items: { type: Array as PropType<unknown[]>, required: true } },
  setup(props, { expose, slots }) {
    expose({ scrollToTop: () => undefined, scrollToIndex: () => undefined, scrollTo: () => undefined, scrollOffset: () => 0 })
    return () => h('div', props.items.map((entry, index) => slots.default?.({ item: entry, index })))
  },
})

describe('LibraryPage ?sort= deep link', () => {
  async function open(path: string) {
    const urls: string[] = []
    setFetch(async (input) => {
      const url = String(input)
      urls.push(url)
      if (/\/loras\/list/.test(url)) return json({ items: [], total: 0, page: 1, total_pages: 0 })
      if (url.includes('unified-folder-tree')) return json({ tree: {} })
      if (url.includes('/settings')) return json({ success: true, settings: {} })
      return json({ success: true, base_models: [], tags: [] })
    })
    const LibraryPage = (await import('@/pages/LibraryPage.vue')).default
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/loras', component: LibraryPage, props: { prefix: 'loras' } }] })
    await router.push(path)
    const wrapper = mount(RouterView, { global: { plugins: [router], stubs: { VirtualGrid: GridStub, ModelDrawer: true } } })
    await flushPromises()
    return { wrapper, router, lists: () => urls.filter((url) => /\/loras\/list/.test(url)) }
  }

  it('applies an offered sort and drops the parameter', async () => {
    const { wrapper, router, lists } = await open('/loras?sort=size:desc')
    expect(lists().at(-1)).toContain('sort_by=size%3Adesc')
    expect(router.currentRoute.value.query.sort).toBeUndefined()
    wrapper.unmount()
  })

  it('ignores a sort the library does not offer', async () => {
    const { wrapper, router, lists } = await open('/loras?sort=bogus')
    expect(lists().at(-1)).not.toContain('bogus')
    expect(router.currentRoute.value.query.sort).toBeUndefined()
    wrapper.unmount()
  })
})
