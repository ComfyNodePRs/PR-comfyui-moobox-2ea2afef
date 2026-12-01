/** Re-match results: one summary shape for the global run, the bulk run and a single recipe, its state and its text report. */

import type { RematchBulkResponse, RematchMatch, RematchProgress, RematchResponse } from '@/api/recipes'
import type { RecipeItem } from '@/api/types'
import { t } from '@/i18n'

export type RematchScope = 'global' | 'bulk' | 'single'
export type RematchState = 'success' | 'warning' | 'error'

export interface RematchSummary {
  scope: RematchScope
  cancelled: boolean
  total: number
  matchedRecipes: number
  matchedEntries: number
  unresolvedRecipes: number
  unresolvedEntries: number
  skipped: number
  errors: number
  /** Filename-level matches that need a look; each one can be undone. */
  l4Matches: RematchMatch[]
  /** Recipe titles by id, where the answer carried the recipes (bulk, single). */
  titles: Record<string, string>
}

type Counters = Partial<RematchProgress & RematchBulkResponse & RematchResponse>

export function toSummary(scope: RematchScope, source: Counters, options: { cancelled?: boolean; total?: number; recipes?: RecipeItem[] } = {}): RematchSummary {
  const titles: Record<string, string> = {}
  for (const recipe of options.recipes ?? []) titles[recipe.id] = recipe.title || recipe.id
  return {
    scope,
    cancelled: !!options.cancelled,
    total: options.total ?? source.total ?? 0,
    matchedRecipes: source.matched_recipes ?? 0,
    matchedEntries: source.matched_entries ?? 0,
    unresolvedRecipes: source.unresolved_recipes ?? 0,
    unresolvedEntries: source.unresolved_entries ?? 0,
    skipped: source.skipped ?? 0,
    errors: source.errors ?? 0,
    l4Matches: source.l4_matches ?? [],
    titles,
  }
}

/** A run that matched nothing, left nothing unresolved and had no error only gets a toast. */
export const isNoop = (summary: RematchSummary) =>
  !summary.cancelled && !summary.matchedEntries && !summary.unresolvedEntries && !summary.errors && !summary.l4Matches.length

export function summaryState(summary: RematchSummary): RematchState {
  if (!summary.matchedEntries && summary.errors) return 'error'
  if (summary.errors || summary.unresolvedEntries || summary.l4Matches.length || summary.cancelled) return 'warning'
  return 'success'
}

/** Plain-text report; `undone` holds the indexes of the review rows undone so far. */
export function reportText(summary: RematchSummary, undone: ReadonlySet<number> = new Set()): string {
  const lines = [
    t(`rematch.scope.${summary.scope}`),
    summary.cancelled ? t('rematch.cancelledNote') : '',
    `${t('rematch.stat.matched')}: ${summary.matchedEntries}`,
    `${t('rematch.stat.review')}: ${summary.l4Matches.length}`,
    `${t('rematch.stat.unresolved')}: ${summary.unresolvedEntries}`,
    `${t('rematch.stat.errors')}: ${summary.errors}`,
    `${t('rematch.report.recipes')}: ${summary.matchedRecipes}/${summary.total}, ${t('rematch.report.skipped')}: ${summary.skipped}`,
  ].filter(Boolean)
  if (summary.l4Matches.length) {
    lines.push('', t('rematch.review', { count: summary.l4Matches.length }))
    summary.l4Matches.forEach((match, index) => {
      const title = summary.titles[match.recipe_id] ?? match.recipe_id
      lines.push(`${index + 1}. ${title} | ${match.entry ?? ''} -> ${match.file_name ?? ''}${undone.has(index) ? ` (${t('rematch.undone')})` : ''}`)
    })
  }
  return lines.join('\n')
}
