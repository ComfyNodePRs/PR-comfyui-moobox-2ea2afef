/**
 * Facet counts (folder, letter, library health) for the current library filter, from
 * `GET /api/lm/{prefix}/facets`. Re-read whenever the filter `signature`
 * changes, a moment after the list (a burst of changes sends one request); the
 * previous request is aborted. A failed request leaves no counts (`null`), so
 * the folder panel, the alphabet bar and the Library health group fall back
 * to their uncounted look.
 */

import { onScopeDispose, shallowRef, watch, type Ref } from 'vue'
import { useTimeoutFn } from '@vueuse/core'
import type { FacetName, FacetsResponse, FolderCounts, HealthCounts, LetterCounts } from '@/api/types'

export const FACETS_DELAY_MS = 120

export type FacetFetcher = (facets: FacetName[], signal: AbortSignal) => Promise<FacetsResponse>

export function useFacets(signature: Ref<string>, fetchFacets: FacetFetcher, facets: FacetName[] = ['folder', 'letter', 'health']) {
  const folders = shallowRef<FolderCounts | null>(null)
  const letters = shallowRef<LetterCounts | null>(null)
  const health = shallowRef<HealthCounts | null>(null)
  let controller: AbortController | null = null

  async function load(): Promise<void> {
    controller?.abort()
    const request = new AbortController()
    controller = request
    try {
      const response = await fetchFacets(facets, request.signal)
      if (controller !== request) return
      folders.value = response.facets?.folder ?? null
      letters.value = response.facets?.letter ?? null
      health.value = response.facets?.health ?? null
    } catch {
      if (controller !== request) return
      folders.value = null
      letters.value = null
      health.value = null
    }
  }

  const { start: reload, stop } = useTimeoutFn(load, FACETS_DELAY_MS, { immediate: false })
  watch(signature, () => reload())

  onScopeDispose(() => {
    stop()
    controller?.abort()
  })

  return { folders, letters, health, load, reload }
}
