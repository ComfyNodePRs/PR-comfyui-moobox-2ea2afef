<script setup lang="ts">
/**
 * One-click suggestions from the configured priority tags, for the tag editors
 * (model drawer, bulk "Add tags"). Tags the model already has are left out;
 * nothing renders without a list. Mousedown is prevented so a click does not
 * blur the input it belongs to.
 */
import { computed, onMounted } from 'vue'
import AppIcon from './AppIcon.vue'
import { usePriorityTags } from '@/composables/usePriorityTags'
import type { PriorityTagType } from '@/utils/tags'
import { t } from '@/i18n'

const props = defineProps<{ type: PriorityTagType | null; present: readonly string[] }>()
const emit = defineEmits<{ add: [tag: string] }>()

const { tags, load } = usePriorityTags()
onMounted(() => {
  if (props.type) void load()
})

const suggestions = computed(() => {
  const have = new Set(props.present.map((tag) => tag.toLowerCase()))
  const seen = new Set<string>()
  const list: string[] = []
  for (const tag of (props.type && tags.value[props.type]) || []) {
    const lower = tag.toLowerCase()
    if (have.has(lower) || seen.has(lower)) continue
    seen.add(lower)
    list.push(tag)
  }
  return list
})
</script>

<template>
  <div v-if="suggestions.length" class="flex flex-wrap items-center gap-2" role="group" :aria-label="t('ptags.suggest')" data-testid="priority-chips">
    <span class="text-xs text-muted">{{ t('ptags.suggest') }}</span>
    <button
      v-for="tag in suggestions"
      :key="tag"
      type="button"
      class="inline-flex h-[1.75rem] max-w-full cursor-pointer items-center gap-1 rounded-sm hairline border-border px-2 text-sm text-fg hover:bg-accent-soft phone:h-touch touch:h-touch"
      :aria-label="t('ptags.suggestAdd', { tag })"
      @mousedown.prevent
      @click="emit('add', tag)"
    >
      <AppIcon name="plus" :size="12" class="flex-none text-muted" /><span class="truncate">{{ tag }}</span>
    </button>
  </div>
</template>
