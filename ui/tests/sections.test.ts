/**
 * Group by (Phase 9 item 6): the section row map, keyboard movement across
 * headers, the virtual grid with header rows, the list loader and the View
 * option that sends `section_by`.
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { modelListParams } from '@/api/endpoints'
import type { PagedResponse } from '@/api/types'
import ViewPopover from '@/components/ViewPopover.vue'
import VirtualGrid from '@/components/VirtualGrid.vue'
import { gridStep } from '@/composables/useGridKeyboard'
import { useInfiniteList } from '@/composables/useInfiniteList'
import { useLibraryFilters } from '@/composables/useLibraryFilters'
import { LIBRARIES } from '@/config/libraries'
import { anchorInRows, buildRows, itemRowTop, SECTION_HEADER_HEIGHT, type GridMetrics } from '@/utils/gridLayout'

const metrics = (columns: number): GridMetrics => ({ columns, gap: 10, itemWidth: 100, itemHeight: 50 })
const H = SECTION_HEADER_HEIGHT

describe('buildRows', () => {
  it('is uniform without sections', () => {
    const layout = buildRows(10, undefined, metrics(4), H)
    expect(layout.rowCount).toBe(3)
    expect(layout.height).toBe(3 * 60 - 10)
    expect(layout.at(2)).toMatchObject({ top: 120, first: 8, last: 10, header: false })
    expect(layout.rowAtOffset(65)).toBe(1)
    expect(layout.rowOfItem(9)).toBe(2)
  })

  it('puts a header before each section and starts every section on a new row', () => {
    // 3 + 5 items in 4 columns: header, 1 row, header, 2 rows.
    const layout = buildRows(8, [{ key: 'a', count: 3 }, { key: 'b', count: 5 }], metrics(4), H)
    expect(layout.rowCount).toBe(5)
    expect(layout.sizes).toEqual([3, 5])
    const rows = Array.from({ length: layout.rowCount }, (_, row) => layout.at(row))
    expect(rows.map((row) => [row.header, row.first, row.last])).toEqual([
      [true, 0, 0],
      [false, 0, 3],
      [true, 3, 3],
      [false, 3, 7],
      [false, 7, 8],
    ])
    expect(rows[1].top).toBe(H + 10)
    expect(rows[2].top).toBe(H + 10 + 50 + 10)
    expect(layout.height).toBe(rows[4].top + 50)
    // A header and the row after it share the first item; the item row wins.
    expect(layout.rowOfItem(3)).toBe(3)
    expect(layout.rowOfItem(0)).toBe(1)
    expect(layout.rowOfItem(7)).toBe(4)
    expect(layout.rowAtOffset(0)).toBe(0)
    expect(layout.rowAtOffset(rows[3].top + 5)).toBe(3)
    expect(layout.rowAtOffset(99999)).toBe(4)
  })

  it('follows the column count', () => {
    const sections = [{ key: 'a', count: 5 }, { key: 'b', count: 5 }]
    expect(buildRows(10, sections, metrics(5), H).rowCount).toBe(4)
    expect(buildRows(10, sections, metrics(2), H).rowCount).toBe(8)
    expect(buildRows(10, sections, metrics(1), H).rowCount).toBe(12)
  })

  it('shows only sections that have a loaded item and clamps the last one to the loaded count', () => {
    const layout = buildRows(5, [{ key: 'a', count: 3 }, { key: 'b', count: 100 }, { key: 'c', count: 4 }], metrics(4), H)
    expect(layout.sizes).toEqual([3, 2, 0])
    expect(layout.rowCount).toBe(4)
  })

  it('keeps items past the sections visible without a header', () => {
    const layout = buildRows(6, [{ key: 'a', count: 2 }], metrics(4), H)
    expect(layout.sizes).toEqual([2, 4])
    expect(Array.from({ length: layout.rowCount }, (_, row) => layout.at(row).header)).toEqual([true, false, false])
  })

  it('anchors on the first item of the top row, with a signed offset over a header', () => {
    const layout = buildRows(8, [{ key: 'a', count: 3 }, { key: 'b', count: 5 }], metrics(4), H)
    expect(anchorInRows(0, layout)).toEqual({ index: 0, offset: -(H + 10) })
    const second = layout.at(3)
    expect(anchorInRows(second.top + 7, layout)).toEqual({ index: 3, offset: 7 })
    expect(itemRowTop(3, layout)).toBe(second.top)
    // Restoring `index` + `offset` lands on the same pixel.
    const anchor = anchorInRows(layout.at(2).top + 4, layout)
    expect(itemRowTop(anchor.index, layout) + anchor.offset).toBe(layout.at(2).top + 4)
  })
})

describe('gridStep across sections', () => {
  // Sections of 3 and 5 items in 4 columns: rows [0 1 2] [3 4 5 6] [7].
  const shape = { columns: 4, count: 8, pageRows: 2, sections: [3, 5] }

  it('moves down within a section and into the next one, keeping the column', () => {
    expect(gridStep(3, 'ArrowDown', shape)).toBe(7)
    expect(gridStep(1, 'ArrowDown', shape)).toBe(4)
    expect(gridStep(2, 'ArrowDown', shape)).toBe(5)
    expect(gridStep(7, 'ArrowDown', shape)).toBe(7)
  })

  it('moves up within a section and into the last row of the previous one', () => {
    expect(gridStep(7, 'ArrowUp', shape)).toBe(3)
    expect(gridStep(5, 'ArrowUp', shape)).toBe(2)
    expect(gridStep(6, 'ArrowUp', shape)).toBe(2)
    expect(gridStep(0, 'ArrowUp', shape)).toBe(0)
  })

  it('walks the flat order left and right and pages by rows', () => {
    expect(gridStep(2, 'ArrowRight', shape)).toBe(3)
    expect(gridStep(3, 'ArrowLeft', shape)).toBe(2)
    expect(gridStep(0, 'PageDown', shape)).toBe(7)
    expect(gridStep(7, 'PageUp', shape)).toBe(0)
    expect(gridStep(1, 'End', shape)).toBe(7)
  })

  it('keeps the flat movement without sections', () => {
    expect(gridStep(1, 'ArrowDown', { columns: 4, count: 8, pageRows: 1 })).toBe(5)
  })
})

describe('VirtualGrid sections', () => {
  const scrollTops = new WeakMap<Element, number>()
  beforeAll(() => {
    Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, get: () => 300 })
    Object.defineProperty(HTMLElement.prototype, 'scrollTop', {
      configurable: true,
      get(this: Element) {
        return scrollTops.get(this) ?? 0
      },
      set(this: Element, value: number) {
        scrollTops.set(this, value)
      },
    })
  })
  afterAll(() => {
    delete (HTMLElement.prototype as { clientHeight?: number }).clientHeight
    delete (HTMLElement.prototype as { scrollTop?: number }).scrollTop
  })
  afterEach(() => {
    document.body.innerHTML = ''
  })

  const ITEMS = Array.from({ length: 12 }, (_, index) => `i${index}`)
  const SECTIONS = [{ key: 'A', count: 4 }, { key: 'B', count: 8 }]

  function mountGrid(sections?: { key: string; count: number }[]) {
    const Host = defineComponent({
      setup: () => () =>
        h(
          VirtualGrid<string>,
          { items: ITEMS, itemKey: (item: string) => item, minItemWidth: 210, layout: 'list', sections, overscan: 20 },
          {
            default: ({ item }: { item: string }) => h('button', { type: 'button', 'data-grid-primary': '' }, item),
            section: ({ section }: { section: { key: string; count: number } }) => h('h3', `${section.key} (${section.count})`),
          },
        ),
    })
    return mount(Host, { attachTo: document.body })
  }

  it('renders a full-width header before each section and keeps every item', async () => {
    const wrapper = mountGrid(SECTIONS)
    await flushPromises()
    const body = new DOMWrapper(document.body)
    expect(body.findAll('[data-grid-section]').map((header) => header.text())).toEqual(['A (4)', 'B (8)'])
    expect(body.findAll('[data-grid-key]').map((cell) => cell.attributes('data-grid-key'))).toEqual(ITEMS)
    // Items and headers follow each other in order.
    const order = [...document.querySelectorAll('[data-grid-section], [data-grid-key]')].map((el) => el.textContent)
    expect(order.slice(0, 2)).toEqual(['A (4)', 'i0'])
    expect(order[5]).toBe('B (8)')
    expect((body.get('[data-grid-section]').element as HTMLElement).style.gridColumn).toBe('1 / -1')
    wrapper.unmount()
  })

  it('renders no header rows without sections', async () => {
    const wrapper = mountGrid()
    await flushPromises()
    expect(document.querySelectorAll('[data-grid-section]')).toHaveLength(0)
    expect(document.querySelectorAll('[data-grid-key]')).toHaveLength(12)
    wrapper.unmount()
  })

  it('moves the keyboard cursor over a header with the arrows', async () => {
    const wrapper = mountGrid(SECTIONS)
    await flushPromises()
    const buttons = () => new DOMWrapper(document.body).findAll('button')
    buttons()[3].element.focus() // i3, last item of A (one column)
    document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, cancelable: true }))
    await flushPromises()
    expect(document.activeElement?.textContent).toBe('i4')
    wrapper.unmount()
  })
})

describe('useInfiniteList sections', () => {
  const page = (sections: { key: string; count: number }[], items: string[]): PagedResponse<string> => ({
    items,
    total: items.length,
    page: 1,
    page_size: 60,
    total_pages: 1,
    sections,
  })

  it('keeps the sections of the response and clears them on reset', async () => {
    const list = useInfiniteList<string>(async () => page([{ key: 'a', count: 2 }], ['x', 'y']))
    await list.loadMore()
    expect(list.sections.value).toEqual([{ key: 'a', count: 2 }])
    const reset = list.reset()
    expect(list.sections.value).toEqual([])
    await reset
    expect(list.sections.value).toEqual([{ key: 'a', count: 2 }])
  })

  it('has no sections for a flat response', async () => {
    const list = useInfiniteList<string>(async () => ({ items: ['x'], total: 1, page: 1, page_size: 60, total_pages: 1 }))
    await list.loadMore()
    expect(list.sections.value).toEqual([])
  })

  it('keeps the counts in step when items are removed', async () => {
    const list = useInfiniteList<string>(
      async () => page([{ key: 'a', count: 2 }, { key: 'b', count: 1 }], ['a1', 'a2', 'b1']),
      (item) => item[0],
    )
    await list.loadMore()
    list.removeWhere((item) => item === 'a1' || item === 'b1')
    expect(list.sections.value).toEqual([{ key: 'a', count: 1 }])
    expect(list.total.value).toBe(1)
  })
})

describe('Group by option', () => {
  beforeEach(() => localStorage.clear())

  it('sends section_by only when a grouping is chosen', () => {
    expect(modelListParams({ page: 1, pageSize: 60 }).section_by).toBeUndefined()
    expect(modelListParams({ page: 1, pageSize: 60, sectionBy: 'folder' }).section_by).toBe('folder')
  })

  it('persists per library, ignores an unknown stored value, and reloads the list when it changes', async () => {
    const loras = useLibraryFilters(LIBRARIES.loras)
    expect(loras.sectionBy.value).toBe('none')
    expect(loras.modelQuery().sectionBy).toBeUndefined()
    const before = loras.signature.value
    loras.sectionBy.value = 'base_model'
    await nextTick()
    expect(loras.signature.value).not.toBe(before)
    expect(loras.modelQuery().sectionBy).toBe('base_model')
    expect(JSON.parse(localStorage.getItem('lm-ui.library.loras') ?? '{}').sectionBy).toBe('base_model')
    expect(useLibraryFilters(LIBRARIES.loras).sectionBy.value).toBe('base_model')
    expect(useLibraryFilters(LIBRARIES.checkpoints).sectionBy.value).toBe('none')
    localStorage.setItem('lm-ui.library.loras', JSON.stringify({ sectionBy: 'tag' }))
    expect(useLibraryFilters(LIBRARIES.loras).sectionBy.value).toBe('none')
  })

  it('is a select in the View popover that Reset view sets back to None', async () => {
    const wrapper = mount(ViewPopover, {
      props: { idPrefix: 'loras', viewToggle: true, quickRowOption: false, groupByOption: true, view: 'grid', cardSize: 210, quickRow: false, shape: 'portrait', fit: 'cover', sectionBy: 'folder' },
      attachTo: document.body,
    })
    await wrapper.get('button').trigger('click')
    await flushPromises()
    const body = new DOMWrapper(document.body)
    const select = body.get<HTMLSelectElement>('[data-testid="group-by"]')
    expect(select.findAll('option').map((option) => option.text())).toEqual(['None', 'Base model', 'Folder'])
    expect(select.element.value).toBe('folder')
    await select.setValue('base_model')
    expect(wrapper.emitted('update:sectionBy')?.at(-1)).toEqual(['base_model'])
    await body.findAll('button').find((button) => button.text() === 'Reset view')!.trigger('click')
    expect(wrapper.emitted('update:sectionBy')?.at(-1)).toEqual(['none'])
    wrapper.unmount()
  })

  it('is not offered where the page does not group (recipes)', async () => {
    const wrapper = mount(ViewPopover, {
      props: { idPrefix: 'recipes', viewToggle: false, quickRowOption: false, groupByOption: false, view: 'grid', cardSize: 210, quickRow: false, shape: 'portrait', fit: 'cover' },
      attachTo: document.body,
    })
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(document.querySelector('[data-testid="group-by"]')).toBeNull()
    wrapper.unmount()
  })
})
