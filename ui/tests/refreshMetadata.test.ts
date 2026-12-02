/**
 * "Refresh metadata from Civitai": the dry-run counts, the scope choice of the confirm (this library / all libraries), the selection, the
 * result toast, the activity job and the menu entries. Every backend call goes to a mocked fetch.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick, watch } from 'vue'
import { createModelApi } from '@/api/endpoints'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useActivity } from '@/composables/useActivity'
import { useConfirm, useToasts, type ConfirmRequest } from '@/composables/useFeedback'
import { useModelTools } from '@/composables/useModelTools'
import { runSelectionMenuAction, selectionMenu, type SelectionMenuDeps } from '@/utils/menuItems'
import { t } from '@/i18n'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const ITEM: ModelItem = { model_name: 'Alpha', file_name: 'alpha', file_path: 'D:/loras/alpha.safetensors', folder: '', preview_url: '', base_model: 'SDXL', tags: [] }
const RESULT = { success: true, total: 5, processed: 5, updated: 3, skipped_count: 1, not_found_count: 1, failure_count: 0, cancelled: false, message: '' }

/** Answers the dry run with `dry` and the run with `result`; the posted bodies are recorded. */
function installBackend(dry: Record<string, unknown>, result: Response = json(RESULT)) {
  const bodies: Record<string, unknown>[] = []
  setFetch(async (input, init) => {
    if (!String(input).includes('loras/refresh-civitai-metadata')) return json({ success: true })
    const body = JSON.parse(String(init?.body)) as Record<string, unknown>
    bodies.push(body)
    return body.dry_run ? json({ success: true, ...dry }) : result
  })
  return bodies
}

/** Answers every confirm, after `pick` chose a scope option when the confirm offers one. */
function autoConfirm(answer: boolean, pick?: string) {
  const { confirmState } = useConfirm()
  const seen: ConfirmRequest[] = []
  const stop = watch(confirmState, (state) => {
    if (!state) return
    seen.push({ ...state, choice: state.choice && { ...state.choice } })
    if (pick && state.choice) state.choice.value = pick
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

describe('refresh metadata from Civitai (useModelTools)', () => {
  it('offers this library or all libraries with the dry-run counts, runs the library and reports the counts', async () => {
    const bodies = installBackend({ total: 7, counts: { loras: 5, checkpoints: 2, embeddings: 0 } })
    const confirmed = autoConfirm(true)
    const hook = hooks()
    await expect(useModelTools(api, hook).refreshMetadata('LoRAs')).resolves.toBe(true)
    confirmed.stop()
    expect(bodies).toEqual([{ libraries: 'all', dry_run: true }, {}])
    const [request] = confirmed.seen
    expect(request.message).toBe(t('tools.refreshMeta.messageScope'))
    expect(request.choice?.options.map((option) => option.label)).toEqual(['This library (5)', 'All libraries (7)'])
    expect(request.choice?.value).toBe('library')
    expect(lastToast()).toMatchObject({ kind: 'success', message: 'Civitai metadata: 3 refreshed, 2 skipped or not found, 0 failed.' })
    expect(useActivity().entries.value[0]).toMatchObject({ label: 'Refreshing Civitai metadata for LoRAs', status: 'done' })
    expect(hook.changed).toHaveBeenCalledTimes(1)
  })

  it('runs every library when "All libraries" is picked', async () => {
    const bodies = installBackend({ total: 7, counts: { loras: 5, checkpoints: 2 } })
    const confirmed = autoConfirm(true, 'all')
    await useModelTools(api, hooks()).refreshMetadata('LoRAs')
    confirmed.stop()
    expect(bodies.at(-1)).toEqual({ libraries: 'all' })
    expect(useActivity().entries.value[0].label).toBe('Refreshing Civitai metadata for all libraries')
  })

  it('sends the selected files without a scope choice and says "model" for one', async () => {
    const bodies = installBackend({ total: 1, counts: { loras: 1 } })
    const confirmed = autoConfirm(true)
    await useModelTools(api, hooks()).refreshMetadata('LoRAs', [ITEM])
    confirmed.stop()
    expect(bodies).toEqual([{ file_paths: [ITEM.file_path], dry_run: true }, { file_paths: [ITEM.file_path] }])
    expect(confirmed.seen[0].choice).toBeUndefined()
    expect(confirmed.seen[0].message).toBe(
      'Refreshes the Civitai information of 1 model in the background. Names and base models you changed yourself, your notes and tags stay as they are. This can take a while.',
    )
  })

  it('starts nothing when no model is linked, or when the confirm is declined', async () => {
    let bodies = installBackend({ total: 0, counts: { loras: 0 } })
    const confirmed = autoConfirm(false)
    await expect(useModelTools(api, hooks()).refreshMetadata('LoRAs')).resolves.toBe(false)
    expect(confirmed.seen).toEqual([])
    expect(lastToast()).toMatchObject({ kind: 'info', message: t('tools.refreshMeta.none') })

    bodies = installBackend({ total: 3, counts: { loras: 3 } })
    await expect(useModelTools(api, hooks()).refreshMetadata('LoRAs')).resolves.toBe(false)
    confirmed.stop()
    expect(bodies).toEqual([{ libraries: 'all', dry_run: true }])
  })

  it('warns about failures and a cancelled run, and shows an error', async () => {
    const confirmed = autoConfirm(true)
    installBackend({ total: 5, counts: { loras: 5 } }, json({ ...RESULT, failure_count: 1, cancelled: true, message: 'Cancelled.' }))
    await useModelTools(api, hooks()).refreshMetadata('LoRAs')
    expect(lastToast()).toMatchObject({ kind: 'warning', message: 'Civitai metadata: 3 refreshed, 2 skipped or not found, 1 failed. Cancelled.' })

    installBackend({ total: 5, counts: { loras: 5 } }, json({ success: false, error: 'Civitai is rate limiting requests.', code: 'rate_limited' }, 429))
    await expect(useModelTools(api, hooks()).refreshMetadata('LoRAs')).resolves.toBe(false)
    confirmed.stop()
    expect(lastToast()).toMatchObject({ kind: 'error', message: t('tools.refreshMeta.failed', { error: 'Civitai is rate limiting requests.' }) })
  })
})

describe('the scope choice of the confirm dialog', () => {
  it('shows the options as radios and writes the pick into the choice', async () => {
    const wrapper = mount(ConfirmDialog, { attachTo: document.body })
    const choice = { label: 'Which models', options: [{ value: 'library', label: 'This library (5)' }, { value: 'all', label: 'All libraries (7)' }], value: 'library' }
    const answer = useConfirm().confirm({ message: 'Go?', choice })
    await nextTick()
    const radios = [...document.querySelectorAll<HTMLInputElement>('input[name="confirm-choice"]')]
    expect(radios.map((radio) => radio.checked)).toEqual([true, false])
    radios[1].checked = true
    radios[1].dispatchEvent(new Event('change'))
    useConfirm().confirmState.value?.resolve(true)
    await expect(answer).resolves.toBe(true)
    expect(choice.value).toBe('all')
    wrapper.unmount()
  })
})

describe('refresh metadata in the selection menu', () => {
  it('is offered for model libraries only and runs on the selected items', () => {
    expect(selectionMenu(2, { canSend: false, previews: true }).find((entry) => entry.action === 'refreshMeta')).toMatchObject({
      label: 'Refresh metadata from Civitai',
      disabled: false,
    })
    expect(selectionMenu(2, { canSend: false }).map((entry) => entry.action)).not.toContain('refreshMeta')
    const refreshMeta = vi.fn()
    runSelectionMenuAction('refreshMeta', [ITEM], { refreshMeta } as unknown as SelectionMenuDeps)
    expect(refreshMeta).toHaveBeenCalledWith([ITEM])
  })
})
