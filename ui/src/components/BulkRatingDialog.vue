<script setup lang="ts">
/**
 * Content rating for the selection: pick one level; the page then saves it
 * model by model (progress in the activity centre) and the dialog closes.
 */
import { ref } from 'vue'
import AppIcon from './AppIcon.vue'
import ModalShell from './ModalShell.vue'
import { NSFW_LEVELS } from '@/utils/modelTools'
import { t } from '@/i18n'

defineProps<{ count: number }>()
const emit = defineEmits<{ close: []; apply: [level: number] }>()
const level = ref<number | null>(null)

function apply(): void {
  if (level.value === null) return
  emit('apply', level.value)
  emit('close')
}
</script>

<template>
  <ModalShell :title="t('bulk.rating.title', { count })" title-id="bulk-rating-title" @close="emit('close')">
    <form class="flex min-h-0 flex-1 flex-col" novalidate @submit.prevent="apply">
      <div class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 pb-4">
        <p class="lm-hint">{{ t('tools.nsfw.hint') }}</p>
        <fieldset class="flex flex-col gap-2">
          <legend class="lm-label mb-1">{{ t('tools.nsfw.label') }}</legend>
          <div class="flex flex-wrap gap-2" role="radiogroup">
            <label v-for="entry in NSFW_LEVELS" :key="entry.value" class="lm-btn relative px-4 has-focus-visible:focus-ring" :class="{ 'lm-btn--primary': level === entry.value }">
              <input v-model="level" class="sr-only" type="radio" name="bulk-nsfw-level" :value="entry.value" />{{ entry.label }}
            </label>
          </div>
        </fieldset>
      </div>
      <div class="lm-dialog-footer">
        <button type="button" class="lm-btn" @click="emit('close')">{{ t('common.cancel') }}</button>
        <button type="submit" class="lm-btn lm-btn--primary" :disabled="level === null">
          <AppIcon name="shield" :size="16" />{{ t('tools.nsfw.save') }}
        </button>
      </div>
    </form>
  </ModalShell>
</template>
