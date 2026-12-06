/**
 * The Settings page itself, mounted with a memory router and a fake manager:
 * Enter in a field never saves, Ctrl+S saves, Discard offers Undo, a saved
 * restart setting keeps a notice until the server reports a new start.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { watch } from 'vue'
import SettingsPage from '@/pages/SettingsPage.vue'
import SettingsField from '@/components/settings/SettingsField.vue'
import { ALL_FIELDS } from '@/config/settingsSchema'
import { setFetch } from '@/api/http'
import { routes } from '@/router'
import { useConfirm, useToasts } from '@/composables/useFeedback'
import { t } from '@/i18n'

let wrapper: VueWrapper | null = null
let stored: Record<string, unknown>
let started: number
let posts: Record<string, unknown>[]

function answer(url: string, init?: RequestInit): unknown {
  if (url.includes('/api/lm/settings') && !url.includes('open-location')) {
    if (init?.method === 'POST') {
      const patch = JSON.parse(String(init.body)) as Record<string, unknown>
      posts.push(patch)
      stored = { ...stored, ...patch }
      return { success: true }
    }
    return { settings: { ...stored, server_started: started, settings_file: 'C:/data/settings.json' } }
  }
  if (url.includes('/roots')) return { roots: ['D:/models/loras'] }
  if (url.includes('/base-models')) return { base_models: [] }
  if (url.includes('/top-tags') || url.includes('/search-tags')) return { tags: [] }
  return { success: true }
}

beforeEach(() => {
  stored = { backup_retention_count: 5, backup_auto_enabled: true, extra_folder_paths: {}, download_queue_max_concurrent: 2 }
  started = 1000
  posts = []
  localStorage.clear()
  setFetch(vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => new Response(JSON.stringify(answer(String(input), init)), { status: 200 })))
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  setFetch(null)
  document.body.innerHTML = ''
  useToasts().toasts.value = []
})

async function mountPage(path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  wrapper = mount(SettingsPage, { global: { plugins: [router] }, attachTo: document.body })
  await flushPromises()
  return router
}

const input = (key: string) => wrapper!.get<HTMLInputElement>(`#field-${key.replace(/[^\w-]/g, '_')}`)

describe('settings page: saving', () => {
  it('Enter in the only text field of a tab does not save', async () => {
    await mountPage('/settings/maintenance')
    await input('backup_retention_count').setValue('6')
    await input('backup_retention_count').trigger('keydown', { key: 'Enter' })
    expect(wrapper!.find('form').exists()).toBe(false)
    await flushPromises()
    expect(posts).toEqual([])
    expect(document.body.textContent).toContain(t('set.unsavedOne'))
  })

  it('Ctrl+S saves the changes; without changes it does nothing', async () => {
    await mountPage('/settings/maintenance')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 's', ctrlKey: true }))
    await flushPromises()
    expect(posts).toEqual([])
    await input('backup_retention_count').setValue('7')
    const event = new KeyboardEvent('keydown', { key: 's', ctrlKey: true, cancelable: true })
    window.dispatchEvent(event)
    await flushPromises()
    expect(event.defaultPrevented).toBe(true)
    expect(posts).toEqual([{ backup_retention_count: 7 }])
  })

  it('offers "Reset tab to defaults" only when something differs from its default', async () => {
    await mountPage('/settings/maintenance')
    const resetButton = () => wrapper!.findAll('button').find((b) => b.text() === t('set.resetTab'))
    expect(resetButton()).toBeUndefined()
    expect(wrapper!.text()).toContain(t('set.resetTabNone'))
    await input('backup_retention_count').setValue('8')
    expect(resetButton()).toBeDefined()
  })

  it('Discard offers Undo, which puts the edits back', async () => {
    await mountPage('/settings/maintenance')
    await input('backup_retention_count').setValue('9')
    const discard = wrapper!.findAll('button').find((b) => b.text() === t('settings.reset'))!
    await discard.trigger('click')
    expect(input('backup_retention_count').element.value).toBe('5')
    const toast = useToasts().toasts.value.at(-1)!
    expect(toast.message).toBe(t('set.discarded', { count: 1 }))
    toast.action!.run()
    await flushPromises()
    expect(input('backup_retention_count').element.value).toBe('9')
  })

  it('a saved restart setting shows a notice until the server started again', async () => {
    const stop = watch(useConfirm().confirmState, (state) => state?.resolve(true))
    await mountPage('/settings/library')
    const field = wrapper!.get<HTMLTextAreaElement>('#field-extra_folder_paths_loras')
    await field.setValue('D:/more-loras')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 's', ctrlKey: true }))
    await flushPromises()
    expect(posts.at(-1)).toMatchObject({ extra_folder_paths: { loras: ['D:/more-loras'] } })
    expect(wrapper!.get('[data-testid="restart-notice"]').text()).toContain(t('set.extra_folder_paths.loras'))
    // Another page load against a restarted server: the notice is gone.
    wrapper!.unmount()
    started = 2000
    await mountPage('/settings/library')
    expect(wrapper!.find('[data-testid="restart-notice"]').exists()).toBe(false)
    stop()
  })
})

describe('settings row layout', () => {
  const field = (key: string) => ALL_FIELDS.find((f) => f.key === key)!
  const row = (key: string, value: unknown) => mount(SettingsField, { props: { field: field(key), value: value as string } }).get(`[data-key="${key}"]`)

  it('long values take the full row, short controls stay on the right, a switch stays on its line', () => {
    for (const key of ['recipes_path', 'download_path_templates.lora', 'download_filename_templates.lora', 'extra_folder_paths.loras', 'base_model_path_mappings', 'priority_tags.lora', 'llm_api_base']) {
      expect(row(key, '').classes(), key).toContain('grid-cols-1')
    }
    expect(row('backup_retention_count', '5').classes()).toContain('grid-cols-[minmax(0,1fr)_minmax(0,22rem)]')
    expect(row('backup_auto_enabled', true as never).classes()).toContain('grid-cols-[minmax(0,1fr)_auto]')
  })

  it('Reset is a labelled icon button in the label line, shown only for a changed default', async () => {
    const wrapper = mount(SettingsField, { props: { field: field('backup_retention_count'), value: '5' } })
    expect(wrapper.find('[data-testid="field-reset"]').exists()).toBe(false)
    await wrapper.setProps({ value: '9' })
    const reset = wrapper.get('[data-testid="field-reset"]')
    expect(reset.attributes('aria-label')).toBe(t('set.resetDefaultOf', { label: t('set.backup_retention_count') }))
    await reset.trigger('click')
    expect(wrapper.emitted('reset')).toHaveLength(1)
  })
})
