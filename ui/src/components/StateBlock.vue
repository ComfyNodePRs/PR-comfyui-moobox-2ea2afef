<script setup lang="ts">
/** Shared loading / error / empty placeholder. */
import AppIcon, { type IconName } from './AppIcon.vue'
import { t } from '@/i18n'

withDefaults(
  defineProps<{
    kind: 'loading' | 'error' | 'empty' | 'missing'
    title?: string
    message?: string
    icon?: IconName
    /** Less padding, for a state inside a panel rather than in place of a page. */
    compact?: boolean
  }>(),
  { title: '', message: '', icon: 'image', compact: false },
)
defineEmits<{ retry: [] }>()
</script>

<template>
  <div
    class="flex flex-col items-center justify-center gap-3 px-4 text-center"
    :class="[compact ? 'py-3' : 'py-[4rem]', kind === 'error' ? 'text-danger' : kind === 'missing' ? 'text-warning' : 'text-muted']"
    :role="kind === 'error' ? 'alert' : 'status'"
  >
    <div
      v-if="kind === 'loading'"
      class="size-[1.75rem] animate-spinner rounded-pill border-[3px] border-border border-t-accent"
      aria-hidden="true"
    ></div>
    <AppIcon v-else :name="kind === 'error' || kind === 'missing' ? 'alert' : icon" :size="28" />
    <p class="font-medium text-fg">
      {{ title || (kind === 'loading' ? t('common.loading') : kind === 'error' ? t('common.error') : kind === 'missing' ? t('state.missingTitle') : t('library.emptyTitle')) }}
    </p>
    <p v-if="message || kind === 'missing'" class="max-w-[48ch] text-sm text-muted">{{ message || t('state.missingMessage') }}</p>
    <button v-if="kind === 'error'" type="button" class="lm-btn" @click="$emit('retry')">
      <AppIcon name="refresh" :size="16" />{{ t('common.retry') }}
    </button>
    <slot />
  </div>
</template>
