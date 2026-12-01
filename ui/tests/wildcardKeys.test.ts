/**
 * Wildcards library, 7b: the key browser, the activation settings dialog, the conflicts notice and the helpers
 * behind them. Backend calls go to a mocked fetch.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import WildcardActivationDialog from '@/components/WildcardActivationDialog.vue'
import WildcardConflictsNotice from '@/components/WildcardConflictsNotice.vue'
import WildcardKeysPanel from '@/components/WildcardKeysPanel.vue'
import { effectiveWildcardKey, wildcardOwnerName } from '@/utils/wildcards'
import { t } from '@/i18n'

const PACK: ModelItem = {
  model_name: 'Colors',
  file_name: 'colors',
  file_path: 'D:/wc/colors.zip',
  folder: '',
  preview_url: '',
  base_model: '',
  sub_type: 'wildcard',
  active: false,
  tags: [],
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function installBackend(answers: Record<string, Response> = {}) {
  const calls: string[] = []
  setFetch(async (input) => {
    const url = String(input)
    calls.push(url)
    for (const [part, answer] of Object.entries(answers)) if (url.includes(part)) return answer.clone()
    return json({ success: true })
  })
  return { calls, answers }
}

afterEach(() => {
  setFetch(null)
  document.body.innerHTML = ''
})

describe('wildcard key helpers', () => {
  it('builds the runtime key like the backend and names the owners of a conflict', () => {
    expect(effectiveWildcardKey('Colors', '')).toBe('colors')
    expect(effectiveWildcardKey('colors', ' Style\\Sub/')).toBe('style/sub/colors')
    expect(effectiveWildcardKey('colors', 'style', ' Tones ')).toBe('style/tones')
    expect(wildcardOwnerName('manual')).toBe(t('wildcards.owner.manual'))
    expect(wildcardOwnerName('D:\\wc\\pack.zip')).toBe('pack.zip')
  })
})

describe('WildcardKeysPanel', () => {
  const entries = [
    { key: 'colors', effective_key: 'style/colors', values_count: 3 },
    { key: 'moods', effective_key: 'style/moods', values_count: 250, reference_problem: 'contains __' },
  ]
  const item = { ...PACK, entries }
  const page = (values: string[], offset: number) => json({ success: true, key: 'style/moods', source_key: 'moods', source_path: 'm.txt', values, total: 3, offset })

  it('stays closed until opened, then lists the keys as they run and filters them', async () => {
    const wrapper = mount(WildcardKeysPanel, { props: { item } })
    expect(wrapper.find('[data-testid="keys-list"]').exists()).toBe(false)
    await wrapper.get('[data-testid="keys-toggle"]').trigger('click')
    expect(wrapper.findAll('[data-testid="keys-item"]').map((row) => row.text())).toEqual(['style/colors3', 'style/moods250'])
    await wrapper.get('[data-testid="keys-filter"]').setValue('MOO')
    expect(wrapper.findAll('[data-testid="keys-item"]')).toHaveLength(1)
    await wrapper.get('[data-testid="keys-filter"]').setValue('zzz')
    expect(wrapper.text()).toContain(t('wildcards.keys.none'))
  })

  it('starts expanded for the deep link', () => {
    expect(mount(WildcardKeysPanel, { props: { item, open: true } }).find('[data-testid="keys-list"]').exists()).toBe(true)
  })

  it('loads the values of a key by its source key and pages them with Load more', async () => {
    const backend = installBackend({ 'wildcards/entries': page(['a', 'b'], 0) })
    const wrapper = mount(WildcardKeysPanel, { props: { item, open: true } })
    await wrapper.findAll('[data-testid="keys-item"]')[1].trigger('click')
    await flushPromises()
    const first = new URL(backend.calls[0], 'http://host')
    expect(first.searchParams.get('key')).toBe('moods')
    expect(first.searchParams.get('file_path')).toBe(PACK.file_path)
    expect(first.searchParams.get('offset')).toBe('0')
    expect(wrapper.get('[data-testid="keys-value-list"]').text()).toBe('ab')
    expect(wrapper.get('[data-testid="keys-more"]').text()).toBe(t('wildcards.keys.loadMore', { shown: 2, total: 3 }))
    backend.answers['wildcards/entries'] = page(['c'], 2)
    await wrapper.get('[data-testid="keys-more"]').trigger('click')
    await flushPromises()
    expect(new URL(backend.calls[1], 'http://host').searchParams.get('offset')).toBe('2')
    expect(wrapper.get('[data-testid="keys-value-list"]').text()).toBe('abc')
    expect(wrapper.find('[data-testid="keys-more"]').exists()).toBe(false)
  })

  it('copies the reference of the chosen key and shows a failed load', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    installBackend({ 'wildcards/entries': json({ success: false, error: 'gone' }, 404) })
    const wrapper = mount(WildcardKeysPanel, { props: { item, open: true } })
    await wrapper.findAll('[data-testid="keys-item"]')[0].trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toBe(t('wildcards.keys.failed', { message: 'gone' }))
    await wrapper.get('[data-testid="keys-copy"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('__style/colors__')
  })

  it('goes back to the keys on a narrow screen', async () => {
    installBackend({ 'wildcards/entries': json({ success: true, key: 'a', source_key: 'colors', source_path: '', values: [], total: 0, offset: 0 }) })
    const wrapper = mount(WildcardKeysPanel, { props: { item, open: true } })
    await wrapper.findAll('[data-testid="keys-item"]')[0].trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="keys-list"]').classes()).toContain('max-sm:hidden')
    await wrapper.get('[data-testid="keys-back"]').trigger('click')
    expect(wrapper.get('[data-testid="keys-list"]').classes()).not.toContain('max-sm:hidden')
  })
})

describe('WildcardActivationDialog', () => {
  const view = async (props: Record<string, unknown>) => {
    const wrapper = mount(WildcardActivationDialog, { props: props as never, attachTo: document.body })
    await flushPromises()
    return wrapper
  }
  const body = () => new DOMWrapper(document.body)

  it('shows the alias field only for a single-key pack and previews the references live', async () => {
    const wrapper = await view({ item: { ...PACK, entries: [{ key: 'colors' }] }, save: vi.fn() })
    expect(body().find('[data-testid="activation-alias"]').exists()).toBe(true)
    await body().get('[data-testid="activation-namespace"]').setValue('Style')
    await body().get('[data-testid="activation-alias"]').setValue('tones')
    expect(body().get('[data-testid="activation-preview"]').text()).toBe('__style/tones__')
    wrapper.unmount()
    const many = await view({ item: { ...PACK, entries: [{ key: 'a' }, { key: 'b' }] }, save: vi.fn() })
    expect(body().find('[data-testid="activation-alias"]').exists()).toBe(false)
    many.unmount()
  })

  it('saves the prefix and alias and closes on success', async () => {
    const save = vi.fn().mockResolvedValue(null)
    const wrapper = await view({ item: { ...PACK, entries: [{ key: 'colors' }] }, save })
    await body().get('[data-testid="activation-namespace"]').setValue(' style ')
    await body().get('[data-testid="activation-alias"]').setValue('tones')
    await body().get('form').trigger('submit')
    await flushPromises()
    expect(save).toHaveBeenCalledWith({ namespace: 'style', aliases: { colors: 'tones' } })
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('lists the initial conflicts and keeps the dialog open on a new clash or an error', async () => {
    const conflicts = [{ key: 'colors', owners: [{ resource_id: 'manual', source: 'colors' }, { resource_id: 'D:/wc/a.zip', source: 'colors' }] }]
    const save = vi.fn().mockResolvedValueOnce({ conflicts: [] }).mockResolvedValueOnce({ error: 'boom' })
    const wrapper = await view({ item: { ...PACK, entries: [{ key: 'colors' }] }, conflicts, save })
    expect(body().get('[data-testid="activation-conflicts"]').text()).toContain(`__colors__ · ${t('wildcards.owner.manual')}, a.zip`)
    await body().get('form').trigger('submit')
    await flushPromises()
    expect(body().find('[data-testid="activation-conflicts"]').exists()).toBe(false)
    await body().get('form').trigger('submit')
    await flushPromises()
    expect(body().get('[data-testid="activation-error"]').text()).toBe('boom')
    expect(wrapper.emitted('close')).toBeUndefined()
    wrapper.unmount()
  })

  it('starts from the stored prefix and alias of the pack', async () => {
    const wrapper = await view({ item: { ...PACK, activation_namespace: 'style', activation_aliases: { colors: 'tones' }, entries: [{ key: 'colors' }] }, save: vi.fn() })
    expect((body().get('[data-testid="activation-namespace"]').element as HTMLInputElement).value).toBe('style')
    expect((body().get('[data-testid="activation-alias"]').element as HTMLInputElement).value).toBe('tones')
    wrapper.unmount()
  })
})

describe('WildcardConflictsNotice', () => {
  const conflicts = [{ key: 'a', owners: ['D:/wc/x.zip', 'manual'], kept: 'manual' }]

  it('renders nothing without conflicts, and lists the keys with the kept owner on demand', async () => {
    expect(mount(WildcardConflictsNotice, { props: { conflicts: [] } }).find('[data-testid="wildcard-conflicts"]').exists()).toBe(false)
    const wrapper = mount(WildcardConflictsNotice, { props: { conflicts } })
    expect(wrapper.find('[data-testid="wildcard-conflicts-list"]').exists()).toBe(false)
    await wrapper.get('[data-testid="wildcard-conflicts-toggle"]').trigger('click')
    const text = wrapper.get('[data-testid="wildcard-conflicts-list"]').text()
    expect(text).toContain('__a__')
    expect(text).toContain(t('wildcards.runtime.kept', { owner: t('wildcards.owner.manual') }))
    expect(text).toContain('x.zip')
  })
})
