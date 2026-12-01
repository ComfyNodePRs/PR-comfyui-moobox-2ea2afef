<script setup lang="ts">
/**
 * Metadata storage: mode (next to the models / one central folder), the central folder with the directory picker,
 * the folder in use, an in-repository warning and the migration. The flow is useSidecarStorage; these two keys are
 * not fields of the generic settings form, they save and migrate together.
 */
import { computed, onMounted } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import SidecarModeField from '@/components/settings/SidecarModeField.vue'
import SidecarMigrationDialog from '@/components/SidecarMigrationDialog.vue'
import { useSidecarStorage } from '@/composables/useSidecarStorage'
import { t } from '@/i18n'

const store = useSidecarStorage()
const { info, mode, path, busy, progress, result, deferred, loadError, dirty } = store
const progressText = computed(() => (progress.value?.total ? t('sidecar.running', { done: progress.value.processed ?? 0, total: progress.value.total }) : t('sidecar.runningPlain')))

onMounted(() => void store.load())
</script>

<template>
  <div class="flex flex-col gap-3" data-testid="sidecar-panel">
    <p v-if="loadError" class="lm-error-text" role="alert">{{ loadError }}</p>
    <template v-if="info">
      <SidecarModeField v-model:mode="mode" v-model:path="path" :path-changed="path.trim() !== info.path" :disabled="busy !== null" />

      <div v-if="info.root" class="flex flex-wrap items-center gap-3" data-testid="sidecar-root">
        <div class="min-w-0 flex-1">
          <p class="flex items-center gap-2 text-xs text-muted">{{ t('sidecar.resolved') }}<span v-if="info.isDefault" class="lm-badge">{{ t('sidecar.default') }}</span></p>
          <p class="font-mono text-xs wrap-anywhere">{{ info.root }}</p>
        </div>
        <button type="button" class="lm-btn lm-btn--sm" :disabled="busy !== null" @click="store.openFolder()"><AppIcon name="folder" :size="14" />{{ t('sidecar.openFolder') }}</button>
      </div>
      <p v-if="info.inRepo" class="flex items-start gap-2 text-xs text-warning" role="alert" data-testid="sidecar-in-repo">
        <AppIcon name="alert" :size="12" class="mt-[2px] flex-none" />{{ t('sidecar.inRepo') }}
      </p>

      <div class="flex flex-wrap items-center gap-2">
        <template v-if="dirty">
          <button type="button" class="lm-btn lm-btn--sm lm-btn--primary" :disabled="busy !== null" data-testid="sidecar-save" @click="store.apply()">{{ t('sidecar.save') }}</button>
          <button type="button" class="lm-btn lm-btn--sm lm-btn--ghost" :disabled="busy !== null" @click="store.reset()">{{ t('sidecar.discard') }}</button>
        </template>
        <button v-else type="button" class="lm-btn lm-btn--sm" :disabled="busy !== null" data-testid="sidecar-migrate" @click="store.migrateNow()">{{ t('sidecar.migrateNow') }}</button>
        <span v-if="busy === 'migrating'" class="flex items-center gap-2 text-xs text-muted" role="status" data-testid="sidecar-progress">
          <span class="size-[14px] animate-spinner rounded-pill border-2 border-border border-t-accent" aria-hidden="true"></span>{{ progressText }}
        </span>
      </div>
      <p v-if="deferred && !dirty" class="text-xs text-muted" data-testid="sidecar-deferred">{{ t('sidecar.deferred') }}</p>
    </template>
    <SidecarMigrationDialog v-if="result" :result="result" :open-folder="store.openFolder" @close="result = null" />
  </div>
</template>
