/**
 * Example-image folder clean-up (Settings > Example images): one confirmed
 * POST that moves empty and model-less folders into `_deleted` inside the
 * example images folder. The result stays on screen as a summary.
 */

import { ref } from 'vue'
import { ApiError } from '@/api/http'
import { exampleImagesApi, type ExampleCleanupResult } from '@/api/maintenance'
import { startActivity } from '@/composables/useActivity'
import { useConfirm } from '@/composables/useFeedback'
import { t, type MessageKey } from '@/i18n'

function failureText(err: unknown): string {
  const code = err instanceof ApiError && err.payload && typeof err.payload === 'object' ? (err.payload as { error_code?: string }).error_code : undefined
  const key = `cleanup.err.${code}` as MessageKey
  return code === 'path_not_configured' || code === 'path_not_found' ? t(key) : t('cleanup.err.generic', { error: (err as Error).message })
}

/** One-line outcome of a finished clean-up. */
export function cleanupSummary(done: ExampleCleanupResult): string {
  if (!done.moved_total) return t('cleanup.nothing', { checked: done.checked_folders })
  return t('cleanup.moved', { total: done.moved_total, empty: done.moved_empty_folders, orphaned: done.moved_orphaned_folders, checked: done.checked_folders })
}

export function useExampleCleanup() {
  const { confirm } = useConfirm()
  const result = ref<ExampleCleanupResult | null>(null)
  const error = ref<string | null>(null)
  const busy = ref(false)

  async function run(): Promise<void> {
    const ok = await confirm({ title: t('cleanup.confirmTitle'), message: t('cleanup.confirmMessage'), confirmLabel: t('cleanup.confirm') })
    if (!ok) return
    busy.value = true
    result.value = null
    error.value = null
    const job = startActivity(t('cleanup.job'))
    try {
      result.value = await exampleImagesApi.cleanupFolders()
      job.finish(cleanupSummary(result.value))
    } catch (err) {
      // Some folders moved and some failed: HTTP 200 with success false, which the client reports as an error.
      const payload = err instanceof ApiError ? (err.payload as Partial<ExampleCleanupResult> | undefined) : undefined
      if (payload?.partial_success) {
        result.value = payload as ExampleCleanupResult
        job.finish(cleanupSummary(result.value))
      } else {
        error.value = failureText(err)
        job.finish(error.value, true)
      }
    } finally {
      busy.value = false
    }
  }

  return { busy, result, error, run }
}
