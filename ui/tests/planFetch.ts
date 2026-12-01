/** Test helper: the answers of the dry-run preview (plan, then library roots) a delete confirm asks for before the real request. */
import type { vi } from 'vitest'
import type { PlanItem } from '@/api/types'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** Queue the plan and roots answers; `items: null` makes the preview fail (500). */
export function queuePlan(fetchMock: ReturnType<typeof vi.fn>, items: PlanItem[] | null = []): void {
  fetchMock
    .mockResolvedValueOnce(
      items
        ? json({ success: true, dry_run: true, summary: { total: items.length, ok: 0, skipped: 0, conflicts: 0, errors: 0 }, plan: items })
        : json({ success: false, error: 'boom' }, 500),
    )
    .mockResolvedValueOnce(json({ roots: ['D:/loras'] }))
}
