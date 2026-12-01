/**
 * Phase 10 step 17 (item 12 rows) and the two leftovers: send a model file to ComfyUI (checkpoints, embeddings,
 * Other models), precision, skip / resume the metadata refresh, fetch missing licences, trigger words from
 * training data, forget a folder, the directory picker in the recipe batch import and the wildcard import.
 * Every backend call goes to a mocked fetch.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, watch, type PropType } from 'vue'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { createModelApi } from '@/api/endpoints'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import ModelDrawer from '@/components/ModelDrawer.vue'
import RecipeBatchImportDialog from '@/components/RecipeBatchImportDialog.vue'
import { useAppSettings } from '@/composables/useAppSettings'
import { useConfirm, useToasts } from '@/composables/useFeedback'
import { useDirectoryPicker } from '@/composables/useDirectoryPicker'
import { useModelTools } from '@/composables/useModelTools'
import { useNodePicker, useSendToWorkflow } from '@/composables/useSendToWorkflow'
import { LIBRARIES } from '@/config/libraries'
import { routes } from '@/router'
import { clearBrowseView } from '@/utils/browse'
import { createFolderActions } from '@/utils/folderActions'
import { itemMenu, selectionMenu } from '@/utils/menuItems'
import { modelSendTarget, pickRelativePath } from '@/utils/modelSend'
import { textTargetNodes, widgetTargetNodes, type RegistryNode } from '@/utils/workflow'
import { t } from '@/i18n'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const CKPT: ModelItem = { model_name: 'Sdxl Base', file_name: 'sdxl', file_path: 'D:/ckpt/sdxl.safetensors', folder: '', preview_url: '', base_model: 'SDXL 1.0', sub_type: 'checkpoint', tags: [] }
const EMBEDDING: ModelItem = { model_name: 'Easy', file_name: 'easy', file_path: 'D:/emb/people/easy.pt', folder: 'people', preview_url: '', base_model: 'SD 1.5', tags: [] }
const LORA: ModelItem = { model_name: 'Alpha', file_name: 'alpha', file_path: 'D:/loras/alpha.safetensors', folder: '', preview_url: '', base_model: 'SDXL', tags: [], civitai: { modelId: 5, id: 50 } }

interface Call {
  url: string
  method: string
  body: unknown
}

/** Answers by URL part (first match wins); the calls are recorded. */
function installBackend(answers: Record<string, Response | (() => Response)> = {}) {
  const calls: Call[] = []
  setFetch(async (input, init) => {
    const url = String(input)
    const body = init?.body instanceof FormData ? init.body : init?.body ? JSON.parse(String(init.body)) : undefined
    calls.push({ url, method: init?.method ?? 'GET', body })
    for (const [part, answer] of Object.entries(answers)) {
      if (url.includes(part)) return typeof answer === 'function' ? answer() : answer.clone()
    }
    if (url.includes('/settings')) return json({ success: true, settings: { enable_wildcards: true } })
    return json({ success: true })
  })
  return calls
}
const posted = (calls: Call[], part: string) => calls.find((call) => call.url.includes(part) && call.method === 'POST')

const registry = (nodes: Record<string, Partial<RegistryNode>>) => json({ success: true, data: { nodes } })

beforeEach(() => {
  useAppSettings().settings.value = null
  useToasts().toasts.value.length = 0
  useNodePicker().pickerState.value = null
  localStorage.clear()
})
afterEach(() => {
  setFetch(null)
  clearBrowseView()
  document.body.innerHTML = ''
})

describe('send a model file: targets', () => {
  it('maps checkpoints, embeddings and the Other sub-types to a widget or a prompt text', () => {
    expect(modelSendTarget('checkpoints', CKPT)).toEqual({ kind: 'widget', widget: 'ckpt_name' })
    expect(modelSendTarget('checkpoints', { ...CKPT, sub_type: 'diffusion_model' })).toEqual({ kind: 'widget', widget: 'unet_name' })
    expect(modelSendTarget('embeddings', EMBEDDING)).toEqual({ kind: 'text', text: 'embedding:people/easy' })
    expect(modelSendTarget('embeddings', { ...EMBEDDING, folder: '' })).toEqual({ kind: 'text', text: 'embedding:easy' })
    expect(modelSendTarget('other', { ...CKPT, sub_type: 'vae' })).toEqual({ kind: 'widget', widget: 'vae_name' })
    expect(modelSendTarget('other', { ...CKPT, sub_type: 'controlnet' })).toEqual({ kind: 'widget', widget: 'control_net_name' })
    expect(modelSendTarget('other', { ...CKPT, sub_type: 'mystery' })).toBeNull()
    expect(modelSendTarget('loras', LORA)).toBeNull()
  })

  it('takes the loader value from the library search by file name, else builds it from the folder', () => {
    const item = { file_path: 'D:/ckpt/sub/sdxl.safetensors', folder: 'sub' }
    expect(pickRelativePath(['other-sdxl.safetensors', 'sub\\sdxl.safetensors'], item)).toBe('sub\\sdxl.safetensors')
    expect(pickRelativePath(['other-sdxl.safetensors'], item)).toBe('sub/sdxl.safetensors')
    expect(pickRelativePath([], { file_path: 'D:/ckpt/sdxl.safetensors', folder: '' })).toBe('sdxl.safetensors')
  })

  it('filters registry nodes: enabled, not excluded, a matching widget or an unconnected text widget', () => {
    const nodes: Record<string, RegistryNode> = {
      a: { id: 1, capabilities: { widget_names: ['ckpt_name'] } },
      b: { id: 2, mode: 2, capabilities: { widget_names: ['ckpt_name'] } },
      c: { id: 3, title: 'Preview Loader', capabilities: { widget_names: ['ckpt_name'] } },
      d: { id: 4, capabilities: { widget_names: ['vae_name'] } },
      e: { id: 5, capabilities: { has_text_widget: true } },
      f: { id: 6, capabilities: { has_text_widget: true, text_widget_connected: true } },
      g: { id: 7, marker_role: 'send_prompt_target', capabilities: { text_widget_connected: false } },
    }
    expect(Object.keys(widgetTargetNodes(nodes, 'ckpt_name'))).toEqual(['a', 'c'])
    expect(Object.keys(widgetTargetNodes(nodes, 'ckpt_name', { title_patterns: ['preview'] }))).toEqual(['a'])
    expect(Object.keys(textTargetNodes(nodes))).toEqual(['e', 'g'])
  })

  it('is on for checkpoints, embeddings and Other models only, in the menu as one entry', () => {
    expect(['loras', 'checkpoints', 'embeddings', 'other', 'workflows', 'wildcards'].map((prefix) => !!LIBRARIES[prefix as keyof typeof LIBRARIES].sendModel)).toEqual([false, true, true, true, false, false])
    const entries = itemMenu(CKPT, { canSend: false, sendModel: true, isLora: false, civitaiHost: 'civitai.com' })
    const send = entries.filter((entry) => entry.action === 'send')
    expect(send).toHaveLength(1)
    expect(send[0].children).toBeUndefined()
    expect(entries.map((entry) => entry.action)).not.toContain('tray')
    expect(itemMenu(CKPT, { canSend: false, isLora: false, civitaiHost: 'civitai.com' }).map((entry) => entry.action)).not.toContain('send')
  })
})

describe('sendModelFile', () => {
  const nodeIds = (calls: Call[]) => (posted(calls, 'update-node-widget')!.body as { node_ids: unknown[] }).node_ids

  it('writes the relative path of a checkpoint into the ckpt_name widget of the one matching node', async () => {
    const calls = installBackend({
      'checkpoints/relative-paths': json({ success: true, relative_paths: ['x-sdxl.safetensors', 'sub\\sdxl.safetensors'] }),
      'get-registry': registry({ '7': { id: 7, capabilities: { widget_names: ['ckpt_name'] } }, '8': { id: 8, capabilities: { widget_names: ['vae_name'] } } }),
    })
    await expect(useSendToWorkflow().sendModelFile('checkpoints', CKPT)).resolves.toBe(true)
    expect(new URL(calls.find((call) => call.url.includes('relative-paths'))!.url, 'http://x').searchParams.get('search')).toBe('sdxl')
    expect(posted(calls, 'update-node-widget')!.body).toEqual({ widget_name: 'ckpt_name', value: 'sub\\sdxl.safetensors', node_ids: [{ node_id: 7, graph_id: null }] })
    expect(useToasts().toasts.value.at(-1)).toMatchObject({ kind: 'success', message: t('send.model.done', { name: 'Sdxl Base' }) })
  })

  it('uses unet_name for a diffusion model and the loader widget of an Other sub-type', async () => {
    const calls = installBackend({ 'get-registry': registry({ '1': { id: 1, capabilities: { widget_names: ['unet_name', 'vae_name'] } } }) })
    await useSendToWorkflow().sendModelFile('checkpoints', { ...CKPT, sub_type: 'diffusion_model' })
    await useSendToWorkflow().sendModelFile('other', { ...CKPT, sub_type: 'vae', file_name: 'ae' })
    const widgets = calls.filter((call) => call.url.includes('update-node-widget')).map((call) => (call.body as { widget_name: string }).widget_name)
    expect(widgets).toEqual(['unet_name', 'vae_name'])
  })

  it('appends embedding:<folder>/<name> to a prompt node', async () => {
    const calls = installBackend({ 'get-registry': registry({ '3': { id: 3, graph_id: 'g1', capabilities: { has_text_widget: true } } }) })
    await expect(useSendToWorkflow().sendModelFile('embeddings', EMBEDDING)).resolves.toBe(true)
    expect(posted(calls, 'update-node-widget')!.body).toEqual({ action: 'inject_text', value: 'embedding:people/easy', mode: 'append', node_ids: [{ node_id: 3, graph_id: 'g1' }] })
  })

  it('asks which node when several take the model, and sends to the chosen ones only', async () => {
    const calls = installBackend({
      'get-registry': registry({ '1': { id: 1, capabilities: { widget_names: ['ckpt_name'] } }, '2': { id: 2, capabilities: { widget_names: ['ckpt_name'] } } }),
    })
    const sending = useSendToWorkflow().sendModelFile('checkpoints', CKPT)
    await vi.waitFor(() => expect(useNodePicker().pickerState.value).not.toBeNull())
    const picker = useNodePicker().pickerState.value!
    expect(picker.labels).toEqual({ title: t('send.model.pickTitle', { name: 'Sdxl Base' }), hint: 'send.model.pickHint' })
    picker.resolve(['2'])
    await sending
    expect(nodeIds(calls)).toEqual([{ node_id: 2, graph_id: null }])
  })

  it('cancelling the picker sends nothing', async () => {
    const calls = installBackend({ 'get-registry': registry({ '1': { id: 1, capabilities: { widget_names: ['ckpt_name'] } }, '2': { id: 2, capabilities: { widget_names: ['ckpt_name'] } } }) })
    const sending = useSendToWorkflow().sendModelFile('checkpoints', CKPT)
    await vi.waitFor(() => expect(useNodePicker().pickerState.value).not.toBeNull())
    useNodePicker().pickerState.value!.resolve(null)
    await expect(sending).resolves.toBe(false)
    expect(posted(calls, 'update-node-widget')).toBeUndefined()
  })

  it('warns with a copy action when no node takes it, and explains standalone mode', async () => {
    const calls = installBackend({ 'get-registry': registry({ '8': { id: 8, capabilities: { widget_names: ['vae_name'] } } }) })
    await expect(useSendToWorkflow().sendModelFile('checkpoints', CKPT)).resolves.toBe(false)
    expect(posted(calls, 'update-node-widget')).toBeUndefined()
    const warning = useToasts().toasts.value.at(-1)!
    expect(warning).toMatchObject({ kind: 'warning', message: t('send.model.noWidgetNodes', { widget: 'ckpt_name' }) })
    expect(warning.action?.label).toBe(t('common.copy'))

    useToasts().toasts.value.length = 0
    installBackend({ 'get-registry': json({ success: false, error: 'Standalone Mode Active' }, 503) })
    await useSendToWorkflow().sendModelFile('checkpoints', CKPT)
    expect(useToasts().toasts.value.at(-1)?.message).toBe(t('workflow.standalone'))
  })

  it('refuses an Other sub-type without a loader before any request', async () => {
    const calls = installBackend()
    await expect(useSendToWorkflow().sendModelFile('other', { ...CKPT, sub_type: 'mystery' })).resolves.toBe(false)
    expect(calls).toEqual([])
    expect(useToasts().toasts.value.at(-1)?.message).toBe(t('send.model.unsupported'))
  })
})

describe('fetch missing licences and forget folder (useModelTools)', () => {
  const hooks = () => ({ changed: vi.fn(), updated: vi.fn() })
  const api = createModelApi('checkpoints')
  const lastToast = () => useToasts().toasts.value.at(-1)

  function autoConfirm(answer: boolean) {
    const { confirmState } = useConfirm()
    const seen: string[] = []
    const stop = watch(confirmState, (state) => {
      if (!state) return
      seen.push(state.title)
      state.resolve(answer)
    })
    return { seen, stop }
  }

  it('posts one request without a confirm, reports the count and reloads the list', async () => {
    const calls = installBackend({ 'updates/fetch-missing-license': json({ success: true, updated: [{ modelId: 1, filePath: 'a' }, { modelId: 2, filePath: 'b' }] }) })
    const hook = hooks()
    await expect(useModelTools(api, hook).fetchMissingLicenses('Checkpoints')).resolves.toBe(true)
    expect(posted(calls, 'checkpoints/updates/fetch-missing-license')!.body).toEqual({})
    expect(lastToast()).toMatchObject({ kind: 'success', message: t('tools.licenses.done', { count: 2 }) })
    expect(hook.changed).toHaveBeenCalledTimes(1)
  })

  it('says so when nothing was missing, warns about files that could not be saved, and shows a failure', async () => {
    const hook = hooks()
    installBackend({ 'updates/fetch-missing-license': json({ success: true, updated: [] }) })
    await useModelTools(api, hook).fetchMissingLicenses('Checkpoints')
    expect(lastToast()?.message).toBe(t('tools.licenses.none', { type: 'Checkpoints' }))
    expect(hook.changed).not.toHaveBeenCalled()

    installBackend({ 'updates/fetch-missing-license': json({ success: true, updated: [{ modelId: 1, filePath: 'a' }], errors: [{ filePath: 'b', error: 'x' }] }) })
    await useModelTools(api, hook).fetchMissingLicenses('Checkpoints')
    expect(lastToast()).toMatchObject({ kind: 'warning', message: `${t('tools.licenses.done', { count: 1 })} ${t('tools.licenses.failedFiles', { count: 1 })}` })

    installBackend({ 'updates/fetch-missing-license': json({ success: false, error: 'Civitai provider not available' }, 503) })
    await expect(useModelTools(api, hook).fetchMissingLicenses('Checkpoints')).resolves.toBe(false)
    expect(lastToast()).toMatchObject({ kind: 'error', message: t('tools.licenses.failed', { error: 'Civitai provider not available' }) })
  })

  it('forgets a vanished folder after a confirm, posting the library-relative folder', async () => {
    const calls = installBackend({ 'forget-folder': json({ success: true, folder: 'old/set' }) })
    const confirmed = autoConfirm(true)
    const hook = hooks()
    await expect(useModelTools(api, hook).forgetFolder('old/set', 'set')).resolves.toBe(true)
    confirmed.stop()
    expect(confirmed.seen).toEqual([t('folders.forgetTitle', { name: 'set' })])
    expect(posted(calls, 'checkpoints/forget-folder')!.body).toEqual({ folder: 'old/set' })
    expect(lastToast()?.message).toBe(t('folders.forgotten', { name: 'set' }))
    expect(hook.changed).toHaveBeenCalledTimes(1)
  })

  it('does nothing when the confirm is declined, and explains a folder that still exists', async () => {
    const declined = autoConfirm(false)
    const calls = installBackend()
    await expect(useModelTools(api, hooks()).forgetFolder('old/set', 'set')).resolves.toBe(false)
    declined.stop()
    expect(calls).toEqual([])

    const accepted = autoConfirm(true)
    installBackend({ 'forget-folder': json({ success: false, code: 'exists', error: 'The folder still exists on disk' }, 409) })
    const hook = hooks()
    await expect(useModelTools(api, hook).forgetFolder('old/set', 'set')).resolves.toBe(false)
    accepted.stop()
    expect(lastToast()).toMatchObject({ kind: 'error', message: t('folders.forgetExists', { name: 'set' }) })
    expect(hook.changed).not.toHaveBeenCalled()
  })

  it('runs "forget" from the folder actions without resolving the folder, and reports it as removed', async () => {
    const forgetFolder = vi.fn(async () => true)
    const deps = {
      api: { resolveFolder: vi.fn(async () => []), roots: vi.fn(async () => []) },
      tools: { deleteFolder: vi.fn(async () => true), forgetFolder },
      toasts: { error: vi.fn() },
      openDialog: vi.fn(),
      openTemplate: vi.fn(),
      deleted: vi.fn(),
      scan: vi.fn(),
      checkUpdates: vi.fn(),
    }
    await createFolderActions(deps).run('forget', 'old/set')
    expect(deps.api.resolveFolder).not.toHaveBeenCalled()
    expect(forgetFolder).toHaveBeenCalledWith('old/set', 'set')
    expect(deps.deleted).toHaveBeenCalledWith('old/set')
    forgetFolder.mockResolvedValueOnce(false)
    deps.deleted.mockClear()
    await createFolderActions(deps).run('forget', 'old/set')
    expect(deps.deleted).not.toHaveBeenCalled()
  })

  it('has the skip and resume entries in the selection menu only for model files', () => {
    expect(selectionMenu(2, { canSend: false, refreshFlag: true }).map((entry) => entry.action)).toEqual(expect.arrayContaining(['skipRefresh', 'resumeRefresh']))
    expect(selectionMenu(2, { canSend: false }).map((entry) => entry.action)).not.toContain('skipRefresh')
  })
})

// --- the drawer ----------------------------------------------------------------

describe('drawer: precision, metadata refresh and training data', () => {
  const drawerRoutes = [{ path: '/loras', component: { template: '<div />' } }]

  async function mountDrawer(item: ModelItem, prefix: 'loras' | 'checkpoints' = 'loras') {
    const router = createRouter({ history: createMemoryHistory(), routes: drawerRoutes })
    const wrapper = mount(ModelDrawer, { global: { plugins: [router] }, attachTo: document.body, props: { item, api: createModelApi(prefix), canSend: prefix === 'loras', sendModel: prefix !== 'loras' } })
    await flushPromises()
    return { wrapper, body: new DOMWrapper(document.body) }
  }
  const updates = (wrapper: ReturnType<typeof mount>) => wrapper.emitted('updated')!.map(([item]) => item as ModelItem)

  it('edits the precision as a manual value and takes the stored value from the answer', async () => {
    const calls = installBackend({ 'save-metadata': json({ success: true, quantization: 'FP8', quantization_source: 'manual' }) })
    const { wrapper, body } = await mountDrawer({ ...LORA, quantization: 'INT8' })
    expect(body.get('[data-testid="drawer-precision"]').text()).toContain('INT8')
    await body.get('[data-testid="drawer-edit-precision"]').trigger('click')
    const input = body.get('#drawer-edit-precision')
    expect((input.element as HTMLInputElement).value).toBe('INT8')
    await input.setValue('fp8')
    await body.get('#drawer-edit-precision').element.closest('form')!.dispatchEvent(new Event('submit', { cancelable: true }))
    await flushPromises()
    expect(posted(calls, 'loras/save-metadata')!.body).toEqual({ file_path: LORA.file_path, quantization: 'fp8' })
    expect(updates(wrapper).at(-1)).toMatchObject({ quantization: 'FP8', quantization_source: 'manual' })
    wrapper.unmount()
  })

  it('"Reset to Auto" sends null and shows the detected value the backend answers', async () => {
    const calls = installBackend({ 'save-metadata': json({ success: true, quantization: 'Q4_K_M', quantization_source: 'content' }) })
    const { wrapper, body } = await mountDrawer({ ...LORA, quantization: 'FP8', quantization_source: 'manual' })
    expect(body.get('[data-testid="drawer-precision"]').text()).toContain(t('detail.precisionSetByHand'))
    await body.get('[data-testid="drawer-edit-precision"]').trigger('click')
    await body.get('[data-testid="drawer-precision-auto"]').trigger('click')
    await flushPromises()
    expect(posted(calls, 'loras/save-metadata')!.body).toEqual({ file_path: LORA.file_path, quantization: null })
    expect(updates(wrapper).at(-1)).toMatchObject({ quantization: 'Q4_K_M', quantization_source: 'content' })
    wrapper.unmount()
  })

  it('toggles the bulk-refresh flag through save-metadata', async () => {
    const calls = installBackend()
    const { wrapper, body } = await mountDrawer(LORA)
    expect(body.get('[data-testid="drawer-refresh-flag"]').text()).toContain(t('detail.refreshIncluded'))
    await body.get('[data-testid="drawer-refresh-toggle"]').trigger('click')
    await flushPromises()
    expect(posted(calls, 'loras/save-metadata')!.body).toEqual({ file_path: LORA.file_path, skip_metadata_refresh: true })
    expect(updates(wrapper).at(-1)).toMatchObject({ skip_metadata_refresh: true })
    await wrapper.setProps({ item: { ...LORA, skip_metadata_refresh: true } })
    expect(body.get('[data-testid="drawer-refresh-flag"]').text()).toContain(t('detail.refreshSkippedState'))
    await body.get('[data-testid="drawer-refresh-toggle"]').trigger('click')
    await flushPromises()
    expect(calls.filter((call) => call.url.includes('save-metadata')).at(-1)!.body).toEqual({ file_path: LORA.file_path, skip_metadata_refresh: false })
    wrapper.unmount()
  })

  it('has neither row on a workflow drawer', async () => {
    installBackend()
    const router = createRouter({ history: createMemoryHistory(), routes: drawerRoutes })
    const wrapper = mount(ModelDrawer, { global: { plugins: [router] }, attachTo: document.body, props: { item: LORA, api: createModelApi('workflows'), workflow: true } })
    await flushPromises()
    expect(document.body.querySelector('[data-testid="drawer-precision"]')).toBeNull()
    expect(document.body.querySelector('[data-testid="drawer-refresh-flag"]')).toBeNull()
    wrapper.unmount()
  })

  it('lists the training data (class token first, then by count), adds a word as a trigger word and marks it added', async () => {
    const calls = installBackend({ 'trained-words': json({ success: true, trained_words: [['rare', 2], ['common', 40]], class_tokens: 'sks' }) })
    const { wrapper, body } = await mountDrawer({ ...LORA, civitai: { modelId: 5, id: 50, trainedWords: ['common'] } })
    expect(calls.some((call) => call.url.includes('trained-words'))).toBe(false)
    await body.get('[data-testid="drawer-training-words"]').trigger('click')
    await flushPromises()
    const read = calls.find((call) => call.url.includes('trained-words'))!
    expect(read.method).toBe('GET')
    expect(new URL(read.url, 'http://x').searchParams.get('file_path')).toBe(LORA.file_path)
    expect(body.findAll('[data-testid="training-word"]').map((word) => word.text())).toEqual([`common${t('detail.trainingAdded')}`, 'rare2'])
    expect(body.get('[data-testid="training-class-token"]').text()).toContain(t('detail.trainingClassToken'))
    expect(body.findAll('[data-testid="training-word"]')[0].attributes('disabled')).toBeDefined()
    await body.findAll('[data-testid="training-word"]')[1].trigger('click')
    await flushPromises()
    expect(posted(calls, 'loras/save-metadata')!.body).toEqual({ file_path: LORA.file_path, civitai: { trainedWords: ['common', 'rare'] } })
    wrapper.unmount()
  })

  it('shows a file without training data and a failed read in the popover', async () => {
    installBackend({ 'trained-words': json({ success: true, trained_words: [], class_tokens: null }) })
    const first = await mountDrawer(LORA)
    await first.body.get('[data-testid="drawer-training-words"]').trigger('click')
    await flushPromises()
    expect(first.body.get('[data-testid="training-empty"]').text()).toBe(t('detail.trainingEmpty'))
    first.wrapper.unmount()
    document.body.innerHTML = ''

    installBackend({ 'trained-words': json({ success: false, error: 'File must be a safetensors file' }, 400) })
    const second = await mountDrawer(LORA)
    await second.body.get('[data-testid="drawer-training-words"]').trigger('click')
    await flushPromises()
    expect(second.body.text()).toContain('File must be a safetensors file')
    second.wrapper.unmount()
  })

  it('offers the training popover on LoRAs only, and the file send on checkpoints', async () => {
    installBackend()
    const checkpoint = await mountDrawer(CKPT, 'checkpoints')
    expect(checkpoint.body.find('[data-testid="drawer-training-words"]').exists()).toBe(false)
    expect(checkpoint.body.find('[data-testid="drawer-send-model"]').exists()).toBe(true)
    expect(checkpoint.body.find('[data-testid="drawer-send"]').exists()).toBe(false)
    checkpoint.wrapper.unmount()
  })
})

// --- pages ---------------------------------------------------------------------

describe('library pages', () => {
  const GridStub = defineComponent({
    props: {
      items: { type: Array as PropType<ModelItem[]>, required: true },
      itemKey: { type: Function as PropType<(item: ModelItem) => string>, required: true },
    },
    setup(props, { expose, slots }) {
      expose({ scrollToTop: () => undefined, scrollToIndex: () => undefined, scrollTo: () => undefined, scrollOffset: () => 0, anchor: () => ({ index: 0, offset: 0 }), scrollToAnchor: () => undefined })
      return () => h('div', props.items.map((entry, index) => h('div', { key: props.itemKey(entry) }, slots.default?.({ item: entry, index, tabbable: index === 0 }))))
    },
  })
  const originalMatchMedia = window.matchMedia
  afterEach(() => {
    window.matchMedia = originalMatchMedia
  })

  /** A backend with the list of one prefix; everything else gets the page defaults. */
  function pageBackend(prefix: string, items: ModelItem[], answers: Record<string, Response> = {}) {
    return installBackend({
      ...answers,
      '/settings': json({ success: true, settings: { enable_wildcards: true } }),
      [`/${prefix}/list`]: json({ items, total: items.length, page: 1, total_pages: 1 }),
      [`/${prefix}/roots`]: json({ success: true, roots: ['D:/wc'] }),
      '/init-status': json({ status: 'complete' }),
      unified_folder_tree: json({ tree: {} }),
      'unified-folder-tree': json({ tree: {} }),
      'base-models': json({ base_models: [] }),
      'top-tags': json({ tags: [] }),
      'model-types': json({ model_types: [] }),
    })
  }

  async function mountPage(path: string) {
    window.matchMedia = ((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    })) as typeof window.matchMedia
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push(path)
    const wrapper = mount(RouterView, { global: { plugins: [router], stubs: { VirtualGrid: GridStub } }, attachTo: document.body })
    await flushPromises()
    return { wrapper, body: new DOMWrapper(document.body) }
  }

  it('Checkpoints: the card has one send button that writes the file into a loader node; Embeddings and LoRAs differ', async () => {
    const calls = pageBackend('checkpoints', [CKPT], {
      'checkpoints/relative-paths': json({ success: true, relative_paths: ['sdxl.safetensors'] }),
      'get-registry': registry({ '5': { id: 5, capabilities: { widget_names: ['ckpt_name'] } } }),
    })
    const { wrapper, body } = await mountPage('/checkpoints')
    expect(body.find('[data-testid="send-model"]').exists()).toBe(true)
    expect(body.find('button[aria-label="Copy LoRA syntax"]').exists()).toBe(false)
    await body.get('[data-testid="send-model"]').trigger('click')
    await flushPromises()
    expect(posted(calls, 'update-node-widget')!.body).toEqual({ widget_name: 'ckpt_name', value: 'sdxl.safetensors', node_ids: [{ node_id: 5, graph_id: null }] })
    wrapper.unmount()
  })

  it('LoRAs keep their own send (no file send button)', async () => {
    pageBackend('loras', [LORA])
    const { wrapper, body } = await mountPage('/loras')
    expect(body.find('[data-testid="send-model"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('Tools menu has "Fetch missing licences" on model libraries and runs it', async () => {
    const calls = pageBackend('checkpoints', [CKPT], { 'updates/fetch-missing-license': json({ success: true, updated: [] }) })
    const { wrapper, body } = await mountPage('/checkpoints')
    await body.get('button[aria-label="Tools"]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    const entry = [...document.body.querySelectorAll<HTMLElement>('[role^="menuitem"]')].find((item) => item.textContent?.trim() === t('tools.licenses.open'))
    expect(entry).toBeDefined()
    entry!.click()
    await flushPromises()
    expect(posted(calls, 'checkpoints/updates/fetch-missing-license')).toBeDefined()
    wrapper.unmount()
  })

  it('selection More menu skips and resumes the metadata refresh, sending only the models that change', async () => {
    const resumed = { ...CKPT, file_name: 'b', file_path: 'D:/ckpt/b.safetensors', skip_metadata_refresh: true }
    const calls = pageBackend('checkpoints', [CKPT, resumed], { 'bulk-save-metadata': json({ success: true, updated: 1, failed: 0, results: [] }) })
    const { wrapper, body } = await mountPage('/checkpoints')
    const cards = body.findAll('button[data-grid-primary]')
    cards[0].element.dispatchEvent(new MouseEvent('click', { bubbles: true, ctrlKey: true, detail: 1 }))
    cards[1].element.dispatchEvent(new MouseEvent('click', { bubbles: true, ctrlKey: true, detail: 1 }))
    await flushPromises()
    const choose = async (label: string) => {
      await body.get(`button[aria-label="${t('selection.more')}"]`).trigger('keydown', { key: 'Enter' })
      await flushPromises()
      ;[...document.body.querySelectorAll<HTMLElement>('[role^="menuitem"]')].find((item) => item.textContent?.trim() === label)!.click()
      await flushPromises()
    }
    await choose(t('selection.skipRefresh'))
    expect(posted(calls, 'checkpoints/bulk-save-metadata')!.body).toEqual({ file_paths: [CKPT.file_path], updates: { skip_metadata_refresh: true } })
    // The first model now carries the flag too, so resuming sends both.
    await choose(t('selection.resumeRefresh'))
    const resume = calls.filter((call) => call.url.includes('bulk-save-metadata')).at(-1)!
    expect(resume.body).toEqual({ file_paths: [CKPT.file_path, resumed.file_path], updates: { skip_metadata_refresh: false } })
    wrapper.unmount()
  })

  it('Wildcards: "Import files" uploads the chosen files in one multipart request and reads the list again', async () => {
    const calls = pageBackend('wildcards', [], { 'wildcards/import': json({ success: true, resources: [{ file_name: 'a' }, { file_name: 'b' }] }) })
    const { wrapper, body } = await mountPage('/wildcards')
    const input = body.get('[data-testid="wildcard-import-input"]')
    expect(input.attributes('accept')).toContain('.zip')
    expect(input.attributes('multiple')).toBeDefined()
    const files = [new File(['a'], 'a.txt'), new File(['b'], 'b.zip')]
    Object.defineProperty(input.element, 'files', { value: files, configurable: true })
    const lists = () => calls.filter((call) => call.url.includes('/wildcards/list')).length
    const before = lists()
    await input.trigger('change')
    await flushPromises()
    const upload = posted(calls, 'wildcards/import')!
    expect(upload.body).toBeInstanceOf(FormData)
    expect((upload.body as FormData).getAll('file').map((file) => (file as File).name)).toEqual(['a.txt', 'b.zip'])
    expect(useToasts().toasts.value.at(-1)).toMatchObject({ kind: 'success', message: t('wildcards.import.done', { count: 2 }) })
    expect(lists()).toBeGreaterThan(before)
    wrapper.unmount()
  })

  it('Wildcards: a failed import shows the backend message and keeps the list', async () => {
    pageBackend('wildcards', [], { 'wildcards/import': json({ success: false, error: 'Supported formats are ZIP, TXT, YAML and JSON' }, 400) })
    const { wrapper, body } = await mountPage('/wildcards')
    const input = body.get('[data-testid="wildcard-import-input"]')
    Object.defineProperty(input.element, 'files', { value: [new File(['x'], 'x.png')], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(useToasts().toasts.value.at(-1)).toMatchObject({ kind: 'error', message: t('wildcards.import.failed', { message: 'Supported formats are ZIP, TXT, YAML and JSON' }) })
    wrapper.unmount()
  })

  it('has no import button on the model libraries', async () => {
    pageBackend('loras', [LORA])
    const { wrapper, body } = await mountPage('/loras')
    expect(body.find('[data-testid="wildcard-import"]').exists()).toBe(false)
    wrapper.unmount()
  })
})

// --- recipe batch import: server folder ------------------------------------------

describe('recipe batch import: server folder', () => {
  afterEach(() => useDirectoryPicker().pickerState.value?.resolve(null))

  it('keeps the list mode as the default', async () => {
    installBackend()
    const wrapper = mount(RecipeBatchImportDialog, { attachTo: document.body })
    await flushPromises()
    expect(document.body.querySelector('#recipe-batch-input')).not.toBeNull()
    expect(document.body.querySelector('#recipe-batch-folder')).toBeNull()
    wrapper.unmount()
  })

  it('browses with the directory picker, then imports the folder with the sub-folder choice, tags and the skip flag', async () => {
    const calls = installBackend({
      'batch-import/directory': json({ success: true, operation_id: 'op1' }),
      'batch-import/progress': json({ success: true, progress: { total: 4, completed: 4, success: 3, failed: 0, skipped: 1, status: 'completed', items: [] } }),
    })
    const wrapper = mount(RecipeBatchImportDialog, { attachTo: document.body })
    await flushPromises()
    const body = new DOMWrapper(document.body)
    await body.get('[data-testid="batch-mode-folder"]').trigger('click')
    expect(body.get('[data-testid="batch-start"]').attributes('disabled')).toBeDefined()
    const picker = useDirectoryPicker()
    await body.get('[data-testid="batch-browse"]').trigger('click')
    expect(picker.pickerState.value?.initial).toBe('')
    picker.pickerState.value!.resolve('D:/pictures/recipes')
    await flushPromises()
    expect((body.get('#recipe-batch-folder').element as HTMLInputElement).value).toBe('D:/pictures/recipes')
    await body.get('#recipe-batch-tags').setValue('cabin, night')
    await body.get('input.lm-check').setValue(false)
    await body.get('[data-testid="batch-start"]').trigger('click')
    await flushPromises()
    expect(posted(calls, 'recipes/batch-import/directory')!.body).toEqual({ directory: 'D:/pictures/recipes', recursive: false, tags: ['cabin', 'night'], skip_no_metadata: true })
    expect(calls.some((call) => call.url.includes('batch-import/start'))).toBe(false)
    wrapper.unmount()
  })

  it('a cancelled picker leaves the path alone, and a backend refusal is shown', async () => {
    installBackend({ 'batch-import/directory': json({ success: false, error: 'Directory not found: D:/nope' }, 400) })
    const wrapper = mount(RecipeBatchImportDialog, { attachTo: document.body })
    await flushPromises()
    const body = new DOMWrapper(document.body)
    await body.get('[data-testid="batch-mode-folder"]').trigger('click')
    await body.get('#recipe-batch-folder').setValue('D:/nope')
    await body.get('[data-testid="batch-browse"]').trigger('click')
    expect(useDirectoryPicker().pickerState.value?.initial).toBe('D:/nope')
    useDirectoryPicker().pickerState.value!.resolve(null)
    await flushPromises()
    expect((body.get('#recipe-batch-folder').element as HTMLInputElement).value).toBe('D:/nope')
    await body.get('[data-testid="batch-start"]').trigger('click')
    await flushPromises()
    expect(body.text()).toContain('Directory not found: D:/nope')
    wrapper.unmount()
  })
})
