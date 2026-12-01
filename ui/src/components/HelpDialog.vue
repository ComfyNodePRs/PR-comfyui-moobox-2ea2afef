<script setup lang="ts">
/**
 * Help (rail): the keyboard shortcuts from config/shortcuts.ts, grouped by
 * where they work, a short text tour (its keys come from the same list) and
 * the link to MooBox's own documentation.
 */
import AppIcon from './AppIcon.vue'
import ModalShell from './ModalShell.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { HelpTab } from '@/composables/useHelpDialog'
import { DOCS_URL } from '@/config/credits'
import { SHORTCUT_SCOPES, SHORTCUTS, type Shortcut } from '@/config/shortcuts'
import { t, type MessageKey } from '@/i18n'

const props = withDefaults(defineProps<{ tab?: HelpTab }>(), { tab: 'shortcuts' })
const emit = defineEmits<{ close: [] }>()

const TOUR: { id: string; keys: readonly Shortcut[] }[] = [
  { id: 'library', keys: [] },
  { id: 'filters', keys: [SHORTCUTS.filters, SHORTCUTS.localSearch] },
  { id: 'tokens', keys: [] },
  { id: 'select', keys: [SHORTCUTS.select, SHORTCUTS.selectAll] },
  { id: 'details', keys: [SHORTCUTS.open, SHORTCUTS.send] },
  { id: 'tray', keys: [SHORTCUTS.tray] },
  { id: 'palette', keys: [SHORTCUTS.search] },
  { id: 'appearance', keys: [] },
]

const groups = SHORTCUT_SCOPES.map((group) => ({
  ...group,
  shortcuts: Object.values(SHORTCUTS).filter((entry) => entry.scope === group.scope),
}))
</script>

<template>
  <ModalShell :title="t('help.title')" title-id="help-dialog-title" wide @close="emit('close')">
    <Tabs :default-value="props.tab" class="min-h-0 flex-1 px-5 pb-5">
      <TabsList class="-mx-5 -mt-4 px-5" :aria-label="t('help.tabs')">
        <TabsTrigger value="shortcuts">{{ t('help.shortcuts') }}</TabsTrigger>
        <TabsTrigger value="tour">{{ t('help.tour') }}</TabsTrigger>
        <TabsTrigger value="docs">{{ t('help.docs') }}</TabsTrigger>
      </TabsList>
      <TabsContent value="shortcuts" class="flex min-h-0 flex-col gap-5 overflow-y-auto pt-4">
        <section v-for="group in groups" :key="group.scope" class="flex flex-col gap-2" :aria-labelledby="`help-scope-${group.scope}`">
          <h3 :id="`help-scope-${group.scope}`" class="lm-overline">{{ t(group.label) }}</h3>
          <dl class="grid grid-cols-[minmax(8rem,max-content)_1fr] items-center gap-x-4 gap-y-2 text-sm phone:grid-cols-1 phone:gap-y-1">
            <template v-for="entry in group.shortcuts" :key="entry.label">
              <dt class="flex flex-wrap items-center gap-1">
                <template v-for="(key, index) in entry.keys" :key="key">
                  <span v-if="index" class="text-xs text-muted">{{ t('shortcuts.or') }}</span>
                  <kbd class="lm-kbd">{{ key }}</kbd>
                </template>
              </dt>
              <dd class="phone:mb-2">{{ t(entry.label) }}</dd>
            </template>
          </dl>
        </section>
      </TabsContent>
      <TabsContent value="tour" class="flex min-h-0 flex-col gap-3 overflow-y-auto pt-4">
        <p class="lm-hint">{{ t('help.tourIntro') }}</p>
        <ol class="flex flex-col gap-4" data-testid="help-tour">
          <li v-for="(step, index) in TOUR" :key="step.id" class="grid grid-cols-[1.5rem_1fr] gap-x-2">
            <span class="font-mono text-sm text-muted tabular-nums" aria-hidden="true">{{ index + 1 }}</span>
            <div class="flex flex-col gap-1">
              <h3 class="text-sm font-medium">{{ t(`help.tour.${step.id}.title` as MessageKey) }}</h3>
              <p class="text-sm text-muted">{{ t(`help.tour.${step.id}.text` as MessageKey) }}</p>
              <p v-if="step.keys.length" class="flex flex-wrap items-center gap-1 text-xs text-muted">
                <template v-for="entry in step.keys" :key="entry.label">
                  <kbd v-for="key in entry.keys" :key="key" class="lm-kbd" :title="t(entry.label)">{{ key }}</kbd>
                </template>
              </p>
            </div>
          </li>
        </ol>
      </TabsContent>
      <TabsContent value="docs" class="flex min-h-0 flex-col gap-3 overflow-y-auto pt-4">
        <p class="lm-hint">{{ t('help.docsIntro') }}</p>
        <a :href="DOCS_URL" target="_blank" rel="noopener noreferrer" class="lm-row flex min-h-control items-center gap-3 px-3 text-fg no-underline phone:min-h-touch">
          <span class="min-w-0 flex-1">{{ t('help.doc.moobox') }}</span>
          <AppIcon name="external" :size="15" class="flex-none text-muted" />
        </a>
      </TabsContent>
    </Tabs>
  </ModalShell>
</template>
