/**
 * Pure helpers for dry-run plans (PlanResponse of every `dry_run` request):
 * grouping by status, the count that would run, and the text of a reason code.
 */

import type { ModelApi } from '@/api/endpoints'
import type { PlanItem, PlanResponse, PlanStatus } from '@/api/types'
import { messages, t, type MessageKey } from '@/i18n'

/** Order of the sections: what needs attention first. */
export const PLAN_STATUS_ORDER: PlanStatus[] = ['conflict', 'error', 'ok', 'skip']

export function groupPlan(items: PlanItem[]): Record<PlanStatus, PlanItem[]> {
  const groups: Record<PlanStatus, PlanItem[]> = { conflict: [], error: [], ok: [], skip: [] }
  for (const item of items) groups[item.status].push(item)
  return groups
}

/** Items the real run would act on: a move into a taken name still runs (under another name). */
export function actionableCount(items: PlanItem[]): number {
  return items.filter((item) => item.status === 'ok' || (item.status === 'conflict' && item.reason === 'renamed_on_conflict')).length
}

const basename = (path: string | null) => (path ?? '').replace(/\\/g, '/').split('/').pop() ?? ''

/** The sentence for a plan item's reason; the backend's message or the bare code when there is no text for it. */
export function reasonText(item: PlanItem): string {
  if (!item.reason) return ''
  const key = `plan.reason.${item.reason}`
  if (key in messages) return t(key as MessageKey, { name: basename(item.target) })
  return item.message || item.reason
}

/**
 * Runs a dry-run request together with the library roots (plans show paths
 * relative to them). Null when the preview fails: the caller then asks for the
 * confirmation without a plan instead of blocking the action.
 */
export async function fetchPlan(api: Pick<ModelApi, 'roots'>, run: () => Promise<PlanResponse>): Promise<{ response: PlanResponse; roots: string[] } | null> {
  try {
    const [response, roots] = await Promise.all([run(), api.roots().catch(() => [] as string[])])
    return { response, roots }
  } catch {
    return null
  }
}

/** The plan item that would fail or conflict: the first one that is not `ok`, with its sentence. */
export function planProblem(items: PlanItem[]): { item: PlanItem; text: string } | null {
  const item = items.find((entry) => entry.status !== 'ok')
  return item ? { item, text: reasonText(item) } : null
}
