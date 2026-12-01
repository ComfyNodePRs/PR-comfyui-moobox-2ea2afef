/**
 * The assistant conversation. The server keeps the conversation; the page sends one message
 * and reads the event stream of `POST agent/chat` (`fetch` + body reader). Read tools show as one-line rows;
 * a write tool ends the stream with a `confirm` card that the user approves or declines
 * (`POST agent/chat/confirm`, which streams the rest of the turn). A `changed` event bumps
 * `assistantChanges`, which the open library or recipes page watches to reload.
 *
 * Module-level state: the conversation survives leaving and reopening the page (the server forgets it after
 * 60 idle minutes; an unknown session id starts a new one).
 */

import { ref, shallowRef } from 'vue'
import { agentChatApi, type ChatConfirm, type ChatDoneReason } from '@/api/endpoints'
import { ApiError } from '@/api/http'
import { readEvents, type StreamEvent } from '@/utils/sse'
import { t } from '@/i18n'

export const MAX_MESSAGE_CHARS = 8000

type NewEntry =
  | { kind: 'user' | 'assistant' | 'error' | 'note'; text: string }
  | { kind: 'tool'; callId: string; name: string; status: 'running' | 'ok' | 'failed'; summary: string }
export type ChatEntry = NewEntry & { id: number }

/** What a write tool changed: the page showing one of these lists reloads it. */
export const assistantChanges = shallowRef<{ libraries: string[]; recipes: boolean; serial: number }>({ libraries: [], recipes: false, serial: 0 })

// Replaced as a whole on every change (a streamed token makes a new last entry), so no deep proxy is needed.
const entries = shallowRef<ChatEntry[]>([])
const pending = shallowRef<ChatConfirm | null>(null)
const streaming = ref(false)
const sessionId = ref('')
let nextId = 1
let controller: AbortController | null = null

const DONE_NOTES: Partial<Record<ChatDoneReason, () => string>> = {
  stopped: () => t('assistant.stopped'),
  max_steps: () => t('assistant.maxSteps'),
}

function add(entry: NewEntry): void {
  entries.value = [...entries.value, { ...entry, id: nextId++ }]
}

function appendText(text: string): void {
  const last = entries.value.at(-1)
  if (last && last.kind === 'assistant') entries.value = [...entries.value.slice(0, -1), { ...last, text: last.text + text }]
  else add({ kind: 'assistant', text })
}

function handle({ event, data }: StreamEvent): void {
  const body = (data ?? {}) as Record<string, unknown>
  switch (event) {
    case 'session':
      sessionId.value = String(body.session_id ?? '')
      break
    case 'delta':
      if (typeof body.text === 'string' && body.text) appendText(body.text)
      break
    case 'tool_call':
      add({ kind: 'tool', callId: String(body.call_id ?? ''), name: String(body.name ?? ''), status: 'running', summary: '' })
      break
    case 'tool_result': {
      const callId = String(body.call_id ?? '')
      const status = body.ok ? 'ok' : 'failed'
      const summary = String(body.summary ?? '')
      entries.value = entries.value.map((entry) => (entry.kind === 'tool' && entry.callId === callId ? { ...entry, status, summary } : entry))
      break
    }
    case 'confirm':
      pending.value = {
        call_id: String(body.call_id ?? ''),
        name: String(body.name ?? ''),
        arguments: (body.arguments ?? {}) as Record<string, unknown>,
        title: String(body.title ?? ''),
        lines: Array.isArray(body.lines) ? body.lines.map(String) : [],
        danger: body.danger === true,
      }
      break
    case 'changed':
      assistantChanges.value = {
        libraries: Array.isArray(body.libraries) ? body.libraries.map(String) : [],
        recipes: body.recipes === true,
        serial: assistantChanges.value.serial + 1,
      }
      break
    case 'error':
      add({ kind: 'error', text: String(body.error ?? t('common.error')) })
      break
    case 'done': {
      const note = DONE_NOTES[body.reason as ChatDoneReason]
      if (note) add({ kind: 'note', text: note() })
      break
    }
  }
}

/** Runs one stream to its end; an error before the stream becomes an error row (or the expired note for a confirm). */
async function run(open: (signal: AbortSignal) => Promise<ReadableStreamDefaultReader<Uint8Array>>, expired?: () => void): Promise<void> {
  streaming.value = true
  controller = new AbortController()
  try {
    await readEvents(await open(controller.signal), handle)
  } catch (error) {
    if ((error as Error)?.name === 'AbortError') add({ kind: 'note', text: t('assistant.stopped') })
    else if (expired && error instanceof ApiError && error.status === 404) expired()
    else add({ kind: 'error', text: (error as Error)?.message || t('common.error') })
  } finally {
    streaming.value = false
    controller = null
  }
}

export function useAssistant() {
  /** Sends a message; a pending confirmation counts as declined by the server. */
  async function send(message: string): Promise<void> {
    const text = message.trim()
    if (!text || text.length > MAX_MESSAGE_CHARS || streaming.value) return
    pending.value = null
    add({ kind: 'user', text })
    await run((signal) => agentChatApi.chat(text, sessionId.value, signal))
  }

  async function answer(approve: boolean): Promise<void> {
    const call = pending.value
    if (!call || streaming.value) return
    pending.value = null
    // The approved call gets its tool row now; its tool_result fills it in. A declined call only leaves a note.
    if (approve) add({ kind: 'tool', callId: call.call_id, name: call.name, status: 'running', summary: '' })
    else add({ kind: 'note', text: t('assistant.declined') })
    await run(
      (signal) => agentChatApi.confirm(sessionId.value, call.call_id, approve, signal),
      () => {
        entries.value = entries.value.filter((entry) => !(entry.kind === 'tool' && entry.callId === call.call_id))
        add({ kind: 'note', text: t('assistant.expired') })
      },
    )
  }

  /** Stops the running stream; the server ends it with `done: stopped`. Before the session is known the request is aborted. */
  async function stop(): Promise<void> {
    if (!streaming.value) return
    if (!sessionId.value) {
      controller?.abort()
      return
    }
    try {
      await agentChatApi.stop(sessionId.value)
    } catch {
      controller?.abort()
    }
  }

  /** Forgets the conversation here and on the server. */
  async function reset(): Promise<void> {
    if (streaming.value) return
    const id = sessionId.value
    entries.value = []
    pending.value = null
    sessionId.value = ''
    if (id) await agentChatApi.reset(id).catch(() => undefined)
  }

  return { entries, pending, streaming, send, answer, stop, reset }
}
