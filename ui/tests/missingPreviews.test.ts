/**
 * "Fetch missing previews": the count before the confirm, the selection or the whole library, the result toast and the
 * selection menu entry. Every backend call goes to a mocked fetch.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { watch } from 'vue'
import { createModelApi } from '@/api/endpoints'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import { useConfirm, useToasts } from '@/composables/useFeedback'
import { useModelTools } from '@/composables/useModelTools'
import { runSelectionMenuAction, selectionMenu, type SelectionMenuDeps } from '@/utils/menuItems'
import { t } from '@/i18n'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const ITEM: ModelItem = { model_name: 'Alpha', file_name: 'alpha', file_path: 'D:/loras/alpha.safetensors', folder: '', preview_url: '', base_model: 'SDXL', tags: [] }

/** Answers the dry run with `total` and the run with `result`; the posted bodies are recorded. */
function installBackend(total: number, result: Response | (() => Response) = json({ success: true })) {
  const bodies: Record<string, unknown>[] = []
  setFetch(async (input, init) => {
    if (!String(input).includes('loras/fetch-missing-previews')) return json({ success: true })
    const body = JSON.parse(String(init?.body)) as Record<string, unknown>
    bodies.push(body)
    if (body.dry_run) return json({ success: true, total })
    return typeof result === 'function' ? result() : result
  })
  return bodies
}

function autoConfirm(answer: boolean) {
  const { confirmState } = useConfirm()
  const seen: { title: string; message: string }[] = []
  const stop = watch(confirmState, (state) => {
    if (!state) return
    seen.push({ title: state.title, message: String(state.message) })
    state.resolve(answer)
  })
  return { seen, stop }
}

const api = createModelApi('loras')
const hooks = () => ({ changed: vi.fn(), updated: vi.fn() })
const lastToast = () => useToasts().toasts.value.at(-1)

beforeEach(() => {
  useToasts().toasts.value.length = 0
})
afterEach(() => setFetch(null))

describe('fetch missing previews (useModelTools)', () => {
  it('counts the whole library, confirms in plain words, runs and reports the counts', async () => {
    const bodies = installBackend(12, json({ success: true, total: 12, processed: 12, updated: 9, skipped_count: 3, failure_count: 0, cancelled: false, message: '' }))
    const confirmed = autoConfirm(true)
    const hook = hooks()
    await expect(useModelTools(api, hook).fetchMissingPreviews('LoRAs')).resolves.toBe(true)
    confirmed.stop()
    expect(bodies).toEqual([{ dry_run: true }, {}])
    expect(confirmed.seen).toEqual([
      { title: t('tools.previews.title', { type: 'LoRAs' }), message: 'Downloads missing thumbnails for 12 models. Names and other metadata stay as they are.' },
    ])
    expect(lastToast()).toMatchObject({ kind: 'success', message: 'Previews: 9 downloaded, 3 without an image on Civitai, 0 failed.' })
    expect(hook.changed).toHaveBeenCalledTimes(1)
  })

  it('sends the selected files and says "model" for one', async () => {
    const bodies = installBackend(1, json({ success: true, updated: 1 }))
    const confirmed = autoConfirm(true)
    await useModelTools(api, hooks()).fetchMissingPreviews('LoRAs', [ITEM])
    confirmed.stop()
    expect(bodies).toEqual([{ file_paths: [ITEM.file_path], dry_run: true }, { file_paths: [ITEM.file_path] }])
    expect(confirmed.seen[0].message).toBe('Downloads missing thumbnails for 1 model. Names and other metadata stay as they are.')
  })

  it('asks nothing and starts nothing when no model is missing a preview, or when the confirm is declined', async () => {
    let bodies = installBackend(0)
    const confirmed = autoConfirm(false)
    const hook = hooks()
    await expect(useModelTools(api, hook).fetchMissingPreviews('LoRAs')).resolves.toBe(false)
    expect(confirmed.seen).toEqual([])
    expect(lastToast()).toMatchObject({ kind: 'info', message: t('tools.previews.none') })
    expect(bodies).toHaveLength(1)

    bodies = installBackend(4)
    await expect(useModelTools(api, hook).fetchMissingPreviews('LoRAs')).resolves.toBe(false)
    confirmed.stop()
    expect(confirmed.seen).toHaveLength(1)
    expect(bodies).toEqual([{ dry_run: true }])
    expect(hook.changed).not.toHaveBeenCalled()
  })

  it('warns about failures and a stopped run, and shows an error', async () => {
    const confirmed = autoConfirm(true)
    installBackend(5, json({ success: true, updated: 2, skipped_count: 0, failure_count: 1, cancelled: true, message: 'Cancelled.' }))
    await useModelTools(api, hooks()).fetchMissingPreviews('LoRAs')
    expect(lastToast()).toMatchObject({ kind: 'warning', message: 'Previews: 2 downloaded, 0 without an image on Civitai, 1 failed. Cancelled.' })

    installBackend(5, json({ success: false, error: 'Civitai is rate limiting requests.', code: 'rate_limited' }, 429))
    await expect(useModelTools(api, hooks()).fetchMissingPreviews('LoRAs')).resolves.toBe(false)
    confirmed.stop()
    expect(lastToast()).toMatchObject({ kind: 'error', message: t('tools.previews.failed', { error: 'Civitai is rate limiting requests.' }) })
  })
})

describe('fetch missing previews in the selection menu', () => {
  it('is offered for model libraries only and runs on the selected items', () => {
    expect(selectionMenu(2, { canSend: false, previews: true }).find((entry) => entry.action === 'previews')).toMatchObject({ label: 'Fetch missing previews', disabled: false })
    expect(selectionMenu(2, { canSend: false }).map((entry) => entry.action)).not.toContain('previews')
    const previews = vi.fn()
    runSelectionMenuAction('previews', [ITEM], { previews } as unknown as SelectionMenuDeps)
    expect(previews).toHaveBeenCalledWith([ITEM])
  })
})
