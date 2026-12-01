/**
 * Recent items and search history (#14): storage rules (per-library cap of
 * 20, 10 queries, de-duplication, validation on read, scoped clear) and the
 * empty search box that lists them with "Clear history".
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { setFetch } from '@/api/http'
import SearchCombobox from '@/components/SearchCombobox.vue'
import {
  buildHistoryOptions,
  clearHistory,
  readRecent,
  readSearches,
  recentEntries,
  RECENT_KEY,
  rememberItem,
  rememberSearch,
  SEARCH_HISTORY_KEY,
} from '@/utils/history'
import type { SuggestItem } from '@/utils/suggest'

const hit = (key: string, name = key): SuggestItem => ({ key, name, secondary: `${name}.safetensors`, thumb: '/p.png', payload: { big: 'object' } })

beforeEach(() => localStorage.clear())

describe('history storage', () => {
  it('keeps the last 20 opened items per library, newest first, once each, without the payload', () => {
    for (let index = 0; index < 25; index++) rememberItem('loras', hit(`k${index}`), index)
    rememberItem('loras', hit('k10'), 100)
    rememberItem('recipes', hit('r1'), 50)
    const store = readRecent()
    expect(store.loras).toHaveLength(20)
    expect(store.loras[0]).toEqual({ key: 'k10', name: 'k10', secondary: 'k10.safetensors', thumb: '/p.png', at: 100 })
    expect(store.loras.filter((item) => item.key === 'k10')).toHaveLength(1)
    expect(store.recipes.map((item) => item.key)).toEqual(['r1'])
    expect(localStorage.getItem(RECENT_KEY)).not.toContain('big')
  })

  it('keeps the last 10 searches, case-insensitively unique, and ignores blanks', () => {
    for (let index = 0; index < 12; index++) rememberSearch(`query ${index}`)
    rememberSearch('  ')
    rememberSearch('QUERY 5')
    const searches = readSearches()
    expect(searches).toHaveLength(10)
    expect(searches[0]).toBe('QUERY 5')
    expect(searches.filter((query) => query.toLowerCase() === 'query 5')).toHaveLength(1)
  })

  it('drops malformed stored data instead of failing', () => {
    localStorage.setItem(RECENT_KEY, JSON.stringify({ loras: [{ key: 1 }, { key: 'a', name: 'A', at: 1 }, null], checkpoints: 'nope' }))
    localStorage.setItem(SEARCH_HISTORY_KEY, JSON.stringify(['ok', 3, '', null]))
    expect(readRecent()).toEqual({ loras: [{ key: 'a', name: 'A', at: 1 }], checkpoints: [] })
    expect(readSearches()).toEqual(['ok'])
    localStorage.setItem(RECENT_KEY, '{broken')
    expect(readRecent()).toEqual({})
  })

  it('clears the searches and the recent items of the given libraries only', () => {
    rememberItem('loras', hit('a'))
    rememberItem('recipes', hit('b'))
    rememberSearch('x')
    clearHistory(['loras'])
    expect(readRecent()).toEqual({ recipes: [expect.objectContaining({ key: 'b' })] })
    expect(readSearches()).toEqual([])
    clearHistory()
    expect(readRecent()).toEqual({})
  })

  it('merges libraries newest first and adds "Clear history" only when there is history', () => {
    rememberItem('loras', hit('old'), 1)
    rememberItem('recipes', hit('new'), 2)
    const entries = recentEntries(readRecent(), ['loras', 'recipes'], 5)
    expect(entries.map((entry) => [entry.scope, entry.item.key])).toEqual([['recipes', 'new'], ['loras', 'old']])
    expect(buildHistoryOptions(entries, ['q'], 'x').map((option) => option.kind)).toEqual(['recent', 'recent', 'history', 'clear'])
    expect(buildHistoryOptions([], [], 'x')).toEqual([])
  })
})

describe('SearchCombobox history', () => {
  beforeEach(() => {
    setFetch(async () => new Response(JSON.stringify({ success: true, settings: {} }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
  })
  afterEach(() => {
    setFetch(null)
    document.body.innerHTML = ''
  })

  function mountBox(modelValue = '') {
    return mount(SearchCombobox, {
      props: { id: 'box', scope: 'loras', modelValue, placeholder: 'Search', label: 'Search LoRAs' },
      attachTo: document.body,
    })
  }

  it('lists the recent items of its library and the recent searches when the empty box is clicked', async () => {
    rememberItem('loras', hit('D:/a.safetensors', 'Model A'))
    rememberItem('checkpoints', hit('D:/c.safetensors', 'Checkpoint'))
    rememberSearch('anime')
    const wrapper = mountBox()
    await wrapper.get('input').trigger('click')
    await flushPromises()
    expect(wrapper.get('input').attributes('aria-expanded')).toBe('true')
    const listbox = wrapper.get('[role="listbox"]')
    expect(listbox.text()).toContain('Recently opened')
    expect(listbox.text()).toContain('Model A')
    expect(listbox.text()).not.toContain('Checkpoint')
    expect(listbox.text()).toContain('Recent searches')
    expect(wrapper.findAll('[role="option"]').map((option) => option.text())).toEqual(expect.arrayContaining(['anime', 'Clear history']))

    await wrapper.findAll('[role="option"]').find((option) => option.text().includes('Model A'))!.trigger('click')
    expect(wrapper.emitted('choose')?.[0]?.[0]).toMatchObject({ kind: 'recent', item: { key: 'D:/a.safetensors' } })
    wrapper.unmount()
  })

  it('runs a past query and records committed ones', async () => {
    rememberSearch('anime')
    const wrapper = mountBox()
    await wrapper.get('input').trigger('click')
    await wrapper.findAll('[role="option"]').find((option) => option.text() === 'anime')!.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['anime'])
    expect(wrapper.emitted('commit')?.[0]).toEqual(['anime'])

    await wrapper.setProps({ modelValue: 'style' })
    await wrapper.get('input').trigger('keydown', { key: 'Enter' })
    expect(readSearches()).toEqual(['style', 'anime'])
    wrapper.unmount()
  })

  it('clears the history from the list and shows nothing while there is none', async () => {
    rememberItem('loras', hit('a', 'Model A'))
    rememberSearch('anime')
    const wrapper = mountBox()
    await wrapper.get('input').trigger('click')
    await wrapper.findAll('[role="option"]').find((option) => option.text() === 'Clear history')!.trigger('click')
    expect(readSearches()).toEqual([])
    expect(readRecent().loras).toBeUndefined()
    await wrapper.get('input').trigger('click')
    expect(wrapper.get('input').attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })
})
