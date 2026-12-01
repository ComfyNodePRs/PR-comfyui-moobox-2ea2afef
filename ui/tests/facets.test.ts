/**
 * Facet counts: useFacets (debounced with the filter signature, aborts the
 * previous request, no counts on failure) and the alphabet bar's disabled
 * letters.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import AlphabetBar from '@/components/AlphabetBar.vue'
import { FACETS_DELAY_MS, useFacets, type FacetFetcher } from '@/composables/useFacets'
import type { FacetsResponse } from '@/api/types'

const response = (letter: Record<string, number>): FacetsResponse => ({
  total: 1,
  facets: { folder: { '': { direct: 1, total: 1 } }, letter, health: { no_preview: 1, never_used: 0 } },
})

describe('useFacets', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  function setup(fetcher: FacetFetcher) {
    const signature = ref('a')
    const scope = effectScope()
    const facets = scope.run(() => useFacets(signature, fetcher))!
    return { signature, facets, scope }
  }

  it('sends one request for a burst of filter changes, a moment after the last one', async () => {
    const fetcher = vi.fn<FacetFetcher>().mockResolvedValue(response({ A: 2 }))
    const { signature, facets, scope } = setup(fetcher)
    signature.value = 'b'
    await nextTick()
    vi.advanceTimersByTime(FACETS_DELAY_MS / 2)
    signature.value = 'c'
    await nextTick()
    vi.advanceTimersByTime(FACETS_DELAY_MS - 1)
    expect(fetcher).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    await flushPromises()
    expect(fetcher).toHaveBeenCalledTimes(1)
    expect(fetcher.mock.calls[0][0]).toEqual(['folder', 'letter', 'health'])
    expect(facets.letters.value).toEqual({ A: 2 })
    expect(facets.health.value).toEqual({ no_preview: 1, never_used: 0 })
    expect(facets.folders.value).toEqual({ '': { direct: 1, total: 1 } })
    scope.stop()
  })

  it('aborts the previous request and ignores its late answer', async () => {
    const pending: { resolve: (value: FacetsResponse) => void; signal: AbortSignal }[] = []
    const fetcher: FacetFetcher = (_names, signal) => new Promise((resolve) => pending.push({ resolve, signal }))
    const { facets, scope } = setup(fetcher)
    void facets.load()
    void facets.load()
    expect(pending[0].signal.aborted).toBe(true)
    expect(pending[1].signal.aborted).toBe(false)
    pending[1].resolve(response({ B: 1 }))
    await flushPromises()
    pending[0].resolve(response({ Z: 9 }))
    await flushPromises()
    expect(facets.letters.value).toEqual({ B: 1 })
    scope.stop()
    expect(pending[1].signal.aborted).toBe(true)
  })

  it('drops the counts when the request fails, without throwing', async () => {
    const fetcher = vi.fn<FacetFetcher>().mockResolvedValueOnce(response({ A: 1 })).mockRejectedValueOnce(new Error('500'))
    const { facets, scope } = setup(fetcher)
    await facets.load()
    expect(facets.letters.value).toEqual({ A: 1 })
    await expect(facets.load()).resolves.toBeUndefined()
    expect(facets.letters.value).toBeNull()
    expect(facets.folders.value).toBeNull()
    expect(facets.health.value).toBeNull()
    scope.stop()
  })
})

describe('AlphabetBar counts', () => {
  let wrapper: VueWrapper | null = null

  beforeEach(() => localStorage.setItem('lm-ui.alpha.open', 'true'))
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    localStorage.clear()
  })

  const button = (w: VueWrapper, value: string) => w.findAll('[role="group"] button').find((b) => b.text() === value)!

  it('enables every letter while counts are unknown', () => {
    wrapper = mount(AlphabetBar, { props: { modelValue: '', idPrefix: 'loras' } })
    expect(wrapper.findAll('[role="group"] button')).toHaveLength(29)
    expect(wrapper.findAll('[role="group"] button[disabled]')).toHaveLength(0)
  })

  it('disables the letters without a match but keeps the active one enabled to switch it off', async () => {
    const counts = { '#': 0, A: 3, B: 0, '@': 1, 漢: 2 }
    wrapper = mount(AlphabetBar, { props: { modelValue: 'B', idPrefix: 'loras', counts, 'onUpdate:modelValue': (value: string) => wrapper!.setProps({ modelValue: value }) } })
    expect(button(wrapper, 'A').attributes('disabled')).toBeUndefined()
    expect(button(wrapper, 'A').attributes('title')).toBe('Starts with A (3)')
    expect(button(wrapper, '#').attributes('disabled')).toBeDefined()
    expect(button(wrapper, 'Z').attributes('disabled')).toBeDefined()
    expect(button(wrapper, '漢').attributes('disabled')).toBeUndefined()
    const active = button(wrapper, 'B')
    expect(active.attributes('disabled')).toBeUndefined()
    await active.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([''])
    await flushPromises()
    expect(button(wrapper, 'B').attributes('disabled')).toBeDefined()
  })
})
