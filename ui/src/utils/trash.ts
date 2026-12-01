/**
 * Pure helpers of "Recently deleted": the retention setting, the age and
 * expiry texts of a row, and the plain-words summary of a restore. No I/O;
 * see components/TrashDialog.vue.
 */

import type { SettingsMap, TrashItem, TrashRestoreResult } from '@/api/types'
import { t, type MessageKey } from '@/i18n'

const DAY = 86_400

/** `trash_retention_days` of the loaded settings; 0 (off) when unknown. */
export function keptDays(settings: SettingsMap | null | undefined): number {
  const value = Number(settings?.trash_retention_days ?? 0)
  return Number.isFinite(value) && value > 0 ? Math.floor(value) : 0
}

/** "1 day", "30 days". */
export function daysText(count: number): string {
  return `${count} ${count === 1 ? t('trash.day') : t('trash.days')}`
}

export function itemsWord(count: number): string {
  return count === 1 ? t('trash.item') : t('trash.items')
}

/** "Deleted just now", "Deleted 5 min ago", "Deleted 3 h ago", "Deleted 2 days ago". */
export function deletedAgoText(deletedAt: number, nowSeconds: number): string {
  const age = Math.max(0, nowSeconds - deletedAt)
  if (age < 60) return t('trash.ago.now')
  if (age < 3600) return t('trash.ago.minutes', { count: Math.floor(age / 60) })
  if (age < DAY) return t('trash.ago.hours', { count: Math.floor(age / 3600) })
  const days = Math.floor(age / DAY)
  return t('trash.ago.days', { count: days, days: days === 1 ? t('trash.day') : t('trash.days') })
}

/** "12 days left" (rounded, so a fresh delete kept 3 days reads "3 days left"); under a full day "Less than a day left". */
export function expiresInText(expiresAt: number, nowSeconds: number): string {
  const left = Math.max(0, expiresAt - nowSeconds)
  if (left < DAY) return t('trash.leftToday')
  const days = Math.round(left / DAY)
  return t('trash.left', { count: days, days: days === 1 ? t('trash.day') : t('trash.days') })
}

export const trashRowKey = (row: Pick<TrashItem, 'batch_id' | 'original_path'>) => `${row.batch_id}|${row.original_path}`

const normPath = (path: string) => path.replace(/\\/g, '/').toLowerCase()

const REASONS = new Set(['not_found', 'not_restorable', 'not_in_batch', 'target_occupied', 'staged_missing', 'unsafe_target', 'restore_failed'])

/** The plain-words reason of a restore error code. */
export function restoreReason(code: string | null | undefined): string {
  if (code && REASONS.has(code)) return t(`trash.reason.${code}` as MessageKey)
  return t('trash.reason.unknown', { code: code || '?' })
}

export interface RestoreSummary {
  restored: TrashItem[]
  failures: { name: string; reason: string }[]
}

/**
 * Matches the per-item restore results to the requested rows. A result
 * without a path (the whole batch failed) fails every requested row of that
 * batch; a requested row without any result counts as failed too.
 */
export function summarizeRestore(rows: readonly TrashItem[], results: readonly TrashRestoreResult[]): RestoreSummary {
  const restored: TrashItem[] = []
  const failures: RestoreSummary['failures'] = []
  const answered = new Set<string>()
  const label = (row: TrashItem) => row.name || row.file_name
  for (const result of results) {
    const matches = rows.filter((row) =>
      row.batch_id === result.batch_id && (result.path === null || normPath(row.original_path) === normPath(result.path)),
    )
    if (!matches.length && result.path) {
      if (!result.restored) failures.push({ name: result.path.split('/').pop() ?? result.path, reason: restoreReason(result.error) })
      continue
    }
    for (const row of matches) {
      const key = trashRowKey(row)
      if (answered.has(key)) continue
      answered.add(key)
      if (result.restored) restored.push(row)
      else failures.push({ name: label(row), reason: restoreReason(result.error) })
    }
  }
  for (const row of rows) {
    if (!answered.has(trashRowKey(row))) failures.push({ name: label(row), reason: t('trash.reason.unknown', { code: 'no result' }) })
  }
  return { restored, failures }
}
