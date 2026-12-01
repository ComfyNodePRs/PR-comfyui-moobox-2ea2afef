/**
 * The assistant and the "Load models" button of the AI settings: the event-stream parser,
 * the conversation (deltas, tool rows, errors), the confirm card (approve, decline, expired), the reload
 * signal of `changed`, plain-text rendering of model text and the not-configured state. Every backend call
 * goes to a mocked fetch: no LLM provider is ever contacted.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { isShallow, nextTick, ref, watch } from 'vue'
import { setFetch } from '@/api/http'
import AssistantPage from '@/pages/AssistantPage.vue'
import { llmConfigured } from '@/composables/useAgent'
import { useAppSettings } from '@/composables/useAppSettings'
import { assistantChanges, useAssistant } from '@/composables/useAssistant'
import { useLlmModels } from '@/composables/useLlmModels'
import { SseParser } from '@/utils/sse'
import type { Draft } from '@/utils/settingsModel'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const sse = (...events: [string, unknown][]) => events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join('')
/** A streamed answer delivered in the given text pieces. */
function stream(...pieces: string[]): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const piece of pieces) controller.enqueue(encoder.encode(piece))
      controller.close()
    },
  })
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

const CONFIRM = {
  call_id: '0123456789abcdef',
  name: 'delete_models',
  arguments: { paths: ['loras:a/dup.safetensors', 'loras:b/dup.safetensors'] },
  title: 'Delete 2 models?',
  lines: ['2 models, 400 MB in total', 'a/dup.safetensors', 'b/dup.safetensors', 'They can be restored for 20 seconds.'],
  danger: true,
}
const STATUS = { running: false, skill: '', status: 'idle', processed: 0, total: 0, success: 0, skipped: 0, current_path: '', summary: '', error: '', errors: [], updated_paths: [], llm_configured: true }

describe('SseParser', () => {
  it('assembles events split anywhere, skips comments and accepts CRLF', () => {
    const parser = new SseParser()
    const text = ': ping\n\nevent: session\ndata: {"session_id":"s1"}\n\nevent: delta\r\ndata: {"text":"Hi"}\r\n\r\n'
    const out = []
    for (let i = 0; i < text.length; i += 7) out.push(...parser.push(text.slice(i, i + 7)))
    expect(out).toEqual([
      { event: 'session', data: { session_id: 's1' } },
      { event: 'delta', data: { text: 'Hi' } },
    ])
  })

  it('keeps a multi-byte character cut between two chunks', () => {
    const parser = new SseParser()
    const bytes = new TextEncoder().encode('event: delta\ndata: {"text":"Zoë"}\n\n')
    const cut = bytes.indexOf(0xc3) + 1
    expect(parser.pushBytes(bytes.slice(0, cut))).toEqual([])
    expect(parser.pushBytes(bytes.slice(cut))).toEqual([{ event: 'delta', data: { text: 'Zoë' } }])
  })

  it('drops data that is not JSON and an event without data', () => {
    const parser = new SseParser()
    expect(parser.push('event: delta\ndata: not json\n\nevent: done\n\n')).toEqual([])
  })
})

describe('assistant', () => {
  const fetchMock = vi.fn()
  const stubs = { RouterLink: { props: ['to'], template: '<a :href="to" data-testid="settings-link"><slot /></a>' } }
  let wrapper: VueWrapper | null = null
  let chatAnswers: Response[] = []
  let settings: Record<string, unknown> = {}

  const posts = () =>
    (fetchMock.mock.calls as [string, RequestInit][]).filter(([, init]) => init?.method === 'POST').map(([url, init]) => ({ url, body: JSON.parse(String(init.body)) }))

  beforeEach(async () => {
    chatAnswers = []
    settings = { llm_provider: 'openai', llm_api_base: '' }
    fetchMock.mockReset()
    fetchMock.mockImplementation(async (url: string) => {
      if (url.includes('agent/status')) return json(STATUS)
      if (url.endsWith('/settings')) return json({ success: true, settings })
      if (url.includes('agent/chat/stop') || url.includes('agent/chat/reset')) return json({ success: true })
      return chatAnswers.shift() ?? json({ success: false, error: 'unexpected' }, 500)
    })
    setFetch(fetchMock)
    await useAssistant().reset()
    useAppSettings().settings.value = null
    llmConfigured.value = null
    fetchMock.mockClear()
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    setFetch(null)
    document.body.innerHTML = ''
  })

  async function open() {
    wrapper = mount(AssistantPage, { attachTo: document.body, global: { stubs } })
    await flushPromises()
    return wrapper
  }
  async function say(text: string) {
    await wrapper!.get('textarea').setValue(text)
    await wrapper!.get('form').trigger('submit')
    await flushPromises()
  }

  it('sends the message and shows the streamed answer and the read tool as one row', async () => {
    chatAnswers.push(
      stream(
        sse(['session', { session_id: 'a'.repeat(32) }]),
        sse(['tool_call', { call_id: 'c1', name: 'search_models', kind: 'read', arguments: { library: 'loras' } }]).slice(0, 30),
        sse(['tool_call', { call_id: 'c1', name: 'search_models', kind: 'read', arguments: { library: 'loras' } }]).slice(30),
        ': ping\n\n',
        sse(['tool_result', { call_id: 'c1', ok: true, summary: '2 models' }], ['delta', { text: 'You have ' }], ['delta', { text: '12 LoRAs.' }], ['done', { reason: 'stop' }]),
      ),
    )
    await open()
    await say('How many LoRAs?')
    expect(posts()[0]).toEqual({ url: '/api/lm/agent/chat', body: { message: 'How many LoRAs?' } })
    const tool = wrapper!.get('[data-testid="chat-tool"]')
    expect(tool.text()).toContain('search_models')
    expect(tool.text()).toContain('2 models')
    expect(wrapper!.findAll('[data-testid="chat-text"]').map((node) => node.text())).toEqual(['How many LoRAs?', 'You have 12 LoRAs.'])
    // The list is replaced per token, so it is kept without a deep proxy.
    expect(isShallow(useAssistant().entries)).toBe(true)
    // The next message carries the session id of the first event.
    chatAnswers.push(stream(sse(['session', { session_id: 'a'.repeat(32) }], ['done', { reason: 'stop' }])))
    await say('More?')
    expect(posts()[1].body).toEqual({ session_id: 'a'.repeat(32), message: 'More?' })
  })

  it('never renders model text as HTML', async () => {
    const evil = '<img src=x onerror="alert(1)"><b>bold</b>'
    chatAnswers.push(stream(sse(['session', { session_id: 's' }], ['delta', { text: evil }], ['confirm', { ...CONFIRM, title: evil, lines: [evil] }], ['done', { reason: 'awaiting_confirmation' }])))
    await open()
    await say('hi')
    expect(document.body.querySelector('img')).toBeNull()
    expect(document.body.querySelector('[data-testid="chat-log"] b, [data-testid="chat-confirm"] b')).toBeNull()
    expect(wrapper!.findAll('[data-testid="chat-text"]').at(-1)!.text()).toBe(evil)
    expect(wrapper!.get('[data-testid="chat-confirm"]').text()).toContain(evil)
  })

  it('shows the confirm card; approve posts the stored call, streams on and signals the reload of the changed library', async () => {
    chatAnswers.push(stream(sse(['session', { session_id: 's' }], ['confirm', CONFIRM], ['done', { reason: 'awaiting_confirmation' }])))
    await open()
    await say('Delete the two duplicates')
    const card = wrapper!.get('[data-testid="chat-confirm"]')
    expect(card.text()).toContain('Delete 2 models?')
    expect(card.text()).toContain('They can be restored for 20 seconds.')
    expect(card.classes()).toContain('border-l-danger')
    expect(card.get('[data-testid="chat-approve"]').classes()).toContain('lm-btn--danger')

    const reloads: { libraries: string[]; recipes: boolean }[] = []
    const stop = watch(assistantChanges, (change) => reloads.push({ libraries: change.libraries, recipes: change.recipes }))
    chatAnswers.push(
      stream(
        sse(['session', { session_id: 's' }], ['tool_result', { call_id: CONFIRM.call_id, ok: true, summary: '2 models deleted' }], ['changed', { libraries: ['loras'], recipes: false }]),
        sse(['delta', { text: 'Done.' }], ['done', { reason: 'stop' }]),
      ),
    )
    await card.get('[data-testid="chat-approve"]').trigger('click')
    await flushPromises()
    stop()
    expect(posts().at(-1)).toEqual({ url: '/api/lm/agent/chat/confirm', body: { session_id: 's', call_id: CONFIRM.call_id, approve: true } })
    expect(wrapper!.find('[data-testid="chat-confirm"]').exists()).toBe(false)
    expect(wrapper!.get('[data-testid="chat-tool"]').text()).toContain('delete_models')
    expect(wrapper!.get('[data-testid="chat-tool"]').text()).toContain('2 models deleted')
    expect(reloads).toEqual([{ libraries: ['loras'], recipes: false }])
  })

  it('decline posts approve false and leaves a note', async () => {
    chatAnswers.push(stream(sse(['session', { session_id: 's' }], ['confirm', { ...CONFIRM, danger: false }], ['done', { reason: 'awaiting_confirmation' }])))
    await open()
    await say('x')
    expect(wrapper!.get('[data-testid="chat-approve"]').classes()).toContain('lm-btn--primary')
    chatAnswers.push(stream(sse(['session', { session_id: 's' }], ['delta', { text: 'OK, not deleting.' }], ['done', { reason: 'stop' }])))
    await wrapper!.get('[data-testid="chat-decline"]').trigger('click')
    await flushPromises()
    expect(posts().at(-1)!.body).toEqual({ session_id: 's', call_id: CONFIRM.call_id, approve: false })
    expect(wrapper!.text()).toContain('You declined the change.')
    expect(wrapper!.find('[data-testid="chat-tool"]').exists()).toBe(false)
  })

  it('an expired call (404) says so and removes the card', async () => {
    chatAnswers.push(stream(sse(['session', { session_id: 's' }], ['confirm', CONFIRM], ['done', { reason: 'awaiting_confirmation' }])))
    await open()
    await say('x')
    chatAnswers.push(json({ success: false, code: 'not_found', error: 'Not found.' }, 404))
    await wrapper!.get('[data-testid="chat-approve"]').trigger('click')
    await flushPromises()
    expect(wrapper!.text()).toContain('This request expired')
    expect(wrapper!.find('[data-testid="chat-confirm"]').exists()).toBe(false)
    expect(wrapper!.find('[data-testid="chat-tool"]').exists()).toBe(false)
  })

  it('a new message drops the pending card (the server counts it as declined)', async () => {
    chatAnswers.push(stream(sse(['session', { session_id: 's' }], ['confirm', CONFIRM], ['done', { reason: 'awaiting_confirmation' }])))
    await open()
    await say('x')
    chatAnswers.push(stream(sse(['session', { session_id: 's' }], ['done', { reason: 'stop' }])))
    await say('never mind')
    expect(wrapper!.find('[data-testid="chat-confirm"]').exists()).toBe(false)
  })

  it('errors before and inside the stream become error rows', async () => {
    chatAnswers.push(json({ success: false, code: 'busy', error: 'The conversation is busy.' }, 409))
    await open()
    await say('x')
    expect(wrapper!.get('[role="alert"]').text()).toContain('The conversation is busy.')
    chatAnswers.push(stream(sse(['session', { session_id: 's' }], ['error', { code: 'llm_unauthorized', error: 'The AI provider refused the API key.' }], ['done', { reason: 'error' }])))
    await say('y')
    expect(wrapper!.findAll('[role="alert"]').at(-1)!.text()).toContain('refused the API key')
  })

  it('Stop posts the session id while a stream runs; Reset forgets the conversation', async () => {
    let release!: () => void
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode(sse(['session', { session_id: 's9' }])))
        release = () => {
          controller.enqueue(new TextEncoder().encode(sse(['done', { reason: 'stopped' }])))
          controller.close()
        }
      },
    })
    chatAnswers.push(new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } }))
    await open()
    await say('x')
    await wrapper!.get('[data-testid="chat-stop"]').trigger('click')
    await flushPromises()
    expect(posts().at(-1)).toEqual({ url: '/api/lm/agent/chat/stop', body: { session_id: 's9' } })
    release()
    await flushPromises()
    expect(wrapper!.text()).toContain('Stopped.')
    expect(wrapper!.find('[data-testid="chat-stop"]').exists()).toBe(false)
    await wrapper!.get('[data-testid="chat-reset"]').trigger('click')
    await flushPromises()
    expect(posts().at(-1)).toEqual({ url: '/api/lm/agent/chat/reset', body: { session_id: 's9' } })
    expect(wrapper!.findAll('[data-testid="chat-text"]')).toHaveLength(0)
  })

  it('names the LLM host above the input and refuses a message over 8,000 characters', async () => {
    settings = { llm_provider: 'ollama', llm_api_base: '' }
    await open()
    expect(wrapper!.get('[data-testid="chat-privacy"]').text()).toContain('localhost:11434')
    await wrapper!.get('textarea').setValue('x'.repeat(8001))
    expect(wrapper!.get('[data-testid="chat-send"]').attributes('disabled')).toBeDefined()
    expect(wrapper!.text()).toContain('8001 / 8000')
  })

  it('without an LLM it links to the AI settings and offers no input', async () => {
    fetchMock.mockImplementation(async (url: string) => (url.includes('agent/status') ? json({ ...STATUS, llm_configured: false }) : json({ success: true, settings })))
    await open()
    expect(wrapper!.get('[data-testid="chat-no-llm"]').text()).toContain('No AI provider is set up')
    expect(wrapper!.get('[data-testid="settings-link"]').attributes('href')).toBe('/settings/integrations')
    expect(wrapper!.find('textarea').exists()).toBe(false)
  })
})

describe('Load models', () => {
  const fetchMock = vi.fn()
  beforeEach(() => {
    fetchMock.mockReset()
    setFetch(fetchMock)
  })
  afterEach(() => setFetch(null))

  it('asks the saved provider, shows its refusal and waits while the AI fields are unsaved', async () => {
    const draft = ref<Draft | null>({ llm_provider: 'openai', llm_api_base: '' })
    const changed = ref<string[]>([])
    const models = useLlmModels(draft, changed)
    fetchMock.mockResolvedValueOnce(json({ success: true, models: { openai: [] }, error: 'The AI provider refused the API key.', code: 'llm_unauthorized' }))
    await models.load()
    expect(fetchMock.mock.calls[0][0]).toBe('/api/lm/llm/provider-models')
    expect(models.error.value).toBe('The AI provider refused the API key.')
    fetchMock.mockResolvedValueOnce(json({ success: true, models: { openai: ['model-a', 'model-b'] } }))
    await models.load()
    expect(models.list.value).toEqual(['model-a', 'model-b'])
    expect(models.error.value).toBe('')
    changed.value = ['llm_api_key']
    await nextTick()
    expect(models.blockedReason.value).toContain('Save the AI settings first')
    await models.load()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    changed.value = ['llm_model']
    expect(models.blockedReason.value).toBe('')
  })

  it('Ollama and custom servers are asked at the typed address even before saving', async () => {
    const draft = ref<Draft | null>({ llm_provider: 'ollama', llm_api_base: 'http://192.168.1.5:11434/v1' })
    const models = useLlmModels(draft, ref(['llm_provider', 'llm_api_base']))
    expect(models.blockedReason.value).toBe('')
    fetchMock.mockResolvedValueOnce(json({ success: true, models: ['local-model:latest', 'other:7b'] }))
    await models.load()
    expect(fetchMock.mock.calls[0][0]).toBe('/api/lm/llm/models?provider=ollama&api_base=http%3A%2F%2F192.168.1.5%3A11434%2Fv1')
    expect(models.list.value).toEqual(['local-model:latest', 'other:7b'])
    draft.value = { llm_provider: 'custom', llm_api_base: 'ftp://x' }
    fetchMock.mockResolvedValueOnce(json({ success: false, code: 'forbidden_url', error: 'The address is not allowed.' }, 400))
    await models.load()
    expect(models.error.value).toBe('The address is not allowed.')
  })
})
