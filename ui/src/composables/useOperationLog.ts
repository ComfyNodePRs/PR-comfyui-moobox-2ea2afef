/**
 * The "History" list of the Activity panel: the operation log of the backend
 * (GET /api/lm/operations, newest first, paged by the id of the last row).
 * A delete that is still in "Recently deleted" offers Restore; whether it is
 * still there is read from the trash list once per load (only when a row has
 * an undo batch). Shared state: the panel reads it, `load()` refreshes it.
 */

import { ref } from 'vue'
import { operationsApi, trashApi } from '@/api/endpoints'
import type { OperationRecord } from '@/api/types'
import { useConfirm, useToasts } from './useFeedback'
import { runRefresh } from './useRefresh'
import { t } from '@/i18n'

const PAGE = 25

const entries = ref<OperationRecord[]>([])
const enabled = ref(true)
const hasMore = ref(false)
const loading = ref(false)
const error = ref<string | null>(null)
/** Undo batches that are still in "Recently deleted". */
const restorable = ref<Set<string>>(new Set())

const message = (failure: unknown) => (failure as Error)?.message || t('common.error')

async function refreshRestorable(rows: OperationRecord[]): Promise<void> {
  if (!rows.some((row) => row.undo)) return
  try {
    restorable.value = new Set((await trashApi.list()).items.map((item) => item.batch_id))
  } catch {
    // Restore is an extra: without the trash list the rows just show no button.
    restorable.value = new Set()
  }
}

export function useOperationLog() {
  const toasts = useToasts()
  const { confirm } = useConfirm()

  async function load(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      const response = await operationsApi.list({ limit: PAGE })
      entries.value = response.entries ?? []
      enabled.value = response.enabled !== false
      hasMore.value = !!response.has_more
      await refreshRestorable(entries.value)
    } catch (failure) {
      error.value = t('oplog.loadFailed', { error: message(failure) })
    } finally {
      loading.value = false
    }
  }

  async function more(): Promise<void> {
    const last = entries.value.at(-1)
    if (!last || loading.value) return
    loading.value = true
    try {
      const response = await operationsApi.list({ limit: PAGE, before: last.id })
      entries.value = [...entries.value, ...(response.entries ?? [])]
      hasMore.value = !!response.has_more
      await refreshRestorable(entries.value)
    } catch (failure) {
      error.value = t('oplog.loadFailed', { error: message(failure) })
    } finally {
      loading.value = false
    }
  }

  async function clear(): Promise<void> {
    const ok = await confirm({
      title: t('oplog.clearConfirm.title'),
      message: t('oplog.clearConfirm.message'),
      confirmLabel: t('oplog.clearConfirm.confirm'),
      danger: true,
    })
    if (!ok) return
    try {
      await operationsApi.clear()
      entries.value = []
      hasMore.value = false
      toasts.success(t('oplog.cleared'))
    } catch (failure) {
      toasts.error(t('oplog.clearFailed', { error: message(failure) }))
    }
  }

  /** Restores a logged delete from "Recently deleted". */
  async function restore(record: OperationRecord): Promise<void> {
    if (!record.undo) return
    try {
      const response = await trashApi.restore([{ batchId: record.undo.batch_id }])
      const failed = response.results.find((result) => !result.restored)
      if (failed) {
        toasts.error(t('oplog.restoreFailed', { error: failed.message || failed.error || t('common.error') }))
      } else {
        toasts.success(t('oplog.restored'))
        void runRefresh({ silent: true })
      }
    } catch (failure) {
      toasts.error(t('oplog.restoreFailed', { error: message(failure) }))
    }
    await load()
  }

  return { entries, enabled, hasMore, loading, error, restorable, load, more, clear, restore }
}
