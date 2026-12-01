<script setup lang="ts">
/** Compact notice above the Wildcards library: keys defined twice at runtime (only one definition runs). */
import { ref } from 'vue'
import type { WildcardRuntimeConflict } from '@/api/types'
import { wildcardOwnerName, wildcardReference } from '@/utils/wildcards'
import { t } from '@/i18n'

defineProps<{ conflicts: WildcardRuntimeConflict[] }>()
const open = ref(false)
</script>

<template>
  <div v-if="conflicts.length" class="mx-4 mt-2 rounded-md hairline border-border px-3 py-2 text-sm" data-testid="wildcard-conflicts">
    <p class="flex flex-wrap items-center gap-2">
      <span class="min-w-0 flex-1">{{ t('wildcards.runtime.title', { count: conflicts.length }) }}</span>
      <button type="button" class="lm-btn lm-btn--sm" :aria-expanded="open" data-testid="wildcard-conflicts-toggle" @click="open = !open">
        {{ t(open ? 'wildcards.runtime.hide' : 'wildcards.runtime.show') }}
      </button>
    </p>
    <ul v-if="open" class="mt-2 max-h-48 overflow-y-auto wrap-anywhere" data-testid="wildcard-conflicts-list">
      <li v-for="conflict in conflicts" :key="`${conflict.key}|${conflict.owners.join('|')}`">
        <span class="font-mono font-bold">{{ wildcardReference(conflict.key) }}</span>
        <span class="text-muted">
          · {{ t('wildcards.runtime.kept', { owner: wildcardOwnerName(conflict.kept) }) }} · {{ t('wildcards.runtime.owners', { owners: conflict.owners.map(wildcardOwnerName).join(', ') }) }}
        </span>
      </li>
    </ul>
  </div>
</template>
