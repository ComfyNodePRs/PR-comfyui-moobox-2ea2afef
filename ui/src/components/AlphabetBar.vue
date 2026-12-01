<script setup lang="ts">
/**
 * First-letter filter (the list endpoint's `first_letter`). Collapsed
 * to one "A-Z" button by default (open state remembered in `lm-ui.alpha.open`);
 * the letters are toggle buttons, pressing the active one again clears it.
 * `counts` (the letter facet: every other filter applied, the letter left out)
 * disables the letters without a match; the active letter stays enabled so it
 * can be switched off. Without counts every letter is enabled.
 */
import { useLocalStorage } from '@vueuse/core'
import AppIcon from './AppIcon.vue'
import type { LetterCounts } from '@/api/types'
import { ALPHABET, letterLabel } from '@/utils/alphabet'
import { t } from '@/i18n'

const letter = defineModel<string>({ required: true })
const props = withDefaults(defineProps<{ idPrefix: string; counts?: LetterCounts | null }>(), { counts: null })

const open = useLocalStorage('lm-ui.alpha.open', false, { writeDefaults: false })
const lettersId = `${props.idPrefix}-letters`

function label(value: string): string {
  const { key, params } = letterLabel(value)
  return t(key, params)
}

function disabled(value: string): boolean {
  return !!props.counts && !props.counts[value] && letter.value !== value
}

function title(value: string): string {
  const count = props.counts?.[value]
  return count === undefined ? label(value) : `${label(value)} (${count.toLocaleString()})`
}

const letterClass =
  'inline-grid h-[1.5rem] min-w-[1.5rem] cursor-pointer place-items-center rounded-sm px-1 text-sm text-muted hover:bg-sunken hover:text-fg aria-pressed:bg-accent aria-pressed:font-bold aria-pressed:text-on-accent disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:text-muted'
</script>

<template>
  <div class="flex min-w-0 items-center gap-1">
    <button
      type="button"
      class="lm-btn lm-btn--ghost lm-btn--sm flex-none gap-1 px-1 font-mono"
      :class="letter ? 'text-fg' : 'text-muted'"
      :aria-expanded="open"
      :aria-controls="lettersId"
      :aria-label="letter ? `${t('alpha.toggle')}: ${label(letter)}` : t('alpha.toggle')"
      :title="t('alpha.toggle')"
      @click="open = !open"
    >
      <AppIcon :name="open ? 'chevronDown' : 'chevronRight'" :size="14" />{{ letter || t('alpha.all') }}
    </button>
    <div v-show="open" :id="lettersId" class="flex min-w-0 flex-wrap gap-px" role="group" :aria-label="t('alpha.label')">
      <button
        v-for="value in ALPHABET"
        :key="value"
        type="button"
        :class="letterClass"
        :aria-pressed="letter === value"
        :aria-label="label(value)"
        :title="title(value)"
        :disabled="disabled(value)"
        @click="letter = letter === value ? '' : value"
      >
        {{ value }}
      </button>
    </div>
  </div>
</template>
