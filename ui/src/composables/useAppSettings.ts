/** Cached backend settings (GET /api/lm/settings), shared app-wide. */

import { ref } from 'vue'
import { settingsApi } from '@/api/endpoints'
import type { SettingsMap } from '@/api/types'

const settings = ref<SettingsMap | null>(null)
const error = ref<string | null>(null)
const loading = ref(false)
let pending: Promise<SettingsMap | null> | null = null

async function load(force = false): Promise<SettingsMap | null> {
  if (settings.value && !force) return settings.value
  if (pending && !force) return pending
  loading.value = true
  error.value = null
  pending = settingsApi
    .get()
    .then((value) => {
      settings.value = value
      return value
    })
    .catch((err: Error) => {
      error.value = err.message
      return null
    })
    .finally(() => {
      loading.value = false
      pending = null
    })
  return pending
}

/** Merge saved values into the cache without a reload. */
function patch(changes: SettingsMap): void {
  settings.value = { ...(settings.value ?? {}), ...changes }
}

export function useAppSettings() {
  return {
    settings,
    error,
    loading,
    load,
    patch,
    /** Save values outside the Settings form (the status bar NSFW switch) and merge them into the cache. */
    async save(changes: SettingsMap): Promise<void> {
      await settingsApi.update(changes)
      patch(changes)
    },
  }
}
