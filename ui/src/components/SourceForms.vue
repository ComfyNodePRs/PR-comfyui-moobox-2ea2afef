<script setup lang="ts">
/** The URL forms the link dialog accepts: the server's list of sites, the built-in table when it cannot be read. */
import { onMounted, ref } from 'vue'
import { modelSourcesApi } from '@/api/endpoints'
import { MODEL_SOURCE_SITES } from '@/utils/modelSources'
import { t } from '@/i18n'

const examples = ref(MODEL_SOURCE_SITES.map((site) => site.example))

onMounted(async () => {
  try {
    const sources = await modelSourcesApi.list()
    const served = Array.isArray(sources) ? sources.map((source) => source.example_url).filter(Boolean) : []
    if (served.length) examples.value = served
  } catch {
    /* the built-in forms stay */
  }
})
</script>

<template>
  <div class="flex flex-col gap-1" data-testid="source-forms">
    <p class="lm-overline">{{ t('tools.source.forms') }}</p>
    <ul class="flex flex-col gap-[2px] text-xs">
      <li v-for="url in examples" :key="url" class="lm-mono wrap-anywhere">{{ url }}</li>
    </ul>
    <p class="lm-hint">{{ t('tools.source.note') }}</p>
  </div>
</template>
