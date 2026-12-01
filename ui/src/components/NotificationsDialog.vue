<script setup lang="ts">
/**
 * Activity (rail): the activity centre (running work and this session's
 * messages, ActivityPanel.vue), the browser-only "Show update notifications"
 * switch (the rail's update badge) and the installed MooBox LM version.
 */
import { onMounted } from 'vue'
import ActivityPanel from './ActivityPanel.vue'
import ModalShell from './ModalShell.vue'
import VersionFacts from './settings/VersionFacts.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAppSettings } from '@/composables/useAppSettings'
import { useUpdateNotifications } from '@/composables/useUpdates'
import { t } from '@/i18n'

const emit = defineEmits<{ close: [] }>()

const appSettings = useAppSettings()
onMounted(() => void appSettings.load())
const showUpdates = useUpdateNotifications()
</script>

<template>
  <ModalShell :title="t('notifications.title')" title-id="notifications-dialog-title" @close="emit('close')">
    <Tabs default-value="activity" class="min-h-0 flex-1 px-5 pb-5">
      <TabsList class="-mx-5 -mt-4 px-5" :aria-label="t('notifications.tabs')">
        <TabsTrigger value="activity">{{ t('activity.tab') }}</TabsTrigger>
        <TabsTrigger value="updates">{{ t('notifications.updates') }}</TabsTrigger>
      </TabsList>
      <TabsContent value="activity" class="flex min-h-0 flex-col gap-4 overflow-y-auto pt-4">
        <div class="flex items-start justify-between gap-4">
          <div class="flex flex-col gap-1">
            <label for="notify-updates" class="cursor-pointer text-sm font-medium text-fg">{{ t('notifications.showUpdates') }}</label>
            <p id="notify-updates-hint" class="text-xs text-muted">{{ t('notifications.showUpdatesHint') }}</p>
          </div>
          <input
            id="notify-updates"
            v-model="showUpdates"
            type="checkbox"
            role="switch"
            class="lm-switch flex-none"
            :aria-checked="showUpdates"
            aria-describedby="notify-updates-hint"
          />
        </div>
        <ActivityPanel @navigate="emit('close')" />
      </TabsContent>
      <TabsContent value="updates" class="overflow-y-auto pt-4">
        <VersionFacts />
      </TabsContent>
    </Tabs>
  </ModalShell>
</template>
