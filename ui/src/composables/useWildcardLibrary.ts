/**
 * Activation of wildcard packs (Wildcards library): the card toggle (optimistic, rolled back on a failure; a key
 * clash opens the activation settings), saving those settings, the bulk Activate / Deactivate of the selection, the
 * keys that run twice and the import of wildcard files.
 */

import { ApiError } from '@/api/http'
import { wildcardApi } from '@/api/endpoints'
import { ref } from 'vue'
import type { ModelItem, WildcardConflict, WildcardRuntimeConflict } from '@/api/types'
import { useToasts } from './useFeedback'
import { t } from '@/i18n'

const nameOf = (item: ModelItem) => item.model_name || item.file_name

export interface WildcardLibraryHooks {
  /** Applies `active` to the items at these paths (the list rows and the open drawer). */
  setActive: (filePaths: string[], active: boolean) => void
  /** A key clash: the activation settings open on the clashing keys. */
  conflict: (item: ModelItem, conflicts: WildcardConflict[]) => void
  /** The pack as the backend now reports it (key prefix, aliases and effective keys changed). */
  replace: (item: ModelItem) => void
  /** Files were added to the library folder: the page reads its list again. */
  imported?: () => void
}

const clashes = (error: unknown) => (error instanceof ApiError && error.status === 409 ? (error.payload as { conflicts?: WildcardConflict[] } | undefined)?.conflicts : undefined)

export function useWildcardLibrary(hooks: WildcardLibraryHooks) {
  const toasts = useToasts()
  /** The keys the runtime defines twice (the first definition wins); read again after every change. */
  const runtimeConflicts = ref<WildcardRuntimeConflict[]>([])

  async function loadRuntimeConflicts(): Promise<void> {
    try {
      runtimeConflicts.value = await wildcardApi.runtimeConflicts()
    } catch {
      /* the notice is an extra; the page works without it */
    }
  }

  /** Switch one pack on or off. The card flips at once; a failure puts it back. */
  async function toggle(item: ModelItem): Promise<void> {
    const next = !item.active
    hooks.setActive([item.file_path], next)
    try {
      await (next ? wildcardApi.activate(item.file_path) : wildcardApi.deactivate(item.file_path))
      toasts.success(t(next ? 'wildcards.activate.done' : 'wildcards.deactivate.done', { name: nameOf(item) }))
    } catch (error) {
      hooks.setActive([item.file_path], !next)
      const conflicts = clashes(error)
      if (conflicts) {
        toasts.error(t('wildcards.activate.conflict', { name: nameOf(item), count: conflicts.length }))
        hooks.conflict(item, conflicts)
      } else toasts.error(t('wildcards.activate.failed', { message: (error as Error).message }))
      return
    }
    void loadRuntimeConflicts()
  }

  /** Activate (or re-save an active pack) with a key prefix and aliases; a clash or failure comes back for the dialog to show. */
  async function saveSettings(item: ModelItem, settings: { namespace: string; aliases: Record<string, string> }): Promise<{ conflicts?: WildcardConflict[]; error?: string } | null> {
    try {
      const answer = await wildcardApi.activate(item.file_path, settings)
      if (answer.resource) hooks.replace(answer.resource)
      else hooks.setActive([item.file_path], true)
      toasts.success(t('wildcards.settings.saved', { name: nameOf(item) }))
      void loadRuntimeConflicts()
      return null
    } catch (error) {
      const conflicts = clashes(error)
      return conflicts ? { conflicts } : { error: (error as Error).message }
    }
  }

  /** Activate or deactivate the selection; the answer lists every file, so a partial failure keeps the successes. */
  async function setMany(items: ModelItem[], active: boolean): Promise<void> {
    if (!items.length) return
    try {
      const answer = await wildcardApi.bulkSet(items.map((item) => item.file_path), active)
      const failed = answer.results.filter((result) => !result.success)
      hooks.setActive(answer.results.filter((result) => result.success).map((result) => result.file_path), active)
      if (!failed.length) toasts.success(t(active ? 'wildcards.bulk.activated' : 'wildcards.bulk.deactivated', { count: answer.success_count }))
      else toasts.error(t('wildcards.bulk.partial', { ok: answer.success_count, failed: answer.failure_count, message: failed[0].error ?? '' }))
      void loadRuntimeConflicts()
    } catch (error) {
      toasts.error(t('wildcards.bulk.failed', { message: (error as Error).message }))
    }
  }

  /** Upload wildcard files in one request; the backend registers each one, a pack that is not valid fails the whole request. */
  async function importFiles(files: File[]): Promise<void> {
    if (!files.length) return
    try {
      const resources = await wildcardApi.importFiles(files)
      toasts.success(t('wildcards.import.done', { count: resources.length }))
      hooks.imported?.()
    } catch (error) {
      toasts.error(t('wildcards.import.failed', { message: (error as Error).message }))
    }
  }

  /** Create an empty pack; answers the backend's refusal (a taken name) for the name dialog to show. */
  async function createFile(name: string): Promise<string | null> {
    try {
      const { resource } = await wildcardApi.create(name)
      toasts.success(t('wildcards.create.done', { name: resource.file_name }))
      hooks.imported?.()
      return null
    } catch (error) {
      return (error as Error).message
    }
  }

  return { toggle, saveSettings, setMany, importFiles, createFile, runtimeConflicts, loadRuntimeConflicts }
}
