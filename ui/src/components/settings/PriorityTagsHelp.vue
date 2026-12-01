<script setup lang="ts">
/** "Format" disclosure under the priority-tag fields: the syntax, an example and what the tags drive. */
import { t } from '@/i18n'
</script>

<template>
  <details class="text-xs text-muted" data-testid="priority-help">
    <summary class="inline-flex min-h-control-sm cursor-pointer items-center text-fg">{{ t('ptags.help.toggle') }}</summary>
    <div class="mt-1 flex flex-col gap-2">
      <p>{{ t('ptags.help.syntax') }}</p>
      <code class="block rounded-sm bg-sunken px-2 py-1 font-mono wrap-anywhere">{{ t('ptags.help.example') }}</code>
      <p>{{ t('ptags.help.drives') }}</p>
    </div>
  </details>
</template>
