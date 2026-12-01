import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiUrl, request, setFetch } from '@/api/http'
import { createModelApi, DEFAULT_SEARCH_IN, downloadsApi, modelListParams } from '@/api/endpoints'
import { setBasePathsForTesting } from '@/utils/basePath'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('http client', () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    setBasePathsForTesting({ appBase: 'http://host/comfy/lm-ui/', appPath: '/comfy/lm-ui/', mountPrefix: '/comfy' })
    fetchMock.mockReset()
    setFetch(fetchMock)
  })

  afterEach(() => {
    setFetch(null)
    setBasePathsForTesting(null)
  })

  it('builds prefixed API URLs with repeated query keys', () => {
    expect(apiUrl('loras/list', { page: 1, base_model: ['A', 'B'], empty: '' })).toBe(
      '/comfy/api/lm/loras/list?page=1&base_model=A&base_model=B',
    )
  })

  it('asks the scan endpoint for a full rebuild (Tools > Rebuild cache)', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ success: true }))
    await createModelApi('loras').rebuildCache()
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/api\/lm\/loras\/scan\?full_rebuild=true$/)
  })

  it('asks for facet counts with the list filters, without paging', async () => {
    fetchMock.mockImplementation(async () => jsonResponse({ success: true, total: 3, facets: { letter: { A: 3 } } }))
    const controller = new AbortController()
    const result = await createModelApi('checkpoints').facets(
      { sortBy: 'name:asc', folder: 'sdxl', baseModels: ['Pony'], firstLetter: 'A', favoritesOnly: true },
      ['folder', 'letter'],
      controller.signal,
    )
    expect(result.facets.letter).toEqual({ A: 3 })
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe(
      '/comfy/api/lm/checkpoints/facets?sort_by=name%3Aasc&folder=sdxl&recursive=true&base_model=Pony&favorites_only=true&first_letter=A&facet=folder&facet=letter',
    )
    expect(url).not.toMatch(/page/)
    expect(init.signal).toBe(controller.signal)
    await createModelApi('loras').facets({})
    expect(fetchMock.mock.calls[1][0]).toBe('/comfy/api/lm/loras/facets')
  })

  it('asks for the health facet with the health and usage filters', async () => {
    fetchMock.mockImplementation(async () => jsonResponse({ success: true, total: 2, facets: { health: { no_preview: 2 } } }))
    const result = await createModelApi('loras').facets({ health: ['no_hash'], usedMin: 0, usedMax: 0, sizeMin: 5 }, ['health'])
    expect(result.facets.health).toEqual({ no_preview: 2 })
    expect(fetchMock.mock.calls[0][0]).toBe('/comfy/api/lm/loras/facets?health=no_hash&size_min=5&used_min=0&used_max=0&facet=health')
  })

  it('returns parsed JSON on success', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ success: true, value: 3 }))
    await expect(request('settings')).resolves.toEqual({ success: true, value: 3 })
    expect(fetchMock).toHaveBeenCalledWith('/comfy/api/lm/settings', expect.objectContaining({ method: 'GET' }))
  })

  it('sends JSON bodies for POST', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ success: true }))
    await request('settings', { method: 'POST', body: { a: 1 } })
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(init.method).toBe('POST')
    expect(init.body).toBe('{"a":1}')
    expect((init.headers as Record<string, string>)['Content-Type']).toBe('application/json')
  })

  it('throws ApiError with the backend message on success:false', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ success: false, error: 'nope' }))
    await expect(request('x')).rejects.toMatchObject({ name: 'ApiError', message: 'nope', status: 200 })
  })

  it('throws ApiError for HTTP errors, including plain-text bodies', async () => {
    fetchMock.mockResolvedValue(new Response('File path is required', { status: 400 }))
    const error = await request('x').catch((err: unknown) => err)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(400)
    expect((error as ApiError).message).toBe('File path is required')
  })

  it('maps network failures to a readable ApiError', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(request('x')).rejects.toMatchObject({ status: 0 })
  })

  it('re-throws aborts untouched', async () => {
    const abort = new DOMException('aborted', 'AbortError')
    fetchMock.mockRejectedValue(abort)
    await expect(request('x')).rejects.toBe(abort)
  })

  it('model api hits the prefixed endpoints', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ success: true, tree: { A: {} } }))
    const api = createModelApi('checkpoints')
    await expect(api.folderTree()).resolves.toEqual({ A: {} })
    expect(fetchMock.mock.calls[0][0]).toBe('/comfy/api/lm/checkpoints/unified-folder-tree?include_empty=true')

    fetchMock.mockResolvedValue(jsonResponse({ success: true }))
    await api.saveMetadata('C:/m.safetensors', { notes: 'hi' })
    const init = fetchMock.mock.calls[1][1] as RequestInit
    expect(fetchMock.mock.calls[1][0]).toBe('/comfy/api/lm/checkpoints/save-metadata')
    expect(JSON.parse(String(init.body))).toEqual({ file_path: 'C:/m.safetensors', notes: 'hi' })
  })

  it('download queue actions are GET requests with download_id', async () => {
    fetchMock.mockImplementation(async () => jsonResponse({ success: true }))
    await downloadsApi.moveToTop('abc')
    expect(fetchMock.mock.calls[0][0]).toBe('/comfy/api/lm/downloads/queue/move-to-top?download_id=abc')
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe('GET')

    await downloadsApi.add({ modelId: 12, versionId: null })
    expect(fetchMock.mock.calls[1][0]).toBe('/comfy/api/lm/downloads/queue/add?model_id=12&source=civitai')
  })
})

describe('modelListParams', () => {
  it('maps the query to backend parameter names', () => {
    expect(
      modelListParams({
        page: 2,
        pageSize: 60,
        sortBy: 'name:asc',
        search: '  anime ',
        folder: 'Anima/style',
        baseModels: ['Illustrious'],
        tags: ['style'],
        favoritesOnly: true,
        updateAvailableOnly: false,
      }),
    ).toEqual({
      page: 2,
      page_size: 60,
      sort_by: 'name:asc',
      search: 'anime',
      folder: 'Anima/style',
      recursive: 'true',
      base_model: ['Illustrious'],
      tag_include: ['style'],
      model_type: [],
      favorites_only: 'true',
      update_available_only: undefined,
    })
  })

  it('sends the search fields, tag logic, model types, licence flags and letter only when they differ from the backend default', () => {
    const defaults = modelListParams({ page: 1, pageSize: 20, search: 'x', searchIn: { ...DEFAULT_SEARCH_IN }, tags: ['a', 'b'], tagLogic: 'any' })
    for (const key of ['search_filename', 'search_modelname', 'search_tags', 'search_creator', 'search_trigger_words', 'tag_logic', 'credit_required', 'allow_selling_generated_content', 'first_letter'] as const) {
      expect(defaults[key]).toBeUndefined()
    }
    const params = modelListParams({
      page: 1,
      pageSize: 20,
      search: 'x',
      searchIn: { filename: false, modelname: true, tags: true, creator: true, triggerWords: true },
      tags: ['a', 'b'],
      tagLogic: 'all',
      modelTypes: ['LoCon', 'DoRA'],
      creditRequired: false,
      allowSelling: true,
      firstLetter: 'B',
    })
    expect(params).toMatchObject({
      search_filename: 'false',
      search_tags: 'true',
      search_creator: 'true',
      search_trigger_words: 'true',
      tag_logic: 'all',
      model_type: ['LoCon', 'DoRA'],
      credit_required: 'false',
      allow_selling_generated_content: 'true',
      first_letter: 'B',
    })
    expect(params.search_modelname).toBeUndefined()
    // Without a search text the search fields are not sent at all.
    expect(modelListParams({ page: 1, pageSize: 20, searchIn: { ...DEFAULT_SEARCH_IN, creator: true } }).search_creator).toBeUndefined()
  })

  it('omits empty filters', () => {
    const params = modelListParams({ page: 1, pageSize: 20, search: '   ' })
    expect(params.search).toBeUndefined()
    expect(params.folder).toBeUndefined()
    expect(params.recursive).toBeUndefined()
    const open = modelListParams({ page: 1, pageSize: 20, health: [], sizeMin: null, usedMax: null })
    for (const key of ['health', 'size_min', 'size_max', 'used_min', 'used_max'] as const) expect(open[key]).toBeUndefined()
  })

  it('sends library health flags and the size / usage ranges (zero included)', () => {
    const params = modelListParams({ page: 1, pageSize: 20, health: ['no_preview', 'never_used'], sizeMin: 1024, sizeMax: 2048, usedMin: 0, usedMax: 0 })
    expect(params).toMatchObject({ health: ['no_preview', 'never_used'], size_min: 1024, size_max: 2048, used_min: 0, used_max: 0 })
  })
})

describe('request guard header', () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    fetchMock.mockReset()
    setFetch(fetchMock)
  })

  afterEach(() => {
    setFetch(null)
  })

  it('sends X-LM-Client: lm-ui on GET requests (state-changing GET routes need it)', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ success: true }))
    await request('downloads/queue/pause-all')
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect((init.headers as Record<string, string>)['X-LM-Client']).toBe('lm-ui')
  })

  it('keeps the header next to Content-Type on POST', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ success: true }))
    await request('settings', { method: 'POST', body: { a: 1 } })
    const headers = (fetchMock.mock.calls[0][1] as RequestInit).headers as Record<string, string>
    expect(headers['X-LM-Client']).toBe('lm-ui')
    expect(headers['Content-Type']).toBe('application/json')
  })
})
