/**
 * First-run welcome (Phase 10 item 8): shown only while the backend awaits the first scan and only in place of the
 * library pages, the library table and estimate, the no-folders notice, the storage choice and its path rule, Start
 * and Not now payloads, the running scan (also when another client started it), and the follow-ups after the scan
 * (one metadata fetch prompt through the backend flag, one tour toast). Mocked fetch and timers only.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, watch } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { setFetch } from '@/api/http'
import App from '@/App.vue'
import WelcomePanel from '@/components/WelcomePanel.vue'
import { useActivity } from '@/composables/useActivity'
import { useConfirm, useToasts } from '@/composables/useFeedback'
import { resetFirstRunForTesting, TOUR_OFFERED_KEY, useFirstRun } from '@/composables/useFirstRun'
import { useHelpDialog } from '@/composables/useHelpDialog'
import { setBasePathsForTesting } from '@/utils/basePath'
import { FIRST_SCAN_POLL_MS } from '@/utils/libraryScan'
import { t } from '@/i18n'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const INFO = {
  status: 'awaiting_first_scan',
  loras: { roots: [{ path: 'D:/models/loras', exists: true }, { path: 'D:/gone', exists: false }], file_count: 12, total_bytes: 3 * 1024 ** 3 },
  checkpoints: { roots: [{ path: 'D:/models/ckpt', exists: true }], file_count: 2, total_bytes: 8 * 1024 ** 3 },
  embeddings: { roots: [{ path: 'D:/models/emb', exists: true }], file_count: 0, total_bytes: 0 },
  file_count: 14,
  total_bytes: 11 * 1024 ** 3,
  estimated_seconds: 130,
  sidecar_storage_mode: 'alongside',
  sidecar_storage_path: '',
  standalone: false,
}

interface Backend {
  info: Record<string, unknown>
  init: { status: string; details?: string }
  start: { status: string } | Response
  settings: Record<string, unknown>
  counts: Record<string, number>
}
let backend: Backend
const fetchMock = vi.fn()
const mounted: VueWrapper[] = []

function call(url: string, init?: RequestInit) {
  return { path: new URL(String(url), 'http://x').pathname.replace('/api/lm/', ''), method: init?.method ?? 'GET', body: init?.body ? JSON.parse(String(init.body)) : undefined }
}
const calls = () => fetchMock.mock.calls.map(([url, init]) => call(url, init as RequestInit))

beforeEach(() => {
  setBasePathsForTesting({ appBase: 'http://host/lm-ui/', appPath: '/lm-ui/', mountPrefix: '' })
  window.localStorage.removeItem(TOUR_OFFERED_KEY)
  resetFirstRunForTesting()
  backend = { info: INFO, init: { status: 'awaiting_first_scan' }, start: { status: 'scanning' }, settings: { bulk_fetch_prompt_pending: true }, counts: { loras: 12, checkpoints: 2, embeddings: 0, other: 5 } }
  fetchMock.mockReset()
  fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
    const c = call(url, init)
    if (c.path === 'first-run-info') return json(backend.info)
    if (c.path === 'init-status') return json(backend.init)
    if (c.path === 'first-scan/start') return backend.start instanceof Response ? backend.start : json({ success: true, ...backend.start })
    if (c.path === 'settings' && c.method === 'POST') {
      backend.settings = { ...backend.settings, ...c.body }
      return json({ success: true })
    }
    if (c.path === 'settings') return json({ success: true, settings: backend.settings })
    if (c.path === 'metadata-fetch-candidates') return json({ success: true, counts: backend.counts })
    if (c.path.endsWith('/fetch-all-civitai')) return json({ success: true, processed: 6, updated: 5, failure_count: 0 })
    return json({ success: true })
  })
  setFetch(fetchMock)
})
afterEach(() => {
  while (mounted.length) mounted.pop()!.unmount()
  resetFirstRunForTesting()
  vi.useRealTimers()
  setFetch(null)
  setBasePathsForTesting(null)
})

const stubs = { RouterLink: defineComponent({ props: { to: String }, setup: (props, { slots }) => () => h('a', { href: props.to }, slots.default?.()) }) }

async function mountWelcome() {
  await useFirstRun().check()
  const wrapper = mount(WelcomePanel, { attachTo: document.body, global: { stubs } })
  mounted.push(wrapper as VueWrapper)
  await flushPromises()
  return wrapper
}

function autoConfirm(answer: boolean) {
  const { confirmState } = useConfirm()
  const seen: { title: string; message: string; confirmLabel: string; cancelLabel?: string }[] = []
  const stop = watch(confirmState, (state) => {
    if (!state) return
    seen.push({ title: state.title, message: state.message, confirmLabel: state.confirmLabel, cancelLabel: state.cancelLabel })
    state.resolve(answer)
  })
  return { seen, stop }
}

async function tick(ms = FIRST_SCAN_POLL_MS + 100) {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

describe('check', () => {
  it('a finished first scan means no welcome', async () => {
    backend.info = { status: 'completed' }
    const firstRun = useFirstRun()
    await firstRun.check()
    expect(firstRun.phase.value).toBe('done')
    expect(firstRun.gated.value).toBe(false)
  })

  it('awaiting_first_scan gates the library pages', async () => {
    const firstRun = useFirstRun()
    await firstRun.check()
    expect(firstRun.phase.value).toBe('welcome')
    expect(firstRun.gated.value).toBe(true)
  })

  it('a backend that does not answer leaves the app usable', async () => {
    fetchMock.mockImplementation(async () => json({ error: 'down' }, 500))
    const firstRun = useFirstRun()
    await firstRun.check()
    expect(firstRun.gated.value).toBe(false)
  })
})

describe('the app shell', () => {
  async function mountApp(path: string) {
    const page = (name: string) => defineComponent({ setup: () => () => h('div', { 'data-testid': `page-${name}` }) })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/loras', name: 'loras', component: page('loras'), meta: { layout: 'grid' } },
        { path: '/settings', name: 'settings', component: page('settings'), meta: { layout: 'content' } },
      ],
    })
    await router.push(path)
    const wrapper = mount(App, {
      attachTo: document.body,
      global: { plugins: [router], stubs: { AppRail: true, StatusBar: true, ConnectionBanner: true, ToastHost: true, ConfirmDialog: true, ...stubs } },
    })
    mounted.push(wrapper as VueWrapper)
    await flushPromises()
    await flushPromises()
    return { wrapper, router }
  }

  it('replaces a library page by the welcome panel but keeps Settings reachable', async () => {
    const { wrapper, router } = await mountApp('/loras')
    expect(wrapper.find('[data-testid="welcome"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="page-loras"]').exists()).toBe(false)
    await router.push('/settings')
    await flushPromises()
    expect(wrapper.find('[data-testid="page-settings"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="welcome"]').exists()).toBe(false)
  })

  it('shows the library when the first scan is done', async () => {
    backend.info = { status: 'completed' }
    const { wrapper } = await mountApp('/loras')
    expect(wrapper.find('[data-testid="page-loras"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="welcome"]').exists()).toBe(false)
  })
})

describe('welcome panel', () => {
  it('lists the libraries with counts and sizes, flags a missing folder, shows the estimate and the off libraries', async () => {
    const wrapper = await mountWelcome()
    const loras = wrapper.get('[data-library="loras"]')
    expect(loras.text()).toContain('D:/models/loras')
    expect(loras.text()).toContain(t('welcome.stats', { count: '12', size: '3.0 GB' }))
    expect(loras.get('[data-missing]').text()).toContain('D:/gone')
    expect(wrapper.find('[data-library="embeddings"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="welcome-estimate"]').text()).toContain(t('welcome.estimate', { count: '14', size: '11.0 GB', minutes: 3 }))
    expect(wrapper.findAll('[data-off]').map((el) => el.attributes('data-off'))).toEqual(['other', 'workflows', 'wildcards'])
    expect(wrapper.get('[data-off="other"] a').attributes('href')).toBe('/settings/library')
    expect(wrapper.find('[data-testid="welcome-no-roots"]').exists()).toBe(false)
  })

  it('without any existing folder: the notice (plugin and standalone wording) and Start is disabled', async () => {
    backend.info = { ...INFO, loras: { roots: [{ path: 'D:/gone', exists: false }], file_count: 0, total_bytes: 0 }, checkpoints: undefined, embeddings: undefined }
    const wrapper = await mountWelcome()
    expect(wrapper.get('[data-testid="welcome-no-roots"]').text()).toContain(t('welcome.noRoots.plugin'))
    expect(wrapper.get('[data-testid="welcome-start"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-testid="welcome-later"]').attributes('disabled')).toBeUndefined()
  })

  it('standalone mode has its own wording', async () => {
    backend.info = { ...INFO, loras: { roots: [], file_count: 0, total_bytes: 0 }, checkpoints: undefined, embeddings: undefined, standalone: true }
    const wrapper = await mountWelcome()
    expect(wrapper.get('[data-testid="welcome-no-roots"]').text()).toContain(t('welcome.noRoots.standalone'))
  })

  it('centralized storage without a folder blocks Start with the field error and sends nothing', async () => {
    const wrapper = await mountWelcome()
    await wrapper.findAll('input[type="radio"]')[1].setValue(true)
    await wrapper.get('[data-testid="welcome-start"]').trigger('click')
    await flushPromises()
    expect(calls().some((c) => c.path === 'first-scan/start')).toBe(false)
    expect(wrapper.text()).toContain(t('sidecar.pathRequired'))
  })

  it('Start posts the mode, the folder and defer false, then shows the running scan', async () => {
    vi.useFakeTimers()
    const wrapper = await mountWelcome()
    await wrapper.findAll('input[type="radio"]')[1].setValue(true)
    await wrapper.get('input[id*="sidecar_storage_path"]').setValue(' D:/central ')
    await wrapper.get('[data-testid="welcome-start"]').trigger('click')
    await flushPromises()
    expect(calls().find((c) => c.path === 'first-scan/start')!.body).toEqual({ sidecar_storage_mode: 'centralized', sidecar_storage_path: 'D:/central', defer: false })
    expect(useFirstRun().phase.value).toBe('scanning')
    expect(wrapper.find('[data-testid="welcome-scanning"]').exists()).toBe(true)
    expect(useActivity().entries.value.find((e) => e.label === t('welcome.job'))?.status).toBe('running')
    resetFirstRunForTesting()
  })

  it('alongside storage sends an empty folder', async () => {
    vi.useFakeTimers()
    const wrapper = await mountWelcome()
    await wrapper.get('[data-testid="welcome-start"]').trigger('click')
    await flushPromises()
    expect(calls().find((c) => c.path === 'first-scan/start')!.body).toEqual({ sidecar_storage_mode: 'alongside', sidecar_storage_path: '', defer: false })
  })

  it('Not now posts defer and leaves the welcome without a scan', async () => {
    backend.start = { status: 'deferred' }
    const wrapper = await mountWelcome()
    await wrapper.get('[data-testid="welcome-later"]').trigger('click')
    await flushPromises()
    expect(calls().find((c) => c.path === 'first-scan/start')!.body).toMatchObject({ defer: true })
    expect(useFirstRun().phase.value).toBe('done')
  })

  it('a rejected start (HTTP 400) stays on the form with the reason', async () => {
    backend.start = json({ success: false, error: 'sidecar_storage_path is required' }, 400)
    const wrapper = await mountWelcome()
    await wrapper.get('[data-testid="welcome-start"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="welcome-error"]').text()).toContain('sidecar_storage_path is required')
    expect(useFirstRun().phase.value).toBe('welcome')
  })

  it('already_running goes straight to the progress state', async () => {
    vi.useFakeTimers()
    backend.start = { status: 'already_running' }
    const wrapper = await mountWelcome()
    await wrapper.get('[data-testid="welcome-start"]').trigger('click')
    await flushPromises()
    expect(useFirstRun().phase.value).toBe('scanning')
  })
})

describe('the running scan', () => {
  it('a scan started by another browser switches the panel to progress, with the backend status', async () => {
    vi.useFakeTimers()
    await useFirstRun().check()
    backend.init = { status: 'initializing', details: 'Initializing: lora' }
    await tick()
    const firstRun = useFirstRun()
    expect(firstRun.phase.value).toBe('scanning')
    expect(firstRun.details.value).toBe('Initializing: lora')
  })

  it('completion ends the gate; the job is finished', async () => {
    vi.useFakeTimers()
    backend.settings = {}
    await useFirstRun().check()
    backend.init = { status: 'initializing' }
    await tick()
    backend.init = { status: 'complete' }
    await tick()
    expect(useFirstRun().phase.value).toBe('done')
    expect(useActivity().entries.value.find((e) => e.label === t('welcome.job'))?.status).toBe('done')
  })

  it('a failed scan shows its details with Retry', async () => {
    vi.useFakeTimers()
    await useFirstRun().check()
    backend.init = { status: 'initializing' }
    await tick()
    backend.init = { status: 'error', details: 'Initialization failed: lora: disk' }
    await tick()
    const firstRun = useFirstRun()
    expect(firstRun.phase.value).toBe('failed')
    expect(firstRun.gated.value).toBe(true)
    const wrapper = mount(WelcomePanel, { attachTo: document.body, global: { stubs } })
    mounted.push(wrapper as VueWrapper)
    expect(wrapper.get('[data-testid="welcome-failed"]').text()).toContain('lora: disk')
  })
})

describe('after the scan', () => {
  async function finishScan() {
    await useFirstRun().check()
    backend.init = { status: 'initializing' }
    await tick()
    backend.init = { status: 'complete' }
    await tick()
    await flushPromises()
  }

  it('asks once to fetch metadata (count of the three main types), clears the flag, fetches the types that have models', async () => {
    vi.useFakeTimers()
    const { seen, stop } = autoConfirm(true)
    await finishScan()
    stop()
    expect(seen).toHaveLength(1)
    expect(seen[0].message).toContain('14 models')
    expect(seen[0].cancelLabel).toBe(t('welcome.fetch.later'))
    expect(backend.settings.bulk_fetch_prompt_pending).toBe(false)
    const fetches = calls().filter((c) => c.path.endsWith('/fetch-all-civitai')).map((c) => c.path)
    expect(fetches).toEqual(['loras/fetch-all-civitai', 'checkpoints/fetch-all-civitai'])
  })

  it('"Maybe later" fetches nothing', async () => {
    vi.useFakeTimers()
    const { stop } = autoConfirm(false)
    await finishScan()
    stop()
    expect(calls().some((c) => c.path.endsWith('/fetch-all-civitai'))).toBe(false)
    expect(backend.settings.bulk_fetch_prompt_pending).toBe(false)
  })

  it('no prompt when no model is eligible or the backend flag is not set', async () => {
    vi.useFakeTimers()
    backend.counts = { loras: 0, checkpoints: 0, embeddings: 0, other: 3 }
    const first = autoConfirm(true)
    await finishScan()
    first.stop()
    expect(first.seen).toEqual([])
    expect(backend.settings.bulk_fetch_prompt_pending).toBe(true)

    resetFirstRunForTesting()
    backend.counts = { loras: 4 }
    backend.settings = { bulk_fetch_prompt_pending: false }
    const second = autoConfirm(true)
    await finishScan()
    second.stop()
    expect(second.seen).toEqual([])
  })

  it('offers the tour in one toast, once per browser, and the action opens the Help tour', async () => {
    vi.useFakeTimers()
    backend.settings = {}
    await finishScan()
    const toast = useToasts().toasts.value.find((entry) => entry.message === t('welcome.tour.toast'))
    expect(toast?.action?.label).toBe(t('welcome.tour.action'))
    toast!.action!.run()
    expect(useHelpDialog().requested.value).toBe('tour')
    expect(window.localStorage.getItem(TOUR_OFFERED_KEY)).toBe('1')

    useToasts().toasts.value = []
    useHelpDialog().close()
    resetFirstRunForTesting()
    await finishScan()
    expect(useToasts().toasts.value.some((entry) => entry.message === t('welcome.tour.toast'))).toBe(false)
  })

  it('a second browser that only watched does not get the follow-ups', async () => {
    vi.useFakeTimers()
    backend.settings = {}
    await useFirstRun().check()
    backend.init = { status: 'complete' }
    await tick()
    expect(useFirstRun().phase.value).toBe('done')
    expect(window.localStorage.getItem(TOUR_OFFERED_KEY)).toBeNull()
  })
})
