/**
 * Library health group of the Filters flyout: one checkbox per health flag
 * with its facet count, toggling the flag in useLibraryFilters; the LoRA
 * library asks the health facet and offers "No trigger words", the other
 * libraries do not.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, type PropType } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { setFetch } from '@/api/http'
import LibraryFilterPanel from '@/components/LibraryFilterPanel.vue'
import { clearBrowseView } from '@/utils/browse'

const json = (value: unknown) => new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } })

afterEach(() => {
  setFetch(null)
  clearBrowseView()
  localStorage.clear()
  document.body.innerHTML = ''
})

const selected = { baseModels: [], tags: [], modelTypes: [], tagLogic: 'any' as const, creditRequired: null, allowSelling: null }

describe('Library health group', () => {
  it('shows one checkbox per option with its count and emits the flag', async () => {
    const wrapper = mount(LibraryFilterPanel, {
      props: {
        groups: [],
        selected: { ...selected, health: ['never_used' as const] },
        idPrefix: 'loras',
        health: [
          { flag: 'no_preview', count: 3 },
          { flag: 'never_used', count: 0 },
          { flag: 'no_hash', count: null },
        ],
      },
    })
    const group = wrapper.get('[data-testid="health-filter-group"]')
    expect(group.get('h3').text()).toBe('Library health')
    const rows = group.findAll('label').map((label) => [label.text(), (label.get('input').element as HTMLInputElement).checked])
    expect(rows).toEqual([
      ['No preview3', false],
      ['Never used0', true],
      ['No hash', false],
    ])
    expect(group.get('[role="group"]').attributes('aria-labelledby')).toBe('loras-health-title')
    await group.findAll('input')[0].trigger('change')
    expect(wrapper.emitted('health')).toEqual([['no_preview']])
    wrapper.unmount()
  })

  it('is absent without options (recipes)', () => {
    const wrapper = mount(LibraryFilterPanel, { props: { groups: [], selected, idPrefix: 'recipes' } })
    expect(wrapper.find('[data-testid="health-filter-group"]').exists()).toBe(false)
    wrapper.unmount()
  })
})

const GridStub = defineComponent({
  props: { items: { type: Array as PropType<unknown[]>, required: true } },
  setup(props, { expose, slots }) {
    expose({ scrollToTop: () => undefined, scrollToIndex: () => undefined, scrollTo: () => undefined, scrollOffset: () => 0 })
    return () => h('div', props.items.map((entry, index) => slots.default?.({ item: entry, index })))
  },
})

const PanelStub = defineComponent({
  props: { health: { type: Array as PropType<{ flag: string; count: number | null }[]>, default: undefined } },
  setup(props) {
    return () => h('div', { 'data-testid': 'panel' }, (props.health ?? []).map((option) => `${option.flag}=${option.count}`).join(','))
  },
})

describe('LibraryPage health facet', () => {
  async function open(prefix: 'loras' | 'checkpoints', path = `/${prefix}`) {
    const urls: string[] = []
    setFetch(async (input) => {
      const url = String(input)
      urls.push(url)
      if (url.includes('/list')) return json({ items: [], total: 0, page: 1, total_pages: 0 })
      if (url.includes('/facets')) return json({ success: true, total: 0, facets: { health: { no_preview: 4, no_hash: 1, no_metadata: 2, no_trigger_words: 5, never_used: 7 } } })
      if (url.includes('unified-folder-tree')) return json({ tree: {} })
      if (url.includes('/settings')) return json({ success: true, settings: {} })
      return json({ success: true, base_models: [], tags: [] })
    })
    const LibraryPage = (await import('@/pages/LibraryPage.vue')).default
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: `/${prefix}`, component: LibraryPage, props: { prefix } }] })
    await router.push(path)
    const wrapper = mount(RouterView, {
      global: { plugins: [router], stubs: { VirtualGrid: GridStub, ModelDrawer: true, LibraryFilterPanel: PanelStub, FilterFlyout: { template: '<div><slot /></div>' } } },
    })
    await flushPromises()
    return { wrapper, urls }
  }

  it('LoRAs: asks the health facet and passes every flag with its count', async () => {
    const { wrapper, urls } = await open('loras')
    expect(urls.some((url) => url.includes('/loras/facets') && url.includes('facet=health'))).toBe(true)
    expect(wrapper.get('[data-testid="panel"]').text()).toBe('no_preview=4,no_hash=1,no_metadata=2,no_trigger_words=5,never_used=7')
    wrapper.unmount()
  })

  it('checkpoints: no trigger-words option', async () => {
    const { wrapper } = await open('checkpoints')
    expect(wrapper.get('[data-testid="panel"]').text()).toBe('no_preview=4,no_hash=1,no_metadata=2,never_used=7')
    wrapper.unmount()
  })

  it('a ?q=used:0 deep link (Statistics) sends the usage range', async () => {
    const { wrapper, urls } = await open('loras', '/loras?q=used:0')
    const list = urls.filter((url) => url.includes('/loras/list')).at(-1) ?? ''
    expect(list).toContain('used_min=0')
    expect(list).toContain('used_max=0')
    wrapper.unmount()
  })
})
