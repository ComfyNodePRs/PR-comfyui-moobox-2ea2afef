<script setup lang="ts">
/**
 * The assistant: the conversation, tool calls as one-line rows, the confirm card of a
 * proposed change, and the input with the line naming where the text goes. Without a configured LLM the page
 * only points to the AI settings, as the enrichment dialog does. Every model text is rendered as plain text.
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import ChatConfirmCard from '@/components/ChatConfirmCard.vue'
import PageShell from '@/components/PageShell.vue'
import { llmConfigured, loadAgentStatus } from '@/composables/useAgent'
import { MAX_MESSAGE_CHARS, useAssistant } from '@/composables/useAssistant'
import { useAppSettings } from '@/composables/useAppSettings'
import { LLM_PRESETS } from '@/config/settingsSchema'
import { t } from '@/i18n'

const chat = useAssistant()
const { entries, pending, streaming } = chat
const { settings, load: loadSettings } = useAppSettings()

const draft = ref('')
const list = ref<HTMLElement | null>(null)

const tooLong = computed(() => draft.value.length > MAX_MESSAGE_CHARS)
const canSend = computed(() => !!draft.value.trim() && !tooLong.value && !streaming.value)

/** The host the messages go to: the typed API base, else the provider's preset. */
const host = computed(() => {
  const base = String(settings.value?.llm_api_base ?? '').trim() || LLM_PRESETS[String(settings.value?.llm_provider ?? '')] || ''
  try {
    return new URL(base).host || t('assistant.privacyUnknown')
  } catch {
    return t('assistant.privacyUnknown')
  }
})

async function send(): Promise<void> {
  if (!canSend.value) return
  const text = draft.value
  draft.value = ''
  await chat.send(text)
}

function onKey(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void send()
  }
}

watch(
  () => [entries.value.length, entries.value.at(-1), pending.value],
  () => void nextTick(() => list.value?.lastElementChild?.scrollIntoView?.({ block: 'nearest' })),
)

onMounted(() => {
  void loadAgentStatus()
  void loadSettings()
})
</script>

<template>
  <PageShell :title="t('assistant.title')">
    <template #description>{{ t('assistant.intro') }}</template>
    <template #actions>
      <button type="button" class="lm-btn" :disabled="streaming || (!entries.length && !pending)" data-testid="chat-reset" @click="chat.reset()">
        <AppIcon name="refresh" :size="16" />{{ t('assistant.reset') }}
      </button>
    </template>

    <p v-if="llmConfigured === null" class="flex items-center gap-2 text-sm text-muted" role="status">
      <span class="size-[12px] animate-spinner rounded-pill border-2 border-border border-t-accent" aria-hidden="true" />
      {{ t('assistant.checking') }}
    </p>
    <section v-else-if="llmConfigured === false" class="lm-panel flex flex-col gap-3 p-4" data-testid="chat-no-llm">
      <p class="flex items-start gap-2 text-sm">
        <AppIcon name="alert" :size="16" class="mt-px flex-none" />
        <span>{{ t('assistant.noLlm') }}</span>
      </p>
      <RouterLink class="lm-btn lm-btn--primary self-start" to="/settings/integrations">
        <AppIcon name="settings" :size="16" />{{ t('agent.openSettings') }}
      </RouterLink>
    </section>
    <template v-else>
      <ol ref="list" class="flex flex-col gap-3" aria-live="polite" data-testid="chat-log">
        <li v-if="!entries.length" class="text-sm text-muted">{{ t('assistant.empty') }}</li>
        <li v-for="entry in entries" :key="entry.id" :data-kind="entry.kind">
          <div v-if="entry.kind === 'tool'" class="flex min-w-0 items-center gap-2 text-xs text-muted" data-testid="chat-tool">
            <AppIcon :name="entry.status === 'failed' ? 'alert' : entry.status === 'ok' ? 'check' : 'refresh'" :size="12" class="flex-none" :class="entry.status === 'failed' ? 'text-danger' : ''" />
            <span class="lm-mono flex-none">{{ entry.name }}</span>
            <span class="min-w-0 truncate" :class="entry.status === 'failed' ? 'text-danger' : ''">
              {{ entry.status === 'running' ? t('assistant.toolRunning') : entry.summary || (entry.status === 'failed' ? t('assistant.toolFailed') : '') }}
            </span>
          </div>
          <p v-else-if="entry.kind === 'error'" class="flex items-start gap-2 text-sm text-danger" role="alert">
            <AppIcon name="alert" :size="16" class="mt-px flex-none" /><span class="wrap-anywhere">{{ entry.text }}</span>
          </p>
          <p v-else-if="entry.kind === 'note'" class="text-xs text-muted">{{ entry.text }}</p>
          <div v-else class="flex flex-col gap-1" :class="entry.kind === 'user' ? 'items-end' : 'items-start'">
            <span class="text-xs text-muted">{{ entry.kind === 'user' ? t('assistant.you') : t('assistant.bot') }}</span>
            <p
              class="max-w-[min(100%,48rem)] whitespace-pre-wrap wrap-anywhere rounded-md px-3 py-2 text-sm"
              :class="entry.kind === 'user' ? 'bg-accent-soft' : 'lm-panel'"
              data-testid="chat-text"
            >{{ entry.text }}</p>
          </div>
        </li>
        <li v-if="streaming && entries.at(-1)?.kind !== 'assistant'" class="text-xs text-muted" role="status">{{ t('assistant.thinking') }}</li>
      </ol>

      <ChatConfirmCard v-if="pending" :request="pending" :busy="streaming" @answer="chat.answer" />

      <form class="lm-panel flex flex-col gap-2 p-3" @submit.prevent="send">
        <p class="text-xs text-muted" data-testid="chat-privacy">{{ t('assistant.privacy', { host }) }}</p>
        <label for="chat-input" class="sr-only">{{ t('assistant.input') }}</label>
        <textarea
          id="chat-input"
          v-model="draft"
          class="lm-input min-h-[4.5rem] resize-y"
          rows="3"
          :placeholder="t('assistant.placeholder')"
          :aria-invalid="tooLong"
          @keydown="onKey"
        />
        <div class="flex flex-wrap items-center justify-end gap-2">
          <p v-if="tooLong" class="mr-auto text-xs text-danger" role="alert">{{ t('assistant.tooLong', { count: draft.length, max: MAX_MESSAGE_CHARS }) }}</p>
          <button v-if="streaming" type="button" class="lm-btn" data-testid="chat-stop" @click="chat.stop()">
            <AppIcon name="pause" :size="16" />{{ t('assistant.stop') }}
          </button>
          <button type="submit" class="lm-btn lm-btn--primary" :disabled="!canSend" data-testid="chat-send">
            <AppIcon name="sparkle" :size="16" />{{ t('assistant.send') }}
          </button>
        </div>
      </form>
    </template>
  </PageShell>
</template>
