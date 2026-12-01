/**
 * Compare (#8): 2-4 selected models side by side from the bulk bar, built
 * from the list items (no request), a column name opens that model.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, type PropType } from 'vue'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import { clearBrowseView } from '@/utils/browse'
import CompareDialog from '@/components/CompareDialog.vue'

function item(name: string, overrides: Partial<ModelItem> = {}): ModelItem {
  return { model_name: name, file_name: name.toLowerCase(), file_path: `D:/loras/${name}.safetensors`, folder: '', preview_url: '', base_model: 'SDXL 1.0', ...overrides }
}

const body = () => new DOMWrapper(document.body)

afterEach(() => {
  setFetch(null)
  clearBrowseView()
  document.body.innerHTML = ''
})

describe('CompareDialog', () => {
  it('puts each model in a column with base model, size, usage, folder, trigger words and tags', async () => {
    const items = [
      item('Ink', { file_size: 150 * 1024 * 1024, usage_count: 3, civitai: { trainedWords: ['ink', ' ink '] }, tags: ['style'] }),
      item('Neon', { base_model: 'Flux.1 D', folder: 'styles', tags: [] }),
      item('Pastel'),
    ]
    const wrapper = mount(CompareDialog, { props: { items, blurMature: false }, attachTo: document.body })
    await flushPromises()
    const table = body().get('[data-testid="compare-table"]')
    expect(body().get('[role="dialog"]').text()).toContain('Compare 3 models')
    expect(table.findAll('thead th').map((cell) => cell.find('button').text())).toEqual(['Ink', 'Neon', 'Pastel'])
    const row = (label: string) => table.findAll('tbody tr').find((tr) => tr.get('th').text() === label)!.findAll('td').map((cell) => cell.text())
    expect(row('Base model')).toEqual(['SDXL 1.0', 'Flux.1 D', 'SDXL 1.0'])
    expect(row('Size')).toEqual(['150.0 MB', '-', '-'])
    expect(row('Used')).toEqual(['3 times', '0 times', '0 times'])
    expect(row('Trigger words')[0]).toBe('ink')
    expect(row('Tags')).toEqual(['style', 'None', 'None'])

    await table.findAll('thead th button')[1].trigger('click')
    expect(wrapper.emitted('open')?.[0]).toEqual([items[1]])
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

describe('LibraryPage bulk Compare', () => {
  it('is enabled for 2 to 4 selected models and opens the comparison', async () => {
    const items = ['A', 'B', 'C', 'D', 'E'].map((name) => item(`Model ${name}`))
    setFetch(async (input) => {
      const url = String(input)
      const json = (value: unknown) => new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } })
      if (/\/loras\/list/.test(url)) return json({ items, total: 5, page: 1, total_pages: 1 })
      if (url.includes('unified-folder-tree')) return json({ tree: {} })
      if (url.includes('/settings')) return json({ success: true, settings: {} })
      return json({ success: true, base_models: [], tags: [] })
    })
    const LibraryPage = (await import('@/pages/LibraryPage.vue')).default
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/loras', component: LibraryPage, props: { prefix: 'loras' } }] })
    await router.push('/loras')
    const wrapper = mount(RouterView, { global: { plugins: [router], stubs: { VirtualGrid: GridStub, ModelDrawer: true } }, attachTo: document.body })
    await flushPromises()

    const select = async (name: string) => {
      body().get(`button[data-grid-primary][aria-label$="${name}"]`).element.dispatchEvent(new MouseEvent('click', { bubbles: true, ctrlKey: true, detail: 1 }))
      await flushPromises()
    }
    await select('Model A')
    const compare = () => body().get('[data-testid="bulk-compare"]')
    expect(compare().attributes('disabled')).toBeDefined()
    await select('Model C')
    expect(compare().attributes('disabled')).toBeUndefined()
    for (const name of ['Model B', 'Model D', 'Model E']) await select(name)
    expect(compare().attributes('disabled')).toBeDefined()
    await select('Model E')
    await compare().trigger('click')
    await flushPromises()
    expect(body().get('[data-testid="compare-table"]').findAll('thead th button').map((button) => button.text())).toEqual([
      'Model A',
      'Model B',
      'Model C',
      'Model D',
    ])
    wrapper.unmount()
  })
})
