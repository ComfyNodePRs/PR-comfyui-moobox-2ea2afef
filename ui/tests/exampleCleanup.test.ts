/**
 * Example-image folder clean-up (Phase 10 item 2): confirm, one POST, the
 * result states (moved, nothing, partial success reported with HTTP 200 and
 * success false), the two error codes, the activity entry and the panel
 * button. Mocked fetch only.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { watch } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { setFetch } from '@/api/http'
import ExampleImagesPanel from '@/components/settings/ExampleImagesPanel.vue'
import { useActivity } from '@/composables/useActivity'
import { cleanupSummary, useExampleCleanup } from '@/composables/useExampleCleanup'
import { useConfirm } from '@/composables/useFeedback'
import { setBasePathsForTesting } from '@/utils/basePath'
import { t } from '@/i18n'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const RESULT = {
  success: true,
  partial_success: false,
  checked_folders: 12,
  moved_empty_folders: 2,
  moved_orphaned_folders: 1,
  skipped_non_hash: 3,
  move_failures: 0,
  errors: [],
  deleted_root: 'D:/examples/_deleted',
  moved_total: 3,
}

const fetchMock = vi.fn()
const mounted: VueWrapper[] = []
const posts = () => fetchMock.mock.calls.filter(([url]) => String(url).includes('cleanup-example-image-folders')).map(([url, init]) => ({ url: new URL(String(url), 'http://x').pathname, method: (init as RequestInit).method }))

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

beforeEach(() => {
  setBasePathsForTesting({ appBase: 'http://host/lm-ui/', appPath: '/lm-ui/', mountPrefix: '' })
  fetchMock.mockReset()
  setFetch(fetchMock)
})
afterEach(() => {
  while (mounted.length) mounted.pop()!.unmount()
  setFetch(null)
  setBasePathsForTesting(null)
})

describe('useExampleCleanup', () => {
  it('asks first and does nothing on Cancel', async () => {
    const { seen, stop } = autoConfirm(false)
    const cleanup = useExampleCleanup()
    await cleanup.run()
    stop()
    expect(seen).toHaveLength(1)
    expect(seen[0].message).toContain('_deleted')
    expect(seen[0].message).toContain('Nothing is deleted')
    expect(posts()).toEqual([])
    expect(cleanup.result.value).toBeNull()
  })

  it('posts once after the confirm and keeps the result and an activity entry', async () => {
    const { stop } = autoConfirm(true)
    fetchMock.mockResolvedValueOnce(json(RESULT))
    const cleanup = useExampleCleanup()
    await cleanup.run()
    stop()
    expect(posts()).toEqual([{ url: '/api/lm/cleanup-example-image-folders', method: 'POST' }])
    expect(cleanup.result.value?.moved_total).toBe(3)
    expect(cleanupSummary(RESULT)).toBe(t('cleanup.moved', { total: 3, empty: 2, orphaned: 1, checked: 12 }))
    const entry = useActivity().entries.value.find((e) => e.label === t('cleanup.job'))
    expect(entry?.status).toBe('done')
    expect(entry?.detail).toBe(cleanupSummary(RESULT))
  })

  it('nothing to clean is its own message', () => {
    expect(cleanupSummary({ ...RESULT, moved_total: 0, moved_empty_folders: 0, moved_orphaned_folders: 0 })).toBe(t('cleanup.nothing', { checked: 12 }))
  })

  it('partial success (HTTP 200, success false) still shows the result with its failures', async () => {
    const { stop } = autoConfirm(true)
    fetchMock.mockResolvedValueOnce(json({ ...RESULT, success: false, partial_success: true, move_failures: 2, errors: ['x'] }))
    const cleanup = useExampleCleanup()
    await cleanup.run()
    stop()
    expect(cleanup.error.value).toBeNull()
    expect(cleanup.result.value?.move_failures).toBe(2)
  })

  it.each([
    ['path_not_configured', 'cleanup.err.path_not_configured'],
    ['path_not_found', 'cleanup.err.path_not_found'],
  ] as const)('maps the %s error code to its own text', async (code, key) => {
    const { stop } = autoConfirm(true)
    fetchMock.mockResolvedValueOnce(json({ success: false, error: 'english', error_code: code }, 400))
    const cleanup = useExampleCleanup()
    await cleanup.run()
    stop()
    expect(cleanup.error.value).toBe(t(key))
    expect(cleanup.result.value).toBeNull()
  })

  it('any other failure shows the backend message', async () => {
    const { stop } = autoConfirm(true)
    fetchMock.mockResolvedValueOnce(json({ success: false, error: 'boom', error_code: 'scanner_initialization_failed' }, 500))
    const cleanup = useExampleCleanup()
    await cleanup.run()
    stop()
    expect(cleanup.error.value).toBe(t('cleanup.err.generic', { error: 'boom' }))
  })
})

describe('example images panel', () => {
  async function mountPanel(savedPath: string) {
    fetchMock.mockImplementation(async (url: string) => (String(url).includes('example-images-status') ? json({ success: true, is_downloading: false }) : json(RESULT)))
    const wrapper = mount(ExampleImagesPanel, { props: { savedPath, optimize: true }, attachTo: document.body })
    mounted.push(wrapper as VueWrapper)
    await flushPromises()
    return wrapper
  }
  const button = (wrapper: VueWrapper) => wrapper.get('[data-testid="cleanup"] button')

  it('is disabled until an example images folder is saved', async () => {
    expect(button(await mountPanel('')).attributes('disabled')).toBeDefined()
  })

  it('confirms, posts and renders the result with the copyable moved-to folder', async () => {
    const { stop } = autoConfirm(true)
    const wrapper = await mountPanel('D:/examples')
    await button(wrapper).trigger('click')
    await flushPromises()
    stop()
    expect(posts()).toHaveLength(1)
    const result = wrapper.get('[data-testid="cleanup-result"]')
    expect(result.text()).toContain(t('cleanup.moved', { total: 3, empty: 2, orphaned: 1, checked: 12 }))
    expect(result.text()).toContain(t('cleanup.skipped', { count: 3 }))
    expect(result.get('code').text()).toBe('D:/examples/_deleted')
    expect(result.text()).toContain(t('cleanup.copyPath'))
  })
})
