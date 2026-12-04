<script setup lang="ts">
/** Text editor of a TXT, YAML or JSON wildcard pack (drawer): loads the file when opened, saves it back and hands the re-read pack to the page. */
import { computed, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'
import { wildcardApi } from '@/api/endpoints'
import type { ModelItem } from '@/api/types'
import { useToasts } from '@/composables/useFeedback'
import { t } from '@/i18n'

const props = defineProps<{ item: ModelItem }>()
const emit = defineEmits<{ updated: [item: ModelItem] }>()

const toasts = useToasts()
const expanded = ref(false)
const loaded = ref(false)
const saved = ref('')
const text = ref('')
const sha256 = ref('')
const busy = ref(false)
const error = ref('')
const dirty = computed(() => loaded.value && text.value !== saved.value)

async function load(): Promise<void> {
  busy.value = true
  error.value = ''
  try {
    const answer = await wildcardApi.readText(props.item.file_path)
    saved.value = text.value = answer.content
    sha256.value = answer.sha256
    loaded.value = true
  } catch (failure) {
    error.value = t('wildcards.edit.failed', { message: (failure as Error).message })
  } finally {
    busy.value = false
  }
}

async function save(): Promise<void> {
  busy.value = true
  error.value = ''
  try {
    const answer = await wildcardApi.saveText(props.item.file_path, text.value, sha256.value)
    saved.value = text.value
    emit('updated', { ...props.item, ...answer.resource })
    toasts.success(t('wildcards.edit.saved', { name: props.item.model_name || props.item.file_name }))
    await load()
  } catch (failure) {
    error.value = t('wildcards.edit.failed', { message: (failure as Error).message })
  } finally {
    busy.value = false
  }
}

function toggle(): void {
  expanded.value = !expanded.value
  if (expanded.value && !loaded.value) void load()
}

// Another pack (drawer prev / next) starts from a clean editor.
watch(
  () => props.item.file_path,
  () => {
    loaded.value = false
    text.value = saved.value = sha256.value = error.value = ''
    if (expanded.value) void load()
  },
)
</script>

<template>
  <section data-testid="wildcard-editor">
    <h3 class="mb-2 flex items-center gap-2 text-sm font-bold">
      <button type="button" class="lm-btn lm-btn--ghost lm-btn--sm gap-1" :aria-expanded="expanded" data-testid="editor-toggle" @click="toggle">
        <AppIcon name="chevronDown" :size="14" :class="expanded ? '' : '-rotate-90'" />{{ t('wildcards.edit.title') }}
      </button>
      <span v-if="dirty" class="text-xs font-normal text-muted" data-testid="editor-dirty">{{ t('wildcards.edit.unsaved') }}</span>
    </h3>
    <div v-if="expanded" class="flex flex-col gap-2">
      <p v-if="error" class="lm-error-text" role="alert" data-testid="editor-error">{{ error }}</p>
      <template v-if="loaded">
        <textarea
          v-model="text"
          class="lm-input h-72 w-full resize-y font-mono text-sm"
          :aria-label="t('wildcards.edit.label', { name: item.file_name })"
          spellcheck="false"
          wrap="off"
          data-testid="editor-text"
        />
        <div class="flex gap-2">
          <button type="button" class="lm-btn lm-btn--sm" :disabled="busy || !dirty" data-testid="editor-save" @click="save">{{ t('wildcards.edit.save') }}</button>
          <button type="button" class="lm-btn lm-btn--sm" :disabled="busy || !dirty" data-testid="editor-revert" @click="text = saved">{{ t('wildcards.edit.revert') }}</button>
        </div>
      </template>
    </div>
  </section>
</template>
