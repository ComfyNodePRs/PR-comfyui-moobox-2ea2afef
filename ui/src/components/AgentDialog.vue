<script setup lang="ts">
/**
 * "Enrich metadata (AI)": one or more models. Without a configured LLM the dialog only points to the AI settings;
 * otherwise it names how many models can be read (linked to a source whose page the agent reads), how many
 * are skipped, and that the page text goes to the configured provider. The run itself is an activity job.
 */
import { computed, onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from './AppIcon.vue'
import ModalShell from './ModalShell.vue'
import type { ModelItem } from '@/api/types'
import { agentRunning, llmConfigured, loadAgentStatus } from '@/composables/useAgent'
import { enrichmentState } from '@/utils/modelSources'
import { t } from '@/i18n'

const props = defineProps<{ items: ModelItem[] }>()
const emit = defineEmits<{ close: []; confirm: [items: ModelItem[]] }>()

const targets = computed(() => props.items.filter((item) => enrichmentState(item).state === 'ok'))
const skipped = computed(() => props.items.length - targets.value.length)
/** Why nothing can run: the single model's own reason, or the count of the selection. */
const noneText = computed(() => {
  if (props.items.length !== 1) return t('agent.noneLinked', { count: props.items.length })
  const state = enrichmentState(props.items[0])
  return state.state === 'unsupported' ? t('agent.unsupportedSource', { site: state.label }) : t('agent.needsSource')
})

onMounted(() => void loadAgentStatus())
</script>

<template>
  <ModalShell :title="t('agent.title')" title-id="agent-dialog-title" @close="emit('close')">
    <div class="flex flex-col gap-3 px-5 pb-4 text-sm" data-testid="agent-body">
      <p v-if="llmConfigured === null" class="flex items-center gap-2 text-muted" role="status">
        <span class="size-[12px] animate-spinner rounded-pill border-2 border-border border-t-accent" aria-hidden="true" />
        {{ t('agent.checking') }}
      </p>
      <template v-else-if="llmConfigured === false">
        <p class="flex items-start gap-2" data-testid="agent-no-llm">
          <AppIcon name="alert" :size="16" class="mt-px flex-none" />
          <span>{{ t('agent.noLlm') }}</span>
        </p>
      </template>
      <template v-else>
        <p v-if="agentRunning" class="flex items-start gap-2" data-testid="agent-busy" role="status">
          <AppIcon name="alert" :size="16" class="mt-px flex-none" />
          <span>{{ t('agent.running') }}</span>
        </p>
        <p v-else-if="!targets.length" data-testid="agent-none">
          {{ noneText }}
        </p>
        <template v-else>
          <p data-testid="agent-scope">
            {{ targets.length === 1 ? t('agent.scopeOne', { name: targets[0].model_name || targets[0].file_name }) : t('agent.scopeMany', { count: targets.length }) }}
          </p>
          <p v-if="skipped" class="text-muted" data-testid="agent-skipped">{{ t('agent.skipped', { count: skipped }) }}</p>
          <p class="text-muted">{{ t('agent.privacy') }}</p>
        </template>
      </template>
    </div>
    <footer class="flex flex-wrap justify-end gap-2 hairline-t border-border px-5 py-3">
      <button type="button" class="lm-btn" @click="emit('close')">{{ llmConfigured === false || !targets.length ? t('common.close') : t('common.cancel') }}</button>
      <RouterLink v-if="llmConfigured === false" class="lm-btn lm-btn--primary" to="/settings/integrations" @click="emit('close')">
        <AppIcon name="settings" :size="16" />{{ t('agent.openSettings') }}
      </RouterLink>
      <button
        v-else-if="llmConfigured && targets.length"
        type="button"
        class="lm-btn lm-btn--primary"
        :disabled="agentRunning"
        @click="emit('confirm', targets)"
      >
        <AppIcon name="sparkle" :size="16" />{{ targets.length === 1 ? t('agent.run') : t('agent.runCount', { count: targets.length }) }}
      </button>
    </footer>
  </ModalShell>
</template>
