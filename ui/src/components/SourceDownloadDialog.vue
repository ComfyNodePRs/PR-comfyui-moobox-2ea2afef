<script setup lang="ts">
/**
 * Download from a model source repository (Hugging Face, ModelScope, OpenModelDB): the weight files of the
 * repository with a checkbox each (a file URL preselects its file), the destination, then one request per
 * file that runs as a job in the activity centre (the files are not part of the download queue).
 * Opened by DownloadDialog when its input names such a repository or file.
 */
import { onMounted } from 'vue'
import AppIcon from './AppIcon.vue'
import ModalShell from './ModalShell.vue'
import type { ModelPrefix } from '@/api/types'
import { useAppSettings } from '@/composables/useAppSettings'
import { useSourceDownload } from '@/composables/useSourceDownload'
import { formatBytes } from '@/utils/format'
import type { SourceDownloadTarget } from '@/utils/modelSources'
import { t } from '@/i18n'

const props = defineProps<{ prefix: ModelPrefix; target: SourceDownloadTarget }>()
const emit = defineEmits<{ close: []; back: [] }>()

const { settings, load: loadSettings } = useAppSettings()
const d = useSourceDownload(props.target, props.prefix, () => settings.value)

onMounted(async () => {
  await loadSettings()
  await d.load()
})

function submit(): void {
  if (d.start()) emit('close')
}
</script>

<template>
  <ModalShell :title="t('source.title', { site: target.label })" title-id="source-download-title" wide @close="emit('close')">
    <form class="flex min-h-0 flex-1 flex-col" novalidate @submit.prevent="submit">
      <div class="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 pb-4">
        <p class="font-mono text-sm wrap-anywhere" data-testid="source-repo">{{ target.repo }}<span v-if="target.revision" class="text-muted"> @ {{ target.revision }}</span></p>

        <p v-if="d.loading.value" class="flex items-center gap-2 text-sm text-muted" role="status">
          <span class="size-[12px] animate-spinner rounded-pill border-2 border-border border-t-accent" aria-hidden="true" />
          {{ t('source.loading') }}
        </p>
        <p v-else-if="d.error.value" class="lm-error-text" role="alert">{{ d.error.value }}</p>

        <section v-if="d.files.value.length" class="flex flex-col gap-2" :aria-label="t('source.files')">
          <div class="flex flex-wrap items-center gap-2">
            <p class="mr-auto text-sm text-muted" data-testid="source-counts">
              {{ t('source.counts', { total: d.files.value.length, selected: d.selectedCount.value, size: formatBytes(d.selectedBytes.value) }) }}
            </p>
            <template v-if="d.files.value.length > 1">
              <button type="button" class="lm-btn lm-btn--sm" @click="d.selectAll(true)">{{ t('download.batch.selectAll') }}</button>
              <button type="button" class="lm-btn lm-btn--sm" @click="d.selectAll(false)">{{ t('download.batch.selectNone') }}</button>
            </template>
          </div>
          <ul class="flex max-h-[40vh] flex-col gap-1 overflow-y-auto" data-testid="source-files">
            <li v-for="file in d.files.value" :key="file.filename">
              <label class="flex cursor-pointer items-center gap-2 rounded-md hairline p-2 text-sm" :class="d.selected.value.has(file.filename) ? 'border-border bg-accent-soft' : 'border-border bg-surface'">
                <input
                  class="size-[16px] flex-none cursor-pointer accent-accent"
                  type="checkbox"
                  :checked="d.selected.value.has(file.filename)"
                  @change="d.toggle(file.filename, ($event.target as HTMLInputElement).checked)"
                />
                <span class="min-w-0 flex-1 truncate font-mono text-xs" :title="file.filename">{{ file.filename }}</span>
                <span class="flex-none text-xs text-muted">{{ file.size ? formatBytes(file.size) : '' }}</span>
              </label>
            </li>
          </ul>
        </section>

        <fieldset v-if="!d.loading.value && d.roots.value.length" class="flex min-w-0 flex-col gap-3 rounded-md hairline border-border p-3">
          <legend class="lm-label px-1">{{ t('download.batch.destination') }}</legend>
          <div class="flex flex-col gap-1">
            <label class="lm-label" for="source-root">{{ t('download.root') }}</label>
            <select id="source-root" class="lm-select" :value="d.root.value" @change="d.setRoot(($event.target as HTMLSelectElement).value)">
              <option v-for="entry in d.roots.value" :key="entry" :value="entry">{{ entry }}</option>
            </select>
          </div>
          <label class="flex items-start gap-2 text-sm">
            <input v-model="d.repoFolder.value" class="mt-1 accent-accent" type="checkbox" />
            <span>
              {{ t('source.repoFolder') }}
              <span class="block text-xs text-muted">{{ t('source.repoFolderHint') }}</span>
            </span>
          </label>
          <div v-if="!d.repoFolder.value" class="flex flex-col gap-1">
            <label class="lm-label" for="source-folder">{{ t('download.folder') }}</label>
            <input
              id="source-folder"
              v-model="d.folder.value"
              class="lm-input font-mono"
              list="source-folder-options"
              autocomplete="off"
              spellcheck="false"
              :aria-invalid="!!d.folderError.value"
              aria-describedby="source-folder-hint source-folder-error"
            />
            <datalist id="source-folder-options">
              <option v-for="path in d.folders.value" :key="path" :value="path" />
            </datalist>
            <p id="source-folder-hint" class="lm-hint">{{ t('download.folderHint') }}</p>
            <p id="source-folder-error" class="lm-error-text" role="alert">{{ d.folderError.value ?? '' }}</p>
          </div>
          <div class="rounded-md bg-sunken p-2 text-sm">
            <p class="lm-overline mb-1">{{ t('download.target') }}</p>
            <p class="lm-mono wrap-anywhere" data-testid="source-target">{{ d.preview.value || '-' }}</p>
          </div>
        </fieldset>
        <p class="text-xs text-muted">{{ t('source.note') }}</p>
      </div>

      <footer class="flex flex-wrap items-center justify-end gap-2 hairline-t border-border px-5 py-3">
        <button type="button" class="lm-btn mr-auto" @click="emit('back')">
          <AppIcon name="chevronLeft" :size="14" />{{ t('download.back') }}
        </button>
        <button type="button" class="lm-btn" @click="emit('close')">{{ t('common.cancel') }}</button>
        <button type="submit" class="lm-btn lm-btn--primary" :disabled="d.loading.value || !d.selectedCount.value || !d.root.value || !!d.folderError.value">
          <AppIcon name="download" :size="16" />
          {{ d.selectedCount.value <= 1 ? t('source.start') : t('source.startCount', { count: d.selectedCount.value }) }}
        </button>
      </footer>
    </form>
  </ModalShell>
</template>
