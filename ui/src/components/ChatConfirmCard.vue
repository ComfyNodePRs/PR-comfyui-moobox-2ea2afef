<script setup lang="ts">
/**
 * A change the assistant proposes. Only the server-built `title` and `lines` are shown, as text;
 * the model's own words never appear here. `danger` uses the danger style of the app's confirm dialog.
 */
import AppIcon from './AppIcon.vue'
import type { ChatConfirm } from '@/api/endpoints'
import { t } from '@/i18n'

defineProps<{ request: ChatConfirm; busy: boolean }>()
const emit = defineEmits<{ answer: [approve: boolean] }>()
</script>

<template>
  <section
    class="lm-panel flex flex-col gap-3 p-4"
    :class="request.danger ? 'border-l-4 border-l-danger' : 'border-l-4 border-l-accent'"
    role="group"
    aria-labelledby="chat-confirm-title"
    data-testid="chat-confirm"
  >
    <h2 id="chat-confirm-title" class="flex items-center gap-2 text-md" :class="request.danger ? 'text-danger' : ''">
      <AppIcon :name="request.danger ? 'alert' : 'sparkle'" :size="16" class="flex-none" />{{ request.title }}
    </h2>
    <ul v-if="request.lines.length" class="flex flex-col gap-1 text-sm">
      <li v-for="(line, index) in request.lines" :key="index" class="wrap-anywhere">{{ line }}</li>
    </ul>
    <p class="text-xs text-muted">{{ t('assistant.confirmHint') }}</p>
    <div class="flex flex-wrap justify-end gap-2">
      <button type="button" class="lm-btn" :disabled="busy" data-testid="chat-decline" @click="emit('answer', false)">{{ t('assistant.decline') }}</button>
      <button type="button" class="lm-btn" :class="request.danger ? 'lm-btn--danger' : 'lm-btn--primary'" :disabled="busy" data-testid="chat-approve" @click="emit('answer', true)">
        {{ t('assistant.approve') }}
      </button>
    </div>
  </section>
</template>
