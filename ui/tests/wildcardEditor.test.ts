/** The text editor of a wildcard pack in the drawer. Backend calls go to a mocked fetch. */
import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { setFetch } from '@/api/http'
import type { ModelItem } from '@/api/types'
import WildcardEditor from '@/components/WildcardEditor.vue'
import { useWildcardLibrary } from '@/composables/useWildcardLibrary'

const ITEM: ModelItem = { model_name: 'Colors', file_name: 'colors', file_path: 'D:/wc/colors.txt', folder: '', preview_url: '', base_model: '', sub_type: 'wildcard', active: true, tags: [] }
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

afterEach(() => {
  setFetch(null)
  document.body.innerHTML = ''
})

describe('createFile', () => {
  it('posts the name, reloads the list and answers a refusal as text for the dialog', async () => {
    const sent: { url: string; body?: string }[] = []
    let taken = false
    setFetch(async (input, init) => {
      sent.push({ url: String(input), body: init?.body as string | undefined })
      return taken ? json({ success: false, error: 'colors.txt already exists in the wildcard folder.' }, 409) : json({ success: true, resource: { ...ITEM } })
    })
    let reloads = 0
    const lib = useWildcardLibrary({ setActive: () => undefined, conflict: () => undefined, replace: () => undefined, imported: () => reloads++ })
    expect(await lib.createFile('colors')).toBeNull()
    expect(sent[0].url).toContain('wildcards/create')
    expect(JSON.parse(sent[0].body!)).toEqual({ name: 'colors' })
    expect(reloads).toBe(1)
    taken = true
    expect(await lib.createFile('colors')).toContain('already exists')
    expect(reloads).toBe(1)
  })
})

describe('WildcardEditor', () => {
  it('loads the file when opened, saves the change with its checksum and reports the re-read pack', async () => {
    const sent: { url: string; body?: string }[] = []
    setFetch(async (input, init) => {
      sent.push({ url: String(input), body: init?.body as string | undefined })
      if (init?.method === 'POST') return json({ success: true, resource: { ...ITEM, value_count: 2 } })
      return json({ success: true, content: 'red\n', sha256: 'abc' })
    })
    const wrapper = mount(WildcardEditor, { props: { item: ITEM } })
    expect(wrapper.find('[data-testid="editor-text"]').exists()).toBe(false)
    await wrapper.get('[data-testid="editor-toggle"]').trigger('click')
    await flushPromises()
    expect(sent[0].url).toContain('wildcards/file')
    expect((wrapper.get('[data-testid="editor-save"]').element as HTMLButtonElement).disabled).toBe(true)
    await wrapper.get('[data-testid="editor-text"]').setValue('red\nblue\n')
    expect(wrapper.find('[data-testid="editor-dirty"]').exists()).toBe(true)
    await wrapper.get('[data-testid="editor-save"]').trigger('click')
    await flushPromises()
    expect(JSON.parse(sent[1].body!)).toEqual({ file_path: 'D:/wc/colors.txt', content: 'red\nblue\n', base_sha256: 'abc' })
    expect(wrapper.emitted('updated')?.[0][0]).toMatchObject({ file_path: 'D:/wc/colors.txt', value_count: 2 })
  })

  it('shows the error of a save and keeps the text', async () => {
    setFetch(async (_input, init) => (init?.method === 'POST' ? json({ success: false, error: 'changed on disk' }, 409) : json({ success: true, content: 'red\n', sha256: 'abc' })))
    const wrapper = mount(WildcardEditor, { props: { item: ITEM } })
    await wrapper.get('[data-testid="editor-toggle"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="editor-text"]').setValue('mine\n')
    await wrapper.get('[data-testid="editor-save"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="editor-error"]').text()).toContain('changed on disk')
    expect((wrapper.get('[data-testid="editor-text"]').element as HTMLTextAreaElement).value).toBe('mine\n')
  })
})
