<script setup lang="ts">
/**
 * First-run welcome, in place of the library pages on a fresh install: which folders will be scanned (with file
 * counts and sizes), the estimate, the metadata storage choice (nothing is written yet, so no migration), then Start
 * scan or Not now. After Start the panel shows the running scan; the flow itself is useFirstRun.
 */
import { computed, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import PageShell from './PageShell.vue'
import StateBlock from './StateBlock.vue'
import SidecarModeField from './settings/SidecarModeField.vue'
import type { FirstRunLibraryKey } from '@/api/maintenance'
import { useFirstRun } from '@/composables/useFirstRun'
import type { SidecarMode } from '@/composables/useSidecarStorage'
import { formatBytes } from '@/utils/format'
import { t, type MessageKey } from '@/i18n'

const OPTIONAL: FirstRunLibraryKey[] = ['other', 'workflows', 'wildcards']
const ORDER: FirstRunLibraryKey[] = ['loras', 'checkpoints', 'embeddings', ...OPTIONAL]

const firstRun = useFirstRun()
const { phase, info, details } = firstRun

const mode = ref<SidecarMode>(info.value?.sidecar_storage_mode === 'centralized' ? 'centralized' : 'alongside')
const path = ref(info.value?.sidecar_storage_path ?? '')
const busy = ref(false)
const failure = ref('')
const pathMissing = ref(false)

const libraries = computed(() => ORDER.filter((key) => info.value?.[key]).map((key) => ({ key, ...info.value![key]! })))
const off = computed(() => OPTIONAL.filter((key) => !info.value?.[key]))
const hasRoot = computed(() => libraries.value.some((library) => library.roots.some((root) => root.exists)))
const minutes = computed(() => Math.max(1, Math.ceil((info.value?.estimated_seconds ?? 0) / 60)))

async function submit(defer: boolean): Promise<void> {
  failure.value = ''
  pathMissing.value = !defer && mode.value === 'centralized' && !path.value.trim()
  if (pathMissing.value) return
  busy.value = true
  const error = await (defer ? firstRun.defer : firstRun.start)({ mode: mode.value, path: path.value })
  busy.value = false
  if (error) failure.value = t('welcome.failed', { error })
}
</script>

<template>
  <PageShell :title="t(phase === 'welcome' ? 'welcome.title' : 'welcome.scanning.title')">
    <template v-if="phase === 'welcome'" #description>{{ t('welcome.intro') }}</template>

    <div v-if="phase === 'welcome'" class="flex flex-col gap-5" data-testid="welcome">
      <section class="flex flex-col gap-2" :aria-label="t('welcome.libraries')">
        <h2 class="lm-overline">{{ t('welcome.libraries') }}</h2>
        <ul class="flex flex-col gap-2">
          <li v-for="library in libraries" :key="library.key" class="flex flex-col gap-1 rounded-md hairline border-border p-3" :data-library="library.key">
            <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <span class="font-medium">{{ t(`welcome.lib.${library.key}` as MessageKey) }}</span>
              <span class="text-xs text-muted tabular-nums">{{ t('welcome.stats', { count: library.file_count.toLocaleString(), size: formatBytes(library.total_bytes) }) }}</span>
            </div>
            <ul class="flex flex-col gap-[2px]">
              <li v-for="root in library.roots" :key="root.path" class="flex items-start gap-1 font-mono text-xs wrap-anywhere" :class="root.exists ? 'text-muted' : 'text-warning'" :data-missing="!root.exists || undefined">
                <AppIcon v-if="!root.exists" name="alert" :size="12" class="mt-[2px] flex-none" :title="t('welcome.rootMissing')" />{{ root.path }}
              </li>
            </ul>
          </li>
          <li v-for="key in off" :key="key" class="flex flex-wrap items-center gap-2 rounded-md hairline border-border p-3 text-muted" :data-off="key">
            <span class="font-medium">{{ t(`welcome.lib.${key}` as MessageKey) }}</span>
            <span class="lm-badge">{{ t('welcome.off') }}</span>
            <span class="text-xs">{{ t('welcome.offHint') }}</span>
            <RouterLink to="/settings/library" class="text-xs">{{ t('welcome.offLink') }}</RouterLink>
          </li>
        </ul>
        <p v-if="hasRoot" class="flex items-center gap-2 text-sm" data-testid="welcome-estimate">
          <AppIcon name="clock" :size="14" class="flex-none text-muted" />{{ t('welcome.estimate', { count: (info?.file_count ?? 0).toLocaleString(), size: formatBytes(info?.total_bytes ?? 0), minutes }) }}
        </p>
      </section>

      <section v-if="!hasRoot" class="flex flex-col gap-2 rounded-md hairline border-border p-3" role="alert" data-testid="welcome-no-roots">
        <p class="flex items-center gap-2 font-medium text-warning"><AppIcon name="alert" :size="14" class="flex-none" />{{ t('welcome.noRoots.title') }}</p>
        <p class="text-sm text-muted">{{ t(info?.standalone ? 'welcome.noRoots.standalone' : 'welcome.noRoots.plugin') }}</p>
        <div><RouterLink to="/settings/library" class="lm-btn lm-btn--sm">{{ t('welcome.noRoots.settings') }}</RouterLink></div>
      </section>

      <section class="flex flex-col gap-2" :aria-label="t('welcome.storage')">
        <h2 class="lm-overline">{{ t('welcome.storage') }}</h2>
        <SidecarModeField v-model:mode="mode" v-model:path="path" :path-missing="pathMissing" :disabled="busy" />
        <p class="lm-hint">{{ t('welcome.storage.hint') }}</p>
      </section>

      <div class="flex flex-col gap-2">
        <div class="flex flex-wrap items-center gap-2 phone:flex-col phone:items-stretch">
          <button type="button" class="lm-btn lm-btn--primary phone:min-h-touch" :disabled="busy || !hasRoot" data-testid="welcome-start" @click="submit(false)">{{ t('welcome.start') }}</button>
          <button type="button" class="lm-btn phone:min-h-touch" :disabled="busy" data-testid="welcome-later" @click="submit(true)">{{ t('welcome.later') }}</button>
        </div>
        <p class="lm-hint">{{ t('welcome.later.hint') }}</p>
        <p v-if="failure" class="flex items-center gap-1 text-sm text-danger" role="alert" data-testid="welcome-error"><AppIcon name="alert" :size="14" class="flex-none" />{{ failure }}</p>
      </div>
    </div>

    <StateBlock v-else-if="phase === 'scanning'" kind="loading" :title="t('welcome.scanning.title')" :message="t('welcome.scanning.body')" data-testid="welcome-scanning">
      <p v-if="details" class="text-xs text-muted wrap-anywhere">{{ t('welcome.scanning.details', { details }) }}</p>
    </StateBlock>

    <StateBlock v-else kind="error" :title="t('welcome.scanFailed.title')" :message="details" data-testid="welcome-failed" @retry="firstRun.check()" />
  </PageShell>
</template>
