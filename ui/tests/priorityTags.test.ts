/**
 * Priority tags (Phase 10 item 3): the syntax validator wired into the
 * Settings field, the format help, and the suggestion chips of the tag
 * editors (one request per session, refreshed after a settings save, the
 * present tags left out). Mocked fetch only.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { setFetch } from '@/api/http'
import InputDialog from '@/components/InputDialog.vue'
import PriorityTagChips from '@/components/PriorityTagChips.vue'
import PriorityTagsHelp from '@/components/settings/PriorityTagsHelp.vue'
import { invalidatePriorityTags } from '@/composables/usePriorityTags'
import { ALL_FIELDS } from '@/config/settingsSchema'
import { setBasePathsForTesting } from '@/utils/basePath'
import { draftFromSettings, sanitizeSettings, validateDraft } from '@/utils/settingsModel'
import { priorityTagType, validatePriorityTags } from '@/utils/tags'
import { t } from '@/i18n'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const fetchMock = vi.fn()
const mounted: VueWrapper[] = []
const track = <T extends VueWrapper>(wrapper: T): T => {
  mounted.push(wrapper as VueWrapper)
  return wrapper
}
const tagRequests = () => fetchMock.mock.calls.filter(([url]) => String(url).includes('priority-tags')).length

beforeEach(() => {
  setBasePathsForTesting({ appBase: 'http://host/lm-ui/', appPath: '/lm-ui/', mountPrefix: '' })
  fetchMock.mockReset()
  fetchMock.mockImplementation(async () => json({ success: true, tags: { lora: ['character', 'Style', 'concept'], checkpoint: ['realistic'], embedding: [] } }))
  setFetch(fetchMock)
  invalidatePriorityTags()
})
afterEach(() => {
  while (mounted.length) mounted.pop()!.unmount()
  setFetch(null)
  setBasePathsForTesting(null)
})

describe('validatePriorityTags', () => {
  it.each([
    ['', null],
    ['  \n , ', null],
    ['character, style', null],
    ['character,\nstyle(art style|painting)\nconcept', null],
    ['tag(a||b)', null],
    ['tag()', null],
  ])('accepts %j', (text, expected) => {
    expect(validatePriorityTags(text)).toBe(expected)
  })

  it.each([
    ['character(alias', { key: 'set.err.parens', params: { index: 1 } }],
    ['ok, tag(a|b', { key: 'set.err.parens', params: { index: 2 } }],
    ['tag)', { key: 'set.err.parens', params: { index: 1 } }],
    ['a(b)c', { key: 'set.err.parens', params: { index: 1 } }],
    ['a(b)(c)', { key: 'set.err.parens', params: { index: 1 } }],
    ['x, (alias)', { key: 'ptags.err.empty', params: { index: 2 } }],
    ['Style, other, style(art)', { key: 'ptags.err.duplicate', params: { tag: 'style' } }],
  ])('rejects %j', (text, expected) => {
    expect(validatePriorityTags(text)).toEqual(expected)
  })

  it('reports the entry number in a readable message', () => {
    const error = validatePriorityTags('a, b(c')!
    expect(t(error.key, error.params)).toBe('Entry 2 has unbalanced parentheses.')
  })

  it('is the validator of the three priority fields and blocks a bad draft', () => {
    const fields = ALL_FIELDS.filter((f) => f.key.startsWith('priority_tags.'))
    expect(fields.map((f) => f.key)).toEqual(['priority_tags.lora', 'priority_tags.checkpoint', 'priority_tags.embedding'])
    const draft = draftFromSettings(sanitizeSettings({ priority_tags: { lora: 'a, a', checkpoint: 'ok', embedding: 'x(' } }), ALL_FIELDS)
    const errors = validateDraft(ALL_FIELDS, draft)
    expect(errors['priority_tags.lora']?.key).toBe('ptags.err.duplicate')
    expect(errors['priority_tags.checkpoint']).toBeUndefined()
    expect(errors['priority_tags.embedding']?.key).toBe('set.err.parens')
  })
})

describe('format help', () => {
  it('explains the syntax, shows an example and what the tags drive, without a wiki link', () => {
    const wrapper = track(mount(PriorityTagsHelp))
    const text = wrapper.text()
    expect(wrapper.find('summary').text()).toBe(t('ptags.help.toggle'))
    expect(text).toContain('alias1|alias2')
    expect(text).toContain('{first_tag}')
    expect(wrapper.get('code').text()).toBe(t('ptags.help.example'))
    expect(wrapper.find('a').exists()).toBe(false)
  })
})

describe('priorityTagType', () => {
  it('maps the three model libraries and nothing else', () => {
    expect(priorityTagType('loras')).toBe('lora')
    expect(priorityTagType('checkpoints')).toBe('checkpoint')
    expect(priorityTagType('embeddings')).toBe('embedding')
    expect(priorityTagType('other')).toBeNull()
    expect(priorityTagType('workflows')).toBeNull()
    expect(priorityTagType('wildcards')).toBeNull()
  })
})

describe('suggestion chips', () => {
  const chipTexts = (wrapper: VueWrapper) => wrapper.findAll('[data-testid="priority-chips"] button').map((b) => b.text())

  it('lists the configured tags of the type and emits the clicked one', async () => {
    const wrapper = track(mount(PriorityTagChips, { props: { type: 'lora', present: [] } }))
    await flushPromises()
    expect(chipTexts(wrapper)).toEqual(['character', 'Style', 'concept'])
    await wrapper.findAll('[data-testid="priority-chips"] button')[1].trigger('click')
    expect(wrapper.emitted('add')).toEqual([['Style']])
  })

  it('hides tags the model already has (case-insensitive)', async () => {
    const wrapper = track(mount(PriorityTagChips, { props: { type: 'lora', present: ['style', 'x'] } }))
    await flushPromises()
    expect(chipTexts(wrapper)).toEqual(['character', 'concept'])
    await wrapper.setProps({ present: ['style', 'character', 'concept'] })
    expect(wrapper.find('[data-testid="priority-chips"]').exists()).toBe(false)
  })

  it('renders nothing for an empty list or a library without the setting', async () => {
    const empty = track(mount(PriorityTagChips, { props: { type: 'embedding', present: [] } }))
    const none = track(mount(PriorityTagChips, { props: { type: null, present: [] } }))
    await flushPromises()
    expect(empty.find('[data-testid="priority-chips"]').exists()).toBe(false)
    expect(none.find('[data-testid="priority-chips"]').exists()).toBe(false)
  })

  it('one request per session; a settings save drops the cache', async () => {
    track(mount(PriorityTagChips, { props: { type: 'lora', present: [] } }))
    track(mount(PriorityTagChips, { props: { type: 'checkpoint', present: [] } }))
    await flushPromises()
    expect(tagRequests()).toBe(1)
    invalidatePriorityTags()
    fetchMock.mockImplementation(async () => json({ success: true, tags: { lora: ['new'] } }))
    const wrapper = track(mount(PriorityTagChips, { props: { type: 'lora', present: [] } }))
    await flushPromises()
    expect(tagRequests()).toBe(2)
    expect(wrapper.findAll('[data-testid="priority-chips"] button').map((b) => b.text())).toEqual(['new'])
  })

  it('a failed request is retried by the next editor', async () => {
    fetchMock.mockImplementationOnce(async () => json({ success: false, error: 'down' }, 500))
    track(mount(PriorityTagChips, { props: { type: 'lora', present: [] } }))
    await flushPromises()
    const wrapper = track(mount(PriorityTagChips, { props: { type: 'lora', present: [] } }))
    await flushPromises()
    expect(tagRequests()).toBe(2)
    expect(wrapper.findAll('[data-testid="priority-chips"] button')).toHaveLength(3)
  })

  it('bulk dialog: a chip appends its tag to the field once', async () => {
    const wrapper = track(
      mount(InputDialog, {
        props: { title: 'Add tags', label: 'Tags', confirmLabel: 'Add', validate: () => null, submit: async () => null },
        slots: {
          extra: `<template #extra="{ value, setValue }"><PriorityTagChips type="lora" :present="value.split(',').map((s) => s.trim().toLowerCase()).filter(Boolean)" @add="setValue([...value.split(',').map((s) => s.trim()).filter(Boolean), $event.toLowerCase()].join(', '))" /></template>`,
        },
        global: { components: { PriorityTagChips } },
        attachTo: document.body,
      }),
    )
    await flushPromises()
    const chips = () => Array.from(document.body.querySelectorAll<HTMLButtonElement>('[data-testid="priority-chips"] button'))
    expect(chips().map((b) => b.textContent?.trim())).toEqual(['character', 'Style', 'concept'])
    chips()[0].click()
    await flushPromises()
    const input = document.body.querySelector<HTMLInputElement>('input.lm-input')!
    expect(input.value).toBe('character')
    expect(chips().map((b) => b.textContent?.trim())).toEqual(['Style', 'concept'])
    chips()[0].click()
    await flushPromises()
    expect(input.value).toBe('character, style')
    expect(wrapper.exists()).toBe(true)
  })
})
