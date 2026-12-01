/**
 * The configured priority tags (`GET priority-tags`), offered as one-click
 * suggestions when tagging models. One request per session, shared by every
 * tag editor; dropped after the settings were saved so the next editor
 * fetches the new list.
 */

import { shallowRef } from 'vue'
import { settingsApi } from '@/api/endpoints'
import type { PriorityTagType } from '@/utils/tags'

const tags = shallowRef<Partial<Record<PriorityTagType, string[]>>>({})
let request: Promise<void> | null = null

/** Settings were saved: forget the list (the editors that are open keep what they show). */
export function invalidatePriorityTags(): void {
  request = null
}

export function usePriorityTags() {
  /** Resolves once the list is loaded; a failed request leaves it empty and is retried by the next editor. */
  function load(): Promise<void> {
    request ??= settingsApi
      .priorityTags()
      .then((map) => {
        tags.value = map
      })
      .catch(() => {
        request = null
      })
    return request
  }
  return { tags, load }
}
