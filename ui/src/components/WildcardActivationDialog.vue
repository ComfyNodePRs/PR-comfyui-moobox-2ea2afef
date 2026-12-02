<script setup lang="ts">
/**
 * Activation settings of one wildcard pack: key prefix, an alias (only for a single-key pack) and the keys as they
 * will run. A key clash (HTTP 409, or opened from the toast) lists the clashing keys with their owners and keeps the
 * dialog open so the prefix or alias can be changed. Saving activates the pack, or re-saves an active one.
 */
import { computed, ref } from 'vue'
import ModalShell from './ModalShell.vue'
import type { ModelItem, WildcardConflict } from '@/api/types'
import { effectiveWildcardKey, wildcardOwnerName, wildcardReference } from '@/utils/wildcards'
import { t } from '@/i18n'

const PREVIEW_KEYS = 5

const props = defineProps<{
  item: ModelItem
  conflicts?: WildcardConflict[]
  save: (settings: { namespace: string; aliases: Record<string, string> }) => Promise<{ conflicts?: WildcardConflict[]; error?: string } | null>
}>()
const emit = defineEmits<{ close: [] }>()

const entries = computed(() => props.item.entries ?? [])
/** Only a pack with exactly one key can be renamed here: aliases of many keys are not worth a form. */
const single = computed(() => (entries.value.length === 1 ? entries.value[0].key : ''))
const namespace = ref(props.item.activation_namespace ?? '')
const alias = ref(single.value ? (props.item.activation_aliases?.[single.value] ?? '') : '')
const clashes = ref(props.conflicts ?? [])
const failure = ref('')
const busy = ref(false)
const id = `wildcard-activation-${Math.random().toString(36).slice(2, 8)}`

const preview = computed(() => entries.value.map((entry) => effectiveWildcardKey(entry.key, namespace.value, entry.key === single.value ? alias.value : '')))

async function onSubmit(): Promise<void> {
  if (busy.value) return
  busy.value = true
  failure.value = ''
  try {
    const aliases = single.value && alias.value.trim() ? { [single.value]: alias.value.trim() } : {}
    const result = await props.save({ namespace: namespace.value.trim(), aliases })
    if (!result) emit('close')
    else {
      clashes.value = result.conflicts ?? []
      failure.value = result.error ?? ''
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ModalShell :title="t('wildcards.settings.title', { name: item.model_name || item.file_name })" :title-id="`${id}-title`" :busy="busy" @close="emit('close')">
    <form class="flex min-h-0 flex-1 flex-col" novalidate data-testid="wildcard-activation" @submit.prevent="onSubmit">
      <div class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 pb-4">
        <div class="flex flex-col gap-1">
          <label class="lm-label" :for="`${id}-namespace`">{{ t('wildcards.settings.namespace') }}</label>
          <input :id="`${id}-namespace`" v-model="namespace" class="lm-input font-mono" autocomplete="off" spellcheck="false" :disabled="busy" data-testid="activation-namespace" />
          <p class="lm-hint">{{ t('wildcards.settings.namespaceHint') }}</p>
        </div>
        <div v-if="single" class="flex flex-col gap-1">
          <label class="lm-label" :for="`${id}-alias`">{{ t('wildcards.settings.alias') }}</label>
          <input :id="`${id}-alias`" v-model="alias" class="lm-input font-mono" autocomplete="off" spellcheck="false" :disabled="busy" data-testid="activation-alias" />
          <p class="lm-hint">{{ t('wildcards.settings.aliasHint', { key: single }) }}</p>
        </div>
        <div v-if="preview.length" class="flex flex-col gap-1">
          <span class="lm-label">{{ t('wildcards.settings.reference') }}</span>
          <ul class="font-mono text-sm wrap-anywhere" data-testid="activation-preview">
            <li v-for="key in preview.slice(0, PREVIEW_KEYS)" :key="key">{{ wildcardReference(key) }}</li>
          </ul>
          <p v-if="preview.length > PREVIEW_KEYS" class="lm-hint">{{ t('wildcards.settings.moreKeys', { count: preview.length - PREVIEW_KEYS }) }}</p>
        </div>
        <div v-if="clashes.length" role="alert" class="flex flex-col gap-1 rounded-md hairline border-border px-3 py-2" data-testid="activation-conflicts">
          <p class="text-sm">{{ t('wildcards.settings.conflicts') }}</p>
          <ul class="max-h-40 overflow-y-auto text-sm wrap-anywhere">
            <li v-for="clash in clashes" :key="clash.key">
              <span class="font-mono font-bold">{{ wildcardReference(clash.key) }}</span>
              <span class="text-muted"> · {{ [...new Set(clash.owners.map((owner) => wildcardOwnerName(owner.resource_id)))].join(', ') }}</span>
            </li>
          </ul>
        </div>
        <p v-if="failure" class="lm-error-text" role="alert" data-testid="activation-error">{{ failure }}</p>
      </div>
      <div class="lm-dialog-footer">
        <button type="button" class="lm-btn" :disabled="busy" @click="emit('close')">{{ t('common.cancel') }}</button>
        <button type="submit" class="lm-btn lm-btn--primary" :disabled="busy" data-testid="activation-save">
          {{ busy ? t('common.loading') : t(item.active ? 'common.save' : 'wildcards.settings.save') }}
        </button>
      </div>
    </form>
  </ModalShell>
</template>
