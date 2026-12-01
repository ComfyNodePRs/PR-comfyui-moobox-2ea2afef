/**
 * Download information in the status bar (from the shared download-queue
 * store): active count with overall progress and speed, queued / paused /
 * failed / rate limited only when they apply, a quiet idle text otherwise, a
 * link to the Downloads page. The rail's Downloads entry keeps a short name.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import AppRail from '@/components/AppRail.vue'
import StatusBar from '@/components/StatusBar.vue'
import type { QueueResponse } from '@/api/types'
import { setFetch } from '@/api/http'
import { useDownloadQueue } from '@/composables/useDownloadQueue'
import { routes } from '@/router'

const json = (value: unknown) => new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } })

let wrapper: VueWrapper | null = null

afterEach(async () => {
  wrapper?.unmount()
  wrapper = null
  setFetch(async () => json({ success: true, queue: [], stats: {} }))
  await useDownloadQueue().refresh()
  setFetch(null)
  document.body.innerHTML = ''
})

/** Mounts the component with the given queue answer already in the shared store. */
async function mountWith(component: typeof StatusBar | typeof AppRail, answer: Partial<QueueResponse>) {
  setFetch(async () => json({ success: true, queue: [], stats: {}, groups: [], totals: {}, ...answer }))
  await useDownloadQueue().refresh()
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push('/loras')
  wrapper = mount(component, { global: { plugins: [router] }, attachTo: document.body })
  await flushPromises()
  return router
}

const MB = 1024 * 1024

describe('status bar downloads', () => {
  it('shows the idle text and the Downloads link while the queue is idle', async () => {
    await mountWith(StatusBar, { stats: { completed: 15 } })
    const item = wrapper!.get('[data-testid="status-downloads"]')
    expect(item.text()).toBe('No downloads running')
    expect(item.attributes('href')).toBe('/downloads')
    expect(item.attributes('title')).toBe('No downloads running')
  })

  it('shows the active count with overall progress and speed, then the non-zero counts', async () => {
    await mountWith(StatusBar, {
      queue: [
        { download_id: 'a', status: 'downloading', bytes_downloaded: 30 * MB, total_bytes: 100 * MB, bytes_per_second: 2 * MB },
        { download_id: 'b', status: 'downloading', progress: 60, bytes_per_second: 1 * MB },
        { download_id: 'c', status: 'queued' },
        { download_id: 'd', status: 'queued' },
      ],
      stats: { failed: 1 },
    })
    const item = wrapper!.get('[data-testid="status-downloads"]')
    expect(item.text()).toBe('2 downloading (45%) · 3.0 MB/s · 2 queued · 1 failed')
    expect(item.attributes('href')).toBe('/downloads')
    expect(item.attributes('title')).toBe(item.text())
  })

  it('says when the queue is paused and counts paused items', async () => {
    await mountWith(StatusBar, { queue: [{ download_id: 'a', status: 'paused' }], worker: { paused: true, rate_limited: true } })
    expect(wrapper!.get('[data-testid="status-downloads"]').text()).toBe('Downloads paused · 1 paused · Rate limited by Civitai')
  })

  it('opens the Downloads page on click', async () => {
    const router = await mountWith(StatusBar, { queue: [{ download_id: 'a', status: 'queued' }] })
    await wrapper!.get('[data-testid="status-downloads"]').trigger('click')
    // The Downloads page loads lazily before the navigation completes.
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/downloads'))
  })

  it('follows the shared queue store live', async () => {
    await mountWith(StatusBar, {})
    setFetch(async () => json({ success: true, queue: [{ download_id: 'a', status: 'downloading', progress: 10 }], stats: {} }))
    await useDownloadQueue().refresh()
    await flushPromises()
    expect(wrapper!.get('[data-testid="status-downloads"]').text()).toBe('1 downloading (10%)')
  })
})

describe('rail Downloads entry', () => {
  const downloadsLink = () => wrapper!.get('nav a[href="/downloads"]')

  it('keeps the short name while downloads run; the badge still counts', async () => {
    await mountWith(AppRail, { queue: [{ download_id: 'a', status: 'downloading' }, { download_id: 'b', status: 'queued' }] })
    expect(downloadsLink().attributes('aria-label')).toBe('Downloads')
    expect(downloadsLink().text()).toBe('1/2')
  })

  it('only adds that the queue is paused', async () => {
    await mountWith(AppRail, { queue: [{ download_id: 'a', status: 'queued' }], worker: { paused: true } })
    expect(downloadsLink().attributes('aria-label')).toBe('Downloads (paused)')
  })
})
