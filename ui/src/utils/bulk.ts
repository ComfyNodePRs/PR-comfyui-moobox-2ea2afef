/**
 * Bulk edits (favourite, base model, content rating, added tags) through
 * POST /{prefix}/bulk-save-metadata: one request per chunk of paths.
 */

import type { BulkSaveMetadataResponse } from '@/api/types'

/** Paths per bulk-save-metadata request (the backend rejects more). */
export const BULK_MAX_PATHS = 2000
/** Failed names listed in the summary; the rest is counted. */
export const BULK_NAMES_SHOWN = 5

/**
 * Sends `paths` to `save` in chunks of at most `size`. After each chunk
 * `onChunk` gets the paths that chunk saved and the number of paths handled
 * so far. A chunk whose request fails fails all its paths; a cancelled request
 * fails the paths it did not reach and every later chunk. Resolves with the
 * failed paths.
 */
export async function saveInChunks(
  paths: string[],
  save: (chunk: string[]) => Promise<BulkSaveMetadataResponse>,
  onChunk?: (saved: string[], done: number) => void,
  size = BULK_MAX_PATHS,
): Promise<Set<string>> {
  const failed = new Set<string>()
  for (let start = 0; start < paths.length; start += size) {
    const chunk = paths.slice(start, start + size)
    let cancelled = false
    try {
      const response = await save(chunk)
      for (const result of response.results) if (!result.success) failed.add(result.file_path)
      if (response.cancelled) {
        cancelled = true
        for (const path of paths.slice(start + response.updated + response.failed)) failed.add(path)
      }
    } catch {
      for (const path of chunk) failed.add(path)
    }
    onChunk?.(chunk.filter((path) => !failed.has(path)), Math.min(start + size, paths.length))
    if (cancelled) break
  }
  return failed
}

/** "a, b, c and 2 more" for the failure summary. */
export function failedNames(names: string[], more: (count: number) => string): string {
  const shown = names.slice(0, BULK_NAMES_SHOWN).join(', ')
  return names.length > BULK_NAMES_SHOWN ? `${shown} ${more(names.length - BULK_NAMES_SHOWN)}` : shown
}
