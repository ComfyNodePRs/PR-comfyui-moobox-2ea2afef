<script setup lang="ts">
/**
 * Options before a re-match run: the scope in words and the "Relaxed matching" checkbox (off by default).
 * The caller starts the run on `confirm` and closes the dialog.
 */
import { ref } from 'vue'
import ModalShell from './ModalShell.vue'
import type { RematchScope } from '@/utils/rematch'
import { t, type MessageKey } from '@/i18n'

const props = defineProps<{ scope: RematchScope; count?: number; name?: string; busy?: boolean }>()
const emit = defineEmits<{ confirm: [relaxed: boolean]; close: [] }>()
const relaxed = ref(false)
const id = `rematch-${Math.random().toString(36).slice(2, 8)}`
</script>

<template>
  <ModalShell :title="t('rematch.title')" :title-id="`${id}-title`" :busy="busy" @close="emit('close')">
    <form class="flex min-h-0 flex-col gap-4 overflow-y-auto px-5 pb-5" @submit.prevent="emit('confirm', relaxed)">
      <p class="text-sm" data-testid="rematch-scope">{{ t(`rematch.scopeText.${props.scope}` as MessageKey, { count: props.count ?? 0, name: props.name ?? '' }) }}</p>
      <div class="flex flex-col gap-1">
        <label class="flex items-center gap-2 text-sm font-medium">
          <input v-model="relaxed" type="checkbox" class="accent-accent" :aria-describedby="`${id}-hint`" />{{ t('rematch.relaxed') }}
        </label>
        <p :id="`${id}-hint`" class="lm-hint">{{ t('rematch.relaxedHint') }}</p>
      </div>
      <div class="flex justify-end gap-2">
        <button type="button" class="lm-btn" :disabled="busy" @click="emit('close')">{{ t('common.cancel') }}</button>
        <button type="submit" class="lm-btn lm-btn--primary" :disabled="busy">{{ t('rematch.confirm') }}</button>
      </div>
    </form>
  </ModalShell>
</template>
