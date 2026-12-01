<script setup lang="ts">
/**
 * Compare 2-4 selected models side by side (bulk bar "Compare"): preview,
 * base model, size, usage, trigger words and tags, one column per model.
 * Everything comes from the list items, so opening it sends no request; a
 * column's name opens that model's details.
 */
import { computed } from 'vue'
import LazyMedia from './LazyMedia.vue'
import ModalShell from './ModalShell.vue'
import AppIcon from './AppIcon.vue'
import type { ModelItem } from '@/api/types'
import { withMountPrefix } from '@/utils/basePath'
import { formatBytes } from '@/utils/format'
import { isBlurred } from '@/utils/mature'
import { t } from '@/i18n'

const props = defineProps<{ items: ModelItem[]; blurMature: boolean }>()
const emit = defineEmits<{ close: []; open: [item: ModelItem] }>()

const unique = (values: string[] | undefined) => [...new Set((values ?? []).map((value) => value.trim()).filter(Boolean))]

const rows = computed(() => [
  { label: t('inspector.baseModel'), values: props.items.map((item) => item.base_model || '-') },
  { label: t('inspector.size'), values: props.items.map((item) => (item.file_size ? formatBytes(item.file_size) : '-')) },
  { label: t('inspector.used'), values: props.items.map((item) => t('inspector.usedCount', { count: item.usage_count ?? 0 })) },
  { label: t('inspector.folder'), values: props.items.map((item) => item.folder || t('row.rootFolder')) },
])
const lists = computed(() => [
  { label: t('inspector.triggerWords'), values: props.items.map((item) => unique(item.civitai?.trainedWords)) },
  { label: t('inspector.tags'), values: props.items.map((item) => unique(item.tags)) },
])
</script>

<template>
  <ModalShell :title="t('compare.title', { count: items.length })" title-id="compare-dialog-title" wide @close="emit('close')">
    <div class="min-h-0 overflow-auto px-5 pb-5">
      <table class="w-full table-fixed border-collapse text-sm" data-testid="compare-table">
        <colgroup>
          <col class="w-[7.5rem]" />
          <col v-for="item in items" :key="item.file_path" />
        </colgroup>
        <thead>
          <tr>
            <td></td>
            <th v-for="item in items" :key="item.file_path" scope="col" class="px-2 pb-3 text-left align-top font-medium">
              <div class="mb-2 grid aspect-square place-items-center overflow-hidden rounded-md hairline border-border bg-sunken">
                <LazyMedia
                  class="size-full"
                  :src="item.preview_url ? withMountPrefix(item.preview_url) : ''"
                  :media-class="['size-full object-cover', isBlurred(item.preview_nsfw_level, blurMature) && 'scale-110 blur-[18px]']"
                >
                  <template #fallback><AppIcon name="image" :size="24" /></template>
                </LazyMedia>
              </div>
              <button type="button" class="cursor-pointer text-left break-words text-fg underline-offset-2 hover:underline" @click="emit('open', item)">
                {{ item.model_name || item.file_name }}
              </button>
              <p class="mt-1 font-mono text-xs font-regular break-all text-muted">{{ item.file_name }}</p>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.label" class="hairline-t border-border">
            <th scope="row" class="py-2 pr-2 text-left align-top font-regular text-muted">{{ row.label }}</th>
            <td v-for="(value, index) in row.values" :key="index" class="px-2 py-2 align-top [overflow-wrap:anywhere]">{{ value }}</td>
          </tr>
          <tr v-for="row in lists" :key="row.label" class="hairline-t border-border">
            <th scope="row" class="py-2 pr-2 text-left align-top font-regular text-muted">{{ row.label }}</th>
            <td v-for="(values, index) in row.values" :key="index" class="px-2 py-2 align-top">
              <div v-if="values.length" class="flex flex-wrap gap-1">
                <span v-for="value in values" :key="value" class="lm-chip">{{ value }}</span>
              </div>
              <span v-else class="text-muted">{{ t('common.none') }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </ModalShell>
</template>
