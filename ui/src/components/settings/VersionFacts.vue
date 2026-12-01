<script setup lang="ts">
/** What is installed (version, commit, install type, UI build): Settings > About and the Notifications dialog. Local facts only. */
import { onMounted, ref, shallowRef } from 'vue'
import { systemApi, type VersionInfo } from '@/api/maintenance'
import { installTypeText, uiBuildStamp } from '@/utils/about'
import { t } from '@/i18n'

const info = shallowRef<VersionInfo | null>(null)
const failed = ref(false)

onMounted(async () => {
  try {
    info.value = await systemApi.versionInfo()
  } catch {
    failed.value = true
  }
})
</script>

<template>
  <div class="flex flex-col gap-2">
    <dl class="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm" data-testid="about-facts">
      <dt class="text-muted">{{ t('about.version') }}</dt>
      <dd class="font-mono text-xs leading-normal" data-testid="about-version">{{ failed ? '-' : (info?.app_version ?? info?.version ?? '…') }}</dd>
      <template v-if="info?.commit && info.commit !== 'stable'">
        <dt class="text-muted">{{ t('about.commit') }}</dt>
        <dd class="font-mono text-xs leading-normal">{{ info.commit }}<template v-if="info.commit_date && info.commit_date !== 'unknown'"> ({{ info.commit_date }})</template></dd>
      </template>
      <template v-if="info?.branch && info.branch !== 'unknown'">
        <dt class="text-muted">{{ t('about.branch') }}</dt>
        <dd class="font-mono text-xs leading-normal">{{ info.branch }}</dd>
      </template>
      <template v-if="info">
        <dt class="text-muted">{{ t('about.installType') }}</dt>
        <dd class="min-w-0 text-xs leading-normal" data-testid="about-install">{{ installTypeText(info.has_git) }}</dd>
      </template>
      <dt class="text-muted">{{ t('about.uiBuild') }}</dt>
      <dd class="font-mono text-xs leading-normal" data-testid="about-ui-build">{{ uiBuildStamp() }}</dd>
    </dl>
  </div>
</template>
