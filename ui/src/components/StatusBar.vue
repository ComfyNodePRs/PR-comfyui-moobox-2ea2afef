<script setup lang="ts">
/**
 * Bottom status bar of the app shell: refresh / scan state, the browse page's
 * result count (polite live region) and selection size, and the download
 * queue (active count with overall progress and speed; queued, paused, failed
 * and rate limited only when they apply, a quiet idle text otherwise), a link
 * to the Downloads page.
 * Hidden on phones, where the bottom navigation takes the edge (the phone
 * toolbar keeps its own screen-reader count).
 */
import { computed } from 'vue'
import { useDownloadQueue } from '@/composables/useDownloadQueue'
import { pageStatus } from '@/composables/usePageStatus'
import { useRefresh } from '@/composables/useRefresh'
import { formatSpeed, progressPercent } from '@/utils/format'
import { t } from '@/i18n'

const refresh = useRefresh()
const { queue, stats, worker, active, paused } = useDownloadQueue(5000)

const scanText = computed(() => {
  if (!refresh.busy.value) return ''
  return refresh.phase.value === 'scanning' ? t('refresh.scanning') : t('refresh.busy')
})

const downloadText = computed(() => {
  const parts: string[] = []
  const running = active.value
  if (paused.value) parts.push(t('status.downloadsPaused'))
  if (running.length) {
    const percent = running.reduce((sum, item) => sum + progressPercent(item.progress, item.bytes_downloaded, item.total_bytes), 0) / running.length
    parts.push(t('status.downloading', { count: running.length, percent: Math.floor(percent) }))
    const speed = formatSpeed(running.reduce((sum, item) => sum + (item.bytes_per_second ?? 0), 0))
    if (speed) parts.push(speed)
  }
  const queued = queue.value.filter((item) => item.status === 'queued').length
  const held = queue.value.filter((item) => item.status === 'paused').length
  if (queued) parts.push(t('status.queued', { count: queued }))
  if (held) parts.push(t('status.pausedItems', { count: held }))
  if (stats.value.failed) parts.push(t('status.failed', { count: stats.value.failed }))
  if (worker.value?.rate_limited) parts.push(t('status.rateLimited'))
  return parts.length ? parts.join(' · ') : t('status.downloadsIdle')
})
</script>

<template>
  <footer
    class="flex min-h-[1.75rem] min-w-0 flex-none items-center gap-5 hairline-t border-border bg-rail px-4 text-xs text-muted tabular-nums phone:hidden"
    :aria-label="t('status.label')"
  >
    <span v-if="scanText" class="flex-none">{{ scanText }}</span>
    <span class="flex-none" aria-live="polite">{{ pageStatus.count }}</span>
    <span v-if="pageStatus.selected" class="flex-none">{{ t('library.selected', { count: pageStatus.selected }) }}</span>
    <!-- Shrinks with an ellipsis on narrow windows; the full text is its tooltip. -->
    <RouterLink
      to="/downloads"
      class="ml-auto min-w-0 truncate text-muted no-underline hover:text-fg"
      :title="downloadText"
      data-testid="status-downloads"
    >{{ downloadText }}</RouterLink>
  </footer>
</template>
