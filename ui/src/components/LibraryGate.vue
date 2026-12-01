<script setup lang="ts">
/**
 * Wraps an opt-in library page: while the library is off or has no folder it
 * shows that state with one action instead of the page, which mounts (and
 * loads its list) only once the library is ready. Libraries without a feature
 * setting pass straight through.
 */
import { onMounted } from 'vue'
import StateBlock from './StateBlock.vue'
import AppIcon from './AppIcon.vue'
import { useToasts } from '@/composables/useFeedback'
import { useLibraryGate } from '@/composables/useLibraryGate'
import { LIBRARIES } from '@/config/libraries'
import type { LibraryPrefix } from '@/api/types'
import { t } from '@/i18n'

const props = defineProps<{ prefix: LibraryPrefix }>()
const config = LIBRARIES[props.prefix]
const section = t(config.title)
const toasts = useToasts()
const gate = useLibraryGate(config)

onMounted(() => void gate.check())

async function enable(): Promise<void> {
  try {
    await gate.enable()
  } catch (error) {
    toasts.error(t('gate.enableFailed', { section, message: (error as Error).message }))
  }
}
</script>

<template>
  <slot v-if="gate.state.value === 'ready'" />
  <StateBlock v-else-if="gate.state.value === 'loading'" kind="loading" />
  <StateBlock v-else-if="gate.state.value === 'error'" kind="error" :message="t('gate.checkFailed', { message: gate.error.value })" @retry="gate.check()" />
  <StateBlock
    v-else-if="gate.state.value === 'disabled'"
    kind="empty"
    icon="archive"
    :title="t('gate.disabled.title', { section })"
    :message="t('gate.disabled.body')"
    data-testid="library-gate-disabled"
  >
    <button type="button" class="lm-btn lm-btn--primary phone:min-h-touch" data-testid="library-gate-enable" @click="enable">{{ t('gate.enable', { section }) }}</button>
  </StateBlock>
  <StateBlock v-else kind="empty" icon="folder" :title="t('gate.noFolder.title', { section })" :message="t('gate.noFolder.body')" data-testid="library-gate-no-folder">
    <RouterLink to="/settings/library" class="lm-btn lm-btn--primary phone:min-h-touch"><AppIcon name="folder" :size="16" />{{ t('states.library.folders') }}</RouterLink>
  </StateBlock>
</template>
