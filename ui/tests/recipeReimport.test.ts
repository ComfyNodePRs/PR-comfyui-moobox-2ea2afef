/**
 * Recipe re-import (Phase 10 item 9, first slice): POST per recipe after a danger confirm,
 * sequential loop with counts, cards of the old ids dropped and the grid reloaded. Mocked fetch only.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { watch } from 'vue'
import { setFetch } from '@/api/http'
import type { RecipeItem } from '@/api/types'
import { useConfirm, useToasts } from '@/composables/useFeedback'
import { useRecipeActions } from '@/composables/useRecipeActions'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const recipe = (id: string): RecipeItem => ({ id, title: `Recipe ${id}`, file_path: `D:/r/${id}.webp`, file_url: '', folder: '', base_model: '', tags: [], favorite: false, loras: [] })

function autoConfirm(answer: boolean) {
  const { confirmState } = useConfirm()
  const seen: { title: string; message: string; danger: boolean }[] = []
  const stop = watch(confirmState, (state) => {
    if (!state) return
    seen.push({ title: state.title, message: state.message, danger: state.danger })
    state.resolve(answer)
  })
  return { seen, stop }
}

describe('recipe re-import', () => {
  const fetchMock = vi.fn()
  const toasts = useToasts()
  const hooks = () => ({ removed: vi.fn(), changed: vi.fn(), updated: vi.fn() })
  const posts = () => (fetchMock.mock.calls as [string, RequestInit][]).map(([url, init]) => `${init?.method} ${url}`)

  beforeEach(() => {
    fetchMock.mockReset()
    toasts.toasts.value = []
    setFetch(fetchMock)
  })
  afterEach(() => setFetch(null))

  it('a cancelled confirm sends nothing', async () => {
    const actions = useRecipeActions(hooks())
    const confirm = autoConfirm(false)
    await expect(actions.reimportRecipes([recipe('a')])).resolves.toBe(false)
    confirm.stop()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('single: danger confirm names what is kept and rebuilt, POSTs, drops the old card and reloads', async () => {
    const h = hooks()
    const actions = useRecipeActions(h)
    const confirm = autoConfirm(true)
    fetchMock.mockResolvedValueOnce(json({ success: true, old_recipe_id: 'a', recipe_id: 'a2' }))
    await expect(actions.reimportRecipes([recipe('a')])).resolves.toBe(true)
    confirm.stop()
    expect(confirm.seen[0].danger).toBe(true)
    expect(confirm.seen[0].title).toContain('Recipe a')
    expect(confirm.seen[0].message).toMatch(/title, tags and favorite are kept/i)
    expect(posts()).toEqual(['POST /api/lm/recipe/a/reimport'])
    expect(h.removed).toHaveBeenCalledWith(['a'])
    expect(h.changed).toHaveBeenCalled()
    expect(toasts.toasts.value.at(-1)!.kind).toBe('success')
  })

  it('single failure keeps the card, shows the error and does not reload', async () => {
    const h = hooks()
    const actions = useRecipeActions(h)
    const confirm = autoConfirm(true)
    fetchMock.mockResolvedValueOnce(json({ success: false, error: 'Recipe has no re-importable source' }, 400))
    await expect(actions.reimportRecipes([recipe('a')])).resolves.toBe(false)
    confirm.stop()
    const toast = toasts.toasts.value.at(-1)!
    expect(toast.kind).toBe('error')
    expect(toast.message).toContain('no re-importable source')
    expect(h.removed).not.toHaveBeenCalled()
    expect(h.changed).not.toHaveBeenCalled()
  })

  it('bulk: sequential requests, partial result counted, only the succeeded ids are dropped', async () => {
    const h = hooks()
    const actions = useRecipeActions(h)
    const confirm = autoConfirm(true)
    fetchMock
      .mockResolvedValueOnce(json({ success: true, recipe_id: 'a2' }))
      .mockResolvedValueOnce(json({ success: false, error: 'Source gone' }, 404))
      .mockResolvedValueOnce(json({ success: true, recipe_id: 'c2' }))
    await expect(actions.reimportRecipes([recipe('a'), recipe('b'), recipe('c')])).resolves.toBe(true)
    confirm.stop()
    expect(confirm.seen[0].title).toContain('3')
    expect(posts()).toEqual(['POST /api/lm/recipe/a/reimport', 'POST /api/lm/recipe/b/reimport', 'POST /api/lm/recipe/c/reimport'])
    expect(h.removed).toHaveBeenCalledWith(['a', 'c'])
    const toast = toasts.toasts.value.at(-1)!
    expect(toast.kind).toBe('warning')
    expect(toast.message).toContain('2 of 3')
    expect(toast.message).toContain('Source gone')
  })

  it('bulk where everything fails reports an error and changes nothing', async () => {
    const h = hooks()
    const actions = useRecipeActions(h)
    const confirm = autoConfirm(true)
    fetchMock.mockImplementation(async () => json({ success: false, error: 'nope' }, 400))
    await expect(actions.reimportRecipes([recipe('a'), recipe('b')])).resolves.toBe(false)
    confirm.stop()
    expect(toasts.toasts.value.at(-1)!.kind).toBe('error')
    expect(h.changed).not.toHaveBeenCalled()
  })
})
