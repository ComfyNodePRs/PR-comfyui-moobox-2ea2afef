<script setup lang="ts">
/**
 * The metadata storage choice, shared by the Settings card and the welcome panel: the mode as a two-option control
 * with its hint, and (centralized only) the central folder with the directory picker and the path check.
 */
import SettingsField from '@/components/settings/SettingsField.vue'
import type { SidecarMode } from '@/composables/useSidecarStorage'
import type { FieldDef } from '@/utils/settingsModel'
import { t, type MessageKey } from '@/i18n'

const PATH_FIELD: FieldDef = { key: 'sidecar_storage_path', type: 'path', label: 'sidecar.path', hint: 'sidecar.path.hint', default: '' }
const MODES: SidecarMode[] = ['alongside', 'centralized']

defineProps<{ pathChanged?: boolean; disabled?: boolean; pathMissing?: boolean }>()
const mode = defineModel<SidecarMode>('mode', { required: true })
const path = defineModel<string>('path', { required: true })
</script>

<template>
  <div class="flex flex-col gap-3">
    <fieldset class="min-w-0" :disabled="disabled">
      <legend class="mb-1 text-sm text-fg">{{ t('sidecar.mode') }}</legend>
      <div class="lm-seg">
        <label v-for="value in MODES" :key="value">
          <input v-model="mode" type="radio" name="sidecar-mode" class="peer sr-only" :value="value" />
          <span class="lm-seg__opt">{{ t(`sidecar.${value}` as MessageKey) }}</span>
        </label>
      </div>
      <p class="mt-1 text-xs text-muted">{{ t(`sidecar.${mode}.hint` as MessageKey) }}</p>
    </fieldset>
    <SettingsField v-if="mode === 'centralized'" :field="PATH_FIELD" :value="path" :changed="pathChanged" :error="pathMissing ? { key: 'sidecar.pathRequired' } : null" @update="path = String($event)" />
  </div>
</template>
