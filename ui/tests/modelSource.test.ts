/**
 * Model source link (Phase 10 item 10a): the URL table, the stored source of an item, the link request and its
 * errors, the bare-array site list (F8), the menu entry (not for workflows / wildcards) and the dialog's forms.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createModelApi, modelSourcesApi } from '@/api/endpoints'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import SourceForms from '@/components/SourceForms.vue'
import { useToasts } from '@/composables/useFeedback'
import { useModelTools } from '@/composables/useModelTools'
import { itemMenu, runItemMenuAction, wildcardItemMenu, workflowItemMenu, type ItemMenuDeps } from '@/utils/menuItems'
import { itemSource, parseModelSourceUrl } from '@/utils/modelSources'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const item = (extra: Partial<ModelItem> = {}): ModelItem => ({ model_name: 'A', file_name: 'a', file_path: 'D:/loras/a.safetensors', folder: '', preview_url: '', base_model: 'SDXL', ...extra })

describe('model source URLs', () => {
  it.each([
    ['https://huggingface.co/user/repo', 'huggingface', 'https://huggingface.co/user/repo'],
    ['https://huggingface.co/user/repo/tree/main', 'huggingface', 'https://huggingface.co/user/repo'],
    ['user/repo', 'huggingface', 'https://huggingface.co/user/repo'],
    ['https://modelscope.cn/models/user/repo', 'modelscope', 'https://modelscope.cn/models/user/repo'],
    ['https://www.modelscope.com/models/user/repo', 'modelscope', 'https://modelscope.cn/models/user/repo'],
    ['https://www.modelscope.ai/models/user/repo', 'modelscope-ai', 'https://www.modelscope.ai/models/user/repo'],
    ['https://tensor.art/models/827823520299086029/name', 'tensorart', 'https://tensor.art/models/827823520299086029'],
    ['https://tusi.cn/models/123', 'tensorart', 'https://tensor.art/models/123'],
    ['https://openmodeldb.info/models/4x-UltraSharp', 'openmodeldb', 'https://openmodeldb.info/models/4x-UltraSharp'],
  ])('%s is %s', (input, platform, url) => {
    expect(parseModelSourceUrl(input)).toMatchObject({ platform, url })
  })

  it('refuses unsupported input', () => {
    for (const input of ['', '  ', 'https://example.com/models/1', 'https://civitai.com/models/10', 'just-a-name', 'a/b/c']) {
      expect(parseModelSourceUrl(input)).toBeNull()
    }
  })

  it('itemSource reads source_url with its platform, falls back to the legacy hf_url and to the URL', () => {
    expect(itemSource(item({ source_url: 'https://modelscope.cn/models/u/r', source_platform: 'modelscope' }))).toEqual({ url: 'https://modelscope.cn/models/u/r', label: 'ModelScope' })
    expect(itemSource(item({ hf_url: 'https://huggingface.co/u/r' }))).toEqual({ url: 'https://huggingface.co/u/r', label: 'Hugging Face' })
    expect(itemSource(item({ source_url: 'https://example.org/x', source_platform: 'other' }))).toEqual({ url: 'https://example.org/x', label: 'other' })
    expect(itemSource(item())).toBeNull()
  })
})

describe('link request', () => {
  const fetchMock = vi.fn()
  const toasts = useToasts()
  beforeEach(() => {
    fetchMock.mockReset()
    toasts.toasts.value = []
    setFetch(fetchMock)
  })
  afterEach(() => setFetch(null))
  const setup = () => {
    const updated = vi.fn()
    const tools = useModelTools(createModelApi('loras'), { updated, changed: vi.fn() })
    return { tools, updated }
  }
  const lastCall = () => {
    const [url, init] = fetchMock.mock.calls.at(-1) as [string, RequestInit]
    return { url, method: init.method, body: JSON.parse(String(init.body)) }
  }

  it('POSTs the canonical URL to set-hf-url and patches the item with the answer', async () => {
    const { tools, updated } = setup()
    fetchMock.mockResolvedValueOnce(json({ success: true, source_url: 'https://huggingface.co/user/repo', source_platform: 'huggingface', hf_url: 'https://huggingface.co/user/repo' }))
    await expect(tools.linkSource(item(), 'user/repo')).resolves.toBeNull()
    expect(lastCall()).toEqual({ url: '/api/lm/set-hf-url', method: 'POST', body: { file_path: 'D:/loras/a.safetensors', source_url: 'https://huggingface.co/user/repo' } })
    expect(updated).toHaveBeenCalledWith(expect.objectContaining({ source_url: 'https://huggingface.co/user/repo', source_platform: 'huggingface' }))
    expect(toasts.toasts.value.at(-1)!.message).toContain('Hugging Face')
  })

  it('an unsupported URL is refused before any request', async () => {
    const { tools, updated } = setup()
    await expect(tools.linkSource(item(), 'https://example.com/x')).resolves.toMatch(/Unsupported URL/)
    expect(fetchMock).not.toHaveBeenCalled()
    expect(updated).not.toHaveBeenCalled()
  })

  it('a backend refusal comes back as the dialog message and changes nothing', async () => {
    const { tools, updated } = setup()
    fetchMock.mockResolvedValueOnce(json({ success: false, error: 'File is not within any configured model directory.' }, 400))
    await expect(tools.linkSource(item(), 'https://huggingface.co/user/repo')).resolves.toMatch(/not within/)
    expect(updated).not.toHaveBeenCalled()
  })

  it('the site list is a bare array (no success field)', async () => {
    fetchMock.mockResolvedValueOnce(json([{ platform: 'huggingface', label: 'Hugging Face', supports_enrichment: true, supports_download: true, default_revision: 'main', example_url: 'https://huggingface.co/user/repo' }]))
    await expect(modelSourcesApi.list()).resolves.toHaveLength(1)
    expect(fetchMock.mock.calls[0][0]).toBe('/api/lm/model-sources')
  })
})

describe('menu entry and forms', () => {
  it('"Link to model source" is in the model menu and opens its dialog; not in workflow or wildcard menus', () => {
    const entries = itemMenu(item(), { canSend: true, isLora: true, civitaiHost: 'civitai.com' })
    expect(entries.map((entry) => entry.action)).toContain('sourceLink')
    expect(workflowItemMenu(item(), { standalone: false, comfy: 'clean' }, 'civitai.com').map((entry) => entry.action)).not.toContain('sourceLink')
    expect(wildcardItemMenu(item(), 'civitai.com').map((entry) => entry.action)).not.toContain('sourceLink')
    const dialog = vi.fn()
    runItemMenuAction('sourceLink', item(), { dialog } as unknown as ItemMenuDeps)
    expect(dialog).toHaveBeenCalledWith('sourceLink', expect.objectContaining({ file_name: 'a' }))
  })

  it('the forms list shows the server examples, or the built-in ones when the request fails', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(json([{ platform: 'x', label: 'X', supports_enrichment: false, supports_download: false, default_revision: '', example_url: 'https://x.example/m/1' }]))
    setFetch(fetchMock)
    const served = mount(SourceForms)
    await flushPromises()
    expect(served.findAll('li').map((li) => li.text())).toEqual(['https://x.example/m/1'])
    fetchMock.mockRejectedValueOnce(new Error('offline'))
    const fallback = mount(SourceForms)
    await flushPromises()
    expect(fallback.findAll('li').length).toBeGreaterThanOrEqual(4)
    setFetch(null)
  })
})
