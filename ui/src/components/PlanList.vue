<script setup lang="ts">
/**
 * The shared renderer of a dry-run plan (PlanResponse.plan): a count line and
 * one section per status, conflicts and errors first. Paths are shown relative
 * to their library root; a move into a taken name shows the name it gets.
 */
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'
import type { PlanItem, PlanStatus } from '@/api/types'
import { groupPlan, PLAN_STATUS_ORDER, reasonText } from '@/utils/plan'
import { displayPath } from '@/utils/modelActions'
import { t, type MessageKey } from '@/i18n'

const props = withDefaults(defineProps<{ items: PlanItem[]; roots?: string[]; limit?: number }>(), { roots: () => [], limit: 100 })

const groups = computed(() => groupPlan(props.items))
const sections = computed(() => PLAN_STATUS_ORDER.filter((status) => groups.value[status].length))
const BADGE: Record<PlanStatus, string> = {
  conflict: 'lm-badge--warning',
  error: 'lm-badge--danger',
  ok: 'lm-badge--accent',
  skip: '',
}

const show = (path: string | null) => (path ? displayPath(path, props.roots) : '')
</script>

<template>
  <div class="flex flex-col gap-3" data-testid="plan-list">
    <p class="flex flex-wrap gap-2 text-sm" role="status">
      <span v-for="status in sections" :key="status" class="lm-badge" :class="BADGE[status]" :data-status="status">
        {{ t(`plan.${status}` as MessageKey) }}: {{ groups[status].length }}
      </span>
    </p>
    <section v-for="status in sections" :key="status" :aria-label="t(`plan.${status}` as MessageKey)">
      <h3 class="lm-overline mb-1">{{ t(`plan.${status}` as MessageKey) }}</h3>
      <ul class="flex max-h-[min(220px,30vh)] flex-col gap-1 overflow-y-auto rounded-md hairline border-border bg-surface p-2 text-xs">
        <li v-for="(item, index) in groups[status].slice(0, limit)" :key="`${item.source}-${index}`" class="grid gap-[2px] hairline-b border-border pb-1 last:border-b-0" :data-status="item.status">
          <span v-if="item.model" class="font-medium">{{ item.model }}</span>
          <span class="lm-mono wrap-anywhere" :class="item.target ? 'text-muted' : ''">{{ show(item.source) }}</span>
          <span v-if="item.target && item.target !== item.source" class="lm-mono wrap-anywhere"><AppIcon name="arrowDown" :size="12" /> {{ show(item.target) }}</span>
          <span v-if="item.disposal" class="text-muted">{{ t(`plan.disposal.${item.disposal}` as MessageKey) }}</span>
          <span v-if="item.reason && item.status !== 'ok'" class="text-muted">{{ reasonText(item) }}</span>
        </li>
        <li v-if="groups[status].length > limit" class="text-muted">{{ t('plan.more', { count: groups[status].length - limit }) }}</li>
      </ul>
    </section>
  </div>
</template>
