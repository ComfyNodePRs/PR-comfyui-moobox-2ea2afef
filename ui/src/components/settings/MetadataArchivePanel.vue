<script setup lang="ts">
/**
 * Metadata archive database: status, where the file lives, why a file cannot be used, the download from the
 * saved archive address (multi-GB, confirm) and the removal (confirm).
 */
import { onMounted } from 'vue'
import { useMetadataArchive } from '@/composables/useMetadataArchive'
import { formatBytes } from '@/utils/format'
import { t } from '@/i18n'

const props = defineProps<{ savedUrl: string }>()
/** `changed`: the server stored `enable_metadata_archive_db`; the page reloads its form. */
const emit = defineEmits<{ changed: [] }>()
const archive = useMetadataArchive()
const { status, busy, error } = archive

async function download(): Promise<void> {
  if (await archive.download(props.savedUrl)) emit('changed')
}
async function remove(): Promise<void> {
  if (await archive.remove()) emit('changed')
}

onMounted(() => void archive.load())
</script>

<template>
  <div class="flex flex-col gap-2">
    <p v-if="error" class="lm-error-text" role="alert">{{ error }}</p>
    <template v-if="status">
      <div class="flex flex-wrap gap-2 text-sm">
        <span class="lm-badge" :class="status.available ? 'lm-badge--success' : ''">{{ status.available ? t('archive.available', { size: formatBytes(status.size) }) : t('archive.missing') }}</span>
        <span class="lm-badge" :class="status.enabled ? 'lm-badge--accent' : ''">{{ status.enabled ? t('archive.enabled') : t('archive.disabled') }}</span>
      </div>
      <p class="font-mono text-xs wrap-anywhere text-muted">{{ t('archive.path', { path: status.path }) }}</p>
      <p v-if="status.problem" class="lm-error-text" role="alert">{{ status.problem }}</p>
    </template>
    <p v-if="busy === 'download'" class="flex items-center gap-2 text-sm" role="status">
      <span class="size-[14px] animate-spinner rounded-pill border-2 border-border border-t-accent" aria-hidden="true"></span>{{ t('archive.downloading') }}
    </p>
    <div class="flex flex-wrap gap-2">
      <button
        type="button"
        class="lm-btn lm-btn--sm"
        :disabled="!!busy || !status?.downloadConfigured"
        @click="download"
      >
        {{ t('archive.download') }}
      </button>
      <button type="button" class="lm-btn lm-btn--sm lm-btn--danger" :disabled="!!busy || !status?.size" @click="remove">{{ t('archive.remove') }}</button>
    </div>
    <p v-if="status && !status.downloadConfigured" class="lm-hint" data-testid="archive-no-address">{{ t('archive.noAddress') }}</p>
  </div>
</template>
